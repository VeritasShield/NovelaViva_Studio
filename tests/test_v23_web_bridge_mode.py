"""
tests/test_v23_web_bridge_mode.py - Pruebas herméticas ($0 COP) para Modo Puente Web Manual (v2.3-B).
Verifica: export Schema v2.4, 0 llamadas API, stripping de fences, HTTP 422 + override,
ingesta de entidades/FX/SVGs solo-imagen, caché compartida, Audit Trace web_bridge y gates DOM/CSS/ESM.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.repositorio_global import repositorio_global
from core.studio_engine import StudioEngine
from core.web_bridge import MAX_CHARS_RECOMENDADOS_WEB_BRIDGE, limpiar_respuesta_pegada_web_bridge
from ui.server import app, app_state


def _crear_entorno_web_bridge(tmp_path: Path) -> tuple[StudioEngine, str, Path]:
    base_dir = Path(__file__).resolve().parent.parent
    global_tmp = tmp_path / "global_db"
    shutil.copytree(base_dir / "global_db", global_tmp)
    repositorio_global.inicializar(global_tmp)

    bib_dir = tmp_path / "biblioteca_novelas"
    cfg_path = tmp_path / "config.json"
    cfg = {
        "paths": {"global_db": str(global_tmp), "biblioteca_novelas": str(bib_dir)},
        "ia": {"provider": "offline", "fallback_to_offline": False, "modo_descubrimiento_entidades": "offline"},
        "compilador": {
            "max_vinetas_por_capitulo": 0,
            "max_notas_editor_por_capitulo": 2,
            "permitir_vinetas_decorativas_genericas": False,
        },
        "prompts": {"traduccion_literaria": "Traduce al español según {glosario}:\n{texto}"},
        "auditoria": {"habilitado": True, "max_retencion": 5},
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    eng = StudioEngine(
        base_dir=base_dir,
        biblioteca_path=bib_dir,
        config_path=cfg_path,
        ejecutar_migraciones=False,
    )
    slug = eng.crear_novela("Crónica Puente Web", "Fantasía")
    eng.repositorio.guardar_personajes(slug, {
        "arthur_hale": {
            "nombre_mostrar": "Arthur Hale",
            "alias": ["Arthur Hale", "Lord Hale"],
            "genero": "M",
            "emoji": "🗡️",
            "css_alias": "arthur",
            "color_texto": "#60a5fa",
            "color_fondo": "rgba(30, 58, 138, 0.45)",
            "color_borde": "rgba(96, 165, 250, 0.4)",
            "personalidad": "Vanguardia imperial",
        }
    })
    cap_txt = (
        "# Chapter 1: Obsidian Courtyard\n\n"
        "The cold rain beat against the stone courtyard while Arthur Hale gripped his silver sword in silence.\n\n"
        '"Hold the gate until dawn arrives!" Lyra Vance shouted across the flooded plaza while shadows gathered near the altar.\n\n'
        "Behind the broken pillar, the old sentinel nodded slowly and braced his shield for the coming storm."
    )
    (bib_dir / slug / "capitulos_crudos" / "capitulo_1.txt").write_text(cap_txt, encoding="utf-8")
    return eng, slug, base_dir


def test_01_prompt_endpoint_exports_schema_v24_glossary_fx_and_svg_gating(tmp_path: Path) -> None:
    prev_engine = app_state.engine
    eng, slug, base_dir = _crear_entorno_web_bridge(tmp_path)
    app_state.engine = eng
    try:
        client = TestClient(app)
        res0 = client.post("/api/web-bridge/prompt", json={
            "novela_slug": slug, "nombre_capitulo": "capitulo_1", "max_vinetas_svg": 0,
        })
        assert res0.status_code == 200
        d0 = res0.json()
        assert d0["prompt_schema_version"] == PROMPT_SCHEMA_VERSION == "2.4"
        assert d0["max_vinetas_svg"] == 0
        assert "VIÑETAS SVG" not in d0["prompt_completo"]
        assert "```text" in d0["prompt_completo"]
        assert "PROHIBIDO envolver la salida en bloques" not in d0["prompt_completo"]
        assert "arthur_hale" in d0["prompt_completo"]
        assert "[FX ACTIVOS]:" in d0["prompt_completo"]
        assert d0["caracteres_prompt"] == len(d0["prompt_completo"])
        assert d0["personajes_en_glosario"] >= 1
        assert d0["advertencia_longitud"] is None

        res2 = client.post("/api/web-bridge/prompt", json={
            "novela_slug": slug, "nombre_capitulo": "capitulo_1", "max_vinetas_svg": 2,
        })
        assert res2.status_code == 200
        d2 = res2.json()
        assert d2["max_vinetas_svg"] == 2
        assert "⟦VINETA_SVG:" in d2["prompt_completo"]
        assert "de 1 a 2 viñeta(s)" in d2["prompt_completo"]
        assert "radialGradient" in d2["prompt_completo"]

        texto_largo = "Arthur Hale walked silently across the endless bridge under storm clouds. " * 290
        assert len(texto_largo) > MAX_CHARS_RECOMENDADOS_WEB_BRIDGE
        res_long = client.post("/api/web-bridge/prompt", json={
            "novela_slug": slug, "nombre_capitulo": "capitulo_1", "texto_crudo": texto_largo, "max_vinetas_svg": 0,
        })
        assert res_long.status_code == 200
        assert res_long.json()["advertencia_longitud"] is not None
    finally:
        app_state.engine = prev_engine
        repositorio_global.inicializar(base_dir / "global_db")


def test_02_compilar_web_bridge_zero_api_calls_deltas_3layer_fx_svg_xss_cache_and_audit(tmp_path: Path) -> None:
    prev_engine = app_state.engine
    eng, slug, base_dir = _crear_entorno_web_bridge(tmp_path)
    app_state.engine = eng
    try:
        client = TestClient(app)
        fenced_directo = "```text\n\n# Capítulo 1\n\n<div class=\"special-box\">Mensaje</div>\n\n```"
        assert limpiar_respuesta_pegada_web_bridge(fenced_directo) == '# Capítulo 1\n\n<div class="special-box">Mensaje</div>'

        paste = (
            "```text\n\n"
            "# Capítulo 1: Patio de Obsidiana\n\n"
            "La lluvia helada golpeaba el patio de piedra mientras Arthur Hale empuñaba su espada plateada "
            "⟦FX:escala-grito+fx-terror+fx-fuego|¡Arde en tinieblas!⟧.\n\n"
            "<div class=\"special-box\"><div class=\"box-header\">Sistema</div><div class=\"box-content\">Guardia activa.</div></div>\n\n"
            "⟦VINETA_SVG: <svg viewBox=\"0 0 220 120\" onload=\"alert(1)\"><defs><radialGradient id=\"rgOrb\" cx=\"50%\" cy=\"50%\" r=\"50%\"><stop offset=\"0%\" stop-color=\"#38bdf8\"/></radialGradient></defs><script>alert(1)</script>"
            "<circle cx=\"110\" cy=\"60\" r=\"28\" fill=\"url(#rgOrb)\"/></svg>⟧\n\n"
            "⟦VINETA_SVG: <svg viewBox=\"0 0 100 100\"><rect x=\"10\" y=\"10\" width=\"80\" height=\"80\"/></svg>⟧\n\n"
            "⟦H:lyra_vance⟧ —¡Resistid en la puerta hasta el amanecer! —gritó Lyra Vance sobre la plaza inundada.\n\n"
            "<div class=\"editor-note\"><strong>[ 💀 Editor: ]</strong> Nadie trajo paraguas al apocalipsis.</div>\n\n"
            "Detrás del pilar roto, Marcus Hale asintió despacio y alzó su escudo ante la tormenta.\n\n"
            "⟦PROPUESTA_ENTIDAD: {\"id\":\"marcus_hale\",\"tipo\":\"personaje\",\"nombre\":\"Marcus Hale\",\"genero\":\"M\",\"rol\":\"Centinela\",\"accion\":\"auto\"}⟧\n"
            "⟦PROPUESTA_FX: {\"id_efecto\":\"eco_cristal_wb\",\"clases_aplicar\":[\"fx-eco-cristal\"],\"contexto_previo_requerido\":[\"cristal\"],\"frases_o_palabras_dialogo\":[\"tintineo\"]}⟧\n\n"
            "```\n"
        )
        with patch("aiohttp.ClientSession", side_effect=AssertionError("0 llamadas API permitidas en Puente Web")):
            res = client.post("/api/web-bridge/compilar", json={
                "novela_slug": slug,
                "nombre_capitulo": "capitulo_1",
                "texto_respuesta": paste,
                "max_vinetas_svg": 1,
                "forzar_incompleto": False,
                "generar_auditoria": True,
            })

        assert res.status_code == 200, res.text
        data = res.json()
        assert data["proveedor_traduccion"] == "web_bridge"
        assert data["es_fallback"] is False
        assert data["diagnostico_motor"]["origen_traduccion"] == "web_bridge"
        assert data["audit_trace_id"]

        html_path = eng.biblioteca_path / slug / "capitulos_html" / "capitulo_1.html"
        html_final = html_path.read_text(encoding="utf-8")
        body = html_final.split("<body", 1)[1]
        assert body.count('class="vineta-escena vineta-solo-imagen"') == 1
        assert "<radialGradient" in body
        assert 'class="special-box"' in body
        assert 'class="editor-note"' in body
        assert "<script" not in body and "onload=" not in body
        assert "<figcaption>" not in body and "vineta-titulo" not in body
        assert '<span class="fx-dinamico escala-grito fx-terror"><span class="fx-fuego">¡Arde en tinieblas!</span></span>' in body

        db_p = eng.repositorio.leer_personajes(slug)
        assert "marcus_hale" in db_p
        assert "lyra_vance" in db_p

        traza_res = client.get(f"/api/auditoria/{slug}/capitulo_1/{data['audit_trace_id']}")
        assert traza_res.status_code == 200
        traza = traza_res.json()
        assert traza["llamadas_ia"][0]["proveedor"] == "web_bridge"
        assert traza["llamadas_ia"][0]["modelo_efectivo"] == "web_bridge_manual"
        assert traza["llamadas_ia"][0]["reintentos"] == 0
        et_trad = next(e for e in traza["etapas"] if e["nombre"] == "traduccion_ia")
        assert et_trad["delta_stats"]["llamadas_api"] == 0
        assert et_trad["delta_stats"]["svg_stats"]["aceptadas"] == 1
        assert et_trad["delta_stats"]["svg_stats"]["descartadas_limite"] == 1

        # Segunda compilación normal sin forzar debe reutilizar la caché compartida a $0 COP
        with patch("aiohttp.ClientSession", side_effect=AssertionError("0 llamadas API en re-compilación cacheada")):
            res_hit = client.post("/api/compilar", json={
                "novela_slug": slug, "nombre_capitulo": "capitulo_1", "forzar_re_traduccion": False, "generar_auditoria": True,
            })
        assert res_hit.status_code == 200, res_hit.text
        d_hit = res_hit.json()
        assert "cache" in d_hit["diagnostico_motor"]["origen_traduccion"]
    finally:
        app_state.engine = prev_engine
        repositorio_global.inicializar(base_dir / "global_db")


def test_03_http_422_completeness_guard_and_explicit_override(tmp_path: Path) -> None:
    prev_engine = app_state.engine
    eng, slug, base_dir = _crear_entorno_web_bridge(tmp_path)
    app_state.engine = eng
    try:
        client = TestClient(app)
        paste_cortado = "# Capítulo 1\n\nLa lluvia comenzó a caer sobre el patio mientras Arthur levantó la"
        res_422 = client.post("/api/web-bridge/compilar", json={
            "novela_slug": slug, "nombre_capitulo": "capitulo_1", "texto_respuesta": paste_cortado, "forzar_incompleto": False,
        })
        assert res_422.status_code == 422
        det = res_422.json()["detail"]
        assert det["codigo"] == "respuesta_incompleta"
        assert det["mensaje"]

        res_ok = client.post("/api/web-bridge/compilar", json={
            "novela_slug": slug, "nombre_capitulo": "capitulo_1", "texto_respuesta": paste_cortado, "forzar_incompleto": True,
        })
        assert res_ok.status_code == 200
        assert "completitud_forzada" in res_ok.json()["advertencias"]
    finally:
        app_state.engine = prev_engine
        repositorio_global.inicializar(base_dir / "global_db")


def test_04_frontend_zero_innerhtml_no_inline_handlers_canonical_tokens_and_8_css_parts() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    js_path = base_dir / "ui" / "web" / "js" / "editor" / "web_bridge_modal.js"
    html_path = base_dir / "ui" / "web" / "partials" / "modal_web_bridge.html"
    tokens_path = base_dir / "ui" / "web" / "css" / "parts" / "01_tokens.css"
    modals_css_path = base_dir / "ui" / "web" / "css" / "parts" / "06_modals_entities.css"

    js_txt = js_path.read_text(encoding="utf-8")
    for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "new Function"):
        assert prohibido not in js_txt
    assert 'from "../dom_utils.js"' in js_txt

    html_txt = html_path.read_text(encoding="utf-8")
    assert re.search(r'\sstyle\s*=|\son[a-z]+\s*=', html_txt, re.IGNORECASE) is None

    definidas = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", tokens_path.read_text(encoding="utf-8")))
    usadas = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", modals_css_path.read_text(encoding="utf-8")))
    assert sorted(usadas - definidas) == []

    css_parts = sorted((base_dir / "ui" / "web" / "css" / "parts").glob("*.css"))
    assert len(css_parts) == 8

    proc = subprocess.run(
        ["node", "--check", js_path.relative_to(base_dir).as_posix()],
        cwd=str(base_dir), capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_05_served_html_and_real_click_opens_modal_and_fetches_prompt() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    from ui.server import create_app

    client = TestClient(create_app())
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.text
    assert "<!-- @include:" not in html
    for elem_id in (
        'id="btn-puente-web"',
        'id="modal-web-bridge"',
        'id="wb-select-vinetas"',
        'id="btn-wb-copiar-prompt"',
        'id="wb-prompt-output"',
        'id="wb-response-input"',
        'id="btn-wb-compilar"',
    ):
        assert elem_id in html

    modals_css = (base_dir / "ui" / "web" / "css" / "parts" / "06_modals_entities.css").read_text(encoding="utf-8")
    assert ".modal-overlay.active" in modals_css

    node_harness = """
