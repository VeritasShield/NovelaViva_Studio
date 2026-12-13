"""
tests/test_v25_api_image_generation.py - Suite hermética ($0 COP, cero red real) de Fase 2 v2.5.0:
Generación de ilustraciones bajo demanda con Gemini Image / Imagen API, cabecera x-goog-api-key,
CircuitBreaker aislado, candado de concurrencia 409, configuración en lista blanca y UI segura.
"""

import asyncio
import base64
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Dict, List

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from core.compilador_config import resolver_config_compilador
from core.ia_circuit_breaker import CircuitBreaker, CircuitState
from core.ia_gemini_config import MAX_ILUSTRACIONES_DEFECTO, MAX_VINETAS_DEFECTO, PROMPT_SCHEMA_VERSION
from core.ia_generador_imagenes import (
    ASPECT_RATIOS_ILUSTRACION,
    MODELO_IMAGEN_API_DEFECTO,
    MODELOS_IMAGEN_GEMINI,
    TIMEOUT_GENERACION_IMAGEN_SEG,
    ErrorGeneracionImagenAPI,
    circuit_breaker_imagenes,
    generar_imagen_bytes_api,
    generar_y_guardar_ilustracion_api,
)
from core.ia_imagenes_diagnostico import (
    consultar_modelos_imagen_disponibles,
    obtener_cb_modelo_imagen,
    resetear_circuit_breakers_imagenes,
)
from core.ilustraciones_editorial import MAX_BYTES_ILUSTRACION, guardar_manifest_ilustraciones, obtener_ruta_webp
from core.repositorio_global import repositorio_global
from core.studio_engine import StudioEngine
from ui.server import app, app_state

BASE_DIR = Path(__file__).resolve().parent.parent


def _png_b64(color=(45, 95, 210), size=(120, 160)) -> tuple[bytes, str]:
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="PNG")
    raw = buf.getvalue()
    return raw, base64.b64encode(raw).decode("ascii")


class _FakeResp:
    def __init__(self, status: int, json_data: Any = None, text_data: str = "") -> None:
        self.status = status
        self._json = json_data
        self._text = text_data

    async def __aenter__(self) -> "_FakeResp":
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def json(self) -> Any:
        return self._json

    async def text(self) -> str:
        return self._text


class _FakeClientSession:
    def __init__(self, responder, captured_calls: List[Dict[str, Any]], captured_timeouts: List[Any], **kwargs: Any) -> None:
        self._responder = responder
        self._calls = captured_calls
        captured_timeouts.append(kwargs.get("timeout"))

    async def __aenter__(self) -> "_FakeClientSession":
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    def get(self, url: str, headers: Any = None) -> _FakeResp:
        idx = len(self._calls)
        self._calls.append({"method": "GET", "url": url, "json": None, "headers": dict(headers or {})})
        return self._responder(idx, url, None, headers)

    def post(self, url: str, json: Any = None, headers: Any = None) -> _FakeResp:
        idx = len(self._calls)
        self._calls.append({"method": "POST", "url": url, "json": json, "headers": dict(headers or {})})
        return self._responder(idx, url, json, headers)


def _crear_engine_aislado(tmp_path: Path, *, claves: str = "") -> tuple[StudioEngine, str, Path]:
    global_tmp = tmp_path / "global_db"
    shutil.copytree(BASE_DIR / "global_db", global_tmp)
    repositorio_global.inicializar(global_tmp, force_reload=True)

    bib_dir = tmp_path / "biblioteca_novelas"
    cfg_path = tmp_path / "config.json"
    cfg = {
        "paths": {"global_db": str(global_tmp), "biblioteca_novelas": str(bib_dir)},
        "ia": {
            "provider": "offline",
            "fallback_to_offline": False,
            "modo_descubrimiento_entidades": "offline",
            "gemini": {"api_key": claves, "api_key_env": "GEMINI_KEY_VACIA_TEST"},
        },
        "compilador": {
            "permitir_vinetas_decorativas_genericas": False,
            "max_vinetas_por_capitulo": 0,
            "max_notas_editor_por_capitulo": 2,
            "max_ilustraciones_por_capitulo": 2,
        },
        "prompts": {"traduccion_literaria": "Traduce al español según {glosario}:\n{texto}"},
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    eng = StudioEngine(base_dir=BASE_DIR, biblioteca_path=bib_dir, config_path=cfg_path, ejecutar_migraciones=False)
    slug = eng.crear_novela("Crónicas Imagen API", "Fantasía")
    return eng, slug, bib_dir / slug


def test_01_generate_content_gemini_header_hygiene_and_webp_persistence(tmp_path: Path, monkeypatch) -> None:
    _, b64_png = _png_b64()
    calls: List[Dict[str, Any]] = []
    timeouts: List[Any] = []
    fake_secret = "AIza" + "MockHeaderSecret0123456789ABCDEF"

    def responder(idx: int, url: str, payload: Dict[str, Any], headers: Dict[str, str]) -> _FakeResp:
        return _FakeResp(200, json_data={
            "candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": b64_png}}]}}]
        })

    monkeypatch.setattr("core.ia_generador_imagenes.aiohttp.ClientSession", lambda **kw: _FakeClientSession(responder, calls, timeouts, **kw))

    novel_dir = tmp_path / "novela"
    (novel_dir / "capitulos_html").mkdir(parents=True)
    cb = CircuitBreaker()

    for idx_m, modelo in enumerate(("gemini-2.5-flash-image", "gemini-3.1-flash-image-preview")):
        res = asyncio.run(generar_y_guardar_ilustracion_api(
            novel_dir, "capitulo_1", f"ilus_0{idx_m + 1}", "Dragón plateado bajo lluvia",
            claves=[fake_secret], modelo=modelo, aspect_ratio="16:9", circuit_breaker=cb,
        ))
        assert res["modelo_usado"] == modelo
        assert res["aspect_ratio"] == "16:9"
        webp_path = obtener_ruta_webp(novel_dir, "capitulo_1", f"ilus_0{idx_m + 1}")
        assert webp_path.is_file()
        with Image.open(webp_path) as im:
            assert im.format == "WEBP"

    assert len(calls) == 2
    for c in calls:
        assert ":generateContent" in c["url"]
        assert "?key=" not in c["url"]
        assert fake_secret not in c["url"]
        assert c["headers"].get("x-goog-api-key") == fake_secret
        gen_cfg = c["json"]["generationConfig"]
        assert gen_cfg["responseModalities"] == ["TEXT", "IMAGE"]
        assert gen_cfg["imageConfig"]["aspectRatio"] == "16:9"


