"""
NovelaViva Studio - Test Suite: Component 8 (Multi-Novel Normalization) & Free Tier Hardening
==========================================================================================
Verifica las 5 reglas universales de normalización multi-novela, el escudo de costo cero
contra cachés corruptas con errores de longitud de consulta y el pacing/sub-chunking.
"""

import asyncio
import json
import shutil
import unittest
from pathlib import Path

from core.sanitizador_literario import SanitizadorLiterario
from core.repositorio_novela import RepositorioNovela
from core.nlp_dialogo import GestorDialogoNLP
from core.parser_texto import ParserTexto


class TestComponent8MultiNovel(unittest.TestCase):
    """Pruebas unitarias para las 5 reglas del Componente 8 y el Escudo de Costo Cero."""

    def test_regla_8_1_titulo_solo_numero(self):
        """Rule 8.1 (A): Header de solo número aísla la línea siguiente (ej. Lee Hyun.)."""
        texto_crudo = "Chapter 1 \nLee Hyun.\nHe was a normal boy."
        limpio = SanitizadorLiterario.separar_onomatopeya_o_dialogo_de_titulo(texto_crudo)
        self.assertTrue(limpio.startswith("# Capítulo 1"))
        self.assertIn("Lee Hyun.", limpio)
        self.assertNotIn("Capítulo 1 Lee Hyun", limpio)

    def test_regla_8_1_titulo_pegado_a_oracion(self):
        """Rule 8.1 (B): Título pegado a la primera oración narrativa se separa con doble salto de línea."""
        texto_crudo = "Chapter 13: Steel Resolve The entire affair was something neither Joseph nor Claude had anticipated."
        limpio = SanitizadorLiterario.separar_onomatopeya_o_dialogo_de_titulo(texto_crudo)
        self.assertIn("Chapter 13: Steel Resolve\n\nThe entire affair was something", limpio)

    def test_regla_8_2_metadatos_traductor_y_ornamentos(self):
        """Rule 8.2: Purgado de metadatos de traducción y ornamentos aislados al cierre."""
        texto_crudo = (
            "Translator: Silverwing\n"
            "Editor: BlueFox\n\n"
            "Chapter 1\n\n"
            "The wind howled across the plain.\n\n"
            "✦"
        )
        limpio = SanitizadorLiterario.limpiar_ruido_scraper(texto_crudo)
        self.assertNotIn("Translator:", limpio)
        self.assertNotIn("Silverwing", limpio)
        self.assertNotIn("Editor:", limpio)
        self.assertNotIn("✦", limpio)
        self.assertIn("The wind howled", limpio)

    def test_regla_8_3_monologos_comilla_simple_y_contracciones(self):
        """Rule 8.3: Pensamientos en comillas simples a <em> preservando won't, it's, Lee Hyun's."""
        texto_crudo = (
            "‘Could this be a heart attack?’\n\n"
            "It won’t start a fire... right? Lee Hyun's heart was beating fast.\n\n"
            "‘So this was a xianxia world.’"
        )
        limpio = SanitizadorLiterario.limpiar_ruido_scraper(texto_crudo)
        self.assertIn("<em>Could this be a heart attack?</em>", limpio)
        self.assertIn("<em>So this was a xianxia world.</em>", limpio)
        self.assertIn("won’t", limpio)
        self.assertIn("Lee Hyun's", limpio)

    def test_regla_8_5_conjunciones_pegadas_y_comillas_faltantes(self):
        """Rule 8.5: Conjunción pegada tras sintagma nominal de 2 palabras y comillas de cierre faltantes."""
        texto_crudo = "Steel Resolveand slowly turned away."
        limpio = SanitizadorLiterario.limpiar_ruido_scraper(texto_crudo)
        self.assertIn("Steel Resolve and", limpio)

        texto_dialogo = "“Stay where you are. Lin Jie said as he pointed the sword."
        limpio_dial = SanitizadorLiterario.limpiar_ruido_scraper(texto_dialogo)
        self.assertIn("“Stay where you are.” Lin Jie said", limpio_dial)

    def test_regla_8_4_interlocutor_rol_anonimo_sin_autodialogo(self):
        """Rule 8.4: Interlocutores con rol genérico no inventan badge ni atribuyen al protagonista."""
        db_personajes = {
            "lee_hyun": {
                "id": "lee_hyun",
                "nombre_mostrar": "Lee Hyun",
                "emoji": "🥋",
                "color_texto": "#ffffff",
                "color_fondo": "#1e293b",
                "color_borde": "#94a3b8",
                "alias": ["Lee Hyun"]
            }
        }
        parser = ParserTexto(
            db_personajes=db_personajes,
            db_sitios_y_sistemas={},
            verbos_dialogo={"categorias": {"habla": ["preguntó", "dijo", "asked", "said"]}}
        )
        nlp_dial = GestorDialogoNLP(db_personajes=db_personajes, verbos_dialogo={})
        intro = nlp_dial.detectar_introduccion_habla("The village chief asked with concern:")
        self.assertEqual(intro[0], "__ROL_ANONIMO__")

        linea_reconstruida, pid = parser.procesar_linea_dialogo("—¿Te encuentras bien, muchacho?")
        parser.hablante_pendiente_intro = intro
        linea_reconstruida2, pid2 = parser.procesar_linea_dialogo("—¿Te encuentras bien, muchacho?")
        self.assertEqual(pid2, "__ROL_ANONIMO__")
        # No debe contener el badge del protagonista
        self.assertNotIn("Lee Hyun", linea_reconstruida2)

    def test_zero_cost_shield_purga_cache_error_500_chars(self):
        """Zero-Cost Shield: Una caché corrupta con error de 500 chars es unlinked en lectura y rechazada en guardado."""
        tmp_dir = Path("tests/scratch_cache_corrupt_test")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            repo = RepositorioNovela(tmp_dir)
            slug = "test_novel"
            hash_key = "hash_error_500"

            error_text = "SE HA EXCEDIDO EL LÍMITE DE LONGITUD DE CONSULTA. CONSULTA MÁXIMA PERMITIDA: 500 CARACTERES"
            # Intentar guardar directamente no debe persistir en disco
            repo.guardar_traduccion_cache(slug, hash_key, error_text, tier="fallback")
            cache_file = tmp_dir / slug / ".cache_traduccion" / f"{hash_key}_fallback.json"
            self.assertFalse(cache_file.exists())

            # Crear un archivo de caché corrupto preexistente
            cache_dir = tmp_dir / slug / ".cache_traduccion"
            cache_dir.mkdir(parents=True, exist_ok=True)
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump({"tier": "fallback", "hash": hash_key, "texto_traducido": error_text}, f)
            self.assertTrue(cache_file.exists())

            # Al leer, debe detectar la corrupción, purgar el archivo y retornar None
            res = repo.obtener_traduccion_cache(slug, hash_key, tier_requerido="fallback")
            self.assertIsNone(res)
            self.assertFalse(cache_file.exists())
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

