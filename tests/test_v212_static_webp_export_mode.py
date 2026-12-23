"""
tests/test_v212_static_webp_export_mode.py - Tests herméticos ($0 COP) para el modo
de exportación WEBP estático 1-frame RGB (compatibilidad ManhwaWeb) y sincronización UI Safe-DOM.
"""

import io
import json
from pathlib import Path
import re
import subprocess
import zipfile

from fastapi.testclient import TestClient
from PIL import Image, ImageStat
import pymupdf
import pytest

from core.exportador_multimedia import exportar_a_pdf, exportar_paginas_a_imagenes
from core.exportador_webp import (
    _convertir_a_rgb_opaco,
    es_webp_estatico_bytes,
    exportar_paginas_estaticas_pymupdf,
    normalizar_modo_webp,
)
from core.generador_html import GeneradorHTML
from core.parser_texto import ElementoTexto
from core.studio_engine import StudioEngine
from ui.api.capitulos import get_engine
from ui.server import app, ensamblar_index_html


def _base_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def _crear_html_con_fx(tmp_path: Path, stem: str = "capitulo_1") -> tuple[Path, Path]:
    gen = GeneradorHTML(css_base_path=_base_dir() / "global_db" / "css", config={"ia": {"provider": "offline"}})
    elementos = [
        ElementoTexto(tipo="h1", contenido_raw="Cap 1", contenido_html="<h1>Capítulo I — Prueba Estática</h1>"),
        ElementoTexto(
            tipo="parrafo",
            contenido_raw="Grito",
            contenido_html='<p>Entonces resonó un <span class="fx-grito">¡ESTRUENDO!</span> seguido de un <span class="fx-terror">temblor helado</span> y un <span class="fx-susurro">susurro lejano</span>.</p>',
        ),
        ElementoTexto(
            tipo="parrafo",
            contenido_raw="Cierre",
            contenido_html="<p>El texto narrativo debe conservar nitidez, contraste y legibilidad total incluso con las animaciones CSS congeladas.</p>",
        ),
    ]
    html = gen.compilar_html("Novela Demo", "Capítulo 1", elementos, {})
    html_path = tmp_path / f"{stem}.html"
    pdf_path = tmp_path / f"{stem}.pdf"
    html_path.write_text(html, encoding="utf-8")
    return html_path, pdf_path


def _crear_pdf_minimo(ruta_pdf: Path, paginas: int = 2) -> Path:
    doc = pymupdf.open()
    try:
        for i in range(paginas):
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 100), f"Pagina de prueba {i + 1}", fontsize=18)
        doc.save(str(ruta_pdf))
    finally:
        doc.close()
    return ruta_pdf


def test_01_riff_verificador_webp_y_normalizacion() -> None:
    assert normalizar_modo_webp(None) == "animado"
    assert normalizar_modo_webp({}) == "animado"
    assert normalizar_modo_webp("ESTATICO") == "estatico"
    assert normalizar_modo_webp({"modo_webp": " estatico "}) == "estatico"
    assert normalizar_modo_webp({"modo_webp": "desconocido"}) == "animado"

    rgb = Image.new("RGB", (64, 64), (24, 32, 48))
    buf_rgb = io.BytesIO()
    try:
        rgb.save(buf_rgb, "WEBP", save_all=False, quality=85, method=6)
        data_rgb = buf_rgb.getvalue()
        assert es_webp_estatico_bytes(data_rgb) is True
    finally:
        rgb.close()

    rgba = Image.new("RGBA", (64, 64), (200, 50, 50, 128))
    buf_rgba = io.BytesIO()
    buf_conv = io.BytesIO()
    conv = None
    try:
        rgba.save(buf_rgba, "WEBP", save_all=False, quality=85, method=6)
        assert es_webp_estatico_bytes(buf_rgba.getvalue()) is False
        conv = _convertir_a_rgb_opaco(rgba)
        assert conv.mode == "RGB"
        conv.save(buf_conv, "WEBP", save_all=False, quality=85, method=6)
        assert es_webp_estatico_bytes(buf_conv.getvalue()) is True
    finally:
        rgba.close()
        if conv is not None:
            conv.close()

    f1 = Image.new("RGB", (32, 32), (255, 0, 0))
    f2 = Image.new("RGB", (32, 32), (0, 0, 255))
    buf_anim = io.BytesIO()
    try:
        f1.save(buf_anim, "WEBP", save_all=True, append_images=[f2], duration=100, loop=0)
        assert es_webp_estatico_bytes(buf_anim.getvalue()) is False
    finally:
        f1.close()
        f2.close()

    png_buf = io.BytesIO()
    pimg = Image.new("RGB", (16, 16), (0, 0, 0))
    try:
        pimg.save(png_buf, "PNG")
        assert es_webp_estatico_bytes(png_buf.getvalue()) is False
    finally:
        pimg.close()

    assert es_webp_estatico_bytes(b"") is False
    assert es_webp_estatico_bytes(b"RIFF\x04\x00\x00\x00WEBP") is False