def test_02_predict_imagen_model_and_payload_limits(tmp_path: Path, monkeypatch) -> None:
    _, b64_png = _png_b64(color=(200, 30, 50))
    calls: List[Dict[str, Any]] = []
    timeouts: List[Any] = []
    fake_key = "test-imagen-key-1"

    def responder(idx: int, url: str, payload: Dict[str, Any], headers: Dict[str, str]) -> _FakeResp:
        return _FakeResp(200, json_data={"predictions": [{"bytesBase64Encoded": b64_png}]})

    monkeypatch.setattr("core.ia_generador_imagenes.aiohttp.ClientSession", lambda **kw: _FakeClientSession(responder, calls, timeouts, **kw))

    novel_dir = tmp_path / "novela_img"
    (novel_dir / "capitulos_html").mkdir(parents=True)
    res = asyncio.run(generar_y_guardar_ilustracion_api(
        novel_dir, "capitulo_2", "ilus_01", "Ciudadela flotante",
        claves=[fake_key], modelo="imagen-4.0-generate-001", aspect_ratio="3:4", circuit_breaker=CircuitBreaker(),
    ))
    assert res["modelo_usado"] == "imagen-4.0-generate-001"
    assert calls[0]["url"].endswith("/models/imagen-4.0-generate-001:predict")
    assert "?key=" not in calls[0]["url"]
    assert calls[0]["json"]["parameters"] == {"sampleCount": 1, "aspectRatio": "3:4"}

    # Payload corrupto y payload > 15 MB deben rechazarse limpiamente
    def responder_corrupto(idx: int, url: str, payload: Dict[str, Any], headers: Dict[str, str]) -> _FakeResp:
        return _FakeResp(200, json_data={"predictions": [{"bytesBase64Encoded": "%%%no-es-base64%%%"}]})

    monkeypatch.setattr("core.ia_generador_imagenes.aiohttp.ClientSession", lambda **kw: _FakeClientSession(responder_corrupto, calls, timeouts, **kw))
    with pytest.raises(ErrorGeneracionImagenAPI) as exc_bad:
        asyncio.run(generar_imagen_bytes_api("Prompt", claves=[fake_key], modelo="imagen-4.0-generate-001", circuit_breaker=CircuitBreaker()))
    assert exc_bad.value.codigo == "base64_invalido"

    huge_b64 = base64.b64encode(b"x" * (MAX_BYTES_ILUSTRACION + 5)).decode("ascii")
    def responder_huge(idx: int, url: str, payload: Dict[str, Any], headers: Dict[str, str]) -> _FakeResp:
        return _FakeResp(200, json_data={"predictions": [{"bytesBase64Encoded": huge_b64}]})

    monkeypatch.setattr("core.ia_generador_imagenes.aiohttp.ClientSession", lambda **kw: _FakeClientSession(responder_huge, calls, timeouts, **kw))
    with pytest.raises(ErrorGeneracionImagenAPI) as exc_big:
        asyncio.run(generar_imagen_bytes_api("Prompt", claves=[fake_key], modelo="imagen-4.0-generate-001", circuit_breaker=CircuitBreaker()))
    assert exc_big.value.status_code == 413


