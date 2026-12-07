"""
tests/test_security_and_p0_regressions.py - Suite integral de seguridad P0-A, CSP/Playwright y regresiones C1-C14.
"""

import builtins
import io
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.generador_estilos_css import generar_css_personajes
from core.generador_html import GeneradorHTML
from core.gestor_ia import GestorIA
from core.parser_texto import ElementoTexto
from core.repositorio_cache_traduccion import GestorCacheTraduccion
from core.sanitizador_html_css import escapar_html, validar_color_css, validar_tema_novela
from core.sanitizador_segmentacion import desempaquetar_dialogos_multiples
from core.seguridad_rutas import MEDIA_TYPES_IMAGEN, RutaInseguraError, sanitizar_nombre_capitulo, sanitizar_slug
from main import StudioEngine, ejecutar_cli_interactivo
from scripts.scraping.url_guard import URLInseguraError, interpolar_url_capitulo, validar_url_externa
from tests.fixtures_helper import crear_entorno_aislado
from ui.api.capitulos import CHAPTER_HTML_CSP
from ui.api.novelas import _generar_portada_svg_default
from ui.server import app, app_state


class TestSecurityAndP0Regressions(unittest.TestCase):
    """Verifica todos los controles de P0-A, startup perezoso, CSP real y crashes C1-C14."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls._prev_engine = app_state._engine
        cls._tmp_env, cls._tmp_bib, cls._tmp_cfg, cls._tmp_logs = crear_entorno_aislado(
            base_dir=cls.base_dir, incluir_reales=False, incluir_sinteticas=True, forzar_offline=True
        )
        cls._prev_env = {
            k: os.environ.get(k)
            for k in ("NOVELAVIVA_TESTING", "NOVELAVIVA_BIBLIOTECA_DIR", "NOVELAVIVA_CONFIG_PATH", "NOVELAVIVA_LOG_DIR")
        }
        os.environ["NOVELAVIVA_TESTING"] = "1"
        os.environ["NOVELAVIVA_BIBLIOTECA_DIR"] = str(cls._tmp_bib)
        os.environ["NOVELAVIVA_CONFIG_PATH"] = str(cls._tmp_cfg)
        os.environ["NOVELAVIVA_LOG_DIR"] = str(cls._tmp_logs)
        cls.engine = StudioEngine(base_dir=cls.base_dir, biblioteca_path=cls._tmp_bib, config_path=cls._tmp_cfg)
        app_state.engine = cls.engine
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        app_state.engine = cls._prev_engine
        for k, v in cls._prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cls._tmp_env.cleanup()

    def test_01_lazy_server_import_zero_side_effects(self) -> None:
        """Importar ui.server con NOVELAVIVA_TESTING=1 no debe instanciar StudioEngine ni escribir en disco."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            bib_vacia = Path(tmp_dir) / "bib_inexistente"
            logs_vacios = Path(tmp_dir) / "logs_inexistentes"
            env = dict(os.environ)
            env["NOVELAVIVA_TESTING"] = "1"
            env["NOVELAVIVA_BIBLIOTECA_DIR"] = str(bib_vacia)
            env["NOVELAVIVA_LOG_DIR"] = str(logs_vacios)
            cmd = [
                sys.executable, "-B", "-c",
                "import ui.server as s; assert s.app_state._engine is None, 'StudioEngine instantiated eagerly!'",
            ]
            res = subprocess.run(cmd, cwd=str(self.base_dir), env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertFalse(bib_vacia.exists())
            self.assertFalse(logs_vacios.exists())

    def test_02_p0a_path_traversal_cors_ssrf_and_sanitization(self) -> None:
        """Verifica P0-A: path traversal HTTP 400, MIME whitelist, CORS local, SSRF y sanitización XSS/CSS."""
        r_slug = self.client.get("/api/novelas/..%2Fconfig.json")
        self.assertIn(r_slug.status_code, (400, 404))
        r_bad_cap = self.client.get("/api/capitulos/sss_class_suicide_hunter/html/..secret")
        self.assertEqual(r_bad_cap.status_code, 400)
        r_bad_img = self.client.get("/api/capitulos/sss_class_suicide_hunter/imagenes/capitulo_1/evil.svg")
        self.assertEqual(r_bad_img.status_code, 400)
        self.assertEqual(MEDIA_TYPES_IMAGEN[".png"], "image/png")

        cors_resp = self.client.options(
            "/api/novelas",
            headers={"Origin": "http://127.0.0.1:8000", "Access-Control-Request-Method": "GET"},
        )
        self.assertEqual(cors_resp.headers.get("access-control-allow-origin"), "http://127.0.0.1:8000")
        evil_cors = self.client.options(
            "/api/novelas",
            headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"},
        )
        self.assertIsNone(evil_cors.headers.get("access-control-allow-origin"))

        for bad_url in ("http://127.0.0.1:8000/", "http://169.254.169.254/latest", "http://10.0.0.1/", "file:///C:/x"):
            with self.assertRaises(URLInseguraError):
                validar_url_externa(bad_url, resolver_dns=False)
        self.assertEqual(
            interpolar_url_capitulo("https://novels.example.com/{0.__class__}/ch", 5, resolver_dns=False),
            "https://novels.example.com/{0.__class__}/ch/5",
        )

        svg = _generar_portada_svg_default("</text><script>alert(1)</script>", "Gen", "Aut")
        self.assertNotIn("<script>", svg)
        css_p = generar_css_personajes({'p1" x="1': {"color_texto": "red; } body { color:blue", "fuente": 'A"; }'}})
        self.assertNotIn("body { color:blue", css_p)

        gen = GeneradorHTML(self.base_dir / "global_db" / "estilos_base.css", {})
        elem = ElementoTexto(
            tipo="dialogo",
            contenido_raw="—Hola.",
            contenido_html='<p class="linea-dialogo"><span class="c-tag c-gongja">[ 💀 Gongja ]</span> <span class="dialogo-habla">—Hola.</span></p>',
        )
        comp = gen.compilar_html("Nov <script>", "Cap <img src=x>", [elem], {}, cap_actual="c1", cap_siguiente="c2")
        self.assertNotIn("<script>", comp)
        self.assertIn('<span class="c-tag c-gongja">[ 💀 Gongja ]</span>', comp)

    def test_03_csp_live_reader_iframe_and_playwright_export(self) -> None:
        """Verifica CHAPTER_HTML_CSP contra <iframe id='live-reader'> y exportación Playwright headless."""
        import uvicorn
        from playwright.sync_api import sync_playwright

        slug = "csp_reader_test"
        nov_dir = self._tmp_bib / slug
        (nov_dir / "capitulos_crudos").mkdir(parents=True, exist_ok=True)
        (nov_dir / "capitulos_html").mkdir(parents=True, exist_ok=True)
        (nov_dir / "metadata.json").write_text('{"titulo": "CSP Test"}', encoding="utf-8")
        (nov_dir / "db_personajes.json").write_text("{}", encoding="utf-8")
        (nov_dir / "db_sitios_y_sistemas.json").write_text('{"sitios": {}, "cajas_especiales": {}}', encoding="utf-8")

        cap1_html = (
            "<!DOCTYPE html><html><head><style>.fx-sangre{color:#e11d48;}</style></head><body>"
            "<nav class='nav-capitulo-bar'><a href='capitulo_2.html' data-nav-capitulo='capitulo_2'>Sig</a></nav>"
            "<main class='novela-container'><p id='p1'>Texto CSP</p><span class='fx-sangre'>¡Ah!</span></main>"
            "<script>window.__xss_ran = true;</script></body></html>"
        )
        cap2_html = "<!DOCTYPE html><html><body><main id='cap2-body'><p>Capítulo 2 cargado</p></main></body></html>"
        (nov_dir / "capitulos_html" / "capitulo_1.html").write_text(cap1_html, encoding="utf-8")
        (nov_dir / "capitulos_html" / "capitulo_2.html").write_text(cap2_html, encoding="utf-8")

        r_hdr = self.client.get(f"/api/capitulos/{slug}/html/capitulo_1")
        self.assertEqual(r_hdr.status_code, 200)
        self.assertEqual(r_hdr.headers.get("content-security-policy"), CHAPTER_HTML_CSP)

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        th = threading.Thread(target=server.run, daemon=True)
        th.start()
        base_url = f"http://127.0.0.1:{port}"
        for _ in range(40):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)

        try:
            with sync_playwright() as pw:
                browser = None
                for kwargs in ({}, {"channel": "msedge"}, {"channel": "chrome"}):
                    try:
                        browser = pw.chromium.launch(headless=True, **kwargs)
                        break
                    except Exception:
                        continue
                if not browser:
                    self.skipTest("Chromium headless no disponible para test CSP.")

                page = browser.new_page()
                page.goto(f"{base_url}/api/capitulos/{slug}/html/capitulo_1", wait_until="domcontentloaded")
                self.assertIsNone(page.evaluate("() => window.__xss_ran ?? null"))

                page.goto(base_url, wait_until="domcontentloaded")
                nav_res = page.evaluate(f"""async () => {{
                    const ifr = document.getElementById('live-reader');
                    await new Promise((res) => {{
                        ifr.addEventListener('load', res, {{ once: true }});
                        ifr.src = '/api/capitulos/{slug}/html/capitulo_1';
                    }});
                    const doc = ifr.contentDocument;
                    window.editorWorkbench.actualizarPreferenciaLector({{ fontSize: 22 }});
                    const hasOverrideStyle = Boolean(doc.getElementById('live-reader-realtime-override'));
                    const fSize = getComputedStyle(doc.body).fontSize;
                    let clickedCap = null;
                    doc.querySelector('[data-nav-capitulo="capitulo_2"]').addEventListener('click', (e) => {{
                        e.preventDefault();
                        clickedCap = e.currentTarget.getAttribute('data-nav-capitulo');
                    }});
                    doc.querySelector('[data-nav-capitulo="capitulo_2"]').click();
                    return {{ fSize, clickedCap, hasOverrideStyle }};
                }}""")
                self.assertTrue(nav_res["hasOverrideStyle"])
                self.assertEqual(nav_res["clickedCap"], "capitulo_2")
                self.assertGreater(float(nav_res["fSize"].replace("px", "")), 25.0)
                browser.close()

            html_comp = self.engine.generador_html.compilar_html(
                "CSP Export", "Cap 1",
                [ElementoTexto(tipo="dialogo", contenido_raw="¡Ah!", contenido_html="<p><span class='fx-sangre'>¡Ah!</span></p>")],
                {}, cap_actual="capitulo_1", cap_siguiente="capitulo_2",
            )
            exp_html = nov_dir / "capitulos_html" / "cap_export.html"
            exp_pdf = nov_dir / "capitulos_html" / "cap_export.pdf"
            exp_html.write_text(html_comp, encoding="utf-8")
            self.engine.generador_html.exportar_a_pdf(exp_html, exp_pdf)
            self.assertEqual(exp_pdf.read_bytes()[:5], b"%PDF-")
            imgs = self.engine.generador_html.exportar_paginas_a_imagenes(exp_pdf, dir_salida=nov_dir / "capitulos_html" / "cap_export_paginas")
            self.assertGreaterEqual(len(imgs), 1)
        finally:
            server.should_exit = True

    def test_04_crashes_c1_to_c7(self) -> None:
        """Verifica C1-C7: permitir_fallback, CLI dispatch, X-Ray keys, rmtree onexc, Spanglish group, Hid group, Gemini cfg."""
        # C1 & C3
        slug = "crash_c1_c3"
        nov_dir = self._tmp_bib / slug
        (nov_dir / "capitulos_crudos").mkdir(parents=True, exist_ok=True)
        (nov_dir / "capitulos_html").mkdir(parents=True, exist_ok=True)
        (nov_dir / "metadata.json").write_text('{"titulo": "Test C1 C3"}', encoding="utf-8")
        (nov_dir / "db_personajes.json").write_text(json.dumps({
            "aria": {"nombre_mostrar": "Aria", "alias": ["Aria"], "emoji": "🗡️", "color_texto": "#38bdf8", "genero": "F"}
        }), encoding="utf-8")
        (nov_dir / "db_sitios_y_sistemas.json").write_text('{"sitios": {}, "cajas_especiales": {}}', encoding="utf-8")
        vineta_raw = '<figure class="vineta-escena"><figcaption>Escena épica</figcaption></figure>\n\nAria avanzó hacia la luz.\n\n—Hola —dijo Aria.'
        out_html, _, _ = self.engine.compilar_capitulo(slug, "capitulo_1", texto_crudo=vineta_raw, exportar_pdf=False)
        self.assertTrue(out_html.exists())
        pjs_diag = self.engine.ultimo_diagnostico_motor["personajes_en_capitulo"]
        self.assertEqual(pjs_diag[0]["emoji"], "🗡️")
        self.assertEqual(pjs_diag[0]["color"], "#38bdf8")

        # C2: CLI interactive dispatches `n` cleanly without NameError
        with patch.object(self.engine, "listar_novelas", return_value=[slug]), \
             patch.object(self.engine, "escanear_capitulo", return_value=([], [type("E", (), {"id": "torre", "tipo": "sitio", "nombre_mostrar": "Torre", "emoji": "🏰", "personalidad": "Lugar"})()])), \
             patch.object(self.engine, "compilar_capitulo", return_value=(out_html, None, "")), \
             patch.object(self.engine.gestor_ia, "persistir_sitio", return_value=True) as mock_sit, \
             patch.object(builtins, "input", side_effect=["1", "0", "cap_cli", "Texto prueba", "EOF", "s"]):
            ejecutar_cli_interactivo(self.engine)
            self.assertEqual(mock_sit.call_count, 1)

        # C4: DELETE read-only file succeeds cleanly
        ro_file = nov_dir / "readonly.txt"
        ro_file.write_text("locked", encoding="utf-8")
        os.chmod(ro_file, stat.S_IREAD)
        del_res = self.client.delete(f"/api/novelas/{slug}")
        self.assertEqual(del_res.status_code, 200)
        self.assertFalse(nov_dir.exists())

        # C5: Spanglish institution healing no IndexError
        cache_mgr = GestorCacheTraduccion(self._tmp_bib)
        curado = cache_mgr._aplicar_curacion_memoria("La Corpse Secta de Devouring atacó.", False, self._tmp_bib, "hash1")
        self.assertIn("Secta Devoradora de Cadáveres", curado)

        # C6: False acotacion split with and without ⟦H:...⟧
        sin_hid = desempaquetar_dialogos_multiples("—¡Alto! —Lin Jie se calmó con lentitud.")
        self.assertEqual(sin_hid, "—¡Alto!\n\nLin Jie se calmó con lentitud.")
        con_hid = desempaquetar_dialogos_multiples("⟦H:lin_jie⟧ —¡Alto! —Lin Jie se calmó con lentitud.")
        self.assertEqual(con_hid, "⟦H:lin_jie⟧ —¡Alto!\n\nLin Jie se calmó con lentitud.")

        # C7: Nested config keys ia.gemini.model and ia.fallback_to_offline
        g = GestorIA({"ia": {"provider": "gemini", "fallback_to_offline": False, "gemini": {"model": "gemini-2.5-flash"}}})
        self.assertEqual(g.modelo_gemini, "gemini-2.5-flash")
        self.assertFalse(g.fallback_offline)

    def test_05_crashes_c8_to_c14(self) -> None:
        """Verifica C8-C14: persistir sitio, aprobar sitio canónico, JS fixes, tema JSON body, scraper delay=0, C14 error parser."""
        slug = "contracts_c8_c14"
        self.client.post("/api/novelas", json={"titulo": slug, "genero": "Fantasía"})
        # Use created slug from biblioteca
        nov_dirs = [d.name for d in self._tmp_bib.iterdir() if slug in d.name]
        real_slug = nov_dirs[0]

        # C8: POST /api/entidades/persistir tipo="sitio" -> db_sitios_y_sistemas.json
        r_c8 = self.client.post("/api/entidades/persistir", json={
            "novela_slug": real_slug, "id": "observatorio_estelar", "tipo": "sitio",
            "nombre_mostrar": "Observatorio Estelar", "alias": ["Observatorio"], "emoji": "🔭"
        })
        self.assertEqual(r_c8.status_code, 200)
        sitios_db = self.engine.repositorio.leer_sitios_y_sistemas(real_slug)
        pjs_db = self.engine.repositorio.leer_personajes(real_slug)
        self.assertIn("observatorio_estelar", sitios_db.get("sitios", {}))
        self.assertNotIn("observatorio_estelar", pjs_db)

        # C9: Aprobar propuesta sitio guarda esquema canónico completo
        self.engine.repositorio.guardar_propuestas_entidades(real_slug, [{
            "id": "abismo_azul", "tipo": "sitio", "nombre_mostrar": "Abismo Azul",
            "alias": ["Abismo Azul", "Sima"], "personalidad": "Fosa silenciosa."
        }])
        r_c9 = self.client.post(f"/api/entidades/propuestas/{real_slug}/abismo_azul/aprobar")
        self.assertEqual(r_c9.status_code, 200)
        abismo = self.engine.repositorio.leer_sitios_y_sistemas(real_slug)["sitios"]["abismo_azul"]
        for key in ("nombres_clave", "subtitulo_escena", "titulo_ornamental", "cita_impacto", "svg_predeterminado", "color_atmosfera", "clase_extra"):
            self.assertIn(key, abismo)

        # C11: POST /api/novelas/{slug}/tema accepts JSON body and persists estilo_visual
        r_c11 = self.client.post(f"/api/novelas/{real_slug}/tema", json={"tema": "victoriano_oscuro"})
        self.assertEqual(r_c11.status_code, 200)
        self.assertEqual(r_c11.json()["estilo_visual"], "victoriano_oscuro")

        # C13: Scraper API accepts delay=0.0 without HTTP 422
        with patch("ui.api.scraper_api._ejecutar_tarea_scraping"):
            r_c13 = self.client.post("/api/scraper/start", json={
                "novela_slug": real_slug, "url": "https://example.com/ch-{}", "mode": "range",
                "start_chapter": 1, "end_chapter": 2, "delay": 0.0
            })
            self.assertEqual(r_c13.status_code, 200)

        # C10, C12, C13, C14 static & Node/JS ESM verification
        em_parts = [self.base_dir / "ui" / "web" / "js" / "entity_manager.js"]
        em_parts.extend(sorted((self.base_dir / "ui" / "web" / "js" / "entities").glob("*.js")))
        em_js = "\n".join(p.read_text(encoding="utf-8") for p in em_parts)
        self.assertIn("field-color-bg", em_js)
        self.assertIn("field-color-borde", em_js)
        self.assertIn("e.currentTarget.getAttribute", em_js)
        self.assertIn("fuente_especial: fuentePrevia", em_js)

        modal_js = (self.base_dir / "ui" / "web" / "js" / "entity_modal.js").read_text(encoding="utf-8")
        confirmar_fn = modal_js[modal_js.index("async confirmarVincular()"):]
        self.assertLess(confirmar_fn.index("const card = this.cardElementParaVincular"), confirmar_fn.index("this.cerrarVincularModal()"))
        self.assertLess(confirmar_fn.index("this.cerrarVincularModal()"), confirmar_fn.index("card?.remove()"))

        from ui.web_composer import ensamblar_index_html
        idx_html = ensamblar_index_html(self.base_dir / "ui" / "web")
        self.assertIn('id="input-max-vinetas" class="input-custom" min="0" max="10"', idx_html)
        self.assertIn('id="input-max-notas" class="input-custom" min="0" max="5"', idx_html)
        self.assertIn('<option value="victoriano_arcano">', idx_html)

        dash_parts = [self.base_dir / "ui" / "web" / "js" / "dashboard.js"]
        dash_parts.extend(sorted((self.base_dir / "ui" / "web" / "js" / "dashboard").glob("*.js")))
        dash_js = "\n".join(p.read_text(encoding="utf-8") for p in dash_parts)
        self.assertIn("nov.estilo_visual || nov.estilo", dash_js)

        node_chk = subprocess.run([
            "node", "--input-type=module", "-e",
            "import { parseJsonErrorSeguro } from './ui/web/js/dom_utils.js';"
            "const msg = parseJsonErrorSeguro({detail:[{loc:['body','max_vinetas'],msg:'<=10'}]});"
            "if(msg.includes('[object Object]') || !msg.includes('max_vinetas')) process.exit(1);"
        ], cwd=str(self.base_dir), capture_output=True, text=True)
        self.assertEqual(node_chk.returncode, 0, node_chk.stderr)


if __name__ == "__main__":
    unittest.main()