import assert from 'node:assert/strict';

const makeClassList = (initial = []) => {
  const set = new Set(initial.filter(Boolean));
  return {
    add: (...c) => c.forEach((x) => set.add(x)),
    remove: (...c) => c.forEach((x) => set.delete(x)),
    contains: (x) => set.has(x),
    toggle: (x, force) => (force === undefined ? (set.has(x) ? (set.delete(x), false) : (set.add(x), true)) : (force ? (set.add(x), true) : (set.delete(x), false))),
  };
};

const elementsById = new Map();
const docListeners = new Map();

const makeEl = (tag, id = null, initClasses = []) => {
  const listeners = new Map();
  const attrs = new Map();
  const el = {
    tagName: tag.toUpperCase(),
    id: id || '',
    value: '',
    textContent: '',
    innerHTML: '',
    disabled: false,
    checked: false,
    children: [],
    dataset: {},
    style: {},
    isConnected: true,
    classList: makeClassList(initClasses),
    get className() { return ''; },
    set className(v) { el.classList = makeClassList(String(v).split(/\\s+/)); },
    get firstChild() { return el.children[0] || null; },
    get childElementCount() { return el.children.length; },
    get firstElementChild() { return el.children[0] || null; },
    appendChild: (c) => { el.children.push(c); return c; },
    removeChild: (c) => { el.children = el.children.filter((x) => x !== c); },
    replaceChildren: () => { el.children = []; },
    remove: () => {},
    focus: () => {},
    select: () => {},
    setAttribute: (k, v) => attrs.set(k, String(v)),
    getAttribute: (k) => attrs.get(k) ?? null,
    addEventListener: (evt, fn) => {
      if (!listeners.has(evt)) listeners.set(evt, []);
      listeners.get(evt).push(fn);
    },
    dispatchEvent: async (evt) => {
      for (const fn of (listeners.get(evt.type) || [])) {
        await fn(evt);
      }
    },
    click: async () => { await el.dispatchEvent({ type: 'click', target: el }); },
  };
  if (id) elementsById.set(id, el);
  return el;
};