def test_03_isolated_circuit_breaker_timeout_rotation_and_auth_fast_fail(tmp_path: Path, monkeypatch) -> None:
    assert TIMEOUT_GENERACION_IMAGEN_SEG >= 60.0
    eng, _, _ = _crear_engine_aislado(tmp_path)
    cb_texto = eng.gestor_ia.circuit_breaker
    cb_img = CircuitBreaker(failure_threshold=2, recovery_time=30.0)

    _, b64_ok = _png_b64()
    calls: List[Dict[str, Any]] = []
    timeouts: List[Any] = []
    secret_1 = "AIza" + "AuthSecretKeyOne1234567890ABCD"
    secret_2 = "AIza" + "QuotaKeyTwo0987654321ABCDEFGH"

    # 1) 429 rota clave_1 -> clave_2 y triunfa en clave_2
    def resp_429_luego_ok(idx: int, url: str, payload: Any, headers: Any) -> _FakeResp:
        if idx == 0:
            return _FakeResp(429, text_data=f"Quota exceeded for key={secret_1}")
        return _FakeResp(200, json_data={"candidates": [{"content": {"parts": [{"inlineData": {"data": b64_ok}}]}}]})

    monkeypatch.setattr("core.ia_generador_imagenes.aiohttp.ClientSession", lambda **kw: _FakeClientSession(resp_429_luego_ok, calls, timeouts, **kw))
    img_bytes, mod_used = asyncio.run(generar_imagen_bytes_api(
        "Escena", claves=[secret_1, secret_2], circuit_breaker=cb_img, pacing_dict={}, pacing_seg=0.0,
    ))
    assert len(img_bytes) > 0 and mod_used == MODELO_IMAGEN_API_DEFECTO
    assert len(calls) == 2 and timeouts[0].total >= 60.0

    # 2) Todos los intentos 429 abren SOLO cb_img; cb_texto permanece CLOSED y limpio
    calls.clear()
    def resp_siempre_429(idx: int, url: str, payload: Any, headers: Any) -> _FakeResp:
        return _FakeResp(429, text_data="RESOURCE_EXHAUSTED")

    monkeypatch.setattr("core.ia_generador_imagenes.aiohttp.ClientSession", lambda **kw: _FakeClientSession(resp_siempre_429, calls, timeouts, **kw))
    for _ in range(2):
        with pytest.raises(ErrorGeneracionImagenAPI) as exc_429:
            asyncio.run(generar_imagen_bytes_api(
                "Escena", claves=[secret_1, secret_2], circuit_breaker=cb_img, pacing_dict={}, pacing_seg=0.0,
            ))
        assert exc_429.value.status_code == 429 and exc_429.value.abortar_lote is True

    assert cb_img.state == CircuitState.OPEN
    assert cb_texto.state == CircuitState.CLOSED
    assert cb_texto.failure_count == 0

    # 3) 401/403 hace fast-fail inmediato en la clave 1 sin probar clave 2 ni filtrar secreto
    calls.clear()
    cb_auth = CircuitBreaker(failure_threshold=3)
    def resp_403(idx: int, url: str, payload: Any, headers: Any) -> _FakeResp:
        return _FakeResp(403, text_data=f"API_KEY_INVALID detail {secret_1}")

    monkeypatch.setattr("core.ia_generador_imagenes.aiohttp.ClientSession", lambda **kw: _FakeClientSession(resp_403, calls, timeouts, **kw))
    with pytest.raises(ErrorGeneracionImagenAPI) as exc_auth:
        asyncio.run(generar_imagen_bytes_api(
            "Escena", claves=[secret_1, secret_2], circuit_breaker=cb_auth, pacing_dict={}, pacing_seg=0.0,
        ))
    assert len(calls) == 1
    assert exc_auth.value.status_code == 403 and exc_auth.value.abortar_lote is True
    assert secret_1 not in exc_auth.value.mensaje_usuario
    assert "Copiar Prompt Nano Banana" in exc_auth.value.mensaje_usuario


def test_04_whitelisted_config_api_and_example_json(tmp_path: Path, monkeypatch) -> None:
    cfg_def = resolver_config_compilador({})
    assert cfg_def["modelo_imagen_api"] == MODELO_IMAGEN_API_DEFECTO
    assert cfg_def["aspect_ratio_ilustraciones"] == "3:4"

    cfg_bad = resolver_config_compilador({
        "compilador": {"modelo_imagen_api": "modelo-hack", "aspect_ratio_ilustraciones": "99:1"}
    })
    assert cfg_bad["modelo_imagen_api"] == MODELO_IMAGEN_API_DEFECTO
    assert cfg_bad["aspect_ratio_ilustraciones"] == "3:4"

    eng, _, _ = _crear_engine_aislado(tmp_path)
    monkeypatch.setattr(app_state, "_engine", eng)
    client = TestClient(app)

    g_res = client.get("/api/config/compilador")
    assert g_res.status_code == 200
    g_data = g_res.json()
    assert g_data["modelo_imagen_api"] == MODELO_IMAGEN_API_DEFECTO
    assert g_data["aspect_ratio_ilustraciones"] == "3:4"
    assert [m["id"] for m in g_data["modelos_imagen_disponibles"]] == list(MODELOS_IMAGEN_GEMINI)
    assert g_data["aspect_ratios_disponibles"] == list(ASPECT_RATIOS_ILUSTRACION)

    # Compatibilidad con PUT legado (4 campos sin campos nuevos)
    p_leg = client.put("/api/config/compilador", json={
        "permitir_vinetas_decorativas_genericas": False,
        "max_vinetas_por_capitulo": 0, "max_notas_editor_por_capitulo": 2, "max_ilustraciones_por_capitulo": 2,
    })
    assert p_leg.status_code == 200

    p_ok = client.put("/api/config/compilador", json={
        "permitir_vinetas_decorativas_genericas": False,
        "max_vinetas_por_capitulo": 0, "max_notas_editor_por_capitulo": 2, "max_ilustraciones_por_capitulo": 3,
        "modelo_imagen_api": "imagen-4.0-generate-001", "aspect_ratio_ilustraciones": "16:9",
    })
    assert p_ok.status_code == 200
    assert p_ok.json()["modelo_imagen_api"] == "imagen-4.0-generate-001"
    assert p_ok.json()["aspect_ratio_ilustraciones"] == "16:9"

    assert client.put("/api/config/compilador", json={
        "permitir_vinetas_decorativas_genericas": False,
        "max_vinetas_por_capitulo": 0, "max_notas_editor_por_capitulo": 2, "max_ilustraciones_por_capitulo": 2,
        "modelo_imagen_api": "dall-e-no-permitido",
    }).status_code == 422
    assert client.put("/api/config/compilador", json={
        "permitir_vinetas_decorativas_genericas": False,
        "max_vinetas_por_capitulo": 0, "max_notas_editor_por_capitulo": 2, "max_ilustraciones_por_capitulo": 2,
        "aspect_ratio_ilustraciones": "21:9",
    }).status_code == 422

    cfg_ex = json.loads((BASE_DIR / "config.example.json").read_text(encoding="utf-8"))
    assert cfg_ex["compilador"]["modelo_imagen_api"] == MODELO_IMAGEN_API_DEFECTO
    assert cfg_ex["compilador"]["aspect_ratio_ilustraciones"] == "3:4"


