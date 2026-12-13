"""
tests/test_v24_local_webp_illustrations.py - Suite $0 COP de Phase 3A:
Ilustraciones editoriales locales (.webp), manifiesto 3NF, router FastAPI, lister guards y Schema v2.5.
"""

import io
import json
import re
import shutil
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from core.ia_gemini_config import (
    MAX_ILUSTRACIONES_DEFECTO,
    MAX_VINETAS_DEFECTO,
    PROMPT_SCHEMA_VERSION,
)
from core.ia_gemini_diagnostico import diagnosticar_completitud_lote
from core.ia_gemini_prompt import (
    construir_system_instruction_traduccion,
    resolver_max_ilustraciones,
)
from core.ilustraciones_editorial import (
    MAX_BYTES_ILUSTRACION,
    extraer_y_resolver_ilustraciones,
    listar_slots_ilustraciones,
    obtener_ruta_manifest,
    obtener_ruta_webp,
)
from core.navegacion_capitulos import obtener_vecinos_capitulo
from core.parser_modelos import ElementoTexto
from core.repositorio_global import repositorio_global
from core.studio_engine import StudioEngine
from core.validador_doble_check import ValidadorDobleCheck
from ui.api.novelas_metricas import calcular_resumen_disco
from ui.server import app, app_state


def _crear_imagen_png_bytes(color=(30, 64, 175), size=(320, 420)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buf, format="PNG")
    return buf.getvalue()


def _crear_engine_hermetico(tmp_path: Path, titulo: str = "Crónicas WebP") -> tuple[StudioEngine, str, Path, Path]:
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
            "permitir_vinetas_decorativas_genericas": False,
            "max_vinetas_por_capitulo": 0,
            "max_notas_editor_por_capitulo": 2,
            "max_ilustraciones_por_capitulo": 2,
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
    slug = eng.crear_novela(titulo, "Fantasía")
    return eng, slug, bib_dir / slug, global_tmp / "css"


def test_01_pure_extraction_limits_div_safety_and_dynamic_webp(tmp_path: Path) -> None:
    novel_dir = tmp_path / "novela_demo"
    (novel_dir / "capitulos_html").mkdir(parents=True)

    texto = (
        "Párrafo uno de introducción.\n\n"
        "⟦ILUSTRACION: Dragón emergiendo de la niebla plateada | El despertar ancestral⟧\n\n"
        "<div class=\"special-box\">\n"
        "⟦ILUSTRACION: Marcador inválido dentro de caja⟧\n"
        "Notificación del sistema.\n"
        "</div>\n\n"
        "⟦ILUSTRACION: Torre de cristal bajo tormenta | Torre sellada⟧\n\n"
        "⟦ILUSTRACION: Escena sobrante que excede límite de 2⟧\n"
    )

    out_sin, slots = extraer_y_resolver_ilustraciones(
        texto, cap_stem="capitulo_1", novel_dir=novel_dir, max_ilustraciones=2
    )
    assert len(slots) == 2
    assert [s["id"] for s in slots] == ["ilus_01", "ilus_02"]
    assert "tiene_imagen" not in slots[0] and "attached" not in slots[0]
    assert "3:4" in slots[0]["prompt_nano_banana"] and "Dragón emergiendo" in slots[0]["prompt_nano_banana"]
    assert not (novel_dir / "capitulos_html" / "ilustraciones").exists()
    assert "⟦ILUSTRACION" not in out_sin
    assert "<figure class=\"ilustracion-editorial\"" not in out_sin
    assert "<img" not in out_sin

    webp_01 = obtener_ruta_webp(novel_dir, "capitulo_1", "ilus_01")
    webp_01.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (100, 120), color=(10, 20, 30)).save(webp_01, format="WEBP")

    out_con, _ = extraer_y_resolver_ilustraciones(
        texto, cap_stem="capitulo_1", novel_dir=novel_dir, max_ilustraciones=2
    )
    assert '<figure class="ilustracion-editorial" data-slot="ilus_01">' in out_con
    assert 'src="ilustraciones/capitulo_1/ilus_01.webp"' in out_con
    assert "<figcaption>El despertar ancestral</figcaption></figure>" in out_con
    assert "ilus_02.webp" not in out_con
    assert "⟦ILUSTRACION" not in out_con


