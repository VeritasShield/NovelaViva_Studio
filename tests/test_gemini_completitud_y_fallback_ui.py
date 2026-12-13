"""
tests/test_gemini_completitud_y_fallback_ui.py - Pruebas herméticas ($0 COP) Phase 1:
1. Validación de completitud con propuestas finales v2.3 (con/sin espacio post ':', múltiples propuestas, ratio sobre prosa limpia).
2. Telemetría explícita de HTTP 200 rechazado (ruta principal y retry HTTP 400), break inmediato y descarte de HTTP 404.
3. Retiro de gemini-2.5-flash del catálogo SSOT, cascada por defecto, HTML estático y compatibilidad Legado en GET /api/config/ia.
4. Contratos DOM/ESM/CSS-tokens/LOC/capa del selector visual de modelos fallback.
"""

import asyncio
import json
import re
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.ia_circuit_breaker import CircuitBreaker
from core.ia_cliente_gemini import async_traducir_lote_literario
from core.ia_gemini_config import (
    CATALOGO_MODELOS_GEMINI,
    MODELOS_CASCADA_DEFECTO,
    MODELOS_CON_THINKING_ZERO,
    MODELOS_GEMINI_PERMITIDOS,
    resolver_cascada_modelos_gemini,
    validar_completitud_lote,
)
from core.ia_gemini_diagnostico import diagnosticar_completitud_lote
from core.studio_engine import StudioEngine
from ui.server import app, app_state


BASE_DIR = Path(__file__).resolve().parent.parent
ORIG_LARGO = (
    "Elena walked quietly across the stone courtyard beneath the evening rain while holding a small brass lantern. "
    "Marco waited beside the wooden gate and watched the shadows moving between the ancient pillars of the archive. "
    "Neither of them spoke until the distant bell rang across the misty valley and the northern tower lit up."
)
TRAD_LARGA = (
    "Elena cruzó en silencio el patio de piedra bajo la lluvia vespertina sosteniendo una pequeña linterna de latón. "
    "Marco aguardaba junto al portón de madera y observaba las sombras moverse entre los pilares antiguos del archivo. "
    "Ninguno habló hasta que la campana resonó en el valle brumoso y la torre norte se iluminó."
)


class _FakeResp:
    def __init__(self, status: int, body: dict | str) -> None:
        self.status = status
        self._body = body

    async def __aenter__(self) -> "_FakeResp":
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False

    async def json(self) -> dict:
        return self._body if isinstance(self._body, dict) else json.loads(self._body)

    async def text(self) -> str:
        return json.dumps(self._body) if isinstance(self._body, dict) else str(self._body)


def _dyn_key(idx: int) -> str:
    return "".join(["AIza", f"SyntheticTestSlot{idx}", "X" * 16])


def test_01_completitud_acepta_propuestas_finales_con_y_sin_espacio_y_inline() -> None:
    con_espacio = TRAD_LARGA + '\n⟦PROPUESTA_ENTIDAD: {"id":"valle_brumoso","tipo":"sitio","claves":["Misty Valley"]}⟧'
    sin_espacio = TRAD_LARGA + '\n⟦PROPUESTA_ENTIDAD:{"id":"elena","tipo":"personaje","nombre":"Elena"}⟧'
    multiples = (
        TRAD_LARGA
        + '\n\n⟦PROPUESTA_ENTIDAD: {"id":"torre_norte","tipo":"sitio"}⟧\n\n'
        + '⟦PROPUESTA_FX:{"id":"campana_eco","patron":"campana"}⟧\n'
    )
    inline_misma_linea = TRAD_LARGA + ' ⟦PROPUESTA_ENTIDAD: {"id":"archivo_antiguo","tipo":"sitio"}⟧'
    cierre_inline = TRAD_LARGA[:-1] + " ⟦P:elena|¿Qué fue eso?⟧"
    cierre_fx = TRAD_LARGA + " ⟦FX:crujido_madera|¡Crac!⟧"

    for muestra in (con_espacio, sin_espacio, multiples, inline_misma_linea, cierre_inline, cierre_fx):
        assert diagnosticar_completitud_lote(muestra, ORIG_LARGO) is None
        assert validar_completitud_lote(muestra, ORIG_LARGO) is True