def test_05_fastapi_generar_slot_lock_409_and_batch_abort(tmp_path: Path, monkeypatch) -> None:
    raw_png, _ = _png_b64()
    fake_key = "AIza" + "RouteTestKey00001111222233334444"
    eng, slug, novel_dir = _crear_engine_aislado(tmp_path, claves=fake_key)
    guardar_manifest_ilustraciones(novel_dir, "capitulo_1", [
        {"id": "ilus_01", "escena": "Bosque iluminado", "pie": "Inicio", "prompt_nano_banana": "Prompt 1"},
        {"id": "ilus_02", "escena": "Dragón dorado", "pie": "Clímax", "prompt_nano_banana": "Prompt 2"},
        {"id": "ilus_03", "escena": "Trono antiguo", "pie": "Final", "prompt_nano_banana": "Prompt 3"},
    ])
    monkeypatch.setattr(app_state, "_engine", eng)
    client = TestClient(app)

    # 1) Generación individual por slot con respuesta mockeada
    async def mock_gen_ok(*args: Any, **kwargs: Any) -> tuple[bytes, str]:
        return raw_png, kwargs.get("modelo") or MODELO_IMAGEN_API_DEFECTO

    monkeypatch.setattr("core.ia_generador_imagenes.generar_imagen_bytes_api", mock_gen_ok)
    r_slot = client.post(f"/api/capitulos/{slug}/ilustraciones/capitulo_1/ilus_01/generar", json={})
    assert r_slot.status_code == 200
    d_slot = r_slot.json()
    assert d_slot["status"] == "success"
    assert d_slot["slot_id"] == "ilus_01"
    assert obtener_ruta_webp(novel_dir, "capitulo_1", "ilus_01").is_file()

    # 2) Candado anti doble-clic (409 Conflict) para misma ranura en vuelo
    from ui.api import ilustraciones as api_ilus
    with api_ilus._adquirir_slot_generacion(slug, "capitulo_1", "ilus_02"):
        r_dup = client.post(f"/api/capitulos/{slug}/ilustraciones/capitulo_1/ilus_02/generar", json={})
        assert r_dup.status_code == 409

    # 3) Batch generar-faltantes omite ilus_01 (ya existe), genera ilus_02, y aborta inmediatamente en ilus_03 si ilus_02 da 429?
    # Probemos que genera ilus_02 y aborta en ilus_03 por 429 sin tocar un hipotético slot 4
    prompts_llamados: List[str] = []
    async def mock_gen_parcial(prompt: str, **kwargs: Any) -> tuple[bytes, str]:
        prompts_llamados.append(prompt)
        if prompt == "Prompt 2":
            return raw_png, MODELO_IMAGEN_API_DEFECTO
        raise ErrorGeneracionImagenAPI("Cuota 429 alcanzada. Copiar Prompt Nano Banana.", status_code=429, codigo="cuota", abortar_lote=True)

    monkeypatch.setattr("core.ia_generador_imagenes.generar_imagen_bytes_api", mock_gen_parcial)
    r_batch = client.post(f"/api/capitulos/{slug}/ilustraciones/capitulo_1/generar-faltantes", json={})
    assert r_batch.status_code == 200
    d_batch = r_batch.json()
    assert d_batch["status"] == "partial"
    assert [g["slot_id"] for g in d_batch["generadas"]] == ["ilus_02"]
    assert d_batch["pendientes_restantes"] == 1
    assert d_batch["error_status"] == 429
    assert prompts_llamados == ["Prompt 2", "Prompt 3"]