def test_02_e2e_api_webp_upload_recompile_manifest_3nf_and_delete(tmp_path: Path, monkeypatch) -> None:
    eng, slug, novel_dir, _ = _crear_engine_hermetico(tmp_path, "Crónicas del Dragón WebP")

    texto_cap = (
        "# Capítulo 1: El Nido de Obsidiana\n\n"
        "El cielo retumbó sobre la cordillera oscura cuando las nubes se abrieron.\n\n"
        "⟦ILUSTRACION: Dragón colosal sobre ruinas de obsidiana bajo relámpagos | El despertar en la cima⟧\n\n"
        "Nadie volvió a dudar de la profecía esa noche.\n"
    )
    (novel_dir / "capitulos_crudos" / "capitulo_1.txt").write_text(texto_cap, encoding="utf-8")

    # 1) Compilación real end-to-end sin .webp adjunto (cero <img> roto, manifest 3NF persistido)
    res_1 = eng.compilar_capitulo(slug, "capitulo_1", exportar_pdf=False)
    html_1 = res_1.ruta_html.read_text(encoding="utf-8")
    assert '<figure class="ilustracion-editorial"' not in html_1
    assert "<img" not in html_1
    assert "⟦ILUSTRACION" not in html_1

    manifest_p = obtener_ruta_manifest(novel_dir, "capitulo_1")
    assert manifest_p.is_file()
    manifest_raw = json.loads(manifest_p.read_text(encoding="utf-8"))
    assert manifest_raw["capitulo"] == "capitulo_1"
    assert len(manifest_raw["slots"]) == 1
    assert set(manifest_raw["slots"][0].keys()) == {"id", "escena", "pie", "prompt_nano_banana"}

    # 2) Router FastAPI montado ANTES de capitulos_router
    monkeypatch.setattr(app_state, "_engine", eng)
    client = TestClient(app)

    r_list_pre = client.get(f"/api/capitulos/{slug}/ilustraciones/capitulo_1")
    assert r_list_pre.status_code == 200
    assert r_list_pre.json()["slots"][0]["existe_webp"] is False
    assert r_list_pre.json()["slots"][0]["url_imagen"] is None

    png_bytes = _crear_imagen_png_bytes()
    r_up = client.post(
        f"/api/capitulos/{slug}/ilustraciones/capitulo_1/ilus_01",
        files={"archivo": ("escena.png", png_bytes, "image/png")},
    )
    assert r_up.status_code == 200
    d_up = r_up.json()
    assert d_up["slot_id"] == "ilus_01"
    assert d_up["url_imagen"] == f"/api/capitulos/{slug}/html/ilustraciones/capitulo_1/ilus_01.webp"
    assert obtener_ruta_webp(novel_dir, "capitulo_1", "ilus_01").is_file()

    r_img = client.get(f"/api/capitulos/{slug}/html/ilustraciones/capitulo_1/ilus_01.webp")
    assert r_img.status_code == 200
    assert r_img.headers["content-type"].startswith("image/webp")
    assert r_img.headers.get("cache-control") == "no-store"

    # 3) Recompilar -> ahora el HTML incluye <figure class="ilustracion-editorial"> sin <p> envolvente
    res_2 = eng.compilar_capitulo(slug, "capitulo_1", exportar_pdf=False)
    html_2 = res_2.ruta_html.read_text(encoding="utf-8")
    assert '<figure class="ilustracion-editorial" data-slot="ilus_01">' in html_2
    assert 'src="ilustraciones/capitulo_1/ilus_01.webp"' in html_2
    assert "<figcaption>El despertar en la cima</figcaption></figure>" in html_2
    assert "<p><figure" not in html_2

    # 4) Borrado y derivación dinámica
    r_del = client.delete(f"/api/capitulos/{slug}/ilustraciones/capitulo_1/ilus_01")
    assert r_del.status_code == 200 and r_del.json()["eliminado"] is True
    assert client.get(f"/api/capitulos/{slug}/html/ilustraciones/capitulo_1/ilus_01.webp").status_code == 404
    assert listar_slots_ilustraciones(novel_dir, "capitulo_1")[0]["existe_webp"] is False


