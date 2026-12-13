"""
tests/test_v25_webp_pdf_pagination_parity.py - Tests E2E Playwright ($0 COP) para Wave 2:
Paginador canónico `.nv-hoja-a4`, paridad 1:1 PDF == WEBP, split seguro con FX anidados,
escala de ilustraciones 0.80/custom sin tocar `06_navegacion_print.css`, y limpieza de obsoletos.
"""

import ast
from pathlib import Path
import re
import subprocess
import tempfile

from PIL import Image
import pymupdf

from core.exportador_multimedia import exportar_a_pdf, exportar_paginas_a_imagenes
from core.generador_estilos_css import inyectar_paginacion_a4_screen, preparar_dom_exportacion
from core.generador_html import GeneradorHTML
from core.paginacion_hojas import (
    HOJA_A4_ALTO_PX,
    HOJA_A4_ANCHO_PX,
    HOJA_A4_PAD_TOP_PX,
    ejecutar_paginacion_hojas_a4,
    obtener_script_paginacion_hojas_js,
)
from core.parser_texto import ElementoTexto


def _crear_webp_retrato(ruta: Path, ancho: int = 900, alto: int = 1200) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (ancho, alto), color=(28, 36, 54))
    img.save(ruta, "WEBP", quality=85)
    img.close()
    return ruta


def _crear_generador(base_dir: Path) -> GeneradorHTML:
    return GeneradorHTML(css_base_path=base_dir / "global_db" / "css", config={"ia": {"provider": "offline"}})