def test_06_compilacion_capitulo_nunca_invoca_api_imagenes(tmp_path: Path, monkeypatch) -> None:
    eng, slug, novel_dir = _crear_engine_aislado(tmp_path, claves="AIza" + "UnusedCompileKey1234567890ABCD")
    (novel_dir / "capitulos_crudos" / "capitulo_1.txt").write_text(
        "# Cap 1\n\nEscena de inicio.\n\n⟦ILUSTRACION: Dragón dormido en la cueva | Reposo⟧\n\nFinal.\n",
        encoding="utf-8",
    )

    def prohibido(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("La compilación normal del capítulo JAMÁS debe llamar a la API de imágenes.")

    monkeypatch.setattr("core.ia_generador_imagenes.generar_imagen_bytes_api", prohibido)
    monkeypatch.setattr("core.ia_generador_imagenes.generar_y_guardar_ilustracion_api", prohibido)

    res = eng.compilar_capitulo(slug, "capitulo_1", exportar_pdf=False)
    assert res.ruta_html.is_file()
    assert not obtener_ruta_webp(novel_dir, "capitulo_1", "ilus_01").is_file()


def test_07_frontend_hygiene_settings_ceiling_and_node_esm_modal() -> None:
    assert PROMPT_SCHEMA_VERSION == "2.5"
    assert MAX_ILUSTRACIONES_DEFECTO == 2
    assert MAX_VINETAS_DEFECTO == 0

    circuit_breaker_imagenes.reset()
    settings_js = BASE_DIR / "ui/web/js/settings_modal.js"
    compiler_form_js = BASE_DIR / "ui/web/js/settings_compiler_form.js"
    card_js = BASE_DIR / "ui/web/js/editor/illustrations_card.js"
    modal_js = BASE_DIR / "ui/web/js/editor/illustrations_modal.js"
    api_js = BASE_DIR / "ui/web/js/editor/illustrations_api.js"
    css_07 = BASE_DIR / "ui/web/css/parts/07_fx_webp.css"

    assert len(settings_js.read_text(encoding="utf-8").splitlines()) <= 317
    for p in (compiler_form_js, card_js, modal_js, api_js, css_07):
        assert len(p.read_text(encoding="utf-8").splitlines()) <= 350
    assert len((BASE_DIR / "core/ia_generador_imagenes.py").read_text(encoding="utf-8").splitlines()) < 295
    assert len(modal_js.read_text(encoding="utf-8").splitlines()) < 295
    assert len((BASE_DIR / "ui/api/ilustraciones.py").read_text(encoding="utf-8").splitlines()) <= 330

    assert len(list((BASE_DIR / "ui/web/css/parts").glob("*.css"))) == 8

    for p_js in (compiler_form_js, card_js, modal_js, api_js):
        txt = p_js.read_text(encoding="utf-8")
        for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "window.", ".style."):
            assert prohibido not in txt, f"{prohibido} encontrado en {p_js.name}"

    modal_html = (BASE_DIR / "ui/web/partials/modal_ilustraciones.html").read_text(encoding="utf-8")
    assert re.search(r'\s(?:style|on[a-z]+)\s*=', modal_html, re.IGNORECASE) is None
    assert 'id="btn-ilus-generar-faltantes"' in modal_html
    assert 'id="ilus-diag-bar"' in modal_html
    assert 'id="ilus-error-banner"' in modal_html

    cfg_html = (BASE_DIR / "ui/web/partials/modal_config_sistema.html").read_text(encoding="utf-8")
    for sel_id in ('id="select-modelo-imagen-api"', 'id="select-aspect-ratio-ilustraciones"'):
        assert sel_id in cfg_html
        bloque = cfg_html.split(sel_id)[1].split("</div>")[0]
        assert not re.search(r'\s(?:style|on[a-z]+)\s*=', bloque, re.IGNORECASE)

    node_script = """
import assert from 'node:assert/strict';

const byId = new Map();
const mkClassList = (init = []) => {
  const s = new Set(init.filter(Boolean));
  return {
    add: (...c) => c.forEach((x) => s.add(x)),
    remove: (...c) => c.forEach((x) => s.delete(x)),
    toggle: (x, f) => (f === undefined ? (s.has(x) ? s.delete(x) : s.add(x)) : (f ? s.add(x) : s.delete(x))),
    contains: (x) => s.has(x),
  };
};
const mkEl = (tag, id = '', cls = []) => {
  const attrs = new Map();
  const listeners = new Map();
  const el = {
    tagName: tag.toUpperCase(), id, value: '', textContent: '', children: [], dataset: {},
    disabled: false, isConnected: true, classList: mkClassList(cls),
    set className(v) { el.classList = mkClassList(String(v).split(/\\s+/)); },
    get firstChild() { return el.children[0] || null; },
    appendChild: (c) => { el.children.push(c); return c; },
    removeChild: (c) => { el.children = el.children.filter((x) => x !== c); },
    replaceChildren: () => { el.children = []; },
    setAttribute: (k, v) => attrs.set(k, String(v)),
    getAttribute: (k) => attrs.get(k) ?? null,
    removeAttribute: (k) => attrs.delete(k),
    addEventListener: (t, fn) => { if (!listeners.has(t)) listeners.set(t, []); listeners.get(t).push(fn); },
  };
  if (id) byId.set(id, el);
  return el;
};

[
  ['div', 'modal-ilustraciones', ['modal-overlay', 'hidden']],
  ['span', 'ilus-modal-chapter', []],
  ['div', 'ilus-summary-bar', []],
  ['div', 'ilus-diag-bar', ['ilus-diag-bar', 'hidden']],
  ['div', 'ilus-error-banner', ['hidden']],
  ['div', 'ilus-empty-state', ['hidden']],
  ['div', 'ilus-slots-list', []],
  ['span', 'badge-ilustraciones-count', ['badge-counter', 'hidden']],
  ['button', 'btn-ilus-generar-faltantes', ['hidden']],
  ['button', 'btn-cerrar-modal-ilustraciones', []],
  ['button', 'btn-ilus-cerrar', []],
  ['button', 'btn-ilus-refrescar', []],
  ['div', 'toast-container', []],
].forEach(([t, i, c]) => mkEl(t, i, c));

globalThis.FormData = class { append() {} };
globalThis.setTimeout = () => 0;
globalThis.clearTimeout = () => {};
globalThis.document = {
  activeElement: null,
  getElementById: (id) => byId.get(id) || null,
  createElement: (tag) => mkEl(tag),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t) }),
  addEventListener: () => {},
};

let attached1 = false;
let attached2 = false;
let reloadCount = 0;
let failMode = false;

const fetchMock = async (url, init = {}) => {
  if (url.startsWith('/api/capitulos/ilustraciones/diagnostico-api')) {
    return {
      ok: true,
      status: 200,
      json: async () => ({
        status: 'ok',
        claves_configuradas: 1,
        tiene_claves: true,
        modelo_imagen_api: 'gemini-2.5-flash-image',
        circuit_breaker_modelo: { estado: 'CLOSED', fallos: 0 },
        probe: { ok: true, modelo_activo_visible: true, cache_hit: false, error: null },
      }),
    };
  }
  if (url.endsWith('/ilus_01/generar') && init.method === 'POST') {
    if (failMode === 'billing') {
      return { ok: false, status: 429, json: async () => ({ detail: 'Tu clave Free Tier reporta límite 0 (billing requerido). Copiar Prompt Nano Banana.' }) };
    }
    if (failMode) {
      return { ok: false, status: 429, json: async () => ({ detail: 'Cuota agotada. Usa Copiar Prompt Nano Banana.' }) };
    }
    attached1 = true;
    return { ok: true, status: 200, json: async () => ({ status: 'success', modelo_usado: 'gemini-2.5-flash-image' }) };
  }
  if (url.endsWith('/generar-faltantes') && init.method === 'POST') {
    attached2 = true;
    return { ok: true, status: 200, json: async () => ({ status: 'ok', generadas: [{ slot_id: 'ilus_02' }], pendientes_restantes: 0, error: null }) };
  }
  return {
    ok: true,
    status: 200,
    json: async () => ({
      slots: [
        { id: 'ilus_01', escena: 'Escena 1', pie: '', prompt_nano_banana: 'P1', existe_webp: attached1, url_imagen: attached1 ? '/a.webp' : null },
        { id: 'ilus_02', escena: 'Escena 2', pie: '', prompt_nano_banana: 'P2', existe_webp: attached2, url_imagen: attached2 ? '/b.webp' : null },
      ],
    }),
  };
};

const { IllustrationsModal } = await import('./ui/web/js/editor/illustrations_modal.js');
const modal = new IllustrationsModal({
  getContextoActivo: () => ({ slug: 'novela_demo', capitulo: 'capitulo_1' }),
  onCambioIlustraciones: async () => { reloadCount += 1; },
  fetchImpl: fetchMock,
  clipboardImpl: { writeText: async () => {} },
});

await modal.abrir();
const btnFalt = byId.get('btn-ilus-generar-faltantes');
assert.equal(btnFalt.classList.contains('hidden'), false);
assert.equal(btnFalt.textContent, '✨ Generar faltantes (2)');
assert.equal(byId.get('ilus-diag-bar').classList.contains('hidden'), false);

failMode = 'billing';
await modal._generarSlotApi('ilus_01');
assert.equal(byId.get('ilus-error-banner').classList.contains('hidden'), false);
assert.equal(byId.get('ilus-error-banner').classList.contains('is-billing'), true);
assert.ok(byId.get('ilus-error-banner').textContent.includes('Free Tier'));
assert.ok(byId.get('ilus-error-banner').textContent.includes('Copiar Prompt Nano Banana'));

failMode = true;
await modal._generarSlotApi('ilus_01');
assert.equal(byId.get('ilus-error-banner').classList.contains('hidden'), false);
assert.equal(byId.get('ilus-error-banner').classList.contains('is-quota'), true);
assert.ok(byId.get('ilus-error-banner').textContent.includes('Copiar Prompt Nano Banana'));
assert.equal(reloadCount, 0);

failMode = false;
await modal._generarSlotApi('ilus_01');
assert.equal(byId.get('ilus-error-banner').classList.contains('hidden'), true);
assert.equal(reloadCount, 1);
assert.equal(btnFalt.textContent, '✨ Generar faltantes (1)');

await modal._generarFaltantesApi();
assert.equal(reloadCount, 2);
assert.equal(btnFalt.classList.contains('hidden'), true);
assert.equal(byId.get('badge-ilustraciones-count').textContent, '2/2');
"""
    proc = subprocess.run(["node", "--input-type=module", "-e", node_script], cwd=str(BASE_DIR), capture_output=True, text=True)
    assert proc.returncode == 0, f"Fallo Node ESM Phase 2:\n{proc.stderr}\n{proc.stdout}"


