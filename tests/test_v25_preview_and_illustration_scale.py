"""
Wave 3 ($0 COP) verification suite:
- Canonical A4 pagination endpoints & browser ESM syntax parity
- 3NF per-slot escala_pct persistence, PATCH endpoint, and `<style id="nv-ilustraciones-escalas">`
- PDF query preference sync & cache invalidation
- Real Playwright DOM/measurement check using exact canonical paginator JS
- Safe DOM hygiene (0 innerHTML, 0 .style., 0 window.* across Wave 3 UI files)
"""

from contextlib import contextmanager
from pathlib import Path
import re
import subprocess
from typing import Any, Dict, Iterator
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from core.generador_estilos_css import generar_css_opciones_ui
from core.generador_html import GeneradorHTML
from core.ilustraciones_editorial import (
    guardar_ilustracion_webp,
    guardar_manifest_ilustraciones,
    leer_manifest_ilustraciones,
)
from core.paginacion_hojas import (
    HOJA_A4_ALTO_PX,
    HOJA_A4_ANCHO_PX,
    generar_css_hojas_a4,
    obtener_script_paginacion_hojas_js,
)
from core.parser_texto import ElementoTexto
from main import StudioEngine
from ui.api.capitulos_paginacion import _PDF_CACHE_SIGS
from ui.server import app, app_state
from ui.web_composer import ensamblar_index_html

BASE_DIR = Path(__file__).resolve().parent.parent


@contextmanager
def _engine_aislado(tmp_path: Path) -> Iterator[StudioEngine]:
    """Configura un StudioEngine temporal restaurando `app_state._engine` al finalizar."""
    bib_dir = tmp_path / "biblioteca"
    bib_dir.mkdir(parents=True, exist_ok=True)
    engine = StudioEngine(
        base_dir=BASE_DIR,
        biblioteca_path=bib_dir,
        config_path=BASE_DIR / "config.example.json",
        ejecutar_migraciones=False,
    )
    prev_engine = app_state._engine
    app_state._engine = engine
    _PDF_CACHE_SIGS.clear()
    try:
        yield engine
    finally:
        app_state._engine = prev_engine
        _PDF_CACHE_SIGS.clear()


def _crear_bytes_webp_retrato() -> bytes:
    import io
    buf = io.BytesIO()
    Image.new("RGB", (420, 720), color=(36, 72, 118)).save(buf, format="WEBP")
    return buf.getvalue()


def test_01_paginacion_a4_endpoints_y_esm_valido() -> None:
    client = TestClient(app)
    resp_assets = client.get("/api/capitulos/paginacion-a4/assets")
    assert resp_assets.status_code == 200
    data = resp_assets.json()
    assert data["ancho_px"] == HOJA_A4_ANCHO_PX == 794
    assert data["alto_px"] == HOJA_A4_ALTO_PX == 1123
    assert data["css_hojas_a4"] == generar_css_hojas_a4()
    assert data["paginator_js"] == obtener_script_paginacion_hojas_js()

    resp_js = client.get("/api/capitulos/paginacion-a4/paginator.js")
    assert resp_js.status_code == 200
    assert "application/javascript" in resp_js.headers.get("content-type", "")
    assert "export const paginarHojasA4 = async (docArg, winArg)" in resp_js.text

    chk = subprocess.run(["node", "--input-type=module", "--check"], input=resp_js.text, text=True)
    assert chk.returncode == 0