def test_03_security_traversal_invalid_image_and_directory_lister_isolation(tmp_path: Path, monkeypatch) -> None:
    eng, slug, novel_dir, _ = _crear_engine_hermetico(tmp_path, "Prueba Seguridad Ilustraciones")
    bib_path = eng.biblioteca_path
    (novel_dir / "capitulos_crudos" / "capitulo_1.txt").write_text("Texto.", encoding="utf-8")
    (novel_dir / "capitulos_html" / "capitulo_1.html").write_text("<html></html>", encoding="utf-8")
    webp_dir = novel_dir / "capitulos_html" / "ilustraciones" / "capitulo_1"
    webp_dir.mkdir(parents=True, exist_ok=True)
    (webp_dir / "manifest.json").write_text('{"capitulo":"capitulo_1","slots":[]}', encoding="utf-8")

    ant, sig = obtener_vecinos_capitulo(bib_path, slug, "capitulo_1")
    assert ant is None and sig is None
    resumen = calcular_resumen_disco(novel_dir)
    assert resumen["compilados_count"] == 1
    assert resumen["todos_caps"] == ["capitulo_1"]

    monkeypatch.setattr(app_state, "_engine", eng)
    client = TestClient(app)

    assert client.get(f"/api/novelas/{slug}").json()["capitulos_compilados"] == ["capitulo_1"]
    assert client.post(
        f"/api/capitulos/{slug}/ilustraciones/capitulo_1/ilus_00",
        files={"archivo": ("a.png", _crear_imagen_png_bytes(), "image/png")},
    ).status_code == 400
    assert client.post(
        f"/api/capitulos/{slug}/ilustraciones/capitulo_1/ilus_01",
        files={"archivo": ("malo.png", b"not-an-image", "image/png")},
    ).status_code == 400
    assert client.post(
        f"/api/capitulos/{slug}/ilustraciones/capitulo_1/ilus_01",
        files={"archivo": ("xss.html", b"<script>alert(1)</script>", "text/html")},
    ).status_code == 400
    assert client.post(
        f"/api/capitulos/{slug}/ilustraciones/capitulo_1/ilus_01",
        files={"archivo": ("enorme.png", b"x" * (MAX_BYTES_ILUSTRACION + 1), "image/png")},
    ).status_code == 413
    assert client.get(f"/api/capitulos/{slug}/html/ilustraciones/capitulo_1/secret.txt").status_code == 400