def test_02_completitud_rechaza_prosa_corta_cortada_y_json_truncado() -> None:
    prosa_corta_con_json_largo = (
        "Elena caminó por el patio.\n"
        '⟦PROPUESTA_ENTIDAD: {"id":"valle_brumoso","tipo":"sitio","claves":["Misty Valley","Vale"],'
        '"descripcion":"' + ("x" * 260) + '"}⟧'
    )
    razon_len = diagnosticar_completitud_lote(prosa_corta_con_json_largo, ORIG_LARGO)
    assert razon_len is not None and razon_len.startswith("longitud_insuficiente")
    assert validar_completitud_lote(prosa_corta_con_json_largo, ORIG_LARGO) is False

    prosa_truncada_sin_punto = TRAD_LARGA[:-14] + '\n⟦PROPUESTA_ENTIDAD: {"id":"torre_norte","tipo":"sitio"}⟧'
    razon_punc = diagnosticar_completitud_lote(prosa_truncada_sin_punto, ORIG_LARGO)
    assert razon_punc is not None and razon_punc.startswith("sin_puntuacion_terminal")

    json_sin_cerrar = TRAD_LARGA + '\n⟦PROPUESTA_ENTIDAD: {"id":"torre_norte"'
    razon_json = diagnosticar_completitud_lote(json_sin_cerrar, ORIG_LARGO)
    assert razon_json is not None and razon_json.startswith("tag_sin_cerrar")

    tag_sin_cierre_doble = TRAD_LARGA + '\n⟦PROPUESTA_ENTIDAD: {"id":"torre_norte"}'
    razon_cierre = diagnosticar_completitud_lote(tag_sin_cierre_doble, ORIG_LARGO)
    assert razon_cierre is not None and razon_cierre.startswith("tag_sin_cerrar")


def test_03_rechazo_200_en_ruta_principal_y_retry_400_rompe_inmediato_y_descarta_404() -> None:
    llamadas_p1: list[str] = []

    class _SessionMainReject:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_SessionMainReject":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> _FakeResp:
            llamadas_p1.append(url)
            if "gemini-3.8-flash" in url:
                return _FakeResp(200, {"candidates": [{"content": {"parts": [{"text": TRAD_LARGA[:-10]}]}}]})
            if "gemini-3.6-flash" in url:
                return _FakeResp(400, {"error": {"message": "thinkingBudget disabled"}}) if "thinkingConfig" in json.get("generationConfig", {}) else _FakeResp(
                    200, {"candidates": [{"content": {"parts": [{"text": TRAD_LARGA[:-8]}]}}]}
                )
            return _FakeResp(200, {"candidates": [{"content": {"parts": [{"text": TRAD_LARGA}]}}]})

    aud = ColectorAuditoriaCapitulo("demo", "cap_1", "en", "gemini")
    claves = [_dyn_key(1), _dyn_key(2), _dyn_key(3)]
    with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _SessionMainReject), patch(
        "core.ia_cliente_gemini.esperar_pacing_clave", return_value=None
    ):
        txt, _, err = asyncio.run(
            async_traducir_lote_literario(
                ORIG_LARGO, "Elena: Elena", CircuitBreaker(), claves, "gemini-3.8-flash", {},
                {"traduccion_literaria": "Traduce:\n{texto}"}, audit=aud,
                fallback_models=["gemini-3.6-flash", "gemini-3-flash-preview"],
            )
        )

    assert err is None
    assert txt == TRAD_LARGA
    assert sum(1 for u in llamadas_p1 if "gemini-3.8-flash" in u) == 1
    assert sum(1 for u in llamadas_p1 if "gemini-3.6-flash" in u) == 2  # 400 + 1 retry sin thinkingConfig -> break
    motivo = aud.construir_registro().llamadas_ia[0].motivo_fallback or ""
    assert "HTTP 200 rechazado (gemini-3.8-flash," in motivo
    assert "completitud:sin_puntuacion_terminal" in motivo
    assert "HTTP 200 rechazado (gemini-3.6-flash," in motivo

    llamadas_p2: list[str] = []
    intento_prev = {"n": 0}

    class _Session404Skip:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_Session404Skip":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> _FakeResp:
            llamadas_p2.append(url)
            if "gemini-2.0-flash" in url:
                return _FakeResp(404, {"error": {"code": 404, "message": "retired"}})
            intento_prev["n"] += 1
            if intento_prev["n"] == 1:
                return _FakeResp(503, {"error": {"code": 503}})
            return _FakeResp(200, {"candidates": [{"content": {"parts": [{"text": TRAD_LARGA}]}}]})

    with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _Session404Skip), patch(
        "core.ia_cliente_gemini.esperar_pacing_clave", return_value=None
    ), patch("core.ia_cliente_gemini.asyncio.sleep", return_value=None):
        txt2, _, err2 = asyncio.run(
            async_traducir_lote_literario(
                ORIG_LARGO, "", CircuitBreaker(), [_dyn_key(4)], "gemini-3.8-flash", {},
                {"traduccion_literaria": "Traduce:\n{texto}"},
                fallback_models=["gemini-2.0-flash"],
            )
        )

    assert err2 is None and txt2 == TRAD_LARGA
    assert sum(1 for u in llamadas_p2 if "gemini-2.0-flash" in u) == 1