def test_02_playwright_animado_a_estatico_purga_y_fx_legibles(tmp_path: Path) -> None:
    html_path, pdf_path = _crear_html_con_fx(tmp_path, "capitulo_fx")
    exportar_a_pdf(html_path, pdf_path)
    dir_salida = tmp_path / "capitulo_fx_paginas"

    rutas_anim = exportar_paginas_a_imagenes(
        pdf_path, dir_salida, formato="WEBP", opciones_ui={"modo_webp": "animado"}, escala=1.0, calidad=80
    )
    nombres_anim = [p.name for p in rutas_anim]
    assert "capitulo_fx_animado.webp" in nombres_anim
    assert (dir_salida / "capitulo_fx_animado.webp").is_file()
    assert es_webp_estatico_bytes((dir_salida / "pagina_001.webp").read_bytes()) is False

    # Dejar un archivo *_animado.webp extra para verificar purga completa.
    anim_extra = dir_salida / "otro_animado.webp"
    anim_extra.write_bytes(b"stale")

    rutas_est = exportar_paginas_a_imagenes(
        pdf_path, dir_salida, formato="WEBP", opciones_ui={"modo_webp": "estatico"}, escala=1.0, calidad=80
    )
    nombres_est = [p.name for p in rutas_est]
    assert all(n.startswith("pagina_") and n.endswith(".webp") for n in nombres_est)
    assert not any(n.endswith("_animado.webp") for n in nombres_est)
    assert not (dir_salida / "capitulo_fx_animado.webp").exists()
    assert not anim_extra.exists()

    for ruta in rutas_est:
        raw = ruta.read_bytes()
        assert es_webp_estatico_bytes(raw) is True, f"{ruta.name} no es WEBP estático puro"
        with Image.open(io.BytesIO(raw)) as im:
            assert im.mode == "RGB"
            assert getattr(im, "is_animated", False) is False
            assert getattr(im, "n_frames", 1) == 1
            stats = ImageStat.Stat(im)
            assert max(stats.stddev) > 5.0


def test_03_pymupdf_fallback_modo_estatico(tmp_path: Path) -> None:
    pdf_path = _crear_pdf_minimo(tmp_path / "fallback_cap.pdf", paginas=2)
    dir_salida = tmp_path / "fallback_cap_paginas"
    dir_salida.mkdir(parents=True, exist_ok=True)

    rutas_anim = exportar_paginas_estaticas_pymupdf(
        pdf_path, dir_salida, formato_upper="WEBP", dpi=96, escala_val=1.0, calidad_val=80, estatico=False
    )
    assert any(p.name == "fallback_cap_animado.webp" for p in rutas_anim)

    rutas_est = exportar_paginas_estaticas_pymupdf(
        pdf_path, dir_salida, formato_upper="WEBP", dpi=96, escala_val=1.0, calidad_val=80, estatico=True
    )
    assert [p.name for p in rutas_est] == ["pagina_001.webp", "pagina_002.webp"]
    assert not (dir_salida / "fallback_cap_animado.webp").exists()
    for p in rutas_est:
        assert es_webp_estatico_bytes(p.read_bytes()) is True