def test_04_dom_purge_completitud_config_api_web_bridge_schema_v25_and_css(tmp_path: Path, monkeypatch) -> None:
    assert PROMPT_SCHEMA_VERSION == "2.5"
    assert MAX_VINETAS_DEFECTO == 0
    assert MAX_ILUSTRACIONES_DEFECTO == 2
    assert resolver_max_ilustraciones({}) == 2
    assert resolver_max_ilustraciones({"compilador": {"max_ilustraciones_por_capitulo": 4}}) == 4

    elem_sucio = ElementoTexto(tipo="parrafo", contenido_raw="x", contenido_html="<p>Hola ⟦ILUSTRACION: f | p⟧⟦NV_ILUS_SLOT:ilus_01⟧</p>")
    elems_limpios, _, _ = ValidadorDobleCheck.limpiar_elementos_finales(
        elementos=[elem_sucio],
        notas_editor=[],
        vinetas=[],
        permitir_genericas=False,
        db_personajes={},
    )
    assert "⟦ILUSTRACION" not in elems_limpios[0].contenido_html
    assert "⟦NV_ILUS_SLOT" not in elems_limpios[0].contenido_html

    orig = ("A brave warrior entered the silent stone fortress at midnight. " * 6).strip()
    prosa = ("Un valiente guerrero entró en la silenciosa fortaleza de piedra a medianoche. " * 5).strip()
    assert diagnosticar_completitud_lote(prosa + "\n⟦ILUSTRACION: Fortaleza nocturna | Llegada⟧", orig) is None

    sys_off = construir_system_instruction_traduccion({}, max_ilustraciones=0)
    assert "ILUSTRACIONES EDITORIALES: (DESACTIVADAS) PROHIBIDO" in sys_off
    sys_on = construir_system_instruction_traduccion({}, max_ilustraciones=3)
    assert "ILUSTRACIONES EDITORIALES (1–3 MOMENTOS VISUALES)" in sys_on
    assert "data-tema=" in sys_on
    assert "bloque clímax visual" in sys_on

    eng, slug, novel_dir, _ = _crear_engine_hermetico(tmp_path, "Web Bridge v2.5")
    (novel_dir / "capitulos_crudos" / "capitulo_1.txt").write_text("Hello world dragon.", encoding="utf-8")

    monkeypatch.setattr(app_state, "_engine", eng)
    client = TestClient(app)

    r_get_c = client.get("/api/config/compilador")
    assert r_get_c.status_code == 200 and r_get_c.json()["max_ilustraciones_por_capitulo"] == 2
    r_put_c = client.put("/api/config/compilador", json={
        "permitir_vinetas_decorativas_genericas": False,
        "max_vinetas_por_capitulo": 0,
        "max_notas_editor_por_capitulo": 1,
        "max_ilustraciones_por_capitulo": 3,
    })
    assert r_put_c.status_code == 200 and r_put_c.json()["max_ilustraciones_por_capitulo"] == 3

    r_wb = client.post("/api/web-bridge/prompt", json={"novela_slug": slug, "nombre_capitulo": "capitulo_1"})
    assert r_wb.status_code == 200
    d_wb = r_wb.json()
    assert d_wb["prompt_schema_version"] == "2.5"
    assert d_wb["max_ilustraciones"] == 3
    assert "1 a 3 marcadores ligeros" in d_wb["prompt_completo"]

    root = Path(__file__).resolve().parent.parent
    css_04b = (root / "global_db/css/04b_cajas_y_bloques.css").read_text(encoding="utf-8")
    css_06 = (root / "global_db/css/06_navegacion_print.css").read_text(encoding="utf-8")
    cfg_ex = json.loads((root / "config.example.json").read_text(encoding="utf-8"))
    assert cfg_ex["compilador"]["max_ilustraciones_por_capitulo"] == 2
    assert "figure.ilustracion-editorial" in css_04b
    assert "figure.ilustracion-editorial" in css_06 and "max-height: 175mm" in css_06
    assert re.search(r"https?://", css_04b, re.IGNORECASE) is None


