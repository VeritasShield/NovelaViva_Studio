"""
tests/test_p1a_concurrency_and_resources.py - Pruebas herméticas Sprint P1-A (P1.1 y P1.2).
Verifica aislamiento por compilación, RMW atómico con FileLock, singletons thread-safe,
cierre de descriptores PDF/Playwright/PIL y bus WebSocket único con enrutamiento por job_id.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.compilacion_resultado import ResultadoCompilacion
from core.exportador_multimedia import exportar_paginas_a_imagenes
from core.gestor_ia import GestorIA
from core.ia_circuit_breaker import CircuitBreaker, CircuitState
from core.parser_texto import ParserTexto
from core.repositorio_global import RepositorioGlobal, repositorio_global
from core.repositorio_io import RepositorioError, leer_json_con_lock, leer_y_actualizar_json_atomico
from core.repositorio_novela import RepositorioNovela
from main import StudioEngine
from tests.fixtures_helper import crear_entorno_aislado
from ui.api.scraper_api import MAX_TAREAS_SCRAPER, _TAREAS_SCRAPER, _registrar_tarea_lru
from ui.api.telemetry import TelemetryManager
from ui.server import app, app_state


class TestP1AConcurrencyAndResources(unittest.TestCase):
    """Pruebas de aislamiento concurrente, locking atómico, recursos y bus WebSocket único."""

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

    def test_01_concurrent_compilation_isolation_and_fresh_second_pass_parser(self) -> None:
        """Compilaciones simultáneas retornan ResultadoCompilacion aislado y usan parser fresco en 2da pasada."""
        slug_a, slug_b = "sss_class_suicide_hunter", "lord_of_the_mysteries"
        res_a = self.engine.compilar_capitulo(
            slug_a, "capitulo_base_a",
            texto_crudo="# Cap 1\n\nGongja caminó bajo la lluvia.\n\n—Resiste —dijo Preta.",
            exportar_pdf=False,
        )
        self.assertIsInstance(res_a, ResultadoCompilacion)
        h_a, pdf_a, md_a = res_a
        self.assertTrue(h_a.exists())
        self.assertIsNone(pdf_a)
        self.assertIn("Gongja", md_a)

        def _compile(args: tuple[str, str, str]) -> ResultadoCompilacion:
            slug, cap, txt = args
            return self.engine.compilar_capitulo(slug, cap, texto_crudo=txt, exportar_pdf=False)

        tareas = [
            (slug_a, "capitulo_conc_1", "# Cap 2\n\nGongja miró a Preta.\n\n—Vamos —dijo Gongja."),
            (slug_b, "capitulo_conc_2", "# Cap 2\n\nKlein Moretti observó la niebla.\n\n—Silencio —murmuró Klein."),
        ] * 3
        with ThreadPoolExecutor(max_workers=4) as pool:
            resultados = list(pool.map(_compile, tareas))

        for (slug, _, _), res in zip(tareas, resultados):
            ids = {p["id"] for p in res.diagnostico_motor["personajes_en_capitulo"]}
            if slug == slug_a:
                self.assertIn("gongja", ids)
                self.assertNotIn("klein", ids)
            else:
                self.assertIn("klein", ids)
                self.assertNotIn("gongja", ids)

        # Segunda pasada en español debe instanciar ParserTexto nuevo
        instancias_parser: list[ParserTexto] = []
        orig_init = ParserTexto.__init__

        def _spy_init(self_p: ParserTexto, *args: object, **kwargs: object) -> None:
            orig_init(self_p, *args, **kwargs)
            instancias_parser.append(self_p)

        slug_esp = "novela_reparse_es"
        self.engine.crear_novela("Novela Reparse ES", "Fantasía")
        nov_d = self._tmp_bib / "novela_reparse_es"
        if not nov_d.exists():
            slug_esp = next(d.name for d in self._tmp_bib.iterdir() if "reparse" in d.name)
        with patch.object(ParserTexto, "__init__", _spy_init), patch.object(
            self.engine, "escanear_capitulo", side_effect=[([], []), ([], ["valeria"])]
        ):
            self.engine.compilar_capitulo(
                slug_esp, "capitulo_1",
                texto_crudo="# Capítulo 1\n\nValeria avanzó por la plaza.\n\n—Adelante —dijo Valeria con valor.",
                exportar_pdf=False,
            )
        self.assertGreaterEqual(len(instancias_parser), 2)
        self.assertIsNot(instancias_parser[0], instancias_parser[-1])

    def test_02_atomic_rmw_locks_and_corrupted_json_raises_error(self) -> None:
        """RMW concurrente sobre JSON con FileLock no pierde actualizaciones y JSON corrupto lanza RepositorioError."""
        target = self._tmp_bib / "stress_rmw.json"
        lock = self._tmp_bib / "stress_rmw.json.lock"

        def _inc(idx: int) -> int:
            def _mut(datos: object) -> tuple[dict[str, object], bool, int]:
                d = dict(datos) if isinstance(datos, dict) else {}
                d["count"] = int(d.get("count", 0)) + 1
                items = list(d.get("items", []))
                items.append(idx)
                d["items"] = items
                return d, True, int(d["count"])

            return leer_y_actualizar_json_atomico(target, lock, _mut, default_factory=dict)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(_inc, range(24)))

        final = leer_json_con_lock(target, lock)
        self.assertEqual(final["count"], 24)
        self.assertEqual(len(final["items"]), 24)

        corrupt = self._tmp_bib / "corrupto.json"
        corrupt.write_text("{json invalido", encoding="utf-8")
        with self.assertRaises(RepositorioError):
            leer_json_con_lock(corrupt, self._tmp_bib / "corrupto.json.lock")

        # Verificar vincular_alias_personaje atómico sin TOCTOU
        repo = RepositorioNovela(self._tmp_bib)
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda i: repo.vincular_alias_personaje("sss_class_suicide_hunter", "gongja", f"AliasConc{i}"), range(6)))
        pjs = repo.leer_personajes("sss_class_suicide_hunter")
        for i in range(6):
            self.assertIn(f"AliasConc{i}", pjs["gongja"]["alias"])

    def test_03_threadsafe_singletons_and_coroutine_error_propagation(self) -> None:
        """Verifica locks de RepositorioGlobal, CircuitBreaker y no re-ejecución de corrutina fallida."""
        self.engine.recargar_configuracion({"paths": self.engine.config.get("paths", {}), "ia": {"provider": "offline"}, "pdf": {"page_size": "A4"}})
        self.assertEqual(self.engine.generador_html.config["pdf"]["page_size"], "A4")

        def _read_global(_: int) -> bool:
            repositorio_global.inicializar(self.base_dir / "global_db", force_reload=False)
            return bool(repositorio_global.get_falsos_amigos_lexicos())

        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertTrue(all(pool.map(_read_global, range(12))))
        self.assertIs(RepositorioGlobal(), repositorio_global)

        cb = CircuitBreaker(failure_threshold=50, recovery_timeout=30.0)
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda i: cb.record_failure(f"err_{i}"), range(20)))
        self.assertEqual(cb.snapshot()["fallos"], 20)
        cb.reset()
        self.assertEqual(cb.state, CircuitState.CLOSED)

        llamadas = 0
        async def _boom() -> None:
            nonlocal llamadas
            llamadas += 1
            raise RuntimeError("Fallo interno controlado")

        g = GestorIA({"ia": {"provider": "offline"}})
        with self.assertRaises(RuntimeError):
            g._ejecutar_corutina_sync(_boom())
        self.assertEqual(llamadas, 1)

    def test_04_exportador_closes_pdf_descriptors_cleanly(self) -> None:
        """Tras exportar imágenes desde PDF en Windows, el archivo PDF debe poder eliminarse de inmediato sin WinError 32."""
        import pymupdf
        pdf_path = self._tmp_bib / "fd_close_test.pdf"
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((72, 72), "NovelaViva Studio FD Safety Test")
            doc.save(str(pdf_path))

        out_dir = self._tmp_bib / "fd_close_pages"
        rutas = exportar_paginas_a_imagenes(pdf_path, dir_salida=out_dir, formato="PNG", dpi=72)
        self.assertGreaterEqual(len(rutas), 1)
        self.assertTrue(rutas[0].exists())
        pdf_path.unlink()
        self.assertFalse(pdf_path.exists())

    def test_05_single_ws_bus_job_routing_and_frontend_hygiene(self) -> None:
        """Verifica enrutamiento WS por job_id, validación de payload, límite LRU scraper y bus único JS."""
        mgr = TelemetryManager(max_history_jobs=3)

        class _FakeWS:
            def __init__(self) -> None:
                self.sent: list[dict[str, object]] = []
            async def accept(self) -> None:
                return None
            async def send_json(self, data: dict[str, object]) -> None:
                self.sent.append(data)

        ws_a, ws_b = _FakeWS(), _FakeWS()
        asyncio.run(mgr.connect(ws_a))  # type: ignore[arg-type]
        asyncio.run(mgr.connect(ws_b))  # type: ignore[arg-type]
        mgr.subscribe(ws_a, "job_1")  # type: ignore[arg-type]
        mgr.subscribe(ws_b, "job_2")  # type: ignore[arg-type]
        asyncio.run(mgr.broadcast("job_1", {"job_id": "job_1", "etapa": "TRADUCCION"}))
        asyncio.run(mgr.broadcast("SISTEMA", {"tipo": "SISTEMA"}))
        self.assertEqual([m.get("job_id") or m.get("tipo") for m in ws_a.sent], ["job_1", "SISTEMA"])
        self.assertEqual([m.get("tipo") for m in ws_b.sent], ["SISTEMA"])

        # WebSocket endpoint ignora payload no-dict sin desconectar ni lanzar AttributeError
        with self.client.websocket_connect("/ws/telemetry") as ws:
            hello = ws.receive_json()
            self.assertEqual(hello["tipo"], "SISTEMA")
            ws.send_json(["invalido"])
            ws.send_json({"action": "ping"})
            self.assertEqual(ws.receive_json()["tipo"], "PONG")

        _TAREAS_SCRAPER.clear()
        for idx in range(60):
            _registrar_tarea_lru(f"job_{idx}", {"status": "COMPLETADO"})
        self.assertEqual(len(_TAREAS_SCRAPER), MAX_TAREAS_SCRAPER)

        scraper_js = (self.base_dir / "ui" / "web" / "js" / "scraper_ui.js").read_text(encoding="utf-8")
        self.assertNotIn("new WebSocket", scraper_js)
        self.assertIn("MAX_SCRAPER_LOGS = 200", scraper_js)

        telemetry_js = (self.base_dir / "ui" / "web" / "js" / "telemetry.js").read_text(encoding="utf-8")
        self.assertIn("beforeunload", telemetry_js)
        self.assertIn('data.etapa === "SCRAPING"', telemetry_js)

        editor_parts = [self.base_dir / "ui" / "web" / "js" / "editor.js"]
        editor_parts.extend(sorted((self.base_dir / "ui" / "web" / "js" / "editor").glob("*.js")))
        editor_js = "\n".join(p.read_text(encoding="utf-8") for p in editor_parts)
        self.assertIn('loading: "lazy"', editor_js)
        self.assertNotIn("visorWebpGaleria", editor_js)
        self.assertIn('"14pt"', editor_js)
        self.assertIn("palabras === 0 ? 0", editor_js)


if __name__ == "__main__":
    unittest.main()
