"""
Unit tests verifying strict mode isolation between Gemini and Offline providers:
1. Strict fail-fast: under provider='gemini', any Gemini failure raises GeminiTraduccionError
   and strictly halts compilation without silently falling back to offline translation.
2. Isolated offline: under provider='offline', translation executes directly without calling Gemini.
3. Model validation: _obtener_modelo_gemini_valido correctly preserves supported models and substitutes retired models.
"""

import unittest
from unittest.mock import patch
from pathlib import Path

from main import StudioEngine
from core.ia_circuit_breaker import GeminiTraduccionError
from core.motor_traduccion import MotorTraduccionLiteraria
from tests.fixtures_helper import requiere_novela_local


class TestGeminiModeStrict(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.studio = StudioEngine(base_dir=cls.base_dir)

    def test_01_model_resolution_and_fallback(self) -> None:
        """Verifica que _obtener_modelo_gemini_valido preserve modelos válidos y reemplace retirados."""
        gestor = self.studio.gestor_ia

        # Modelo recomendado oficial
        gestor.modelo_gemini = "gemini-flash-lite-latest"
        self.assertEqual(gestor._obtener_modelo_gemini_valido(), "gemini-flash-lite-latest")

        # Modelos flash válidos
        gestor.modelo_gemini = "gemini-2.5-flash"
        self.assertEqual(gestor._obtener_modelo_gemini_valido(), "gemini-2.5-flash")

        # Modelos inexistentes/retirados (incluyendo 3.5/3.8) deben reasignarse a gemini-flash-lite-latest
        gestor.modelo_gemini = "gemini-3.5-flash-lite"
        self.assertEqual(gestor._obtener_modelo_gemini_valido(), "gemini-flash-lite-latest")
        gestor.modelo_gemini = "gemini-3.8-flash"
        self.assertEqual(gestor._obtener_modelo_gemini_valido(), "gemini-flash-lite-latest")

        gestor.modelo_gemini = "modelo-inexistente-xyz"
        self.assertEqual(gestor._obtener_modelo_gemini_valido(), "gemini-flash-lite-latest")

        # Reset
        gestor.modelo_gemini = None

    @requiere_novela_local("hiding_tunnels_in_xianxia")
    def test_02_gemini_failure_raises_gemini_traduccion_error_without_fallback(self) -> None:
        """
        Bajo provider='gemini', un fallo de API debe levantar GeminiTraduccionError de inmediato.
        No debe invocar el traductor gratuito ni generar un archivo HTML corrompido con fallback.
        """
        slug = "hiding_tunnels_in_xianxia"
        capitulo = "capitulo_10"
        texto_prueba = "The cultivator glanced at the sword. He knew the time had come."

        # Configurar provider en 'gemini'
        prov_ant = self.studio.config.get("ia", {}).get("provider")
        self.studio.config.setdefault("ia", {})["provider"] = "gemini"
        self.studio.gestor_ia.provider = "gemini"

        try:
            # Simular que async_traducir_lote_literario levanta GeminiTraduccionError
            with patch.object(
                self.studio.gestor_ia,
                "async_traducir_lote_literario",
                side_effect=GeminiTraduccionError("HTTP 404: Model not found", detalle_api="Retirado")
            ):
                with patch.object(
                    self.studio.gestor_ia,
                    "async_traducir_lote_gratuito",
                    side_effect=AssertionError("FALLO: Se invocó el traductor gratuito a pesar de tener provider='gemini'")
                ):
                    # 1. Directamente en MotorTraduccionLiteraria
                    with self.assertRaises(GeminiTraduccionError) as ctx:
                        MotorTraduccionLiteraria.traducir_capitulo(
                            texto=texto_prueba,
                            gestor_ia=self.studio.gestor_ia,
                            slug=slug,
                            biblioteca_path=self.studio.biblioteca_path
                        )
                    self.assertIn("HTTP 404", str(ctx.exception))

                    # 2. A través del pipeline completo de StudioEngine
                    with patch.object(
                        self.studio.gestor_ia,
                        "_obtener_traduccion_cache",
                        return_value=None
                    ):
                        with self.assertRaises(GeminiTraduccionError):
                            self.studio.compilar_capitulo(
                                slug=slug,
                                nombre_capitulo=capitulo,
                                texto_crudo=texto_prueba,
                                exportar_pdf=False
                            )
        finally:
            if prov_ant is not None:
                self.studio.config["ia"]["provider"] = prov_ant
                self.studio.gestor_ia.provider = prov_ant

    @requiere_novela_local("hiding_tunnels_in_xianxia")
    def test_03_offline_mode_compilation_never_calls_gemini(self) -> None:
        """
        Bajo provider='offline', la compilación debe ejecutarse directamente usando
        el pipeline local/gratuito sin llamar a ningún método de Gemini.
        """
        slug = "hiding_tunnels_in_xianxia"
        capitulo = "capitulo_10"
        texto_prueba = "The cultivator glanced at the sword. He knew the time had come."

        prov_ant = self.studio.config.get("ia", {}).get("provider")
        self.studio.config.setdefault("ia", {})["provider"] = "offline"
        self.studio.gestor_ia.provider = "offline"

        try:
            with patch.object(
                self.studio.gestor_ia,
                "async_consultar_gemini",
                side_effect=AssertionError("FALLO: Se invocó async_consultar_gemini bajo provider='offline'")
            ):
                with patch.object(
                    self.studio.gestor_ia,
                    "async_traducir_lote_literario",
                    side_effect=AssertionError("FALLO: Se invocó async_traducir_lote_literario bajo provider='offline'")
                ):
                    with patch.object(
                        self.studio.gestor_ia,
                        "async_traducir_lote_gratuito",
                        return_value="El cultivador miró la espada. Supo que el momento había llegado."
                    ):
                        resultado = MotorTraduccionLiteraria.traducir_capitulo(
                            texto=texto_prueba,
                            gestor_ia=self.studio.gestor_ia,
                            slug=slug,
                            biblioteca_path=self.studio.biblioteca_path
                        )
                        self.assertIsInstance(resultado, str)
                        self.assertTrue(len(resultado) > 0)
                        self.assertIn("cultivador", resultado)
        finally:
            if prov_ant is not None:
                self.studio.config["ia"]["provider"] = prov_ant
                self.studio.gestor_ia.provider = prov_ant


if __name__ == "__main__":
    unittest.main()
