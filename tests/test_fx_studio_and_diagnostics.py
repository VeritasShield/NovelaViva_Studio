"""
Pruebas unitarias para Estudio FX, Circuit Breaker reactivo y Barra de Diagnóstico X-Ray.
Valida endpoints REST, manipulación atómica de propuestas y telemetría post-compilación.
"""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from main import StudioEngine
from ui.server import create_app, app_state
from core.ia_circuit_breaker import CircuitBreaker, CircuitState


class TestFxStudioAndDiagnostics(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp(prefix="test_nv_fx_")
        self.biblioteca = Path(self.temp_dir) / "biblioteca"
        self.biblioteca.mkdir(parents=True)
        self.global_db = Path(self.temp_dir) / "global_db"
        self.global_db.mkdir(parents=True)

        # Copiar lexico_efectos.json base
        lexico_src = Path(__file__).resolve().parent.parent / "global_db" / "lexico_efectos.json"
        if lexico_src.exists():
            shutil.copy(lexico_src, self.global_db / "lexico_efectos.json")
        else:
            with open(self.global_db / "lexico_efectos.json", "w", encoding="utf-8") as f:
                json.dump({"reglas_combinadas": []}, f)

        # Crear propuesta de prueba
        propuesta_test = [
            {
                "id_efecto": "rayo_abismal",
                "clases_aplicar": ["fx-dinamico", "fx-rayo-abismal"],
                "contexto_previo_requerido": ["tormenta", "abismo"],
                "frases_o_palabras_dialogo": ["destruye", "fulmina"],
                "muestra": "¡Un rayo abismal descendió del cielo!"
            }
        ]
        with open(self.global_db / "lexico_efectos_propuestas.json", "w", encoding="utf-8") as f:
            json.dump(propuesta_test, f, indent=2, ensure_ascii=False)

        # Guardar engine original y configurar engine de prueba
        self.old_engine = app_state.engine
        self.engine = StudioEngine()
        self.engine.biblioteca_path = self.biblioteca
        self.engine.global_db_path = self.global_db
        app_state.engine = self.engine

        self.app = create_app()
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        app_state.engine = self.old_engine
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_catalogo_fx_endpoint(self) -> None:
        """Verifica que /api/efectos/catalogo devuelva los 9 estilos dinámicos y la propuesta pendiente."""
        response = self.client.get("/api/efectos/catalogo")
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertIn("estilos_dinamicos_atomicos", data)
        self.assertGreaterEqual(len(data["estilos_dinamicos_atomicos"]), 14)
        ids_estilos = {e["id"] for e in data["estilos_dinamicos_atomicos"]}
        self.assertIn("intencion-asesina", ids_estilos)
        self.assertIn("delirio-protagonista", ids_estilos)
        self.assertIn("capas_motor", data)
        self.assertIn("reglas_combinadas", data)
        self.assertIn("propuestas_pendientes", data)
        self.assertEqual(data["conteo_pendientes"], 1)
        self.assertEqual(data["propuestas_pendientes"][0]["id_efecto"], "rayo_abismal")

    def test_02_aprobar_propuesta_fx(self) -> None:
        """Verifica que aprobar una propuesta la traslade atómicamente al léxico activo y recargue el motor."""
        response = self.client.post("/api/efectos/propuestas/rayo_abismal/aprobar")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")

        # Verificar que ya no esté en propuestas
        prop_file = self.global_db / "lexico_efectos_propuestas.json"
        with open(prop_file, "r", encoding="utf-8") as f:
            propuestas = json.load(f)
        self.assertFalse(any(p["id_efecto"] == "rayo_abismal" for p in propuestas))

        # Verificar que esté en lexico_efectos_usuario.json y la base lexico_efectos.json permanezca intacta
        usuario_file = self.global_db / "lexico_efectos_usuario.json"
        self.assertTrue(usuario_file.is_file())
        with open(usuario_file, "r", encoding="utf-8") as f:
            lexico_usr = json.load(f)
        self.assertTrue(any(r["id_efecto"] == "rayo_abismal" for r in lexico_usr["reglas_combinadas"]))

        lex_file = self.global_db / "lexico_efectos.json"
        with open(lex_file, "r", encoding="utf-8") as f:
            lexico_base = json.load(f)
        self.assertFalse(any(r.get("id_efecto") == "rayo_abismal" for r in lexico_base.get("reglas_combinadas", [])))

        catalogo_res = self.client.get("/api/efectos/catalogo")
        self.assertEqual(catalogo_res.status_code, 200)
        self.assertTrue(any(r["id_efecto"] == "rayo_abismal" for r in catalogo_res.json()["reglas_combinadas"]))
        self.assertTrue(any(r["id_efecto"] == "rayo_abismal" for r in self.engine.lexico_efectos.get("reglas_combinadas", [])))

    def test_03_descartar_propuesta_fx(self) -> None:
        """Verifica que descartar una propuesta la elimine sin integrarla al léxico activo."""
        response = self.client.delete("/api/efectos/propuestas/rayo_abismal")
        self.assertEqual(response.status_code, 200)

        prop_file = self.global_db / "lexico_efectos_propuestas.json"
        with open(prop_file, "r", encoding="utf-8") as f:
            propuestas = json.load(f)
        self.assertEqual(len(propuestas), 0)

        lex_file = self.global_db / "lexico_efectos.json"
        with open(lex_file, "r", encoding="utf-8") as f:
            lexico = json.load(f)
        self.assertFalse(any(r.get("id_efecto") == "rayo_abismal" for r in lexico.get("reglas_combinadas", [])))

    def test_04_circuit_breaker_reset_endpoint(self) -> None:
        """Verifica que /api/config/ia/reset-cb reestablezca el circuito y limpie errores."""
        cb = self.engine.gestor_ia.circuit_breaker
        cb.record_failure("Error 429 Cuota agotada")
        cb.record_failure("Error 429 Cuota agotada")
        cb.record_failure("Error 429 Cuota agotada")
        self.assertEqual(cb.state, CircuitState.OPEN)

        response = self.client.post("/api/config/ia/reset-cb")
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["cb_state"], "CLOSED")
        self.assertEqual(data["cb_failures"], 0)
        self.assertIsNone(data["ultimo_error"])
        self.assertEqual(cb.state, CircuitState.CLOSED)

    def test_05_diagnostico_motor_compilacion(self) -> None:
        """Verifica que compilar_capitulo genere el objeto diagnostico_motor con métricas estructurales."""
        slug = "novela_diag_test"
        novela_dir = self.biblioteca / slug
        novela_dir.mkdir(parents=True)
        (novela_dir / "capitulos_crudos").mkdir()
        (novela_dir / "capitulos_html").mkdir()

        # Guardar metadata básica
        with open(novela_dir / "metadata.json", "w", encoding="utf-8") as f:
            json.dump({"titulo": "Novela Diagnóstico"}, f)
        with open(novela_dir / "db_personajes.json", "w", encoding="utf-8") as f:
            json.dump({
                "lin_jie": {
                    "nombre_mostrar": "Lin Jie",
                    "icono_emoji": "☕",
                    "color_hex": "#fef08a",
                    "nombres_clave": ["lin jie"]
                }
            }, f)
        with open(novela_dir / "db_sitios_y_sistemas.json", "w", encoding="utf-8") as f:
            json.dump({}, f)

        texto_crudo = (
            "Lin Jie miró por la ventana mientras la lluvia caía.\n\n"
            "—Bienvenido a la librería —dijo Lin Jie con calma.\n\n"
            "El cliente asintió con temor. *Este lugar es misterioso*, pensó para sus adentros."
        )
        with open(novela_dir / "capitulos_crudos" / "capitulo_1.txt", "w", encoding="utf-8") as f:
            f.write(texto_crudo)

        salida_html, _, _ = self.engine.compilar_capitulo(slug, "capitulo_1")
        self.assertTrue(salida_html.exists())

        diag = getattr(self.engine, "ultimo_diagnostico_motor", None)
        self.assertIsNotNone(diag)
        self.assertEqual(diag["origen_traduccion"], "nativo_espanol")
        self.assertGreaterEqual(diag["conteo_dialogos"], 1)
        self.assertGreaterEqual(diag["conteo_pensamientos"], 1)
        self.assertTrue(any(p["id"] == "lin_jie" for p in diag["personajes_en_capitulo"]))

    def test_06_endpoint_compilar_con_diagnostico_y_forzar_re_trad(self) -> None:
        """Verifica que /api/compilar reciba forzar_re_traduccion y retorne diagnostico_motor."""
        slug = "novela_diag_test_api"
        novela_dir = self.biblioteca / slug
        novela_dir.mkdir(parents=True)
        (novela_dir / "capitulos_crudos").mkdir()
        (novela_dir / "capitulos_html").mkdir()

        with open(novela_dir / "metadata.json", "w", encoding="utf-8") as f:
            json.dump({"titulo": "Novela API Test"}, f)
        with open(novela_dir / "db_personajes.json", "w", encoding="utf-8") as f:
            json.dump({}, f)
        with open(novela_dir / "db_sitios_y_sistemas.json", "w", encoding="utf-8") as f:
            json.dump({}, f)

        texto_crudo = "—Hola mundo —dijo el narrador tranquilamente."
        with open(novela_dir / "capitulos_crudos" / "capitulo_1.txt", "w", encoding="utf-8") as f:
            f.write(texto_crudo)

        response = self.client.post("/api/compilar", json={
            "novela_slug": slug,
            "nombre_capitulo": "capitulo_1",
            "texto_crudo": texto_crudo,
            "forzar_re_traduccion": True
        })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("diagnostico_motor", data)
        diag = data["diagnostico_motor"]
        self.assertIsNotNone(diag)
        self.assertEqual(diag["origen_traduccion"], "nativo_espanol")
        self.assertGreaterEqual(diag["conteo_dialogos"], 1)


if __name__ == "__main__":
    unittest.main()