[
  ['div', 'toast-container', []],
  ['button', 'btn-puente-web', ['btn']],
  ['div', 'modal-web-bridge', ['modal-overlay', 'hidden']],
  ['span', 'wb-modal-chapter', []],
  ['select', 'wb-select-vinetas', []],
  ['button', 'btn-wb-regenerar-prompt', []],
  ['button', 'btn-wb-copiar-prompt', []],
  ['div', 'wb-prompt-stats', []],
  ['div', 'wb-length-warning', ['hidden']],
  ['div', 'wb-copy-status', ['hidden']],
  ['textarea', 'wb-prompt-output', []],
  ['textarea', 'wb-response-input', []],
  ['span', 'wb-response-chars', []],
  ['div', 'wb-incomplete-alert', ['hidden']],
  ['label', 'wb-force-row', ['hidden']],
  ['input', 'wb-chk-forzar-incompleto', []],
  ['button', 'btn-wb-compilar', []],
  ['button', 'btn-cerrar-modal-web-bridge', []],
  ['button', 'btn-wb-cancelar', []],
  ['input', 'input-nombre-capitulo', []],
  ['textarea', 'raw-textarea', []],
].forEach(([tag, id, cls]) => makeEl(tag, id, cls));

elementsById.get('wb-select-vinetas').value = '0';

