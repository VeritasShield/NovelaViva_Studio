"""
Unit and integration tests for application-wide logging and the entity proposal review pipeline.
"""

import json
from pathlib import Path
import tempfile
import unittest
from fastapi.testclient import TestClient

from core.logger_config import setup_logging, get_logger
from core.parser_texto import ParserTexto
from core.repositorio_novela import RepositorioNovela
from main import StudioEngine
from ui.server import app


class TestLoggingAndEntityProposals(unittest.TestCase):
    """Verifies centralized logging rotation, cache preservation, and entity proposal lifecycle."""

    def test_setup_logging_creates_file_and_writes(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            log_dir = Path(tmp_dir) / "logs"
            logger = setup_logging(log_dir=log_dir, log_filename="test_run.log", console_output=False, force=True)
            logger.info("Test log line for verification")

            log_file = log_dir / "test_run.log"
            self.assertTrue(log_file.exists())
            content = log_file.read_text(encoding="utf-8")
            self.assertIn("Test log line for verification", content)

            # Close and remove file handlers to release file lock on Windows
            for h in list(logger.handlers):
                h.close()
                logger.removeHandler(h)

    def test_cache_consolidation_preserves_entidades_json(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = RepositorioNovela(Path(tmp_dir))
            slug = "test_novel_cache"
            cache_dir = Path(tmp_dir) / slug / ".cache_traduccion"
            cache_dir.mkdir(parents=True, exist_ok=True)

            # Create an entities cache file
            hash_key = "abc123456789def"
            ent_file = cache_dir / f"{hash_key}_entidades.json"
            ent_file.write_text(json.dumps([{"id": "lin_jie", "nombre_mostrar": "Lin Jie"}]), encoding="utf-8")

            # Run consolidation
            repo.consolidar_cache_traduccion(slug, hashes_validos={hash_key})

            # Must NOT be renamed to _entidades_fallback.json
            self.assertTrue(ent_file.exists())
            self.assertFalse((cache_dir / f"{hash_key}_entidades_fallback.json").exists())

            # Verify obtener_entidades_cache retrieves it
            data = repo.obtener_entidades_cache(slug, hash_key)
            self.assertIsNotNone(data)
            self.assertEqual(data[0]["id"], "lin_jie")

    def test_obtener_entidades_cache_reads_legacy_fallback(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repo = RepositorioNovela(Path(tmp_dir))
            slug = "test_legacy_novel"
            cache_dir = Path(tmp_dir) / slug / ".cache_traduccion"
            cache_dir.mkdir(parents=True, exist_ok=True)

            hash_key = "legacy987654321"
            fallback_file = cache_dir / f"{hash_key}_entidades_fallback.json"
            fallback_file.write_text(json.dumps([{"id": "qili", "nombre_mostrar": "Qili"}]), encoding="utf-8")

            # Must be retrieved successfully for backward compatibility
            data = repo.obtener_entidades_cache(slug, hash_key)
            self.assertIsNotNone(data)
            self.assertEqual(data[0]["id"], "qili")

    def test_parser_texto_extracts_and_strips_propuesta_entidad(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            b_path = Path(tmp_dir)
            slug = "novel_proposal_test"
            (b_path / slug).mkdir(parents=True, exist_ok=True)

            parser = ParserTexto(
                db_personajes={},
                db_sitios_y_sistemas={},
                verbos_dialogo={},
                slug=slug,
                biblioteca_path=b_path
            )

            raw_narrative = (
                "Lin Jie miró a la extraña visitante que acababa de cruzar el umbral.\n"
                "—Bienvenida —saludó amablemente.\n"
                "⟦PROPUESTA_ENTIDAD: {\"id\": \"elena_frost\", \"tipo\": \"personaje\", \"nombre_mostrar\": \"Elena Frost\", \"genero\": \"F\", \"emoji\": \"❄️\", \"personalidad\": \"Cazadora de hielo\"}⟧"
            )

            elementos = parser.parsear_capitulo(raw_narrative)
            html_output = "\n".join(e.contenido_raw for e in elementos)

            # 1. Proposal tag must be completely stripped from the final narrative
            self.assertNotIn("PROPUESTA_ENTIDAD", html_output)
            self.assertNotIn("elena_frost", html_output)

            # 2. Proposal must be recorded in parser state and saved to disk
            self.assertEqual(len(parser.propuestas_entidades_emitidas), 1)
            self.assertEqual(parser.propuestas_entidades_emitidas[0]["id"], "elena_frost")

            prop_file = b_path / slug / "entidades_propuestas.json"
            self.assertTrue(prop_file.exists())
            saved = json.loads(prop_file.read_text(encoding="utf-8"))
            self.assertEqual(saved[0]["id"], "elena_frost")
            self.assertEqual(saved[0]["nombre_mostrar"], "Elena Frost")

    def test_api_propuestas_crud_lifecycle(self):
        from ui.server import app_state
        with tempfile.TemporaryDirectory() as tmp_dir:
            prev_engine = app_state._engine
            base_dir = Path(__file__).resolve().parent.parent
            tmp_bib = Path(tmp_dir) / "biblioteca_novelas"
            slug = "novela_diag_test_api"
            (tmp_bib / slug).mkdir(parents=True, exist_ok=True)
            (tmp_bib / slug / "metadata.json").write_text('{"titulo": "Test Propuestas"}', encoding="utf-8")
            (tmp_bib / slug / "db_personajes.json").write_text("{}", encoding="utf-8")
            (tmp_bib / slug / "db_sitios_y_sistemas.json").write_text('{"sitios": {}, "cajas_especiales": {}}', encoding="utf-8")
            engine = StudioEngine(base_dir=base_dir, biblioteca_path=tmp_bib)
            app_state.engine = engine
            try:
                client = TestClient(app)
                client.post(f"/api/entidades/propuestas/{slug}/purgar")

                repo = engine.repositorio
                proposals = [
                    {
                        "id": "personaje_misterioso",
                        "tipo": "personaje",
                        "nombre_mostrar": "Personaje Misterioso",
                        "alias": ["El Desconocido"],
                        "genero": "M",
                        "emoji": "🎭",
                        "color_texto": "#c084fc",
                        "color_fondo": "rgba(30, 58, 138, 0.45)",
                        "color_borde": "rgba(96, 165, 250, 0.4)",
                        "personalidad": "Un viajero enigmático de las sombras."
                    }
                ]
                repo.guardar_propuestas_entidades(slug, proposals)

                res_list = client.get(f"/api/entidades/propuestas/{slug}")
                self.assertEqual(res_list.status_code, 200)
                data = res_list.json()
                self.assertEqual(data["conteo_pendientes"], 1)
                self.assertEqual(data["propuestas"][0]["id"], "personaje_misterioso")

                res_app = client.post(f"/api/entidades/propuestas/{slug}/personaje_misterioso/aprobar")
                self.assertEqual(res_app.status_code, 200)

                res_after = client.get(f"/api/entidades/propuestas/{slug}")
                self.assertEqual(res_after.json()["conteo_pendientes"], 0)

                pjs = repo.leer_personajes(slug)
                self.assertIn("personaje_misterioso", pjs)
                self.assertEqual(pjs["personaje_misterioso"]["nombre_mostrar"], "Personaje Misterioso")
            finally:
                app_state.engine = prev_engine


if __name__ == "__main__":
    unittest.main()
