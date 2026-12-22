"""
tests/test_gemini_logging_and_epic_revelation.py - Universal Test Suite for Gemini API Pool,
Epic Revelations Dual Engine, Thought Sandwich NLP Rule, Fuzzy Fusion, and Dialogue Shield.
"""

import asyncio
import re
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock, patch

from core.ia_circuit_breaker import CircuitBreaker, CircuitBreakerOpenError, CircuitState
from core.gestor_ia import GestorIA
from core.ia_descubrimiento_offline import DescubridorOffline
from core.nlp_dialogo import GestorDialogoNLP
from core.nlp_pensamientos_y_cajas import GestorPensamientosYCajasNLP
from core.parser_texto import ParserTexto
from core.sanitizador_literario import SanitizadorLiterario
from ui.api.configuracion import _enmascarar_clave


class TestGeminiLoggingAndEpicRevelation(unittest.TestCase):
    def setUp(self) -> None:
        self.base_dir = Path(__file__).resolve().parent.parent
        self.biblioteca_path = self.base_dir / "biblioteca_novelas"
        self.css_path = self.base_dir / "global_db" / "css"

        self.db_personajes: Dict[str, Any] = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "alias": ["Lin Jie", "El Dueño"],
                "emoji": "☕",
                "css_alias": "lin_jie",
                "genero": "M"
            },
            "joseph": {
                "nombre_mostrar": "Joseph",
                "alias": ["Joseph", "Caballero Joseph"],
                "emoji": "⚔️",
                "css_alias": "joseph",
                "genero": "M"
            },
            "luna_de_plata": {
                "nombre_mostrar": "Luna de Plata",
                "alias": ["Luna de Plata"],
                "emoji": "🌙",
                "css_alias": "luna_de_plata",
                "genero": "F"
            }
        }
        self.db_sitios_y_sistemas: Dict[str, Any] = {"sitios": {}, "cajas_especiales": {}}
        self.verbos_dialogo: Dict[str, Any] = {"dicendi": ["dijo", "preguntó", "respondió", "exclamó"]}

        self.parser = ParserTexto(
            db_personajes=self.db_personajes,
            db_sitios_y_sistemas=self.db_sitios_y_sistemas,
            verbos_dialogo=self.verbos_dialogo
        )

    def test_01_api_key_extraction_and_rotation(self) -> None:
        """Verifica la extracción, sanitización y rotación resiliente del pool de claves Gemini."""
        # 1. Extracción de claves individuales y delimitadas por comas, puntos y comas o saltos de línea
        self.assertEqual(GestorIA._extraer_claves_api("AIzaSingleKey"), ["AIzaSingleKey"])
        self.assertEqual(
            GestorIA._extraer_claves_api("AIzaKey1, AIzaKey2;  AIzaKey3\nAIzaKey4\r\n"),
            ["AIzaKey1", "AIzaKey2", "AIzaKey3", "AIzaKey4"]
        )
        self.assertEqual(GestorIA._extraer_claves_api("  , ; \n  "), [])

        # 2. Rotación asíncrona ante fallos HTTP 400 / 429
        gestor = GestorIA(
            config={"ia": {"provider": "gemini"}, "gemini": {"api_key": "bad_key_1, good_key_2"}},
            biblioteca_path=self.biblioteca_path
        )
        gestor.circuit_breaker.reset()

        class MockResponse:
            def __init__(self, status: int, text_data: str, json_data: dict) -> None:
                self.status = status
                self._text = text_data
                self._json = json_data

            async def text(self) -> str:
                return self._text

            async def json(self) -> dict:
                return self._json

            async def __aenter__(self) -> "MockResponse":
                return self

            async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
                pass

        class MockSessionContext:
            def __init__(self, responses: list) -> None:
                self.responses = list(responses)
                self.closed = False

            def post(self, url: str, **kwargs) -> Any:
                return self.responses.pop(0)

            async def __aenter__(self) -> "MockSessionContext":
                return self

            async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
                pass

        resp_400 = MockResponse(400, '{"error": {"message": "API_KEY_INVALID"}}', {})
        resp_200 = MockResponse(
            200,
            '{"candidates": [{"content": {"parts": [{"text": "[{\\"id\\": \\"lin_jie\\", \\"tipo\\": \\"personaje\\"}]"}]}}]}',
            {"candidates": [{"content": {"parts": [{"text": '[{"id": "lin_jie", "tipo": "personaje"}]'}]}}]}
        )

        async def _run() -> None:
            mock_session = MockSessionContext([resp_400, resp_200])
            with patch("aiohttp.ClientSession", return_value=mock_session):
                resultado = await gestor.async_consultar_gemini("Prompt de prueba")
                self.assertEqual(resultado, [{"id": "lin_jie", "tipo": "personaje"}])
                # El circuit breaker NO debe estar abierto porque la segunda clave funcionó
                self.assertEqual(gestor.circuit_breaker.state, CircuitState.CLOSED)

        asyncio.run(_run())

    def test_02_verbose_logging_and_circuit_breaker_reset(self) -> None:
        """Verifica que reset() reestablezca el breaker y el enmascaramiento múltiple en la UI."""
        cb = CircuitBreaker(failure_threshold=2)
        cb.record_failure()
        cb.record_failure()
        self.assertEqual(cb.state, CircuitState.OPEN)
        self.assertFalse(cb.can_execute())

        cb.reset()
        self.assertEqual(cb.state, CircuitState.CLOSED)
        self.assertEqual(cb.failure_count, 0)
        self.assertTrue(cb.can_execute())

        # Enmascaramiento de claves en la UI
        self.assertEqual(_enmascarar_clave("AIzaSy1234567890"), "AIzaSy...7890")
        self.assertEqual(
            _enmascarar_clave("AIzaSy1234567890, AIzaSy9876543210"),
            "AIzaSy...7890 (+1 más)"
        )
        self.assertEqual(
            _enmascarar_clave("AIzaSy1234567890, AIzaSy9876543210, AIzaSy5555555555"),
            "AIzaSy...7890 (+2 más)"
        )

    def test_03_epic_revelation_dual_engine(self) -> None:
        """Verifica el renderizado de bloques épicos (.fx-revelacion, .fx-sangre) vía IA y vía determinista."""
        # 1. Vía marcador IA
        texto_ia = '⟦E:Revelacion⟧«Cuando suene la última trompeta, me presentaré ante el juez soberano.»⟦/E⟧'
        elementos_ia = self.parser.parsear_capitulo(texto_ia)
        self.assertEqual(len(elementos_ia), 1)
        self.assertIn('class="fx-impacto fx-impacto-bloque escala-grito"', elementos_ia[0].contenido_html)
        self.assertNotIn('style="margin:', elementos_ia[0].contenido_html)
        self.assertIn('class="fx-revelacion"', elementos_ia[0].contenido_html)
        self.assertIn('«Cuando suene la última trompeta', elementos_ia[0].contenido_html)

        # 2. Vía determinista (sin IA): Declamación y recitación solemne
        texto_det = (
            "Tomó el libro en la mano y proclamó en voz alta:\n\n"
            "—«Cuando suene la última trompeta, me presentaré ante el juez soberano con este libro en la mano, "
            "y proclamaré en voz alta: así he actuado; estos fueron mis pensamientos; así fui yo.»"
        )
        elementos_det = self.parser.parsear_capitulo(texto_det)
        self.assertTrue(any('class="fx-impacto' in e.contenido_html and 'escala-grito' in e.contenido_html for e in elementos_det))
        self.assertTrue(any('class="fx-revelacion"' in e.contenido_html for e in elementos_det))

        # 3. Vía determinista: Mensaje grabado en sangre
        texto_sangre = (
            "Había un mensaje grabado con sangre en la pared:\n\n"
            "—¡NO MIRES ATRÁS!"
        )
        elementos_sangre = self.parser.parsear_capitulo(texto_sangre)
        self.assertTrue(any('class="fx-sangre"' in e.contenido_html for e in elementos_sangre))

    def test_04_thought_sandwich_and_present_shift(self) -> None:
        """Verifica la regla del Sandwich de pensamiento y la detección de cambios epistémicos a presente."""
        nlp = GestorPensamientosYCajasNLP(db_sitios_y_sistemas={})

        # 1. Patrones individuales
        self.assertIn("<em>", nlp.procesar_pensamientos("Quiero decir, ¿cómo era posible?"))
        self.assertIn("<em>", nlp.procesar_pensamientos("Es imposible que esto sea una simple coincidencia."))
        self.assertIn("<em>", nlp.procesar_pensamientos("Debe de haber un error en alguna parte."))

        # 2. Regla del Sandwich: pensamientos interconectados sin acción externa del narrador
        parrafo_sandwich = (
            "Quiero decir, ¿cómo era posible? "
            "El precio fijado era exorbitante para un estudiante sin recursos. "
            "Debe de haber una explicación oculta."
        )
        res_sandwich = nlp.procesar_pensamientos(parrafo_sandwich)
        # Debe estar todo agrupado en un solo bloque <em> continuo
        self.assertEqual(res_sandwich.count("<em>"), 1)
        self.assertEqual(res_sandwich.count("</em>"), 1)
        self.assertTrue(res_sandwich.startswith("<em>Quiero decir"))
        self.assertTrue(res_sandwich.endswith("explicación oculta.</em>"))

        # 3. Anti-regresión: si hay acción física del narrador en 3ra persona, NO tragar la acción
        parrafo_con_accion = (
            "Quiero decir, ¿cómo era posible? "
            "Lin Jie sacó su libreta y la abrió con calma. "
            "Debe de haber una explicación oculta."
        )
        res_accion = nlp.procesar_pensamientos(parrafo_con_accion)
        self.assertIn("Lin Jie sacó su libreta y la abrió con calma.", res_accion)
        self.assertNotIn("<em>Lin Jie sacó", res_accion)

    def test_05_fuzzy_fusion_and_self_presentation(self) -> None:
        """Verifica la distancia Levenshtein, fusión difusa de alias y regla de autopresentación."""
        # 1. Pure Levenshtein
        self.assertEqual(DescubridorOffline._distancia_edicion_levenshtein("Joseph", "Josepf"), 1)
        self.assertEqual(DescubridorOffline._distancia_edicion_levenshtein("Joseph", "Josep"), 1)
        self.assertEqual(DescubridorOffline._distancia_edicion_levenshtein("Lin", "Liu"), 1)

        # 2. Fusión difusa universal
        nlp_dialogo = GestorDialogoNLP(self.db_personajes, self.verbos_dialogo)
        # Nombres cortos (< 5 letras de una palabra) NUNCA se fusionan
        self.assertIsNone(nlp_dialogo.resolver_identidad_difusa_universal("Liu", self.db_personajes))
        # Nombres de longitud >= 5 con distancia <= 1 se fusionan
        self.assertEqual(nlp_dialogo.resolver_identidad_difusa_universal("Josepf", self.db_personajes), "joseph")
        # Nombres compuestos con distancia 1 en un token
        self.assertEqual(nlp_dialogo.resolver_identidad_difusa_universal("Luna de Platas", self.db_personajes), "luna_de_plata")

        # 3. Autopresentación ("Yo soy [Nombre]") vence y neutraliza el veto vocativo
        linea_autopres = "—Yo soy Lin Jie."
        reconstruida, pid = self.parser.procesar_linea_dialogo(linea_autopres)
        self.assertEqual(pid, "lin_jie")
        self.assertIn("c-lin_jie", reconstruida)

    def test_06_css_definitions_and_dialogue_shield(self) -> None:
        """Verifica la presencia de estilos épicos y el escudo contra regresión en líneas de diálogo."""
        from core.generador_html import GeneradorHTML
        self.assertTrue(self.css_path.exists())
        css_content = GeneradorHTML.leer_css_base_texto(self.css_path)

        self.assertIn(".fx-impacto", css_content)
        self.assertIn(".escala-grito", css_content)
        self.assertIn(".fx-revelacion", css_content)
        self.assertIn(".fx-locura", css_content)
        self.assertIn("@keyframes onda-expansiva", css_content)

        # Escudo de diálogo: asegura que .escala-grito dentro de p.linea-dialogo se mantenga inline-block y sin margen vertical
        shield_regex = re.compile(
            r'p\.linea-dialogo\s+\.escala-grito[^{]*\{\s*display:\s*inline-block;\s*max-width:\s*100%;\s*margin:\s*0\s*!important;',
            re.MULTILINE
        )
        self.assertTrue(bool(shield_regex.search(css_content)), "El escudo de regresión para diálogos debe estar en estilos_base.css")


if __name__ == "__main__":
    unittest.main()