def test_08_http_429_limit_zero_fast_fail_per_model_cb_and_prompt_feedback(tmp_path: Path, monkeypatch, caplog) -> None:
    resetear_circuit_breakers_imagenes()
    calls: List[Dict[str, Any]] = []
    timeouts: List[Any] = []
    k1 = "AIza" + "FreeLimitZeroKey0000111122223333"
    k2 = "AIza" + "UnusedSecondKey9999888877776666"

    # 1) limit: 0 / free_tier hace fast-fail sin rotar ni abrir CB de otros modelos
    def resp_limit_zero(idx: int, url: str, payload: Any, headers: Any) -> _FakeResp:
        return _FakeResp(
            429,
            text_data='{"error":{"code":429,"message":"Quota exceeded: free_tier_requests, limit: 0. Enable billing.","status":"RESOURCE_EXHAUSTED"}}',
        )

    monkeypatch.setattr("core.ia_generador_imagenes.aiohttp.ClientSession", lambda **kw: _FakeClientSession(resp_limit_zero, calls, timeouts, **kw))
    with pytest.raises(ErrorGeneracionImagenAPI) as exc_bill:
        asyncio.run(generar_imagen_bytes_api(
            "Dragón celestial", claves=[k1, k2], modelo="gemini-2.5-flash-image", pacing_dict={}, pacing_seg=0.0,
        ))
    assert len(calls) == 1
    assert exc_bill.value.status_code == 429
    assert exc_bill.value.codigo == "cuota_billing_limit_0"
    assert exc_bill.value.abortar_lote is True
    assert "límite 0" in exc_bill.value.mensaje_usuario.lower()
    assert "Copiar Prompt Nano Banana" in exc_bill.value.mensaje_usuario

    # 2) Con 1/1 clave y 429 transitorio: registra detalle sanitizado y NO imprime "; rotando"
    calls.clear()
    caplog.clear()
    def resp_429_transient_1k(idx: int, url: str, payload: Any, headers: Any) -> _FakeResp:
        return _FakeResp(429, text_data=f"PerMinute quota reached key={k1}")

    monkeypatch.setattr("core.ia_generador_imagenes.aiohttp.ClientSession", lambda **kw: _FakeClientSession(resp_429_transient_1k, calls, timeouts, **kw))
    with caplog.at_level("INFO", logger="NovelaViva.GeneradorImagenes"):
        for _ in range(3):
            with pytest.raises(ErrorGeneracionImagenAPI) as exc_t:
                asyncio.run(generar_imagen_bytes_api(
                    "Dragón celestial", claves=[k1], modelo="gemini-2.5-flash-image", pacing_dict={}, pacing_seg=0.0,
                ))
            assert exc_t.value.codigo == "cuota"

    logs_429 = "\n".join(r.getMessage() for r in caplog.records if "ImgAPI-429" in r.getMessage())
    assert "PerMinute quota reached" in logs_429
    assert "; rotando" not in logs_429
    assert k1 not in logs_429

    # 3) CB de gemini-2.5-flash-image quedó OPEN, pero imagen-4.0-fast-generate-001 sigue CLOSED y funciona
    assert obtener_cb_modelo_imagen("gemini-2.5-flash-image").state == CircuitState.OPEN
    cb_fast = obtener_cb_modelo_imagen("imagen-4.0-fast-generate-001")
    assert cb_fast.state == CircuitState.CLOSED and cb_fast.can_execute()

    _, b64_ok = _png_b64()
    def resp_ok_fast(idx: int, url: str, payload: Any, headers: Any) -> _FakeResp:
        return _FakeResp(200, json_data={"predictions": [{"bytesBase64Encoded": b64_ok}]})

    monkeypatch.setattr("core.ia_generador_imagenes.aiohttp.ClientSession", lambda **kw: _FakeClientSession(resp_ok_fast, calls, timeouts, **kw))
    img_fast, mod_fast = asyncio.run(generar_imagen_bytes_api(
        "Torre dorada", claves=[k1], modelo="imagen-4.0-fast-generate-001", pacing_dict={}, pacing_seg=0.0,
    ))
    assert len(img_fast) > 0 and mod_fast == "imagen-4.0-fast-generate-001"

    # 4) 200 OK sin bytes extrae promptFeedback.blockReason y finishReason
    def resp_blocked(idx: int, url: str, payload: Any, headers: Any) -> _FakeResp:
        return _FakeResp(200, json_data={
            "promptFeedback": {"blockReason": "SAFETY", "blockReasonMessage": "Blocked by policy"},
            "candidates": [{"finishReason": "IMAGE_SAFETY", "content": {"parts": [{"text": "Refused image"}]}}],
        })

    monkeypatch.setattr("core.ia_generador_imagenes.aiohttp.ClientSession", lambda **kw: _FakeClientSession(resp_blocked, calls, timeouts, **kw))
    with pytest.raises(ErrorGeneracionImagenAPI) as exc_blk:
        asyncio.run(generar_imagen_bytes_api(
            "Escena", claves=[k1], modelo="gemini-3.1-flash-image-preview", pacing_dict={}, pacing_seg=0.0,
        ))
    assert "promptFeedback.blockReason=SAFETY" in exc_blk.value.mensaje_usuario
    assert "finishReason=IMAGE_SAFETY" in exc_blk.value.mensaje_usuario
    assert "Refused image" in exc_blk.value.mensaje_usuario

    # 5) Migración de imagen-3.0-generate-002 -> imagen-4.0-fast-generate-001 en catálogo y HTML
    assert "imagen-4.0-fast-generate-001" in MODELOS_IMAGEN_GEMINI
    assert "imagen-3.0-generate-002" not in MODELOS_IMAGEN_GEMINI
    cfg_html = (BASE_DIR / "ui/web/partials/modal_config_sistema.html").read_text(encoding="utf-8")
    assert "imagen-4.0-fast-generate-001" in cfg_html
    assert "imagen-3.0-generate-002" not in cfg_html
    resetear_circuit_breakers_imagenes()


