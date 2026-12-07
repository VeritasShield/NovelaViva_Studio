"""
tests/test_ui_sync_and_webp_dimensions.py - Test suite para:
1. Absorción de artículos definidos huérfanos antes de insignias en acotaciones.
2. Estandarización de dimensiones A4 (794x1123 px) para capturas WEBP y Playwright.
3. Sincronización de preferencias UI con inyección en CSS y duplicación en @media print.
4. Salvaguardas anti-regresión: flujo de párrafos sin huecos gigantes y FastAPI POST sin body (no 422).
5. Compilación determinista desde estado cero ({}).
"""

import unittest
from pathlib import Path
from typing import Any, Dict
from fastapi.testclient import TestClient

from core.parser_texto import ParserTexto, ElementoTexto
from core.nlp_dialogo import GestorDialogoNLP
from core.generador_html import (
    GeneradorHTML,
    A4_VIEWPORT_WIDTH_PX,
    A4_VIEWPORT_HEIGHT_PX
)
from main import StudioEngine


class TestUISyncAndWebpDimensions(unittest.TestCase):
    def setUp(self) -> None:
        self.base_dir = Path(__file__).resolve().parent.parent
        self.biblioteca_path = self.base_dir / "biblioteca_novelas"
        self.global_db_path = self.base_dir / "global_db"
        self.config: Dict[str, Any] = {
            "ia": {"provider": "offline"},
            "gemini": {"api_key": ""},
            "paths": {
                "biblioteca_novelas": "biblioteca_novelas",
                "global_db": "global_db"
            }
        }
        self.generador = GeneradorHTML(
            css_base_path=self.global_db_path / "css",
            config=self.config
        )

    def test_01_absorcion_articulos_huerfanos_en_acotacion(self) -> None:
        """
        Verifica que artículos determinados huérfanos ('el', 'la', 'los', 'las')
        precediendo a la mención del personaje se absorban dentro del reemplazo,
        mientras preposiciones como 'a' o 'para' se preservan intactas.
        """
        db_p = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "emoji": "☕",
                "alias": ["Lin Jie"],
                "css_alias": "lin"
            },
            "ji_zhi": {
                "nombre_mostrar": "Ji Zhi",
                "emoji": "🌸",
                "alias": ["Ji Zhi"],
                "css_alias": "jizhi"
            }
        }
        parser = ParserTexto(
            db_personajes=db_p,
            db_sitios_y_sistemas={},
            verbos_dialogo={"verbos_habla": {"general": ["comentó", "dijo", "habló"]}}
        )

        # Caso A: Artículo 'el' aislado antes de Lin Jie debe absorberse
        acot_1 = "—comentó el Lin Jie con tranquilidad."
        res_1, pid_1 = parser.resolver_acotacion_dialogo(acot_1)
        self.assertEqual(pid_1, "lin_jie")
        self.assertNotIn("el <span", res_1)
        self.assertIn("—comentó <span class=\"c-tag c-lin\">[ ☕ Lin Jie ]</span> con tranquilidad.", res_1)

        # Caso B: Preposición 'a' con artículo 'el' ('a el Lin Jie') -> debe absorber 'el' y mantener 'a'
        acot_2 = "—dijo a el Lin Jie sonriendo."
        res_2, pid_2 = parser.resolver_acotacion_dialogo(acot_2)
        self.assertNotIn("a el <span", res_2)
        self.assertIn("—dijo a <span class=\"c-tag c-lin\">[ ☕ Lin Jie ]</span> sonriendo.", res_2)

        # Caso C: Preposición 'para' con artículo 'la' ('para la Ji Zhi') -> absorbe 'la' y mantiene 'para'
        acot_3 = "—habló para la Ji Zhi en voz baja."
        res_3, pid_3 = parser.resolver_acotacion_dialogo(acot_3)
        self.assertNotIn("para la <span", res_3)
        self.assertIn("—habló para <span class=\"c-tag c-jizhi\">[ 🌸 Ji Zhi ]</span> en voz baja.", res_3)

        # Caso D: Contracción 'al' ('al Lin Jie') -> 'al' NO es artículo 'el'/'la', debe mantenerse
        acot_4 = "—respondió al Lin Jie con cautela."
        res_4, _ = parser.resolver_acotacion_dialogo(acot_4)
        self.assertIn("al <span class=\"c-tag c-lin\">[ ☕ Lin Jie ]</span>", res_4)

    def test_02_dimensiones_a4_constantes(self) -> None:
        """
        Verifica que el generador HTML use estrictamente las dimensiones A4 estandarizadas
        (794 x 1123 px a 96 DPI, relación 1:1.414).
        """
        self.assertEqual(A4_VIEWPORT_WIDTH_PX, 794)
        self.assertEqual(A4_VIEWPORT_HEIGHT_PX, 1123)
        relacion = A4_VIEWPORT_HEIGHT_PX / A4_VIEWPORT_WIDTH_PX
        self.assertAlmostEqual(relacion, 1.414, places=2)

    def test_03_generar_css_opciones_ui_con_salvaguarda_media_print(self) -> None:
        """
        Verifica que generar_css_opciones_ui duplique las variables e inline styles
        en @media print para evitar que Chromium sobreescriba el tamaño en PDFs,
        mientras en pantalla no lleva !important para permitir sobreescrituras a 60 FPS.
        """
        opciones = {
            "fontSize": "22pt",
            "fontFamily": "Merriweather",
            "themeMode": "sepia"
        }
        css = self.generador.generar_css_opciones_ui(opciones)
        self.assertIn("font-size: 22pt;", css)
        self.assertIn("font-family: 'Merriweather', Georgia, serif !important;", css)
        self.assertIn("--bg-deep: #1c1610 !important;", css)
        self.assertIn("--text-bone: #e6d7c3 !important;", css)
        # Salvaguarda 1: bloque explícito @media print con !important
        self.assertIn("@media print {", css)
        self.assertIn("font-size: 22pt !important;", css.split("@media print {")[1])

    def test_04_compilar_html_inyecta_opciones_ui(self) -> None:
        """
        Verifica que compilar_html incruste el bloque de opciones UI en el <style> final.
        """
        elem = ElementoTexto(
            tipo="parrafo",
            contenido_raw="Un párrafo de prueba.",
            contenido_html="<p>Un párrafo de prueba.</p>"
        )
        opciones = {
            "fontSize": 20,
            "fontFamily": "Cinzel",
            "themeMode": "oled"
        }
        html_comp = self.generador.compilar_html(
            titulo_novela="Test",
            titulo_capitulo="Cap 1",
            elementos=[elem],
            db_personajes={},
            opciones_ui=opciones
        )
        self.assertIn("font-size: 20pt;", html_comp)
        self.assertIn("font-family: 'Cinzel', Georgia, serif !important;", html_comp)
        self.assertIn("--bg-deep: #000000 !important;", html_comp)

        # Cuando no se pasan opciones, no inyecta overrides espurios
        html_def = self.generador.compilar_html(
            titulo_novela="Test",
            titulo_capitulo="Cap 1",
            elementos=[elem],
            db_personajes={},
            opciones_ui=None
        )
        self.assertNotIn("/* OVERRIDES DINÁMICOS DE UI", html_def)

    def test_05_salvaguarda_flujo_parrafos_en_exportacion(self) -> None:
        """
        Salvaguarda 2: Verificar que el CSS base aplique break-inside: auto a <p>
        y restrinja break-inside: avoid exclusivamente a cajas especiales, y que
        _preparar_dom_exportacion oculte la barra de navegación sin alterar el flujo.
        """
        css_text = GeneradorHTML.leer_css_base_texto(self.global_db_path / "css")
        self.assertIn("page-break-inside: auto !important;", css_text)
        self.assertIn("break-inside: auto !important;", css_text)
        self.assertIn("figure.vineta-escena,", css_text)
        self.assertIn(".editor-note,", css_text)

        class DummyPage:
            def __init__(self):
                self.estilos_inyectados = []

            def add_style_tag(self, content: str):
                self.estilos_inyectados.append(content)

        page = DummyPage()
        self.generador._preparar_dom_exportacion(page)
        self.assertEqual(len(page.estilos_inyectados), 1)
        self.assertEqual(page.estilos_inyectados[0], ".nav-capitulo-bar { display: none !important; }")

    def test_06_fastapi_exportar_imagenes_sin_body_no_422(self) -> None:
        """
        Salvaguarda 3: POST /api/capitulos/{slug}/exportar-imagenes/{nombre}
        no debe fallar con HTTP 422 cuando no se envía body JSON.
        """
        from ui.server import app, app_state
        engine = app_state.engine if hasattr(app_state, "engine") else StudioEngine()
        client = TestClient(app)
        # Solicitar exportar imágenes a una novela/capítulo que no existe para verificar
        # que el framework responde 404 (capítulo no encontrado) y NUNCA 422 (Unprocessable Entity).
        response = client.post("/api/capitulos/novela_inexistente_xyz/exportar-imagenes/cap_test")
        self.assertNotEqual(response.status_code, 422)

    def test_07_zero_state_compilation_audit(self) -> None:
        """
        Auditoría Gold-Standard de compilación desde estado cero absoluto ({}).
        """
        parser = ParserTexto(
            db_personajes={},
            db_sitios_y_sistemas={},
            verbos_dialogo={"verbos_habla": {"general": ["dijo", "preguntó"]}}
        )
        texto = "—Hola mundo —dijo el caminante con serenidad."
        elementos = parser.parsear_capitulo(texto)
        self.assertTrue(len(elementos) > 0)
        html_salida = self.generador.compilar_html(
            titulo_novela="Zero Novel",
            titulo_capitulo="Cap 0",
            elementos=elementos,
            db_personajes={}
        )
        self.assertIn("<!DOCTYPE html>", html_salida)
        self.assertIn("Hola mundo", html_salida)

    def test_08_jerarquia_acotacion_sobre_marcador_ia_alucinado(self) -> None:
        """
        Verifica que una acotación explícita venza a un marcador ⟦H:Nombre⟧ alucinado,
        y que un marcador ⟦H:Nombre⟧ en una línea puramente narrativa no la transforme en diálogo.
        """
        db_p = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "emoji": "☕",
                "alias": ["Lin Jie"],
                "css_alias": "lin"
            },
            "ji_zhixiu": {
                "nombre_mostrar": "Ji Zhixiu",
                "emoji": "🩸",
                "alias": ["Ji Zhixiu"],
                "css_alias": "hunter"
            }
        }
        parser = ParserTexto(
            db_personajes=db_p,
            db_sitios_y_sistemas={},
            verbos_dialogo={"verbos_habla": {"general": ["dijo", "indagó", "preguntó"]}}
        )

        # Caso A: Marcador alucinado ⟦H:Ji Zhixiu⟧ pero acotación explícita dice "indagó Lin Jie"
        linea_dialogo = "⟦H:Ji Zhixiu⟧ —¿Estás enfrentando problemas? —indagó Lin Jie."
        elementos = parser.parsear_capitulo(linea_dialogo)
        self.assertEqual(len(elementos), 1)
        self.assertEqual(elementos[0].tipo, "dialogo")
        self.assertEqual(elementos[0].personaje_id, "lin_jie")
        self.assertIn("c-lin", elementos[0].contenido_html)
        self.assertNotIn("c-hunter", elementos[0].contenido_html)

        # Caso B: Marcador ⟦H:Lin Jie⟧ en párrafo narrativo sin raya -> jamás debe convertirse en diálogo
        linea_narrativa = "⟦H:Lin Jie⟧ El cielo estaba nublado y caía una suave llovizna."
        elementos_narr = parser.parsear_capitulo(linea_narrativa)
        self.assertEqual(len(elementos_narr), 1)
        self.assertEqual(elementos_narr[0].tipo, "parrafo")
        self.assertNotEqual(elementos_narr[0].tipo, "dialogo")
        self.assertNotIn("c-tag", elementos_narr[0].contenido_html)
        self.assertIn("El cielo estaba nublado", elementos_narr[0].contenido_html)

    def test_09_webp_sin_paginas_repetidas_al_final(self) -> None:
        """
        Verifica que exportar_paginas_a_imagenes no genere capturas repetidas al final del capítulo
        y que las páginas generadas no sean duplicadas idénticas.
        """
        import tempfile
        from PIL import Image

        elem1 = ElementoTexto(tipo="h1", contenido_raw="Capítulo 1", contenido_html="<h1>Capítulo 1</h1>")
        parrafos = [
            ElementoTexto(tipo="parrafo", contenido_raw=f"Párrafo de prueba {i}.", contenido_html=f"<p>Párrafo de prueba {i}.</p>")
            for i in range(25)
        ]
        html_comp = self.generador.compilar_html(
            titulo_novela="Test Dedup",
            titulo_capitulo="Cap 1",
            elementos=[elem1] + parrafos,
            db_personajes={}
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            html_file = tmp_path / "capitulo_1.html"
            pdf_file = tmp_path / "capitulo_1.pdf"
            html_file.write_text(html_comp, encoding="utf-8")

            # Generar PDF requerido como entrada
            self.generador.exportar_a_pdf(html_file, pdf_file)

            out_dir = tmp_path / "imagenes"
            rutas = self.generador.exportar_paginas_a_imagenes(
                ruta_pdf=pdf_file,
                dir_salida=out_dir,
                formato="WEBP"
            )

            self.assertTrue(len(rutas) >= 1)
            if len(rutas) >= 2:
                img_penultima = Image.open(rutas[-2])
                img_ultima = Image.open(rutas[-1])
                self.assertNotEqual(img_penultima.tobytes(), img_ultima.tobytes())

    def test_10_default_14pt_y_override_en_tiempo_real(self) -> None:
        """
        Verifica que la UI estandarice la fuente a 14pt (Base), que generar_css_opciones_ui
        solo aplique !important en @media print, y que editor.js inyecte live-reader-realtime-override.
        """
        # 1. Base UI en index.html (ensamblado modular)
        from ui.web_composer import ensamblar_index_html
        index_html = ensamblar_index_html(self.base_dir / "ui" / "web")
        self.assertIn('id="reader-font-size" min="14" max="28" value="14"', index_html)
        self.assertIn('id="reader-font-size-label"', index_html)
        self.assertIn('14pt (Base)', index_html)

        # 2. editor.js + editor/live_reader.js override dinámico
        editor_parts = [self.base_dir / "ui" / "web" / "js" / "editor.js"]
        editor_parts.extend(sorted((self.base_dir / "ui" / "web" / "js" / "editor").glob("*.js")))
        editor_js = "\n".join(p.read_text(encoding="utf-8") for p in editor_parts)
        self.assertIn("this.FONT_SIZE_DEFAULT = 14", editor_js)
        self.assertIn("live-reader-realtime-override", editor_js)
        self.assertIn('addEventListener("input", handleFontSlider)', editor_js)

        # 3. CSS generado
        css = self.generador.generar_css_opciones_ui({"fontSize": "14pt"})
        self.assertIn("font-size: 14pt;", css)
        self.assertIn("@media print {", css)
        self.assertIn("font-size: 14pt !important;", css.split("@media print {")[1])

    def test_11_webp_a4_pagination_sin_recortes_horizontales(self) -> None:
        """
        Verifica que exportar_paginas_a_imagenes pagine el contenido en pantalla mediante multi-columna A4
        (794x1123 px exactos), garantizando que ningún párrafo ni oración se corte por la mitad
        en los límites de página (márgenes superior e inferior limpios sin glifos cortados).
        """
        import tempfile
        from PIL import Image
        import numpy as np

        elem1 = ElementoTexto(tipo="h1", contenido_raw="Capítulo Especial", contenido_html="<h1>Capítulo Especial</h1>")
        # Generar párrafos suficientemente densos para provocar múltiples páginas
        parrafos = [
            ElementoTexto(
                tipo="parrafo",
                contenido_raw=f"Párrafo narrativo número {i} con extensión suficiente para simular flujo editorial denso.",
                contenido_html=f"<p>Párrafo narrativo número {i} con extensión suficiente para simular flujo editorial denso y comprobar que las líneas de texto no se dividan horizontalmente en los cortes de página.</p>"
            )
            for i in range(30)
        ]
        html_comp = self.generador.compilar_html(
            titulo_novela="Test Paginación A4",
            titulo_capitulo="Capítulo Especial",
            elementos=[elem1] + parrafos,
            db_personajes={}
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            html_file = tmp_path / "capitulo_especial.html"
            pdf_file = tmp_path / "capitulo_especial.pdf"
            html_file.write_text(html_comp, encoding="utf-8")

            self.generador.exportar_a_pdf(html_file, pdf_file)

            out_dir = tmp_path / "imagenes_webp"
            rutas = self.generador.exportar_paginas_a_imagenes(
                ruta_pdf=pdf_file,
                dir_salida=out_dir,
                formato="WEBP"
            )

            self.assertGreaterEqual(len(rutas), 2)

            for ruta in rutas:
                im = Image.open(ruta)
                # Todas las imágenes deben medir exactamente A4 (794 x 1123 px)
                self.assertEqual(im.size, (A4_VIEWPORT_WIDTH_PX, A4_VIEWPORT_HEIGHT_PX))

                # Verificar ausencia de texto cortado en márgenes superior (0..20) e inferior (1105..1123)
                arr = np.array(im.convert("L"))
                franja_inferior = arr[1105:1123, :]
                franja_superior = arr[0:20, :]
                self.assertLessEqual(franja_inferior.max(), 35, f"Texto cortado en margen inferior de {ruta.name}")
                self.assertLessEqual(franja_superior.max(), 35, f"Texto cortado en margen superior de {ruta.name}")

    def test_12_zip_export_and_web_animations_api(self) -> None:
        """
        Verifica:
        1. Endpoint GET /api/capitulos/{slug}/imagenes-zip/{nombre} para descarga en lote vía ZIP en memoria.
        2. Clases y @keyframes activados en estilos_base.css para Capa C y viñetas.
        3. Presencia del atributo HTML download en los enlaces de descarga por página en editor.js.
        4. Mecanismo de scrubbing de frames determinista con Web Animations API en generador_html.py.
        """
        import io
        import zipfile
        import tempfile
        from ui.server import app, app_state

        engine = app_state.engine if hasattr(app_state, "engine") else StudioEngine()
        client = TestClient(app)

        # 1. Test ZIP endpoint con directorio temporal simulado en biblioteca aislada
        test_slug = "test_novel_zip"
        test_cap = "capitulo_1"
        dir_cap = engine.biblioteca_path / test_slug / "capitulos_html" / f"{test_cap}_paginas"
        dir_cap.mkdir(parents=True, exist_ok=True)
        try:
            (dir_cap / "pagina_001.webp").write_bytes(b"RIFFdummywebp1")
            (dir_cap / "pagina_002.webp").write_bytes(b"RIFFdummywebp2")

            resp = client.get(f"/api/capitulos/{test_slug}/imagenes-zip/{test_cap}")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.headers.get("content-type"), "application/zip")
            self.assertIn("attachment; filename=", resp.headers.get("content-disposition", ""))

            # Descomprimir y validar contenido
            with zipfile.ZipFile(io.BytesIO(resp.content), "r") as zf:
                archivos_zip = zf.namelist()
                self.assertIn("pagina_001.webp", archivos_zip)
                self.assertIn("pagina_002.webp", archivos_zip)
                self.assertEqual(zf.read("pagina_001.webp"), b"RIFFdummywebp1")
        finally:
            import shutil
            test_dir = engine.biblioteca_path / test_slug
            if test_dir.exists():
                shutil.rmtree(test_dir)

        # 2. Keyframes y animaciones en CSS modular de lectura
        css_content = GeneradorHTML.leer_css_base_texto(self.base_dir / "global_db" / "css")
        self.assertIn("@keyframes pulso-sangre", css_content)
        self.assertIn("@keyframes aberracion-abismal", css_content)
        self.assertIn("@keyframes resplandor-divino", css_content)
        self.assertIn("@keyframes brillo-glaciar", css_content)
        self.assertIn("@keyframes efervescencia-veneno", css_content)
        self.assertIn("@keyframes emblema-vivo", css_content)
        self.assertIn("animation: none !important;", css_content)

        # 3. HTML download attribute (XSS-escaped) y feed en editor/webp_viewer_modal.js / index.html
        editor_parts = [self.base_dir / "ui" / "web" / "js" / "editor.js"]
        editor_parts.extend(sorted((self.base_dir / "ui" / "web" / "js" / "editor").glob("*.js")))
        editor_js = "\n".join(p.read_text(encoding="utf-8") for p in editor_parts)
        self.assertIn('download="${archEsc}"', editor_js)
        self.assertIn("visorWebpFeed", editor_js)
        self.assertIn("btnDescargarZip", editor_js)

        from ui.web_composer import ensamblar_index_html
        index_html = ensamblar_index_html(self.base_dir / "ui" / "web")
        self.assertIn('id="visor-webp-feed"', index_html)
        self.assertIn('id="btn-descargar-zip"', index_html)

        # 4. Implementación real de Web Animations API en exportador_multimedia.py y body > svg en generador_estilos_css.py
        export_py = (self.base_dir / "core" / "exportador_multimedia.py").read_text(encoding="utf-8")
        estilos_py = (self.base_dir / "core" / "generador_estilos_css.py").read_text(encoding="utf-8")
        self.assertIn("document.getAnimations({ subtree: true })", export_py)
        self.assertIn("a.currentTime = prog * ciclo", export_py)
        self.assertIn("body > svg", estilos_py)

    def test_13_webp_export_scale_factor_and_size_estimation(self) -> None:
        """
        Verifica:
        1. ExportarImagenesRequest valida escala (float) y calidad (int) con valores por defecto (1.0, 90).
        2. exportar_paginas_a_imagenes con escala=2.0 genera imágenes con resolución física (1588, 2246) px.
        3. exportar_paginas_a_imagenes con escala=1.0 genera imágenes con resolución física (794, 1123) px.
        4. Endpoints de API devuelven archivos_info, tamano_total_bytes y tamano_total_formateado.
        5. Frontend incluye export-scale-selector en index.html y soporte en editor.js.
        """
        import io
        import tempfile
        from PIL import Image
        from ui.schemas.compilacion_schema import ExportarImagenesRequest
        from ui.server import app, app_state

        # 1. Validación de esquema
        req_def = ExportarImagenesRequest()
        self.assertEqual(req_def.escala, 1.0)
        self.assertEqual(req_def.calidad, 90)

        req_custom = ExportarImagenesRequest(escala=2.0, calidad=95)
        self.assertEqual(req_custom.escala, 2.0)
        self.assertEqual(req_custom.calidad, 95)

        # 2. Comprobación de resolución física Playwright (escala=1.0 vs escala=2.0)
        elem = ElementoTexto(tipo="h1", contenido_raw="Capítulo HD", contenido_html="<h1>Capítulo HD</h1>")
        parrafo = ElementoTexto(tipo="parrafo", contenido_raw="Texto de prueba.", contenido_html="<p>Texto de prueba con nitidez Retina.</p>")
        html_comp = self.generador.compilar_html(
            titulo_novela="Test HD",
            titulo_capitulo="Cap HD",
            elementos=[elem, parrafo],
            db_personajes={}
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            html_file = tmp_path / "cap_hd.html"
            pdf_file = tmp_path / "cap_hd.pdf"
            html_file.write_text(html_comp, encoding="utf-8")
            self.generador.exportar_a_pdf(html_file, pdf_file)

            # Exportar con escala 1x
            out_1x = tmp_path / "out_1x"
            rutas_1x = self.generador.exportar_paginas_a_imagenes(
                ruta_pdf=pdf_file,
                dir_salida=out_1x,
                formato="WEBP",
                escala=1.0
            )
            self.assertTrue(len(rutas_1x) >= 1)
            with Image.open(rutas_1x[0]) as im_1x:
                self.assertEqual(im_1x.size, (794, 1123))

            # Exportar con escala 2x (HD Retina)
            out_2x = tmp_path / "out_2x"
            rutas_2x = self.generador.exportar_paginas_a_imagenes(
                ruta_pdf=pdf_file,
                dir_salida=out_2x,
                formato="WEBP",
                escala=2.0
            )
            self.assertTrue(len(rutas_2x) >= 1)
            with Image.open(rutas_2x[0]) as im_2x:
                self.assertEqual(im_2x.size, (1588, 2246))

        # 3. Metadatos de tamaño en API
        engine = app_state.engine
        client = TestClient(app)

        test_slug = "test_novel_sizes"
        test_cap = "capitulo_hd"
        dir_cap = engine.biblioteca_path / test_slug / "capitulos_html" / f"{test_cap}_paginas"
        dir_cap.mkdir(parents=True, exist_ok=True)
        try:
            (dir_cap / "pagina_001.webp").write_bytes(b"A" * 2048)  # 2 KB
            (dir_cap / "pagina_002.webp").write_bytes(b"B" * 4096)  # 4 KB

            resp = client.get(f"/api/capitulos/{test_slug}/imagenes/{test_cap}")
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertIn("archivos_info", data)
            self.assertIn("tamano_total_bytes", data)
            self.assertIn("tamano_total_formateado", data)
            self.assertEqual(data["tamano_total_bytes"], 6144)
            self.assertIn("6.0 KB", data["tamano_total_formateado"])
            self.assertEqual(len(data["archivos_info"]), 2)
            self.assertEqual(data["archivos_info"][0]["nombre"], "pagina_001.webp")
            self.assertEqual(data["archivos_info"][0]["tamano_bytes"], 2048)
            self.assertIn("2.0 KB", data["archivos_info"][0]["tamano_formateado"])
        finally:
            import shutil
            test_dir = engine.biblioteca_path / test_slug
            if test_dir.exists():
                shutil.rmtree(test_dir)

        # 4. Integración frontend
        from ui.web_composer import ensamblar_index_html
        index_html = ensamblar_index_html(self.base_dir / "ui" / "web")
        self.assertIn('id="export-scale-selector"', index_html)
        self.assertIn('2x HD Retina', index_html)
        self.assertIn('id="visor-webp-badge-info"', index_html)

        editor_parts = [self.base_dir / "ui" / "web" / "js" / "editor.js"]
        editor_parts.extend(sorted((self.base_dir / "ui" / "web" / "js" / "editor").glob("*.js")))
        editor_js = "\n".join(p.read_text(encoding="utf-8") for p in editor_parts)
        self.assertIn("this.exportScaleSelector", editor_js)
        self.assertIn("data.tamano_total_formateado", editor_js)
        self.assertIn("mapaTamanos", editor_js)


if __name__ == "__main__":
    unittest.main()