globalThis.setTimeout = () => 0;
globalThis.clearTimeout = () => {};
globalThis.window = { addEventListener: () => {} };
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
globalThis.document = {
  activeElement: null,
  getElementById: (id) => elementsById.get(id) || null,
  createElement: (tag) => makeEl(tag),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t) }),
  addEventListener: (evt, fn) => {
    if (!docListeners.has(evt)) docListeners.set(evt, []);
    docListeners.get(evt).push(fn);
  },
};

const fetchCalls = [];
globalThis.fetch = async (url, init) => {
  fetchCalls.push({ url, body: JSON.parse(init.body) });
  return {
    ok: true,
    status: 200,
    json: async () => ({
      prompt_schema_version: '2.4',
      prompt_completo: 'PROMPT_SCHEMA_2_4_OK',
      caracteres_prompt: 21,
      caracteres_fuente: 18,
      personajes_en_glosario: 1,
      sitios_en_glosario: 0,
      advertencia_longitud: null,
    }),
  };
};

const { EditorWorkbenchController } = await import('./ui/web/js/editor.js');
const editor = new EditorWorkbenchController();
const modalEl = elementsById.get('modal-web-bridge');
const btnPuente = elementsById.get('btn-puente-web');
const toasts = elementsById.get('toast-container');

// 1. Clic sin novela activa -> feedback visible sin abrir modal ni llamar API
await btnPuente.click();
assert.equal(modalEl.classList.contains('active'), false);
assert.equal(modalEl.classList.contains('hidden'), true);
assert.equal(fetchCalls.length, 0);
assert.ok(toasts.children.length >= 1);