def test_02_manifest_3nf_patch_slot_scale_y_style_html(tmp_path: Path) -> None:
    slug = "novela_w3_test"
    cap = "capitulo_1"
    with _engine_aislado(tmp_path) as engine:
        novel_dir = engine.biblioteca_path / slug
        (novel_dir / "capitulos_html").mkdir(parents=True, exist_ok=True)
        slots_init = [
            {"id": "ilus_01", "escena": "Dragón sobre torre", "pie": "Torre en llamas"},
            {"id": "ilus_02", "escena": "Puerta rúnica", "pie": "Umbral sellado"},
        ]
        guardar_manifest_ilustraciones(novel_dir, cap, slots_init)
        html_path = novel_dir / "capitulos_html" / f"{cap}.html"
        html_path.write_text(
            '<!DOCTYPE html><html><head><style id="nv-ilustraciones-escalas"></style></head>'
            '<body><main class="novela-container">'
            '<figure class="ilustracion-editorial" data-slot="ilus_01"><img src="x.webp" alt="1"></figure>'
            "</main></body></html>",
            encoding="utf-8",
        )

        client = TestClient(app)
        resp_patch = client.patch(f"/api/capitulos/{slug}/ilustraciones/{cap}/ilus_01", json={"escala_pct": 64})
        assert resp_patch.status_code == 200
        assert resp_patch.json()["escala_pct"] == 64

        slots_disk = leer_manifest_ilustraciones(novel_dir, cap)
        assert slots_disk[0]["escala_pct"] == 64
        assert "escala_pct" not in slots_disk[1]

        html_updated = html_path.read_text(encoding="utf-8")
        assert '[data-slot="ilus_01"] { --ilus-escala: 0.64; }' in html_updated
        assert 'style="' not in html_updated.split("</head>", 1)[1]

        guardar_manifest_ilustraciones(novel_dir, cap, slots_init, preservar_escalas=True)
        slots_preserved = leer_manifest_ilustraciones(novel_dir, cap)
        assert slots_preserved[0]["escala_pct"] == 64

        resp_reset = client.patch(f"/api/capitulos/{slug}/ilustraciones/{cap}/ilus_01", json={"escala_pct": None})
        assert resp_reset.status_code == 200
        assert resp_reset.json()["escala_pct"] is None
        slots_cleared = leer_manifest_ilustraciones(novel_dir, cap)
        assert "escala_pct" not in slots_cleared[0]
        assert '<style id="nv-ilustraciones-escalas"></style>' in html_path.read_text(encoding="utf-8")

        assert client.patch(f"/api/capitulos/{slug}/ilustraciones/{cap}/ilus_01", json={"escala_pct": 25}).status_code == 422
        assert client.patch(f"/api/capitulos/{slug}/ilustraciones/{cap}/ilus_99", json={"escala_pct": 70}).status_code == 404
        assert client.patch(f"/api/capitulos/{slug}/ilustraciones/{cap}/invalido", json={"escala_pct": 70}).status_code == 400


def test_03_pdf_query_prefs_y_cache_invalidacion(tmp_path: Path) -> None:
    slug = "novela_pdf_cache"
    cap = "capitulo_1"
    with _engine_aislado(tmp_path) as engine:
        novel_dir = engine.biblioteca_path / slug
        html_dir = novel_dir / "capitulos_html"
        html_dir.mkdir(parents=True, exist_ok=True)
        (html_dir / f"{cap}.html").write_text("<html><head></head><body><p>Hola</p></body></html>", encoding="utf-8")
        guardar_manifest_ilustraciones(
            novel_dir, cap, [{"id": "ilus_01", "escena": "Sello antiguo", "pie": "Sello"}],
        )

        llamadas: list[Dict[str, Any]] = []

        def fake_exportar_pdf(ruta_html: Path, ruta_pdf_salida: Path = None, opciones_ui: Dict[str, Any] = None) -> Path:
            llamadas.append(dict(opciones_ui or {}))
            destino = ruta_pdf_salida or ruta_html.with_suffix(".pdf")
            destino.write_bytes(b"%PDF-1.4\n%fake\n")
            return destino

        client = TestClient(app)
        with patch.object(engine.generador_html, "exportar_a_pdf", side_effect=fake_exportar_pdf):
            q1 = "?font_size=16pt&font_family=Cinzel&theme=sepia&ilus_escala_pct=68&ilus_slots=ilus_01:54"
            r1 = client.get(f"/api/capitulos/{slug}/pdf/{cap}{q1}")
            assert r1.status_code == 200
            assert len(llamadas) == 1
            assert llamadas[0]["ilustracionEscalaPct"] == 68
            assert llamadas[0]["escalasSlots"] == {"ilus_01": 54}
            css_pdf = generar_css_opciones_ui(llamadas[0])
            assert "--ilus-escala-global: 0.68;" in css_pdf
            assert '[data-slot="ilus_01"] { --ilus-escala: 0.54; }' in css_pdf

            r2 = client.get(f"/api/capitulos/{slug}/pdf/{cap}{q1}")
            assert r2.status_code == 200
            assert len(llamadas) == 1

            r3 = client.get(
                f"/api/capitulos/{slug}/pdf/{cap}?font_size=16pt&font_family=Cinzel&theme=sepia&ilus_escala_pct=52"
            )
            assert r3.status_code == 200
            assert len(llamadas) == 2

            guardar_manifest_ilustraciones(
                novel_dir, cap, [{"id": "ilus_01", "escena": "Sello antiguo", "pie": "Sello", "escala_pct": 46}],
                preservar_escalas=False,
            )
            r4 = client.get(
                f"/api/capitulos/{slug}/pdf/{cap}?font_size=16pt&font_family=Cinzel&theme=sepia&ilus_escala_pct=52"
            )
            assert r4.status_code == 200
            assert len(llamadas) == 3
            assert llamadas[2]["escalasSlots"] == {"ilus_01": 46}