def test_04_retiro_gemini_2_5_flash_y_soporte_legado_api(tmp_path: Path) -> None:
    ids_cat = [m["id"] for m in CATALOGO_MODELOS_GEMINI]
    assert "gemini-2.5-flash" not in ids_cat
    assert "gemini-2.5-flash" not in MODELOS_CASCADA_DEFECTO
    assert "gemini-2.5-flash" not in MODELOS_GEMINI_PERMITIDOS
    assert "gemini-2.5-flash" not in MODELOS_CON_THINKING_ZERO
    assert resolver_cascada_modelos_gemini(
        "gemini-3.8-flash", fallback_models=["gemini-2.5-flash", "gemini-3.6-flash"]
    ) == ["gemini-3.8-flash", "gemini-3.6-flash"]

    cfg_ex = json.loads((BASE_DIR / "config.example.json").read_text(encoding="utf-8"))
    assert "gemini-2.5-flash" not in json.dumps(cfg_ex.get("ia", {}))
    assert '"gemini-2.5-flash"' not in json.dumps(cfg_ex)

    bib_tmp = tmp_path / "bib"
    bib_tmp.mkdir()
    cfg_tmp = tmp_path / "cfg_legacy.json"
    cfg_tmp.write_text(
        json.dumps({
            "ia": {
                "provider": "gemini",
                "gemini": {"model": "gemini-3.8-flash", "fallback_models": ["gemini-2.5-flash", "gemini-3.6-flash"]},
            }
        }),
        encoding="utf-8",
    )
    prev_engine = app_state._engine
    try:
        app_state.engine = StudioEngine(
            base_dir=BASE_DIR, biblioteca_path=bib_tmp, config_path=cfg_tmp, ejecutar_migraciones=False
        )
        client = TestClient(app)
        res_get = client.get("/api/config/ia")
        assert res_get.status_code == 200
        body = res_get.json()
        assert body["fallback_models"] == ["gemini-2.5-flash", "gemini-3.6-flash"]
        assert "gemini-2.5-flash" not in [m["id"] for m in body["available_models"]]

        res_bad = client.put("/api/config/ia", json={"provider": "gemini", "model": "gemini-2.5-flash"})
        assert res_bad.status_code == 400
    finally:
        app_state.engine = prev_engine