def test_05_compilador_config_srp_and_ia_gemini_prompt_headroom() -> None:
    import ast
    from core import compilador_config, ia_gemini_prompt

    root = Path(__file__).resolve().parent.parent
    comp_path = root / "core/compilador_config.py"
    prompt_path = root / "core/ia_gemini_prompt.py"
    assert comp_path.is_file()
    assert len(comp_path.read_text(encoding="utf-8").splitlines()) <= 350
    assert len(prompt_path.read_text(encoding="utf-8").splitlines()) < 300

    for nombre in (
        "_resolver_entero_config",
        "resolver_max_notas_editor",
        "resolver_max_vinetas_svg",
        "resolver_max_ilustraciones",
        "resolver_config_compilador",
        "aplicar_config_compilador",
    ):
        assert getattr(ia_gemini_prompt, nombre) is getattr(compilador_config, nombre)

    tree = ast.parse(comp_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("ui")
            assert node.module != "core.ia_gemini_prompt"


def test_06_phase3b_ui_hygiene_css_tokens_and_node_esm() -> None:
    import subprocess

    root = Path(__file__).resolve().parent.parent
    ilus_js = (root / "ui/web/js/editor/illustrations_modal.js").read_text(encoding="utf-8")
    assert len(ilus_js.splitlines()) <= 350
    for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "window.", ".style."):
        assert prohibido not in ilus_js

    modal_ilus_html = (root / "ui/web/partials/modal_ilustraciones.html").read_text(encoding="utf-8")
    modal_wb_html = (root / "ui/web/partials/modal_web_bridge.html").read_text(encoding="utf-8")
    modal_cfg_html = (root / "ui/web/partials/modal_config_sistema.html").read_text(encoding="utf-8")
    index_html = (root / "ui/web/index.html").read_text(encoding="utf-8")

    for html_clean in (modal_ilus_html, modal_wb_html):
        assert re.search(r'\s(?:style|on[a-z]+)\s*=', html_clean, re.IGNORECASE) is None
    assert re.search(r'\son[a-z]+\s*=', modal_cfg_html, re.IGNORECASE) is None
    assert re.search(r'\son[a-z]+\s*=', index_html, re.IGNORECASE) is None
    assert 'id="btn-ilustraciones-cap"' in index_html
    assert 'id="badge-ilustraciones-count"' in index_html
    assert "style=" not in index_html.split('id="btn-ilustraciones-cap"')[1].split("</button>")[0]
    assert "<!-- @include:partials/modal_ilustraciones.html -->" in index_html
    assert 'id="input-max-ilustraciones"' in modal_cfg_html
    assert "style=" not in modal_cfg_html.split('id="input-max-ilustraciones"')[1].split("</div>")[0]
    assert 'id="wb-select-ilustraciones"' in modal_wb_html

    parts_dir = root / "ui/web/css/parts"
    assert len(list(parts_dir.glob("*.css"))) == 8
    tokens_css = (parts_dir / "01_tokens.css").read_text(encoding="utf-8")
    fx_webp_css = (parts_dir / "07_fx_webp.css").read_text(encoding="utf-8")
    assert len(fx_webp_css.splitlines()) <= 350
    assert "@import" not in fx_webp_css.lower()
    assert re.search(r"https?://", fx_webp_css, re.IGNORECASE) is None
    definidas = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", tokens_css))
    usadas = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", fx_webp_css))
    assert sorted(usadas - definidas) == []

    for js_file in sorted((root / "ui/web/js").rglob("*.js")):
        chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
        assert chk.returncode == 0, f"Syntax error en {js_file}: {chk.stderr}"

    node_harness = """
import assert from 'node:assert/strict';

const elementsById = new Map();
const makeClassList = (initial = []) => {
  const set = new Set(initial.filter(Boolean));
  return {
    add: (...c) => c.forEach((x) => set.add(x)),
    remove: (...c) => c.forEach((x) => set.delete(x)),
    toggle: (x, force) => (force === undefined ? (set.has(x) ? set.delete(x) : set.add(x)) : (force ? set.add(x) : set.delete(x))),
    contains: (x) => set.has(x),
  };
};
const makeEl = (tag, id = null, cls = []) => {
  const listeners = new Map();
  const attrs = new Map();
  const el = {
    tagName: tag.toUpperCase(),
    id: id || '',
    value: '',
    textContent: '',
    children: [],
    dataset: {},
    disabled: false,
    isConnected: true,
    classList: makeClassList(cls),
    set className(v) { el.classList = makeClassList(String(v).split(/\\s+/)); },
    get firstChild() { return el.children[0] || null; },
    appendChild: (c) => { el.children.push(c); return c; },
    removeChild: (c) => { el.children = el.children.filter((x) => x !== c); },
    replaceChildren: () => { el.children = []; },
    focus: () => {},
    select: () => {},
    setAttribute: (k, v) => attrs.set(k, String(v)),
    getAttribute: (k) => attrs.get(k) ?? null,
    removeAttribute: (k) => attrs.delete(k),
    addEventListener: (evt, fn) => {
      if (!listeners.has(evt)) listeners.set(evt, []);
      listeners.get(evt).push(fn);
    },
    dispatchEvent: async (evt) => {
      for (const fn of (listeners.get(evt.type) || [])) await fn(evt);
    },
  };
  if (id) elementsById.set(id, el);
  return el;
};

[
  ['div', 'modal-ilustraciones', ['modal-overlay', 'hidden']],
  ['span', 'ilus-modal-chapter', []],
  ['div', 'ilus-summary-bar', []],
  ['div', 'ilus-empty-state', ['hidden']],
  ['div', 'ilus-slots-list', []],
  ['span', 'badge-ilustraciones-count', ['badge-counter', 'hidden']],
  ['button', 'btn-cerrar-modal-ilustraciones', []],
  ['button', 'btn-ilus-cerrar', []],
  ['button', 'btn-ilus-refrescar', []],
  ['div', 'toast-container', []],
].forEach(([t, i, c]) => makeEl(t, i, c));

globalThis.FormData = class {
  constructor() { this.fields = new Map(); }
  append(k, v) { this.fields.set(k, v); }
};
globalThis.setTimeout = () => 0;
globalThis.clearTimeout = () => {};
globalThis.document = {
  activeElement: null,
  getElementById: (id) => elementsById.get(id) || null,
  createElement: (tag) => makeEl(tag),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t) }),
  addEventListener: () => {},
};

let slotAttached = false;
let reloadCalls = 0;
const copied = [];
const fetchMock = async (url, init = {}) => {
  if ((init.method || 'GET') === 'POST') { slotAttached = true; return { ok: true, status: 200, json: async () => ({ status: 'success' }) }; }
  if (init.method === 'DELETE') { slotAttached = false; return { ok: true, status: 200, json: async () => ({ eliminado: true }) }; }
  return {
    ok: true,
    status: 200,
    json: async () => ({
      slots: [{
        id: 'ilus_01',
        escena: 'Dragón en acantilado',
        pie: 'El despertar',
        prompt_nano_banana: 'Prompt NB 3:4',
        existe_webp: slotAttached,
        url_imagen: slotAttached ? '/api/capitulos/n/html/ilustraciones/capitulo_1/ilus_01.webp' : null,
        tamano_bytes: slotAttached ? 20480 : 0,
      }],
    }),
  };
};

const { IllustrationsModal } = await import('./ui/web/js/editor/illustrations_modal.js');
const modal = new IllustrationsModal({
  getContextoActivo: () => ({ slug: 'novela_demo', capitulo: 'capitulo_1' }),
  onCambioIlustraciones: async () => { reloadCalls += 1; },
  fetchImpl: fetchMock,
  clipboardImpl: { writeText: async (txt) => copied.push(txt) },
});

await modal.abrir();
const badge = elementsById.get('badge-ilustraciones-count');
assert.equal(badge.textContent, '0/1');
assert.equal(badge.classList.contains('hidden'), false);
await modal._copiarPrompt(makeEl('textarea'), 'Prompt NB 3:4');
assert.deepEqual(copied, ['Prompt NB 3:4']);
await modal._subirImagen('ilus_01', { name: 'escena.png' });
assert.equal(badge.textContent, '1/1');
assert.equal(reloadCalls, 1);
await modal._eliminarImagen('ilus_01');
assert.equal(badge.textContent, '0/1');
assert.equal(reloadCalls, 2);
"""
    proc = subprocess.run(["node", "--input-type=module", "-e", node_harness], cwd=str(root), capture_output=True, text=True)
    assert proc.returncode == 0, f"Fallo Node ESM IllustrationsModal:\\n{proc.stderr}\\n{proc.stdout}"