// 2. Clic con novela/capítulo activos -> abre modal visible (.active sin .hidden) y consulta /api/web-bridge/prompt
editor.novelaActual = 'cronica_demo';
elementsById.get('input-nombre-capitulo').value = 'capitulo_1';
elementsById.get('raw-textarea').value = 'The silver blade gleamed under the pale moon.';
await btnPuente.click();

assert.equal(modalEl.classList.contains('active'), true);
assert.equal(modalEl.classList.contains('hidden'), false);
assert.equal(modalEl.getAttribute('aria-hidden'), 'false');
assert.equal(fetchCalls.length, 1);
assert.equal(fetchCalls[0].url, '/api/web-bridge/prompt');
assert.equal(fetchCalls[0].body.novela_slug, 'cronica_demo');
assert.equal(fetchCalls[0].body.nombre_capitulo, 'capitulo_1');
assert.equal(elementsById.get('wb-prompt-output').value, 'PROMPT_SCHEMA_2_4_OK');

// 3. Cierre con botón X y con Escape
await elementsById.get('btn-cerrar-modal-web-bridge').click();
assert.equal(modalEl.classList.contains('active'), false);
assert.equal(modalEl.classList.contains('hidden'), true);

await btnPuente.click();
assert.equal(modalEl.classList.contains('active'), true);
for (const fn of (docListeners.get('keydown') || [])) {
  await fn({ key: 'Escape' });
}
assert.equal(modalEl.classList.contains('active'), false);
assert.equal(modalEl.classList.contains('hidden'), true);
"""
    proc_e2e = subprocess.run(
        ["node", "--input-type=module", "-e", node_harness],
        cwd=str(base_dir), capture_output=True, text=True,
    )
    assert proc_e2e.returncode == 0, f"Error en flujo click Puente Web:\n{proc_e2e.stderr}\n{proc_e2e.stdout}"
