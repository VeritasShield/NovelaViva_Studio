"""
tests/test_scraper_api.py - Suite de pruebas unitarias para Scraper API y UI Integration (<= 350 LOC).
"""

import unittest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

from ui.server import app, app_state
from tests.fixtures_helper import requiere_novela_local


class TestScraperAPI(unittest.TestCase):
    """Pruebas para los endpoints del scraper web autónomo y su integración con UI."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_01_index_contains_scraper_modal_and_assets(self) -> None:
        """Verifica que index.html sirva el modal del scraper, el botón y el módulo JS."""
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('id="modal-scraper"', response.text)
        self.assertIn('id="btn-abrir-scraper"', response.text)
        self.assertIn('<script type="module" src="/js/app.js"></script>', response.text)
        js_resp = self.client.get("/js/scraper_ui.js")
        self.assertEqual(js_resp.status_code, 200)
        self.assertIn("javascript", js_resp.headers.get("content-type", "").lower())

    def test_02_start_scraper_validation_error(self) -> None:
        """Verifica que campos vacíos o ausentes retornen error 400 o 422."""
        # Falta url
        resp = self.client.post("/api/scraper/start", json={"novela_slug": "test_novela", "url": ""})
        self.assertEqual(resp.status_code, 400)

        # Falta novela_slug
        resp2 = self.client.post("/api/scraper/start", json={"novela_slug": "", "url": "https://example.com"})
        self.assertEqual(resp2.status_code, 400)

    @requiere_novela_local("no_soy_vasallo_del_dios_demonio")
    @patch("ui.api.scraper_api._ejecutar_tarea_scraping")
    def test_03_start_single_scrape_job_lifecycle(self, mock_tarea) -> None:
        """Inicia una tarea en modo 'single', consulta estado y la cancela."""
        payload = {
            "novela_slug": "no_soy_vasallo_del_dios_demonio",
            "url": "https://example.com/chapter-1",
            "mode": "single",
            "chapter_number": 1,
            "delay": 1.0,
            "timeout": 15.0,
            "overwrite": True
        }
        resp = self.client.post("/api/scraper/start", json=payload)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "started")
        self.assertTrue(data["job_id"].startswith("scraper_"))

        job_id = data["job_id"]

        # Consultar estado
        status_resp = self.client.get(f"/api/scraper/status/{job_id}")
        self.assertEqual(status_resp.status_code, 200)
        status_data = status_resp.json()
        self.assertEqual(status_data["job_id"], job_id)
        self.assertEqual(status_data["req"]["mode"], "single")

        # Cancelar tarea
        stop_resp = self.client.post(f"/api/scraper/stop/{job_id}")
        self.assertEqual(stop_resp.status_code, 200)
        stop_data = stop_resp.json()
        self.assertEqual(stop_data["status"], "cancelled")

    def test_04_status_and_stop_not_found(self) -> None:
        """Verifica que IDs inexistentes retornen error 404."""
        resp_status = self.client.get("/api/scraper/status/job_inexistente_123")
        self.assertEqual(resp_status.status_code, 404)

        resp_stop = self.client.post("/api/scraper/stop/job_inexistente_123")
        self.assertEqual(resp_stop.status_code, 404)


if __name__ == "__main__":
    unittest.main()