def test_04_playwright_iframe_paginacion_y_reduccion_fisica_ilustracion(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    novel_dir = tmp_path / "novela_pw"
    (novel_dir / "capitulos_html").mkdir(parents=True, exist_ok=True)
    webp_bytes = _crear_bytes_webp_retrato()
    guardar_ilustracion_webp(novel_dir, "capitulo_1", "ilus_01", webp_bytes)
    guardar_ilustracion_webp(novel_dir, "capitulo_1", "ilus_02", webp_bytes)
    slots = [
        {"id": "ilus_01", "escena": "Lámina 1", "pie": "Pie 1"},
        {"id": "ilus_02", "escena": "Lámina 2", "pie": "Pie 2"},
    ]
    guardar_manifest_ilustraciones(novel_dir, "capitulo_1", slots)

    elementos = [
        ElementoTexto(tipo="h1", contenido_raw="Capítulo 1", contenido_html="<h1>Capítulo 1 — Prueba Visual</h1>"),
        *[
            ElementoTexto(
                tipo="parrafo",
                contenido_raw=f"P{i}",
                contenido_html=f"<p>Párrafo narrativo {i} con extensión suficiente para ocupar varias líneas en la hoja editorial A4.</p>",
            )
            for i in range(6)
        ],
        ElementoTexto(
            tipo="ilustracion_slot",
            contenido_raw="Ilus 1",
            contenido_html="",
            metadata={"ilustracion_slot": slots[0], "novel_dir": str(novel_dir)},
        ),
        *[
            ElementoTexto(
                tipo="parrafo",
                contenido_raw=f"P2_{i}",
                contenido_html=f"<p>Párrafo intermedio {i} separando la primera ilustración de la segunda escena en la página.</p>",
            )
            for i in range(6)
        ],
        ElementoTexto(
            tipo="ilustracion_slot",
            contenido_raw="Ilus 2",
            contenido_html="",
            metadata={"ilustracion_slot": slots[1], "novel_dir": str(novel_dir)},
        ),
    ]

    gen = GeneradorHTML(css_base_path=BASE_DIR / "global_db" / "css", config={"ia": {"provider": "offline"}})
    html_text = gen.compilar_html("Novela", "Cap 1", elementos, {}, cap_actual="capitulo_1")
    html_path = novel_dir / "capitulos_html" / "capitulo_1.html"
    gen.exportar_archivo_html(html_text, html_path)

    paginador_js = obtener_script_paginacion_hojas_js()
    css_a4 = generar_css_hojas_a4()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 794, "height": 1123})
            page.goto(html_path.resolve().as_uri(), wait_until="load")
            page.add_style_tag(content=css_a4)
            page.add_style_tag(content=":root { --ilus-escala-global: 0.90; }")
            rep_90 = page.evaluate(paginador_js)
            assert rep_90["total_paginas"] >= 2
            h_90 = page.evaluate("() => document.querySelector('figure[data-slot=\"ilus_01\"] img').getBoundingClientRect().height")

            page.add_style_tag(content=":root { --ilus-escala-global: 0.50; }")
            rep_50 = page.evaluate(paginador_js)
            h_50 = page.evaluate("() => document.querySelector('figure[data-slot=\"ilus_01\"] img').getBoundingClientRect().height")
            assert h_50 < h_90 * 0.72
            assert page.evaluate("() => document.querySelectorAll('section.nv-hoja-a4').length") == rep_50["total_paginas"]
        finally:
            browser.close()


def test_05_higiene_dom_seguro_y_modal_preview() -> None:
    index_html = ensamblar_index_html(BASE_DIR / "ui" / "web")
    for token_id in (
        'id="btn-vista-previa-paginas"',
        'id="modal-preview-paginas"',
        'id="preview-paginas-iframe"',
        'id="preview-ilus-global-slider"',
    ):
        assert token_id in index_html

    for partial_name in ("modal_preview_paginas.html", "modal_visor_webp.html"):
        raw = (BASE_DIR / "ui" / "web" / "partials" / partial_name).read_text(encoding="utf-8")
        assert 'style="' not in raw
        assert not re.search(r'\son[a-z]+\s*=', raw, re.IGNORECASE)

    js_targets = (
        BASE_DIR / "ui" / "web" / "js" / "editor.js",
        BASE_DIR / "ui" / "web" / "js" / "editor" / "live_reader.js",
        BASE_DIR / "ui" / "web" / "js" / "editor" / "webp_viewer_modal.js",
        BASE_DIR / "ui" / "web" / "js" / "editor" / "page_preview_controls.js",
        BASE_DIR / "ui" / "web" / "js" / "editor" / "page_preview_modal.js",
    )
    patron_inseguro = re.compile(r'\binnerHTML\b|\bouterHTML\b|\binsertAdjacentHTML\b|\bwindow\.|\.style\.')
    for path in js_targets:
        src = path.read_text(encoding="utf-8")
        assert not patron_inseguro.search(src), f"Patrón DOM inseguro encontrado en {path.name}"