def test_01_canonical_ssot_script_syntax_and_zero_ui_imports() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    modulos = [
        "core/paginacion_hojas.py",
        "core/paginacion_hojas_js.py",
        "core/exportador_webp.py",
        "core/exportador_multimedia.py",
        "core/generador_estilos_css.py",
        "global_db/css/04b_cajas_y_bloques.css",
    ]
    for rel in modulos:
        txt = (base_dir / rel).read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= 350, f"{rel} supera 350 LOC"
        if rel.endswith(".py"):
            tree = ast.parse(txt)
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    assert not node.module.startswith("ui"), f"{rel} importa ui"

    js_src = f"const __nvPaginador = {obtener_script_paginacion_hojas_js()};"
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
        tf.write(js_src)
        tmp_js = Path(tf.name)
    try:
        res = subprocess.run(["node", "--check", str(tmp_js)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
    finally:
        tmp_js.unlink(missing_ok=True)


def test_02_pdf_webp_1_to_1_parity_with_lazy_portrait_illustrations(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    base_dir = Path(__file__).resolve().parent.parent
    gen = _crear_generador(base_dir)
    img1 = _crear_webp_retrato(tmp_path / "ilustraciones" / "capitulo_1" / "ilus_01.webp")
    img2 = _crear_webp_retrato(tmp_path / "ilustraciones" / "capitulo_1" / "ilus_02.webp")

    elementos = [ElementoTexto(tipo="h1", contenido_raw="Capítulo I", contenido_html="<h1>Capítulo I — Eco en las Columnas</h1>")]
    for i in range(10):
        elementos.append(ElementoTexto(
            tipo="parrafo",
            contenido_raw=f"Párrafo {i}",
            contenido_html=f"<p>Párrafo narrativo {i}: La luz atravesaba los arcos altos de piedra mientras los pasos resonaban sobre el mármol antiguo sin perder detalle alguno del entorno.</p>",
        ))
    elementos.append(ElementoTexto(
        tipo="ilustracion_slot",
        contenido_raw="Ilustración 1",
        contenido_html=f'<figure class="ilustracion-editorial" data-slot="ilus_01"><img src="{img1.as_uri()}" alt="Escena 1" loading="lazy" /><figcaption>Primera lámina vertical.</figcaption></figure>',
    ))
    for i in range(10, 22):
        elementos.append(ElementoTexto(
            tipo="parrafo",
            contenido_raw=f"Párrafo {i}",
            contenido_html=f"<p>Párrafo posterior {i}: El viento helado recorría la galería subterránea trayendo consigo un murmullo continuo que envolvía cada rincón.</p>",
        ))
    elementos.append(ElementoTexto(
        tipo="ilustracion_slot",
        contenido_raw="Ilustración 2",
        contenido_html=f'<figure class="ilustracion-editorial" data-slot="ilus_02"><img src="{img2.as_uri()}" alt="Escena 2" loading="lazy" /><figcaption>Segunda lámina vertical.</figcaption></figure>',
    ))
    elementos.append(ElementoTexto(
        tipo="parrafo",
        contenido_raw="Cierre",
        contenido_html="<p>Párrafo final de cierre para verificar la última página completa.</p>",
    ))

    # Preservar elementos html directos sin filtro de ilustracion_slot vacío
    for el in elementos:
        if el.tipo == "ilustracion_slot":
            el.tipo = "html_bloque"

    html_comp = gen.compilar_html("Novela Test", "Cap 1", elementos, {})
    html_path = tmp_path / "capitulo_1.html"
    pdf_path = tmp_path / "capitulo_1.pdf"
    html_path.write_text(html_comp, encoding="utf-8")

    exportar_a_pdf(html_path, pdf_path)
    with pymupdf.open(str(pdf_path)) as doc_pdf:
        n_pdf = len(doc_pdf)
    assert n_pdf >= 3

    rutas_1x = exportar_paginas_a_imagenes(pdf_path, dir_salida=tmp_path / "out_1x", formato="WEBP", escala=1.0)
    pags_1x = [r for r in rutas_1x if r.name.startswith("pagina_")]
    assert len(pags_1x) == n_pdf
    for p in pags_1x:
        with Image.open(p) as im:
            assert im.size == (HOJA_A4_ANCHO_PX, HOJA_A4_ALTO_PX)

    rutas_2x = exportar_paginas_a_imagenes(pdf_path, dir_salida=tmp_path / "out_2x", formato="WEBP", escala=2.0)
    pags_2x = [r for r in rutas_2x if r.name.startswith("pagina_")]
    assert len(pags_2x) == n_pdf
    for p in pags_2x:
        with Image.open(p) as im:
            assert im.size == (HOJA_A4_ANCHO_PX * 2, HOJA_A4_ALTO_PX * 2)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": HOJA_A4_ANCHO_PX, "height": HOJA_A4_ALTO_PX})
            page.goto(html_path.resolve().as_uri(), wait_until="load")
            inyectar_paginacion_a4_screen(page)
            preparar_dom_exportacion(page)
            meta = ejecutar_paginacion_hojas_a4(page)
            assert meta["total_paginas"] == n_pdf
            conteo_imgs = page.evaluate("""(padY) => {
                const figs = Array.from(document.querySelectorAll('figure.ilustracion-editorial'));
                return figs.map(f => {
                    const sheet = f.closest('section.nv-hoja-a4');
                    const img = f.querySelector('img');
                    const sr = sheet.getBoundingClientRect();
                    const fr = f.getBoundingClientRect();
                    return {
                        enHoja: Boolean(sheet),
                        corteVertical: fr.bottom > (sr.top + 1123 - padY + 2) || fr.top < sr.top,
                        naturalH: img ? img.naturalHeight : 0,
                    };
                });
            }""", HOJA_A4_PAD_TOP_PX)
            assert len(conteo_imgs) == 2
            assert all(x["enHoja"] and not x["corteVertical"] and x["naturalH"] == 1200 for x in conteo_imgs)
        finally:
            browser.close()


def test_03_long_paragraph_split_preserves_nested_fx_and_100pct_words(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    base_dir = Path(__file__).resolve().parent.parent
    gen = _crear_generador(base_dir)
    relleno = [
        ElementoTexto(
            tipo="parrafo",
            contenido_raw=f"Bloque {i}",
            contenido_html=f"<p>Bloque previo {i} diseñado para llenar casi toda la primera hoja A4 antes del párrafo con efecto dinámico anidado en el límite inferior.</p>",
        )
        for i in range(12)
    ]
    frag_fx = '<span class="fx-dinamico fx-fuego"><span class="fx-sangre">ascua roja incandescente imparable luminosa ardiente profunda</span></span>'
    p_largo_html = (
        "<p>InicioToken uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce "
        f"{frag_fx} quince dieciseis diecisiete dieciocho diecinueve veinte veintiuno veintidos veintitres FinToken.</p>"
    )
    elems = relleno + [ElementoTexto(tipo="parrafo", contenido_raw="Largo", contenido_html=p_largo_html)]
    html_path = tmp_path / "split_fx.html"
    html_path.write_text(gen.compilar_html("Test Split", "Cap Split", elems, {}), encoding="utf-8")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": HOJA_A4_ANCHO_PX, "height": HOJA_A4_ALTO_PX})
            page.goto(html_path.resolve().as_uri(), wait_until="load")
            inyectar_paginacion_a4_screen(page)
            preparar_dom_exportacion(page)
            meta = ejecutar_paginacion_hojas_a4(page)
            assert meta["total_paginas"] >= 2
            info = page.evaluate("""() => {
                const hojas = Array.from(document.querySelectorAll('section.nv-hoja-a4'));
                const txt = hojas.map(h => h.innerText).join(' ');
                const fx = document.querySelectorAll('span.fx-dinamico.fx-fuego span.fx-sangre');
                const desborde = hojas.some(h => h.scrollHeight > 1124);
                return { txt, fxCount: fx.length, desborde };
            }""")
            assert "InicioToken" in info["txt"] and "FinToken." in info["txt"]
            for pal in ("ascua", "roja", "incandescente", "imparable", "luminosa", "ardiente", "profunda"):
                assert pal in info["txt"]
            assert info["fxCount"] >= 1
            assert not info["desborde"]
        finally:
            browser.close()


def test_04_default_080_illustration_scale_and_custom_override(tmp_path: Path) -> None:
    from playwright.sync_api import sync_playwright

    base_dir = Path(__file__).resolve().parent.parent
    gen = _crear_generador(base_dir)
    img_ruta = _crear_webp_retrato(tmp_path / "ilustraciones" / "cap_1" / "ilus_01.webp")
    elems = [
        ElementoTexto(
            tipo="html_bloque",
            contenido_raw="Ilus",
            contenido_html=f'<figure class="ilustracion-editorial" data-slot="ilus_01"><img src="{img_ruta.as_uri()}" alt="Retrato" loading="lazy" /><figcaption>Escala editorial.</figcaption></figure>',
        )
    ]
    html_path = tmp_path / "escala.html"
    html_path.write_text(gen.compilar_html("Test Escala", "Cap 1", elems, {}), encoding="utf-8")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            def _medir(opciones):
                page = browser.new_page(viewport={"width": HOJA_A4_ANCHO_PX, "height": HOJA_A4_ALTO_PX})
                try:
                    page.goto(html_path.resolve().as_uri(), wait_until="load")
                    inyectar_paginacion_a4_screen(page)
                    preparar_dom_exportacion(page, opciones_ui=opciones)
                    ejecutar_paginacion_hojas_a4(page)
                    return page.evaluate("() => document.querySelector('figure.ilustracion-editorial img').getBoundingClientRect().height")
                finally:
                    page.close()

            h_default = _medir(None)
            h_50 = _medir({"ilustracionEscalaPct": 50})
            assert 400 < h_default <= 530
            assert 220 < h_50 <= 332
            assert h_50 < h_default - 150
        finally:
            browser.close()


def test_05_stale_webp_cleanup_and_first_animated_page_selection(tmp_path: Path) -> None:
    base_dir = Path(__file__).resolve().parent.parent
    gen = _crear_generador(base_dir)
    elems = [
        ElementoTexto(
            tipo="parrafo",
            contenido_raw=f"Estático {i}",
            contenido_html=f"<p>Párrafo estático número {i} sin animaciones para asegurar que la página uno quede completamente estática en la prueba.</p>",
        )
        for i in range(18)
    ]
    elems.append(ElementoTexto(
        tipo="parrafo",
        contenido_raw="Animado",
        contenido_html='<p>En la segunda hoja arde <span class="fx-dinamico fx-intencion-asesina">una mirada gélida letal</span> sin cesar.</p>',
    ))
    html_path = tmp_path / "anim_p2.html"
    pdf_path = tmp_path / "anim_p2.pdf"
    html_path.write_text(gen.compilar_html("Test Anim", "Cap Anim", elems, {}), encoding="utf-8")

    exportar_a_pdf(html_path, pdf_path)
    out_dir = tmp_path / "out_anim"
    out_dir.mkdir(parents=True, exist_ok=True)
    obsoleta = out_dir / "pagina_099.webp"
    Image.new("RGB", (10, 10), color=(0, 0, 0)).save(obsoleta, "WEBP")

    rutas = exportar_paginas_a_imagenes(pdf_path, dir_salida=out_dir, formato="WEBP")
    assert not obsoleta.exists()
    anim_path = out_dir / "anim_p2_animado.webp"
    assert anim_path in rutas

    with Image.open(out_dir / "pagina_001.webp") as p1:
        assert getattr(p1, "n_frames", 1) == 1
    pags = sorted(p for p in rutas if p.name.startswith("pagina_"))
    animadas = []
    for p in pags:
        with Image.open(p) as im:
            if getattr(im, "n_frames", 1) > 1:
                animadas.append(p)
    assert animadas, "Se esperaba al menos una página animada después de la página 1"
    with Image.open(anim_path) as anim_im:
        assert getattr(anim_im, "n_frames", 1) > 1
    assert anim_path.read_bytes() == animadas[0].read_bytes()
