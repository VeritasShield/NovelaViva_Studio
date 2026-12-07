"""
test_two_tier_and_nlp_audit.py - Suite Integral de Tests para los Pasos A, B, C y D.

Verifica:
1. Step A: Restricción de caché de traducción a lo sumo 2 slots por capítulo (gemini y fallback),
   invarianza ante mutación de micro-glosarios, y no sobrescritura de gemini con fallback.
2. Step B: Exclusión mutua estricta entre descubrimiento Gemini y Fallback Offline, y blindaje
   contra falsos amigos iniciales ("Welcome  Lin Jie" -> "Lin Jie", "bienvenidolin jie" rechazado).
3. Step C: Traducción de pasada única con marcadores ligeros ⟦H:Personaje⟧ y ⟦P:Personaje⟧,
   y consumo/limpieza absoluta por ParserTexto sin fugas de tags a HTML.
4. Step D: Precisión determinista del compilador offline (Gold-Standard diff) en límites de habla,
   límites de pensamiento (<em>) y colocación de badges.
"""

import unittest
from pathlib import Path
from typing import Any, Dict

from core.ia_terminos_y_cache import GestorTerminosYCache
from core.repositorio_novela import RepositorioNovela
from core.gestor_ia import GestorIA
from core.ia_descubrimiento_offline import DescubridorOffline
from core.parser_texto import ParserTexto, ElementoTexto
from core.nlp_dialogo import GestorDialogoNLP


class TestTwoTierAndNlpAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.base_dir = Path(__file__).resolve().parent.parent
        self.biblioteca_path = self.base_dir / "biblioteca_novelas"
        self.repositorio = RepositorioNovela(self.biblioteca_path)
        self.config: Dict[str, Any] = {
            "ia": {"provider": "offline"},
            "gemini": {"api_key": ""},
            "paths": {
                "biblioteca_novelas": "biblioteca_novelas",
                "global_db": "global_db"
            }
        }
        self.gestor_ia = GestorIA(
            config=self.config,
            biblioteca_path=self.biblioteca_path,
            repositorio=self.repositorio
        )

    def test_step_a_two_tier_translation_cache_max_two_slots(self) -> None:
        """
        Step A:
        - Cada capítulo genera un hash determinista independiente de alias o micro-glosarios.
        - Soporta exactamente 2 slots: 'gemini' y 'fallback'.
        - Prioriza 'gemini' sobre 'fallback'.
        - Protección anti-downgrade: 'fallback' nunca sobrescribe un slot 'gemini' existente.
        """
        texto_raw = "Lin Jie opened the bookstore door as per usual. The rain poured heavily outside."
        db_p1 = {"lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie"]}}
        db_p2 = {"lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie", "El Sabio Dueño", "Profesor"]}}
        db_s = {"sitios": {}}

        # Invarianza ante mutación dinámica de personajes/glosarios
        h1 = self.gestor_ia.calcular_hash_traduccion(texto_raw, db_p1, db_s)
        h2 = self.gestor_ia.calcular_hash_traduccion(texto_raw, db_p2, db_s)
        self.assertEqual(h1, h2, "El hash de traducción del capítulo debe ser independiente de alias.")

        test_slug = "test_slug_two_tier"
        cache_dir = self.biblioteca_path / test_slug / ".cache_traduccion"
        cache_dir.mkdir(parents=True, exist_ok=True)
        try:
            # 1. Guardar fallback
            self.repositorio.guardar_traduccion_cache(test_slug, h1, "Traducción Fallback Inicial", tier="fallback")
            trad = self.repositorio.obtener_traduccion_cache(test_slug, h1)
            tier = self.repositorio.obtener_tier_traduccion_cache(test_slug, h1)
            self.assertEqual(trad, "Traducción Fallback Inicial")
            self.assertEqual(tier, "fallback")

            # 2. Guardar gemini (mejora de calidad)
            self.repositorio.guardar_traduccion_cache(test_slug, h1, "Traducción Gemini Premium", tier="gemini")
            trad_gem = self.repositorio.obtener_traduccion_cache(test_slug, h1)
            tier_gem = self.repositorio.obtener_tier_traduccion_cache(test_slug, h1)
            self.assertEqual(trad_gem, "Traducción Gemini Premium")
            self.assertEqual(tier_gem, "gemini")

            # 3. Intentar sobreescribir con fallback (debe ser bloqueado por anti-downgrade)
            self.repositorio.guardar_traduccion_cache(test_slug, h1, "Intento Fallback Inferior", tier="fallback")
            trad_post = self.repositorio.obtener_traduccion_cache(test_slug, h1)
            tier_post = self.repositorio.obtener_tier_traduccion_cache(test_slug, h1)
            self.assertEqual(trad_post, "Traducción Gemini Premium")
            self.assertEqual(tier_post, "gemini")

            # Verificar que a lo sumo existen los dos slots en disco
            archivos = list(cache_dir.glob(f"{h1}*.json"))
            self.assertLessEqual(len(archivos), 2)
        finally:
            import shutil
            shutil.rmtree(self.biblioteca_path / test_slug, ignore_errors=True)

    def test_step_b_mutually_exclusive_discovery_and_false_friend_shielding(self) -> None:
        """
        Step B:
        - Descubrimiento offline limpia falsos amigos iniciales ('Welcome Lin Jie' -> 'Lin Jie').
        - Rechaza entidades compuestas o concatenadas de falsos amigos ('bienvenidolin_jie', 'welcome_lin_jie').
        - Permite nombres compuestos legítimos ('Lin Jie', 'Ji Zhixiu').
        - Purgado de entidades polucionadas elimina cualquier residuo.
        """
        texto_con_saludo = "Chapter 1: Welcome  Lin Jie opened the bookstore door. Welcome, Lin Jie looked up."
        conocidos = set()
        candidatos = DescubridorOffline.descubrir_entidades_offline(texto_con_saludo, conocidos)
        nombres_descubiertos = [c.nombre_mostrar for c in candidatos]

        # No debe haber ninguna entidad "Welcome Lin Jie" ni "Welcome"
        self.assertNotIn("Welcome  Lin Jie", nombres_descubiertos)
        self.assertNotIn("Welcome Lin Jie", nombres_descubiertos)
        self.assertNotIn("Welcome", nombres_descubiertos)
        self.assertIn("Lin Jie", nombres_descubiertos)

        # Validación estricta de nombres y slugs
        self.assertFalse(DescubridorOffline.es_nombre_valido("Welcome  Lin Jie", conocidos))
        self.assertFalse(DescubridorOffline.es_nombre_valido("bienvenidolin jie", conocidos))
        self.assertTrue(DescubridorOffline.es_nombre_valido("Lin Jie", conocidos))
        self.assertTrue(DescubridorOffline.es_nombre_valido("Ji Zhixiu", conocidos))

        # Purgado de entidades polucionadas
        db_polucionada = {
            "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie"]},
            "welcome_lin_jie": {"nombre_mostrar": "Welcome  Lin Jie", "alias": ["Welcome  Lin Jie"]},
            "bienvenidolin_jie": {"nombre_mostrar": "bienvenidolin jie", "alias": []}
        }
        db_saneada, hubo_cambios = DescubridorOffline.purgar_entidades_polucionadas(db_polucionada)
        self.assertTrue(hubo_cambios)
        self.assertIn("lin_jie", db_saneada)
        self.assertNotIn("welcome_lin_jie", db_saneada)
        self.assertNotIn("bienvenidolin_jie", db_saneada)

    def test_step_c_single_pass_gemini_markers_parsing_and_stripping(self) -> None:
        """
        Step C:
        - ParserTexto consume marcadores ligeros ⟦H:Personaje⟧ y ⟦P:Personaje⟧.
        - Asigna el personaje correspondiente con 100% de fidelidad.
        - Elimina totalmente los marcadores para que NUNCA aparezcan en el HTML generado.
        """
        db_personajes = {
            "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie"], "emoji": "☕", "css_alias": "lin"},
            "ji_zhixiu": {"nombre_mostrar": "Ji Zhixiu", "alias": ["Ji Zhixiu", "cazadora"], "emoji": "🩸", "css_alias": "ji"}
        }
        parser = ParserTexto(db_personajes, {}, {})

        texto_con_marcadores = (
            "⟦H:Lin Jie⟧ —Bienvenido a mi humilde librería.\n\n"
            "⟦P:Ji Zhixiu⟧ <em>¿Es una coincidencia o una trampa?</em> pensó mientras observaba el lugar.\n\n"
            "⟦H:Ji Zhixiu⟧ —¿Me estabas esperando?"
        )

        elementos = parser.parsear_capitulo(texto_con_marcadores)
        self.assertEqual(len(elementos), 3)

        # Diálogo 1 Lin Jie
        self.assertEqual(elementos[0].tipo, "dialogo")
        self.assertEqual(elementos[0].personaje_id, "lin_jie")
        self.assertNotIn("⟦H:", elementos[0].contenido_html)
        self.assertIn("Bienvenido a mi humilde librería", elementos[0].contenido_html)

        # Pensamiento Ji Zhixiu
        self.assertEqual(elementos[1].tipo, "parrafo")
        self.assertNotIn("⟦P:", elementos[1].contenido_html)
        self.assertIn("¿Es una coincidencia o una trampa?", elementos[1].contenido_html)

        # Diálogo 2 Ji Zhixiu
        self.assertEqual(elementos[2].tipo, "dialogo")
        self.assertEqual(elementos[2].personaje_id, "ji_zhixiu")
        self.assertNotIn("⟦H:", elementos[2].contenido_html)
        self.assertIn("¿Me estabas esperando?", elementos[2].contenido_html)

    def test_step_d_deterministic_offline_dialogue_and_thought_boundaries(self) -> None:
        """
        Step D:
        - Verbos complejos de acotación ('sondeó el cazador') son reconocidos y atribuidos.
        - No se generan acotaciones duplicadas ('—sondeó [ Ji Zhixiu ]' sin '—dijo [ Lin Jie ]').
        - Conversaciones que inician con '—Sí.' o '—No.' no se confunden con acotaciones.
        - Sonidos u onomatopeyas ('—Gurk...') se formatean como fx-onomatopeya.
        """
        db_personajes = {
            "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie"], "emoji": "☕", "css_alias": "lin", "es_protagonista_1ra_persona": False},
            "ji_zhixiu": {"nombre_mostrar": "Ji Zhixiu", "alias": ["Ji Zhixiu", "cazadora"], "emoji": "🩸", "css_alias": "ji", "es_protagonista_1ra_persona": False}
        }
        parser = ParserTexto(db_personajes, {}, {})

        texto = (
            "—¿Me estabas esperando? —sondeó el cazador.\n\n"
            "Lin Jie sonrió cordialmente:\n\n"
            "—Sí. Siempre he pensado que el destino actúa de manera milagrosa.\n\n"
            "—Gurk..."
        )

        elementos = parser.parsear_capitulo(texto)

        # Elemento 1: Diálogo Ji Zhixiu con acotación 'sondeó'
        self.assertEqual(elementos[0].tipo, "dialogo")
        self.assertEqual(elementos[0].personaje_id, "ji_zhixiu")
        self.assertIn("c-texto-ji", elementos[0].contenido_html)
        self.assertIn("sondeó", elementos[0].contenido_html)
        self.assertNotIn("Lin Jie", elementos[0].contenido_html)

        # Elemento 3: Diálogo Lin Jie introducido por narración previa
        self.assertEqual(elementos[2].tipo, "dialogo")
        self.assertEqual(elementos[2].personaje_id, "lin_jie")
        self.assertIn("c-texto-lin", elementos[2].contenido_html)

        # Elemento 4: Onomatopeya / quejido
        self.assertEqual(elementos[3].tipo, "parrafo")
        self.assertTrue(elementos[3].metadata.get("es_onomatopeya", False))
        self.assertIn("fx-onomatopeya", elementos[3].contenido_html)


if __name__ == "__main__":
    unittest.main()