def test_05_ui_fallback_picker_dom_csp_tokens_y_techos_loc() -> None:
    selector_js = (BASE_DIR / "ui" / "web" / "js" / "settings_fallback_selector.js").read_text(encoding="utf-8")
    for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "new Function"):
        assert prohibido not in selector_js

    modal_html = (BASE_DIR / "ui" / "web" / "partials" / "modal_config_sistema.html").read_text(encoding="utf-8")
    assert 'value="gemini-2.5-flash"' not in modal_html
    assert 'id="input-gemini-fallback-models"' not in modal_html
    for req_id in (
        'id="fallback-models-list"',
        'id="select-add-fallback-model"',
        'id="btn-add-fallback-model"',
        'id="btn-reset-fallback-models"',
    ):
        assert req_id in modal_html

    m_grp = modal_html.split('id="group-gemini-fallback"', 1)[1].split('id="group-gemini-key"', 1)[0]
    assert "style=" not in m_grp
    assert not re.search(r'\bon[a-z]+\s*=', m_grp, re.IGNORECASE)

    tokens_css = (BASE_DIR / "ui" / "web" / "css" / "parts" / "01_tokens.css").read_text(encoding="utf-8")
    modals_css = (BASE_DIR / "ui" / "web" / "css" / "parts" / "06_modals_entities.css").read_text(encoding="utf-8")
    definidos = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", tokens_css))
    usados_modals = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", modals_css))
    assert sorted(usados_modals - definidos) == []

    ia_cliente_loc = len((BASE_DIR / "core" / "ia_cliente_gemini.py").read_text(encoding="utf-8").splitlines())
    assert ia_cliente_loc <= 315

    import subprocess
    js_url = (BASE_DIR / "ui" / "web" / "js" / "settings_fallback_selector.js").as_uri()
    node_probe = f"""
const nodes = new Map();
function makeEl(tag) {{
  const el = {{
    tagName: tag.toUpperCase(), children: [], attrs: {{}}, dataset: {{}}, style: {{}},
    className: "", textContent: "", value: "", disabled: false, listeners: {{}},
    appendChild(c) {{ this.children.push(c); if (tag === 'select' && this.children.length === 1) this.value = c.attrs.value || ''; }},
    replaceChildren(...items) {{ this.children = items; if (tag === 'select') this.value = ''; }},
    setAttribute(k, v) {{ this.attrs[k] = v; if (k === 'disabled') this.disabled = true; }},
    addEventListener(e, fn) {{ (this.listeners[e] ||= []).push(fn); }},
    click() {{ for (const fn of this.listeners.click || []) fn({{ target: this }}); }},
  }};
  return el;
}}
for (const [id, tag] of [
  ['fallback-models-list', 'div'], ['select-add-fallback-model', 'select'],
  ['btn-add-fallback-model', 'button'], ['btn-reset-fallback-models', 'button'], ['fallback-models-help', 'small']
]) nodes.set(id, makeEl(tag));
globalThis.document = {{
  getElementById: (id) => nodes.get(id) || null,
  createElement: (tag) => makeEl(tag),
  createTextNode: (t) => ({{ textContent: String(t) }}),
}};
const {{ FallbackModelsSelector }} = await import({json.dumps(js_url)});
const sel = new FallbackModelsSelector();
sel.setCatalog([
  {{ id: 'gemini-3.8-flash', label: 'Gemini 3.8 Flash', tier: 'flash' }},
  {{ id: 'gemini-3.6-flash', label: 'Gemini 3.6 Flash', tier: 'flash' }},
  {{ id: 'gemini-flash-lite-latest', label: 'Gemini Lite', tier: 'lite' }},
]);
sel.setPrimaryModel('gemini-3.8-flash');
sel.setSelected(['gemini-2.5-flash', 'gemini-3.6-flash']);
const listEl = nodes.get('fallback-models-list');
if (listEl.children.length !== 2) throw new Error('Expected 2 rows');
const legacyHtmlText = JSON.stringify(listEl.children[0]);
if (!legacyHtmlText.includes('Legado')) throw new Error('Expected Legado badge');
// Remove Legado row (button index 2 in actions div)
listEl.children[0].children[2].children[2].click();
if (JSON.stringify(sel.getSelected()) !== JSON.stringify(['gemini-3.6-flash'])) throw new Error('Remove failed');
// Add remaining catalog model
nodes.get('select-add-fallback-model').value = 'gemini-flash-lite-latest';
sel.addCurrentSelection();
if (JSON.stringify(sel.getSelected()) !== JSON.stringify(['gemini-3.6-flash', 'gemini-flash-lite-latest'])) throw new Error('Add failed');
// Move second item up
listEl.children[1].children[2].children[0].click();
if (JSON.stringify(sel.getSelected()) !== JSON.stringify(['gemini-flash-lite-latest', 'gemini-3.6-flash'])) throw new Error('Move up failed');
// Primary sync removes matching fallback
sel.setPrimaryModel('gemini-3.6-flash');
if (JSON.stringify(sel.getSelected()) !== JSON.stringify(['gemini-flash-lite-latest'])) throw new Error('Primary sync failed');
"""
    proc = subprocess.run(["node", "--input-type=module", "-e", node_probe], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr

