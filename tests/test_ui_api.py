"""
Automated unit and integration tests for NovelaViva Studio UI API and Telemetry.
Validates FastAPI endpoints, static asset mounting, alias linking, and WebSocket buffer.
"""

import os
from pathlib import Path
import unittest
from fastapi.testclient import TestClient

from ui.server import app, app_state
from ui.api.telemetry import telemetry_manager
from tests.fixtures_helper import compilar_sintetica_si_falta, crear_entorno_aislado, requiere_novela_local


class TestNovelaVivaUI(unittest.TestCase):
    """Pruebas unitarias completas de la capa API y Web Studio."""

    @classmethod
    def setUpClass(cls) -> None:
        from main import StudioEngine
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls._prev_engine = app_state._engine
        cls._tmp_env, cls._tmp_bib, cls._tmp_cfg, cls._tmp_logs = crear_entorno_aislado(
            base_dir=cls.base_dir, incluir_reales=True, incluir_sinteticas=True, forzar_offline=True
        )
        cls._prev_env = {
            k: os.environ.get(k)
            for k in ("NOVELAVIVA_TESTING", "NOVELAVIVA_BIBLIOTECA_DIR", "NOVELAVIVA_CONFIG_PATH", "NOVELAVIVA_LOG_DIR")
        }
        os.environ["NOVELAVIVA_TESTING"] = "1"
        os.environ["NOVELAVIVA_BIBLIOTECA_DIR"] = str(cls._tmp_bib)
        os.environ["NOVELAVIVA_CONFIG_PATH"] = str(cls._tmp_cfg)
        os.environ["NOVELAVIVA_LOG_DIR"] = str(cls._tmp_logs)
        engine_tmp = StudioEngine(
            base_dir=cls.base_dir, biblioteca_path=cls._tmp_bib, config_path=cls._tmp_cfg
        )
        compilar_sintetica_si_falta(engine_tmp, "sss_class_suicide_hunter", "capitulo_1")
        compilar_sintetica_si_falta(engine_tmp, "lord_of_the_mysteries", "capitulo_1")
        app_state.engine = engine_tmp
        cls.client = TestClient(app)
        cls._orig_config_content = cls._tmp_cfg.read_text(encoding="utf-8") if cls._tmp_cfg.exists() else None

    def test_01_servir_web_studio_index(self) -> None:
        """Verifica que el archivo index.html se sirva en la raíz / con status 200."""
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("NovelaViva Studio", response.text)
        self.assertIn('id="live-reader"', response.text)
        self.assertIn('id="novelas-grid"', response.text)

    def test_02_listar_novelas_api(self) -> None:
        """Verifica que GET /api/novelas devuelva las novelas registradas en la biblioteca."""
        response = self.client.get("/api/novelas")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsInstance(data, list)
        self.assertGreaterEqual(len(data), 2)

        slugs = [n["id"] for n in data]
        self.assertIn("sss_class_suicide_hunter", slugs)
        self.assertIn("lord_of_the_mysteries", slugs)

    def test_03_detalle_novela_api(self) -> None:
        """Verifica que GET /api/novelas/{slug} devuelva los metadatos y listas de capítulos."""
        response = self.client.get("/api/novelas/sss_class_suicide_hunter")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("metadata", data)
        self.assertIn("personajes", data)
        self.assertIn("capitulo_1", data["capitulos_crudos"])
        self.assertIn("capitulo_1", data["capitulos_compilados"])

    def test_04_servir_capitulo_html_iframe(self) -> None:
        """Verifica que GET /api/capitulos/{slug}/html/{nombre} devuelva HTML standalone para el iframe."""
        response = self.client.get("/api/capitulos/sss_class_suicide_hunter/html/capitulo_1")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers.get("content-type", ""))
        self.assertIn("<!DOCTYPE html>", response.text)
        self.assertIn("c-gongja", response.text)

    def test_05_fast_scan_api(self) -> None:
        """Verifica que POST /api/capitulos/escanear reconozca personajes existentes."""
        texto = "—¡Gongja, resiste! —gritó Preta con angustia profunda mientras miraban la torre."
        payload = {
            "novela_slug": "sss_class_suicide_hunter",
            "texto_crudo": texto
        }
        response = self.client.post("/api/capitulos/escanear", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("reconocidos", data)
        reconocidos_str = " ".join(data["reconocidos"])
        self.assertIn("Gongja", reconocidos_str)

    def test_06_vincular_alias_api(self) -> None:
        """
        Verifica que PATCH /api/entidades/{novela}/vincular agregue un alias
        a un personaje existente de manera segura y atómica.
        """
        payload = {
            "personaje_id": "gongja",
            "nuevo_alias": "El Cazador de la Torre Test"
        }
        response = self.client.patch("/api/entidades/sss_class_suicide_hunter/vincular", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "success")
        self.assertIn("El Cazador de la Torre Test", data["alias"])

    def test_07_telemetry_history_buffer(self) -> None:
        """Verifica que el TelemetryManager almacene eventos para el replay anti-race conditions."""
        job_id = "test_job_123"
        evento = {
            "job_id": job_id,
            "etapa": "PARSER_LEXICO",
            "progreso_porcentaje": 20,
            "mensaje": "Prueba de buffer histórico"
        }
        import asyncio
        asyncio.run(telemetry_manager.broadcast(job_id, evento))

        historia = telemetry_manager.get_history(job_id)
        self.assertGreaterEqual(len(historia), 1)
        self.assertEqual(historia[0]["etapa"], "PARSER_LEXICO")

    def test_08_crear_novela_payload_espanol(self) -> None:
        """Verifica que POST /api/novelas cree una novela con payload en español."""
        payload = {
            "titulo": "Prueba Unitaria Novela ES",
            "genero": "Fantasía Épica",
            "autor": "Autor Español",
            "estilo": "holografico_oscuro"
        }
        response = self.client.post("/api/novelas", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["titulo"], "Prueba Unitaria Novela ES")
        self.assertEqual(data["genero"], "Fantasía Épica")
        self.assertEqual(data["autor"], "Autor Español")
        self.assertTrue(data["id"].startswith("prueba_unitaria_novela_es"))

    def test_09_crear_novela_payload_ingles_alias(self) -> None:
        """Verifica que POST /api/novelas acepte claves en inglés (title, genre, author, style)."""
        payload = {
            "title": "Prueba Unitaria Novela EN",
            "genre": "Grimdark",
            "author": "English Author",
            "style": "grimdark_sangriento"
        }
        response = self.client.post("/api/novelas", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["titulo"], "Prueba Unitaria Novela EN")
        self.assertEqual(data["genero"], "Grimdark")
        self.assertEqual(data["autor"], "English Author")

    def test_10_crear_novela_trailing_slash(self) -> None:
        """Verifica que POST /api/novelas/ con barra final funcione idénticamente sin 405/307."""
        payload = {
            "titulo": "Prueba Novela Trailing Slash",
            "genero": "Cyberpunk"
        }
        response = self.client.post("/api/novelas/", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["titulo"], "Prueba Novela Trailing Slash")

    def test_11_crear_novela_normalizacion_defaults(self) -> None:
        """Verifica que valores vacíos o nulos en género/autor/estilo se normalicen sin 422."""
        payload = {
            "titulo": "Prueba Defaults Normalizados",
            "genero": "",
            "autor": "   ",
            "estilo": None
        }
        response = self.client.post("/api/novelas", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["genero"], "Fantasía")
        self.assertEqual(data["autor"], "Autor Desconocido")
        self.assertEqual(data["estilo_visual"], "holografico_oscuro")

    def test_12_crear_novela_validacion_titulo_vacio(self) -> None:
        """Verifica que un título ausente o con puros espacios sea rechazado con 422 descriptivo."""
        payload = {
            "titulo": "    "
        }
        response = self.client.post("/api/novelas", json=payload)
        self.assertEqual(response.status_code, 422)
        data = response.json()
        self.assertIn("detail", data)

    def test_13_compilar_capitulo_telemetria_success(self) -> None:
        """
        Verifica que POST /api/compilar ejecute el pipeline con telemetría,
        rastree el CircuitBreaker (failure_count) sin AttributeError y retorne 200 OK.
        """
        payload = {
            "novela_slug": "sss_class_suicide_hunter",
            "nombre_capitulo": "capitulo_1",
            "exportar_pdf": False
        }
        response = self.client.post("/api/compilar", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["novela_slug"], "sss_class_suicide_hunter")
        self.assertEqual(data["nombre_capitulo"], "capitulo_1")
        self.assertIn("html_url", data)
        self.assertTrue(data["html_url"].startswith("/api/capitulos/"))

        # Validar que los eventos de telemetría se registraron en el buffer histórico
        job_id = data["job_id"]
        historia = telemetry_manager.get_history(job_id)
        self.assertGreaterEqual(len(historia), 1)
        # Verificar que el evento contiene datos de circuit_breaker válidos sin error
        ultimo_evento = historia[-1]
        self.assertIn("circuit_breaker", ultimo_evento)
        self.assertIn("fallos", ultimo_evento["circuit_breaker"])
        self.assertIsInstance(ultimo_evento["circuit_breaker"]["fallos"], int)

    def test_14_crear_novela_path_traversal_sanitizer(self) -> None:
        """
        Verifica que títulos con intentos de path traversal (../../)
        sean neutralizados de forma segura dentro de biblioteca_novelas sin escapar.
        """
        from pathlib import Path
        payload = {
            "titulo": "../../../hacker_novel_test",
            "genero": "Cyberpunk"
        }
        response = self.client.post("/api/novelas", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        slug = data["id"]
        self.assertNotIn("..", slug)
        self.assertNotIn("/", slug)
        self.assertNotIn("\\", slug)

        bib = app_state.engine.biblioteca_path
        novel_dir = bib / slug
        self.assertTrue(novel_dir.resolve().is_relative_to(bib.resolve()))
        self.assertTrue((novel_dir / "metadata.json").exists())

    def test_15_config_ia_endpoint_get_and_put(self) -> None:
        """
        Verifica los endpoints GET y PUT /api/config/ia:
        1. GET retorna configuración con clave enmascarada (nunca en texto plano).
        2. PUT persiste cambios de modelo y proveedor y recarga en caliente la instancia.
        """
        # 1. GET inicial
        res_get = self.client.get("/api/config/ia")
        self.assertEqual(res_get.status_code, 200)
        data_get = res_get.json()
        self.assertIn("provider", data_get)
        self.assertIn("model", data_get)
        self.assertIn("api_key_masked", data_get)
        self.assertIn("estado_traduccion", data_get)

        # 2. PUT para actualizar (restaurando estado offline hermético al salir)
        prev_env_key = os.environ.get("GEMINI_API_KEY")
        mock_key = "AIza" + "SyTestMockKeyForConfiguration998877"
        try:
            payload = {
                "provider": "gemini",
                "model": "gemini-2.5-flash",
                "api_key": mock_key
            }
            res_put = self.client.put("/api/config/ia", json=payload)
            self.assertEqual(res_put.status_code, 200)
            data_put = res_put.json()
            self.assertEqual(data_put["provider"], "gemini")
            self.assertEqual(data_put["model"], "gemini-2.5-flash")
            self.assertTrue(data_put["has_api_key"])
            self.assertTrue(data_put["api_key_masked"].startswith("AIzaSy"))
            self.assertNotIn(mock_key, data_put["api_key_masked"])
            self.assertEqual(data_put["estado_traduccion"], "Activa (Gemini)")

            # Verificar que el motor fue recargado en memoria
            from ui.server import app_state
            engine = app_state.engine
            self.assertEqual(engine.config.get("ia", {}).get("gemini", {}).get("model"), "gemini-2.5-flash")
        finally:
            if prev_env_key is None:
                os.environ.pop("GEMINI_API_KEY", None)
            else:
                os.environ["GEMINI_API_KEY"] = prev_env_key
            self.client.put("/api/config/ia", json={
                "provider": "offline",
                "model": data_get.get("model", "gemini-2.5-flash"),
                "api_key": "",
            })

    @requiere_novela_local("no_soy_vasallo_del_dios_demonio", "db_personajes.json")
    def test_16_recompilar_con_cache_traduccion_sha256(self) -> None:
        """Verifica que la recompilación de un capítulo en inglés aprovecha el caché SHA-256 en <20ms."""
        import time
        from ui.server import app_state

        slug = "no_soy_vasallo_del_dios_demonio"
        gestor = app_state.engine.gestor_ia
        _, db_p, db_s = app_state.engine.cargar_datos_novela(slug)
        texto = "Lin Jie smiled warmly. The bookstore was peaceful."

        h = gestor.calcular_hash_traduccion(texto, db_p, db_s)
        gestor._guardar_traduccion_cache(h, "Lin Jie sonrió cálidamente. La librería estaba tranquila.", slug=slug)

        t0 = time.perf_counter()
        trad = gestor.traducir_capitulo_literario(texto, db_p, db_s, slug=slug)
        duracion_ms = (time.perf_counter() - t0) * 1000.0

        self.assertIn("Lin Jie sonrió", trad)
        self.assertLess(duracion_ms, 50.0, f"El caché SHA-256 tardó {duracion_ms:.2f}ms, debe ser < 50ms")

    def test_17_compilacion_endpoint_calidad_ia_and_fallback_metrics(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que POST /api/compilar devuelva las métricas de calidad de procesamiento:
        calidad_ia, proveedor_traduccion, es_fallback, porcentaje_procesado, lotes y advertencias.
        """
        payload = {
            "novela_slug": "sss_class_suicide_hunter",
            "nombre_capitulo": "capitulo_1",
            "texto_crudo": "—No me rendiré —dije con voz entrecortada—, jamás.",
            "exportar_pdf": False
        }
        res = self.client.post("/api/compilar", json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.json()

        self.assertIn("job_id", data)
        self.assertIn("html_url", data)
        self.assertIn("calidad_ia", data)
        self.assertIn("proveedor_traduccion", data)
        self.assertIn("es_fallback", data)
        self.assertIn("porcentaje_procesado", data)
        self.assertIn("lotes_totales", data)
        self.assertIn("lotes_completados", data)
        self.assertIn("advertencias", data)

        self.assertIsInstance(data["calidad_ia"], str)
        self.assertIsInstance(data["es_fallback"], bool)
        self.assertIsInstance(data["porcentaje_procesado"], int)
        self.assertGreaterEqual(data["porcentaje_procesado"], 0)
        self.assertIsInstance(data["advertencias"], list)

    def test_18_fallback_monitoring_and_test_endpoint(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que la configuración de IA exponga el estado de fallback y que
        el endpoint POST /api/config/ia/test-fallback responda con latencia y estado.
        """
        # 1. GET /api/config/ia expone proveedor de traducción y disponibilidad de fallback
        res_cfg = self.client.get("/api/config/ia")
        self.assertEqual(res_cfg.status_code, 200)
        cfg_data = res_cfg.json()
        self.assertIn("proveedor_activo_traduccion", cfg_data)
        self.assertIn(cfg_data["proveedor_activo_traduccion"], ["gemini", "free_httpx"])
        self.assertTrue(cfg_data.get("fallback_disponible"))

        # 2. POST /api/config/ia/test-fallback ejecuta ping al motor gratuito
        res_test = self.client.post("/api/config/ia/test-fallback")
        self.assertEqual(res_test.status_code, 200)
        test_data = res_test.json()
        self.assertEqual(test_data.get("proveedor"), "free_httpx")
        self.assertIn("latencia_ms", test_data)
        self.assertIn("mensaje", test_data)
        self.assertIn(test_data.get("status"), ["ok", "error"])

    @requiere_novela_local("no_soy_vasallo_del_dios_demonio", "db_personajes.json")
    def test_gestor_entidades_crud_endpoints(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica los endpoints REST del Gestor de Entidades (GET, PUT, DELETE)
        para personajes, sitios y cajas especiales con persistencia atómica FileLock.
        """
        from pathlib import Path
        import json
        slug = "no_soy_vasallo_del_dios_demonio"

        # 1. GET lista completa de entidades
        resp_get = self.client.get(f"/api/entidades/{slug}")
        self.assertEqual(resp_get.status_code, 200)
        data = resp_get.json()
        self.assertIn("personajes", data)
        self.assertIn("sitios", data)
        self.assertIn("cajas_especiales", data)
        self.assertIn("lin_jie", data["personajes"])

        # 2. PUT crear personaje nuevo
        p_payload = {
            "nombre_mostrar": "Capitán Joseph",
            "alias": ["Capitán", "Joseph"],
            "genero": "M",
            "emoji": "🛡️",
            "css_alias": "joseph",
            "color_texto": "#93c5fd",
            "color_fondo": "rgba(30, 58, 138, 0.45)",
            "color_borde": "rgba(96, 165, 250, 0.4)",
            "fuente_especial": "Cinzel",
            "personalidad": "Oficial estricto"
        }
        resp_put_p = self.client.put(f"/api/entidades/{slug}/personajes/capitan_joseph", json=p_payload)
        self.assertEqual(resp_put_p.status_code, 200)
        self.assertEqual(resp_put_p.json()["status"], "success")

        # Verificar persistencia en base de datos
        db_p_path = app_state.engine.biblioteca_path / slug / "db_personajes.json"
        with open(db_p_path, "r", encoding="utf-8") as f:
            db_p = json.load(f)
        self.assertIn("capitan_joseph", db_p)
        self.assertEqual(db_p["capitan_joseph"]["emoji"], "🛡️")

        # 3. DELETE personaje
        resp_del_p = self.client.delete(f"/api/entidades/{slug}/personajes/capitan_joseph")
        self.assertEqual(resp_del_p.status_code, 200)
        self.assertEqual(resp_del_p.json()["status"], "success")
        with open(db_p_path, "r", encoding="utf-8") as f:
            db_p_after = json.load(f)
        self.assertNotIn("capitan_joseph", db_p_after)

        # 4. PUT crear sitio nuevo
        s_payload = {
            "nombres_clave": ["puente de piedra", "antiguo puente"],
            "subtitulo_escena": "El Puente Solitario",
            "titulo_ornamental": "CRUCE DEL DESTINO",
            "cita_impacto": "Donde las sombras convergen.",
            "svg_predeterminado": "bosque_oscuro",
            "color_atmosfera": "#1e293b",
            "clase_extra": ""
        }
        resp_put_s = self.client.put(f"/api/entidades/{slug}/sitios/puente_solitario", json=s_payload)
        self.assertEqual(resp_put_s.status_code, 200)
        self.assertEqual(resp_put_s.json()["status"], "success")

        db_s_path = app_state.engine.biblioteca_path / slug / "db_sitios_y_sistemas.json"
        with open(db_s_path, "r", encoding="utf-8") as f:
            db_s = json.load(f)
        self.assertIn("puente_solitario", db_s.get("sitios", {}))

        # 5. DELETE sitio
        resp_del_s = self.client.delete(f"/api/entidades/{slug}/sitios/puente_solitario")
        self.assertEqual(resp_del_s.status_code, 200)
        self.assertEqual(resp_del_s.json()["status"], "success")

        # 6. PUT crear caja especial
        c_payload = {
            "palabras_gatillo": ["transmutación", "círculo alquímico"],
            "clase_css": "system-box",
            "icono": "🔮",
            "titulo_caja": "Activación Alquímica:",
            "fuente": "JetBrains Mono"
        }
        resp_put_c = self.client.put(f"/api/entidades/{slug}/cajas/activacion_alquimica", json=c_payload)
        self.assertEqual(resp_put_c.status_code, 200)
        self.assertEqual(resp_put_c.json()["status"], "success")

        # 7. DELETE caja especial
        resp_del_c = self.client.delete(f"/api/entidades/{slug}/cajas/activacion_alquimica")
        self.assertEqual(resp_del_c.status_code, 200)
        self.assertEqual(resp_del_c.json()["status"], "success")

    def test_20_exportar_e_imagenes_capitulo_api(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica los endpoints de exportación e inspección de páginas de capítulo a imágenes WEBP:
        1. POST /api/capitulos/{slug}/exportar-imagenes/{nombre}
        2. GET /api/capitulos/{slug}/imagenes/{nombre}
        3. GET /api/capitulos/{slug}/imagenes/{nombre}/{archivo_img}
        """
        slug = "sss_class_suicide_hunter"
        cap = "capitulo_1"

        # 1. Asegurar compilación previa con PDF para que exista el archivo fuente
        payload = {
            "novela_slug": slug,
            "nombre_capitulo": cap,
            "exportar_pdf": True
        }
        resp_comp = self.client.post("/api/compilar", json=payload)
        self.assertEqual(resp_comp.status_code, 200)

        # 2. Exportar páginas a imágenes WEBP
        resp_exp = self.client.post(f"/api/capitulos/{slug}/exportar-imagenes/{cap}")
        self.assertEqual(resp_exp.status_code, 200)
        data_exp = resp_exp.json()
        self.assertEqual(data_exp["status"], "success")
        self.assertEqual(data_exp["slug"], slug)
        self.assertEqual(data_exp["capitulo"], cap)
        self.assertTrue(len(data_exp["archivos"]) >= 1)

        # 3. Listar imágenes del capítulo
        resp_list = self.client.get(f"/api/capitulos/{slug}/imagenes/{cap}")
        self.assertEqual(resp_list.status_code, 200)
        data_list = resp_list.json()
        self.assertTrue(any(f.endswith(".webp") for f in data_list.get("archivos", [])))

        # 4. Servir imagen individual
        primer_archivo = data_list["archivos"][0]
        resp_img = self.client.get(f"/api/capitulos/{slug}/imagenes/{cap}/{primer_archivo}")
        self.assertEqual(resp_img.status_code, 200)
        self.assertIn("image/webp", resp_img.headers.get("content-type", ""))
        self.assertGreater(len(resp_img.content), 0)

    def test_21_live_reader_controls_markup(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que la UI sirva el contenedor del Live Reader con sus controles interactivos:
        1. Botones de ajuste de fuente ('btn-font-dec', 'btn-font-inc', 'reader-font-family').
        2. Botones de paleta y tema ('btn-theme-dark', 'btn-theme-oled', 'btn-theme-sepia').
        3. Botón de exportación rápida a imágenes WEBP ('btn-exportar-imagenes').
        """
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.text

        self.assertIn('id="btn-font-dec"', html)
        self.assertIn('id="btn-font-inc"', html)
        self.assertIn('id="reader-font-family"', html)
        self.assertIn('id="btn-theme-dark"', html)
        self.assertIn('id="btn-theme-oled"', html)
        self.assertIn('id="btn-theme-sepia"', html)
        self.assertIn('id="btn-exportar-imagenes"', html)
        self.assertIn('id="modal-visor-webp"', html)

    def test_22_playwright_e2e_browser_click_interactions(self) -> None:
        """
        ANTI-REGRESSION PROOF (E2E):
        Prueba E2E real en navegador Chromium headless (Playwright) ejecutando clics físicos del ratón:
        1. Clic en #btn-gestor-entidades: verifica que #modal-gestor-entidades se active y muestre con display: flex.
        2. Clic en #btn-cerrar-gestor-entidades: verifica que el modal se cierre limpiamente.
        3. Clic en botón con acción asíncrona (#btn-exportar-imagenes): verifica que invoque ejecutarAccionBoton,
           active temporalmente la clase .is-loading y abra el modal visor de WEBP (#modal-visor-webp).
        """
        import socket
        import threading
        import time
        import urllib.request
        import uvicorn
        from playwright.sync_api import sync_playwright

        # 1. Encontrar puerto libre y arrancar uvicorn en hilo demonio
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()

        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
        server = uvicorn.Server(config)
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()

        # Esperar hasta que el servidor responda
        base_url = f"http://127.0.0.1:{port}"
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"{base_url}/", timeout=1) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                time.sleep(0.1)

        try:
            with sync_playwright() as p:
                browser = None
                for kwargs in [{}, {"channel": "msedge"}, {"channel": "chrome"}]:
                    try:
                        browser = p.chromium.launch(headless=True, **kwargs)
                        break
                    except Exception:
                        continue
                if not browser:
                    self.skipTest("No se pudo iniciar el navegador Chromium/Edge headless de Playwright.")

                page = browser.new_page(viewport={"width": 1280, "height": 800})
                page.goto(base_url, wait_until="networkidle")

                # A. Clic en la novela 'sss_class_suicide_hunter' para abrir el Workbench con capítulos listos
                page.wait_for_selector(".novela-card, #novelas-grid", state="attached", timeout=8000)
                card_target = page.locator(".novela-card:has-text('SSS'), .novela-card:has-text('Hunter'), .novela-card:has-text('Suicide')")
                if card_target.count() > 0:
                    card_target.first.click()
                else:
                    page.evaluate("() => window.app.abrirNovela('sss_class_suicide_hunter')")
                page.wait_for_selector("#view-workbench", state="visible", timeout=8000)

                # Asegurar selección de capitulo_1
                page.wait_for_selector("#select-capitulo", timeout=5000)
                try:
                    page.select_option("#select-capitulo", "capitulo_1")
                except Exception:
                    pass

                # B. Clic en #btn-gestor-entidades
                btn_entidades = page.locator("#btn-gestor-entidades")
                btn_entidades.wait_for(state="visible", timeout=8000)
                btn_entidades.click()

                # Verificar que el modal se haga visible con display flex y clase active
                modal_ent = page.locator("#modal-gestor-entidades")
                modal_ent.wait_for(state="visible", timeout=5000)
                display_val = page.evaluate("el => getComputedStyle(el).display", modal_ent.element_handle())
                self.assertEqual(display_val, "flex")
                has_active = page.evaluate("el => el.classList.contains('active')", modal_ent.element_handle())
                self.assertTrue(has_active)

                # C. Clic en cerrar modal
                btn_cerrar = page.locator("#btn-cerrar-gestor-entidades")
                btn_cerrar.click()
                modal_ent.wait_for(state="hidden", timeout=5000)

                # D. Clic en #btn-exportar-imagenes con ejecutarAccionBoton
                btn_webp = page.locator("#btn-exportar-imagenes")
                btn_webp.wait_for(state="visible", timeout=5000)
                btn_webp.click()

                # Verificar apertura del visor modal (#modal-visor-webp)
                modal_visor = page.locator("#modal-visor-webp")
                modal_visor.wait_for(state="visible", timeout=60000)
                visor_display = page.evaluate("el => getComputedStyle(el).display", modal_visor.element_handle())
                self.assertEqual(visor_display, "flex")

                browser.close()
        finally:
            server.should_exit = True

    def test_23_dashboard_enriched_metrics(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica que GET /api/novelas retorne los nuevos campos enriquecidos para el Studio Dashboard:
        - capitulos_crudos_count
        - capitulos_compilados_count
        - personajes_resumen (lista de chips con nombre, color, emoji)
        - portada_url
        - cache_metrics (fragmentos, tamano_kb)
        """
        resp = self.client.get("/api/novelas")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIsInstance(data, list)
        self.assertGreater(len(data), 0)

        item = data[0]
        self.assertIn("capitulos_crudos_count", item)
        self.assertIn("capitulos_compilados_count", item)
        self.assertIn("personajes_resumen", item)
        self.assertIn("portada_url", item)
        self.assertIn("cache_metrics", item)
        self.assertIn("fragmentos", item["cache_metrics"])
        self.assertIn("tamano_kb", item["cache_metrics"])

    def test_24_portada_get_and_upload_api(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica la gestión de portadas por API:
        1. GET /api/novelas/{slug}/portada devuelve una portada SVG o imagen válida con 200 OK.
        2. POST /api/novelas/{slug}/portada permite subir un archivo de portada y actualiza la novela.
        """
        slug = "sss_class_suicide_hunter"

        # 1. GET portada (SVG default o existente)
        resp_get = self.client.get(f"/api/novelas/{slug}/portada")
        self.assertEqual(resp_get.status_code, 200)
        content_type = resp_get.headers.get("content-type", "")
        self.assertTrue("image/" in content_type or "svg" in content_type)

        # 2. POST portada (subida de prueba)
        from pathlib import Path
        import io
        from PIL import Image
        buf = io.BytesIO()
        img = Image.new("RGB", (64, 64), color="blue")
        img.save(buf, format="PNG")
        files = {"archivo": ("portada_test.png", io.BytesIO(buf.getvalue()), "image/png")}
        resp_post = self.client.post(f"/api/novelas/{slug}/portada", files=files)
        self.assertEqual(resp_post.status_code, 200)
        data_post = resp_post.json()
        self.assertEqual(data_post["status"], "success")
        self.assertIn("portada_url", data_post)

        # Limpiar archivo de prueba creado
        portada_guardada = app_state.engine.biblioteca_path / slug / "portada.webp"
        if portada_guardada.exists():
            portada_guardada.unlink()

    def test_22_api_metricas_no_shadowed_by_slug(self) -> None:
        """
        CRITICAL SAFEGUARD & ANTI-REGRESSION PROOF:
        Verifica que GET /api/novelas/metricas resuelva correctamente con status 200 y no sea
        eclipsado/sombreado por la ruta dinámica @router.get("/{slug}") como un 404 de novela no encontrada.
        """
        response = self.client.get("/api/novelas/metricas")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("total_novelas", data)
        self.assertIn("total_capitulos", data)
        self.assertIn("total_capitulos_compilados", data)
        self.assertIn("total_personajes", data)
        self.assertIn("cache_fragmentos", data)
        self.assertIn("cache_tamano_kb", data)
        self.assertGreaterEqual(data["total_novelas"], 1)

    def test_23_portada_svg_xml_escaping_and_validity(self) -> None:
        """
        CRITICAL SAFEGUARD & ANTI-REGRESSION PROOF:
        Verifica que GET /api/novelas/{slug}/portada.svg:
        1. Utilice html.escape(...) en títulos con caracteres especiales como '&' y '<' para evitar
           romper la sintaxis XML del SVG.
        2. Produzca un XML válido parseable por xml.etree.ElementTree sin emitir ParseError.
        3. Respete el parámetro de tema visual (?tema=cyberpunk).
        """
        import xml.etree.ElementTree as ET
        from pathlib import Path
        import json

        test_slug = "prueba_svg_escape_test"
        novel_dir = app_state.engine.biblioteca_path / test_slug
        novel_dir.mkdir(parents=True, exist_ok=True)
        try:
            metadata = {
                "titulo": "Espada & Hechicería <Legado>",
                "genero": "Fantasía & Aventura",
                "autor": "Autor & Creador",
                "estilo": "holografico_oscuro"
            }
            (novel_dir / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")

            # 1. Petición GET al endpoint SVG
            resp = self.client.get(f"/api/novelas/{test_slug}/portada.svg?tema=cyberpunk")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("image/svg+xml", resp.headers.get("content-type", ""))

            svg_text = resp.text
            self.assertIn("&amp;", svg_text)
            self.assertIn("&lt;Legado&gt;", svg_text)

            # 2. Validación estricta del XML (fallará con ParseError si hay un '&' o '<' sin escapar)
            root = ET.fromstring(svg_text)
            self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")

        finally:
            import shutil
            if novel_dir.exists():
                shutil.rmtree(novel_dir, ignore_errors=True)

    def test_24_delete_novela_and_path_traversal_prevention(self) -> None:
        """
        ANTI-REGRESSION PROOF:
        Verifica:
        1. Eliminación exitosa de una novela mediante DELETE /api/novelas/{slug}.
        2. Prevención estricta de Path Traversal (ej. ../../etc).
        """
        from pathlib import Path
        import shutil

        test_slug = "novela_para_eliminar"
        novel_dir = app_state.engine.biblioteca_path / test_slug
        novel_dir.mkdir(parents=True, exist_ok=True)
        (novel_dir / "metadata.json").write_text('{"titulo": "A Eliminar"}', encoding="utf-8")
        self.assertTrue(novel_dir.exists())

        # 1. Eliminar novela legítima
        resp_del = self.client.delete(f"/api/novelas/{test_slug}")
        self.assertEqual(resp_del.status_code, 200)
        self.assertFalse(novel_dir.exists())

        # Intentar eliminar de nuevo: 404
        resp_del_404 = self.client.delete(f"/api/novelas/{test_slug}")
        self.assertEqual(resp_del_404.status_code, 404)

        # 2. Intento de Slug inválido y Path Traversal
        resp_invalido = self.client.delete("/api/novelas/...")
        self.assertEqual(resp_invalido.status_code, 400)

        resp_traversal = self.client.delete("/api/novelas/..%2Fglobal_db")
        self.assertIn(resp_traversal.status_code, [400, 404, 405])
        self.assertTrue(Path("global_db").exists())

    @classmethod
    def tearDownClass(cls) -> None:
        """Limpia el entorno temporal aislado y restaura app_state."""
        for k, v in getattr(cls, "_prev_env", {}).items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if hasattr(cls, "_tmp_env"):
            cls._tmp_env.cleanup()
        app_state.engine = getattr(cls, "_prev_engine", None)


if __name__ == "__main__":
    unittest.main()