def test_04_fastapi_export_api_zip_y_animado_url_nullable(tmp_path: Path) -> None:
    bib = tmp_path / "biblioteca"
    bib.mkdir(parents=True, exist_ok=True)
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"ia": {"provider": "offline"}}), encoding="utf-8")
    engine = StudioEngine(biblioteca_path=bib, config_path=cfg_path, ejecutar_migraciones=False)
    slug = engine.crear_novela(titulo="Novela Demo WEBP", genero="Fantasia", autor="Test")
    cap = "capitulo_1"
    html_dir = bib / slug / "capitulos_html"
    html_dir.mkdir(parents=True, exist_ok=True)
    html_tmp, pdf_tmp = _crear_html_con_fx(html_dir, cap)
    exportar_a_pdf(html_tmp, pdf_tmp)

    prev_override = app.dependency_overrides.get(get_engine)
    app.dependency_overrides[get_engine] = lambda: engine
    try:
        client = TestClient(app)

        res_bad = client.post(
            f"/api/capitulos/{slug}/exportar-imagenes/{cap}",
            json={"formato": "WEBP", "modo_webp": "invalido"},
        )
        assert res_bad.status_code == 422

        res_def = client.post(
            f"/api/capitulos/{slug}/exportar-imagenes/{cap}",
            json={"formato": "WEBP", "dpi": 150, "escala": 1.0, "calidad": 80},
        )
        assert res_def.status_code == 200, res_def.text
        data_def = res_def.json()
        assert data_def["modo_webp"] == "animado"
        assert data_def["animado_url"] is not None
        assert data_def["animado_url"].endswith(f"{cap}_animado.webp")

        res_est = client.post(
            f"/api/capitulos/{slug}/exportar-imagenes/{cap}",
            json={"formato": "WEBP", "dpi": 150, "escala": 1.0, "calidad": 80, "modo_webp": "estatico"},
        )
        assert res_est.status_code == 200, res_est.text
        data_est = res_est.json()
        assert data_est["modo_webp"] == "estatico"
        assert data_est["animado_url"] is None
        assert all(not n.endswith("_animado.webp") for n in data_est["archivos"])

        res_list = client.get(f"/api/capitulos/{slug}/imagenes/{cap}")
        assert res_list.status_code == 200
        data_list = res_list.json()
        assert data_list["modo_webp"] == "estatico"
        assert data_list["animado_url"] is None

        res_zip = client.get(f"/api/capitulos/{slug}/imagenes-zip/{cap}")
        assert res_zip.status_code == 200
        with zipfile.ZipFile(io.BytesIO(res_zip.content), "r") as zf:
            names = zf.namelist()
            assert len(names) >= 1
            assert all(n.startswith("pagina_") and n.endswith(".webp") for n in names)
            assert not any("animado" in n for n in names)
            for n in names:
                assert es_webp_estatico_bytes(zf.read(n)) is True
    finally:
        if prev_override is None:
            app.dependency_overrides.pop(get_engine, None)
        else:
            app.dependency_overrides[get_engine] = prev_override


def test_05_ui_safe_dom_html_ensamblado_y_sync_bidireccional() -> None:
    from playwright.sync_api import sync_playwright

    base = _base_dir()
    html = ensamblar_index_html(base / "ui" / "web")
    assert 'id="export-webp-mode-selector"' in html
    assert 'id="preview-export-webp-mode"' in html
    assert html.count('value="estatico"') >= 2
    for sel_id in ("export-webp-mode-selector", "preview-export-webp-mode"):
        m = re.search(rf'<select[^>]*id="{sel_id}"[^>]*>.*?</select>', html, re.DOTALL)
        assert m is not None
        block = m.group(0)
        assert 'value="animado" selected' in block
        assert "style=" not in block.lower()
        assert not re.search(r"\bon[a-z]+\s*=", block, re.IGNORECASE)

    js_path = base / "ui" / "web" / "js" / "editor" / "webp_viewer_modal.js"
    js_src = js_path.read_text(encoding="utf-8")
    assert "innerHTML" not in js_src
    assert ".style." not in js_src
    chk = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True)
    assert chk.returncode == 0, chk.stderr

    dom_utils_src = (base / "ui" / "web" / "js" / "dom_utils.js").read_text(encoding="utf-8")
    test_html = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><style>.hidden{{display:none;}}</style></head>