def test_09_probe_cached_models_diagnostico_api_and_config_reset(tmp_path: Path, monkeypatch) -> None:
    resetear_circuit_breakers_imagenes()
    secret_k = "AIza" + "ProbeSecretKey1234567890ABCDEF"
    eng, _, _ = _crear_engine_aislado(tmp_path, claves=secret_k)
    monkeypatch.setattr(app_state, "_engine", eng)

    probe_calls: List[Dict[str, Any]] = []
    timeouts: List[Any] = []

    def resp_models(idx: int, url: str, payload: Any, headers: Any) -> _FakeResp:
        return _FakeResp(200, json_data={
            "models": [
                {"name": "models/gemini-2.5-flash"},
                {"name": "models/gemini-2.5-flash-image"},
                {"name": "models/imagen-4.0-fast-generate-001"},
            ]
        })

    monkeypatch.setattr("core.ia_imagenes_diagnostico.aiohttp.ClientSession", lambda **kw: _FakeClientSession(resp_models, probe_calls, timeouts, **kw))
    client = TestClient(app)

    r1 = client.get("/api/capitulos/ilustraciones/diagnostico-api")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["tiene_claves"] is True
    assert d1["claves_configuradas"] == 1
    assert d1["probe"]["ok"] is True
    assert d1["probe"]["cache_hit"] is False
    assert d1["probe"]["modelo_activo_visible"] is True
    assert d1["probe"]["modelos_imagen"] == ["gemini-2.5-flash-image", "imagen-4.0-fast-generate-001"]
    assert len(probe_calls) == 1
    assert probe_calls[0]["headers"].get("x-goog-api-key") == secret_k
    assert "?key=" not in probe_calls[0]["url"]
    assert secret_k not in json.dumps(d1) and secret_k[:8] not in json.dumps(d1)

    # Segunda lectura inmediata golpea caché TTL ($0 COP, cero llamadas extra)
    r2 = client.get("/api/capitulos/ilustraciones/diagnostico-api")
    assert r2.status_code == 200 and r2.json()["probe"]["cache_hit"] is True
    assert len(probe_calls) == 1

    # Abrir CB de modelo e invalidar tanto CBs como caché del probe al guardar config de compilador / IA
    cb_def = obtener_cb_modelo_imagen("gemini-2.5-flash-image")
    for _ in range(3):
        cb_def.record_failure("simulado")
    assert cb_def.state == CircuitState.OPEN

    p_comp = client.put("/api/config/compilador", json={
        "permitir_vinetas_decorativas_genericas": False,
        "max_vinetas_por_capitulo": 0, "max_notas_editor_por_capitulo": 2, "max_ilustraciones_por_capitulo": 2,
        "modelo_imagen_api": "imagen-4.0-fast-generate-001", "aspect_ratio_ilustraciones": "3:4",
    })
    assert p_comp.status_code == 200
    assert cb_def.state == CircuitState.CLOSED

    # Caché del probe fue invalidado por resetear_circuit_breakers_imagenes()
    r3 = client.get("/api/capitulos/ilustraciones/diagnostico-api")
    assert r3.status_code == 200 and r3.json()["probe"]["cache_hit"] is False
    assert r3.json()["modelo_imagen_api"] == "imagen-4.0-fast-generate-001"
    assert len(probe_calls) == 2

    cb_fast = obtener_cb_modelo_imagen("imagen-4.0-fast-generate-001")
    for _ in range(3):
        cb_fast.record_failure("simulado")
    assert cb_fast.state == CircuitState.OPEN
    assert client.post("/api/config/ia/reset-cb").status_code == 200
    assert cb_fast.state == CircuitState.CLOSED

    probe_sin_clave = asyncio.run(consultar_modelos_imagen_disponibles([]))
    assert probe_sin_clave["ok"] is False and probe_sin_clave["motivo"] == "sin_claves"
    resetear_circuit_breakers_imagenes()