def test_07_config_compilador_and_web_bridge_max_ilustraciones_contract(tmp_path: Path, monkeypatch) -> None:
    eng, slug, novel_dir, _ = _crear_engine_hermetico(tmp_path, "Puente Web Ilustraciones v2.5")
    (novel_dir / "capitulos_crudos" / "capitulo_1.txt").write_text("The obsidian dragon roared.", encoding="utf-8")
    monkeypatch.setattr(app_state, "_engine", eng)
    client = TestClient(app)

    assert client.put("/api/config/compilador", json={
        "permitir_vinetas_decorativas_genericas": False,
        "max_vinetas_por_capitulo": 0,
        "max_notas_editor_por_capitulo": 2,
        "max_ilustraciones_por_capitulo": 6,
    }).status_code == 422
    assert client.put("/api/config/compilador", json={
        "permitir_vinetas_decorativas_genericas": False,
        "max_vinetas_por_capitulo": 0,
        "max_notas_editor_por_capitulo": 2,
        "max_ilustraciones_por_capitulo": -1,
    }).status_code == 422

    r_wb_0 = client.post("/api/web-bridge/prompt", json={
        "novela_slug": slug, "nombre_capitulo": "capitulo_1", "max_vinetas_svg": 0, "max_ilustraciones": 0,
    })
    assert r_wb_0.status_code == 200
    assert r_wb_0.json()["max_ilustraciones"] == 0
    assert "ILUSTRACIONES EDITORIALES: (DESACTIVADAS) PROHIBIDO" in r_wb_0.json()["prompt_completo"]

    r_wb_3 = client.post("/api/web-bridge/prompt", json={
        "novela_slug": slug, "nombre_capitulo": "capitulo_1", "max_vinetas_svg": 0, "max_ilustraciones": 3,
    })
    assert r_wb_3.status_code == 200
    assert r_wb_3.json()["max_ilustraciones"] == 3
    assert "1 a 3 marcadores ligeros" in r_wb_3.json()["prompt_completo"]