<body>
  <select id="export-scale-selector"><option value="1" data-calidad="80" selected>1x</option></select>
  <select id="export-webp-mode-selector"><option value="animado" selected>Animado</option><option value="estatico">Estatico</option></select>
  <select id="preview-export-webp-mode"><option value="animado" selected>Animado</option><option value="estatico">Estatico</option></select>
  <div id="modal-visor-webp" class="hidden">
    <h3 id="visor-webp-titulo"></h3>
    <span id="visor-webp-subtitulo"></span>
    <span id="visor-webp-badge-info" class="hidden"></span>
    <a id="btn-descargar-animado" href="#"></a>
    <a id="btn-descargar-zip" href="#"><span id="btn-descargar-zip-texto"></span></a>
    <button id="btn-cerrar-visor-webp" type="button"></button>
    <div id="visor-webp-animado-container"><img id="img-visor-animada" src=""></div>
    <div id="visor-webp-feed"></div>
  </div>
</body></html>"""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.route("http://nv-test.local/**", lambda route: route.fulfill(
                status=200,
                content_type="text/html; charset=utf-8" if route.request.url.endswith("/") else "application/javascript; charset=utf-8",
                body=(
                    test_html if route.request.url.endswith("/")
                    else (dom_utils_src if "dom_utils.js" in route.request.url else js_src)
                ),
            ))
            page.goto("http://nv-test.local/")
            res = page.evaluate("""async () => {
                const { WebpViewerModal } = await import('/js/editor/webp_viewer_modal.js');
                const modal = new WebpViewerModal();
                const selMain = document.getElementById('export-webp-mode-selector');
                const selPrev = document.getElementById('preview-export-webp-mode');
                const defaultMode = [selMain.value, selPrev.value];

                selMain.value = 'estatico';
                selMain.dispatchEvent(new Event('change'));
                const afterMain = [selMain.value, selPrev.value, localStorage.getItem('nv_export_webp_mode')];

                // Re-sync idempotente no debe duplicar listeners.
                modal.sincronizarSelectoresModoWebp();
                const boundFlags = [selMain.dataset.nvWebpModeBound, selPrev.dataset.nvWebpModeBound];

                selPrev.value = 'animado';
                selPrev.dispatchEvent(new Event('change'));
                const afterPrev = [selMain.value, selPrev.value, localStorage.getItem('nv_export_webp_mode')];

                // Abrir capítulo estático mientras el selector está en "animado": no debe cargar URL 404.
                modal.abrir({
                    slug: 'demo',
                    capitulo: 'cap_1',
                    archivos: ['pagina_001.webp'],
                    modo_webp: 'estatico',
                    animado_url: null,
                    escala: 1,
                });
                const contHidden = document.getElementById('visor-webp-animado-container').classList.contains('hidden');
                const btnHidden = document.getElementById('btn-descargar-animado').classList.contains('hidden');
                const imgSrc = document.getElementById('img-visor-animada').getAttribute('src');
                const badgeTxt = document.getElementById('visor-webp-badge-info').textContent;
                return { defaultMode, afterMain, boundFlags, afterPrev, contHidden, btnHidden, imgSrc, badgeTxt };
            }""")
            assert res["defaultMode"] == ["animado", "animado"]
            assert res["afterMain"] == ["estatico", "estatico", "estatico"]
            assert res["boundFlags"] == ["1", "1"]
            assert res["afterPrev"] == ["animado", "animado", "animado"]
            assert res["contHidden"] is True
            assert res["btnHidden"] is True
            assert res["imgSrc"] is None
            assert "Estático 1-frame (ManhwaWeb)" in res["badgeTxt"]
        finally:
            browser.close()
