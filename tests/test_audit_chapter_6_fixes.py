"""
NovelaViva Studio - Test Suite for Chapter 6 Architectural Fixes & Universal FX (v2)
===================================================================================
Verifies:
1. Universal scraper noise cleaning (repeated/truncated headers).
2. Sub-token fuzzy identity resolution (e.g. "Wilder" -> "Frank Wilde").
3. Universal cache invalidation on untranslated English institutional titles.
4. Offline compositional translation of institutional concepts (Church of the Dome -> Iglesia de la Cúpula).
5. SSOT schemas for relics and taboo auras compiled from global_db/lexico_efectos.json.
6. Rule 1: Intra-paragraph somatic / experiencing subject veto over AI markers.
7. Rule 2: Universal Echo-Question Law and Cognitive Lookahead bounds guard.
8. Rule 3: Same-Gender Pronoun Collision Guard with safe null handling.
9. Rule 4: Dual-order thought tag matching (direct: "Nombre pensó para sí mismo", inverted: "pensó Nombre").
10. Rule 5: Speaker continuation by sole agent subject in bridge paragraph.
11. Rule 6: Formatting book titles up to 9 words in <span class="fx-titulo-obra">.
12. Rule 7: Liturgical triad grouping into <div class="fx-letania-dogma"> with loop advancement.
"""

import json
from pathlib import Path
import re
import unittest
from typing import Dict, Any

from core.ia_descubrimiento_offline import DescubridorOffline
from core.motor_efectos import MotorEfectos
from core.motor_traduccion import MotorTraduccionLiteraria
from core.nlp_dialogo import GestorDialogoNLP, TokenDialogo
from core.parser_texto import ParserTexto, ElementoTexto, PATRON_CIERRE_PENSO_DUAL, PATRON_INSTITUCION_UNIVERSAL
from core.repositorio_novela import RepositorioNovela, PATRON_INSTITUCION_INGLES_SIN_TRADUCIR
from core.sanitizador_literario import SanitizadorLiterario
from main import StudioEngine
from tests.fixtures_helper import requiere_novela_local


@requiere_novela_local("no_soy_vasallo_del_dios_demonio", "db_personajes.json")
class TestAuditChapter6Fixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.studio = StudioEngine(base_dir=cls.base_dir)
        _, cls.db_personajes, cls.db_sitios = cls.studio.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")

        # Asegurar personajes de prueba para Lin Jie y Frank Wilde
        cls.db_personajes.setdefault("lin_jie", {
            "nombre_mostrar": "Lin Jie",
            "emoji": "☕",
            "css_alias": "lin",
            "genero": "M",
            "es_protagonista_1ra_persona": True,
            "alias": ["lin jie", "el dueño", "el librero", "jefe lin"]
        })
        cls.db_personajes.setdefault("frank_wilde", {
            "nombre_mostrar": "Frank Wilde",
            "emoji": "🐍",
            "css_alias": "frank",
            "genero": "M",
            "es_protagonista_1ra_persona": False,
            "alias": ["frank wilde", "frank", "wilde", "el viejo cazador"]
        })

    def test_01_scraper_header_deduplication(self) -> None:
        """Verifica que SanitizadorLiterario deduplique encabezados truncados/repetidos en la misma línea."""
        texto_raw = (
            "Chapter 6: Corpse Devouring Sect, Rites & Ceremo Chapter 6: Corpse Devouring Sect, Rites & Ceremonies\n\n"
            "“Ahh! W-was this written by you?”"
        )
        limpio = SanitizadorLiterario.limpiar_ruido_scraper(texto_raw)
        self.assertNotIn("Ceremo Chapter 6:", limpio)
        self.assertIn("Chapter 6: Corpse Devouring Sect, Rites & Ceremonies", limpio)

    def test_02_fuzzy_subtoken_typo_resolution(self) -> None:
        """Verifica que 'Wilder' coincida difusamente con 'Frank Wilde' vía sub-token de longitud >= 5."""
        nlp = GestorDialogoNLP(self.db_personajes, self.studio.verbos_dialogo)
        res_nlp = nlp.resolver_identidad_difusa_universal("Wilder", self.db_personajes)
        self.assertEqual(res_nlp, "frank_wilde", "GestorDialogoNLP debe resolver 'Wilder' a 'frank_wilde'")

        res_desc = DescubridorOffline.resolver_identidad_difusa_universal("Wilder", self.db_personajes)
        self.assertEqual(res_desc, "frank_wilde", "DescubridorOffline debe resolver 'Wilder' a 'frank_wilde'")

    def test_03_universal_cache_invalidation(self) -> None:
        """Verifica que el patrón de instituciones en inglés detecte títulos no traducidos e invalide caché."""
        texto_contaminado = (
            "Había tres fes principales en Azir: la Unión de la Verdad, "
            "la Church of the Dome y la Church of Pestilence."
        )
        match = PATRON_INSTITUCION_INGLES_SIN_TRADUCIR.search(texto_contaminado)
        self.assertIsNotNone(match)
        self.assertIn("Church of the Dome", match.group(0))

        # Texto limpio en español no debe coincidir
        texto_limpio = (
            "Había tres fes principales en Azir: la Unión de la Verdad, "
            "la Iglesia de la Cúpula y la Iglesia de la Pestilencia."
        )
        self.assertIsNone(PATRON_INSTITUCION_INGLES_SIN_TRADUCIR.search(texto_limpio))

    def test_04_offline_compositional_institution_translation(self) -> None:
        """Verifica que el adaptador offline traduzca composicionalmente instituciones teológicas en inglés."""
        texto_en = "The Church of the Dome, Church of Pestilence, and Truth Union were powerful."
        texto_adaptado = MotorTraduccionLiteraria._adaptar_literario_offline(texto_en)
        self.assertIn("Iglesia de la Cúpula", texto_adaptado)
        self.assertIn("Iglesia de la Pestilencia", texto_adaptado)
        self.assertIn("Unión de la Verdad", texto_adaptado)

    def test_05_ssot_relics_and_taboo_aura_schemas(self) -> None:
        """Verifica que lexico_efectos.json contenga esquemas de reliquias y aura tabú."""
        lexico_path = self.base_dir / "global_db" / "lexico_efectos.json"
        with open(lexico_path, "r", encoding="utf-8") as f:
            lex_data = json.load(f)

        self.assertIn("reliquias", lex_data)
        self.assertIn("aura_tabu", lex_data)
        self.assertIn("escultura", lex_data["reliquias"]["sustantivos_artefactos"])
        self.assertIn("siniestro", lex_data["aura_tabu"]["adjetivos_prohibicion"])

        # Verificar compilación en MotorEfectos
        motor = MotorEfectos(lex_data, self.studio.verbos_dialogo, {}, self.db_sitios)
        self.assertIsNotNone(motor.PATRON_SINTAGMA_RELIQUIA_UNIVERSAL)
        self.assertIsNotNone(motor.PATRON_AURA_TABU_UNIVERSAL)

    def test_06_intra_paragraph_somatic_veto(self) -> None:
        """Verifica Rule 1: veto somático implícito sobre POV activo y precedencia explícita de ⟦P:...⟧."""
        parser_imp = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        parser_imp.dialogo_nlp.interlocutores_activos = ["lin_jie", "frank_wilde"]
        parser_imp.pov_actual_id = "lin_jie"

        linea_imp = "<em>Parece que quiere que le ayude a propagar su obra...</em> El corazón de Frank Wilde se aligeró."
        elems_imp = parser_imp.parsear_capitulo(linea_imp)
        parrafos_imp = [e for e in elems_imp if e.tipo == "parrafo"]
        self.assertTrue(len(parrafos_imp) >= 1)
        self.assertIn("c-frank", parrafos_imp[0].contenido_html)
        self.assertIn("Frank Wilde", parrafos_imp[0].contenido_html)

        parser_exp = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        parser_exp.dialogo_nlp.interlocutores_activos = ["lin_jie", "frank_wilde"]
        parser_exp.pov_actual_id = "lin_jie"

        linea_exp = "⟦P:lin_jie⟧ <em>Parece que quiere que le ayude a propagar su obra...</em> El corazón de Frank Wilde se aligeró."
        elems_exp = parser_exp.parsear_capitulo(linea_exp)
        parrafos_exp = [e for e in elems_exp if e.tipo == "parrafo"]
        self.assertTrue(len(parrafos_exp) >= 1)
        self.assertIn("c-lin", parrafos_exp[0].contenido_html)
        self.assertIn("Lin Jie", parrafos_exp[0].contenido_html)

    def test_07_echo_question_and_cognitive_lookahead(self) -> None:
        """Verifica Rule 2: el pensamiento eco-pregunta no se atribuye al hablante previo sino al oyente."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        parser.dialogo_nlp.interlocutores_activos = ["lin_jie", "frank_wilde"]
        parser.dialogo_nlp.ultimo_hablante = "lin_jie"
        parser.dialogo_nlp.ultimo_texto_hablado = "—No importa, es algo que sucedió hace mucho tiempo... —suspiró Lin Jie."

        # Pensamiento eco-pregunta en la última línea del texto (prueba bounds guard idx + 1 < len)
        linea_eco = "<em>¿Hace mucho tiempo? ¿Cambio de destino?</em>"
        elementos = parser.parsear_capitulo(linea_eco)
        parrafos = [e for e in elementos if e.tipo == "parrafo"]
        self.assertTrue(len(parrafos) >= 1)
        # Debe atribuirse a Frank Wilde
        self.assertIn("c-frank", parrafos[0].contenido_html)

    def test_08_same_gender_pronoun_collision_guard(self) -> None:
        """Verifica Rule 3: cuando ambos personajes son del mismo género, 'él' no invierte el POV."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        parser.dialogo_nlp.interlocutores_activos = ["lin_jie", "frank_wilde"]
        parser.pov_actual_id = "frank_wilde"

        linea = "<em>Debo admitir que sus palabras tienen razón.</em> Aunque él era solo un cliente, Frank sabía qué hacer."
        elementos = parser.parsear_capitulo(linea)
        parrafos = [e for e in elementos if e.tipo == "parrafo"]
        self.assertTrue(len(parrafos) >= 1)
        # Debe mantenerse Frank Wilde y no colapsar ni alternar arbitrariamente
        self.assertIn("c-frank", parrafos[0].contenido_html)

    def test_09_dual_order_thought_tag_matching(self) -> None:
        """Verifica Rule 4: 'Frank Wilde pensó para sí mismo' al final de <em> se convierte en badge."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        linea = "<em>No hay error, ¡este es absolutamente el libro que necesito!</em> Frank Wilde pensó para sí mismo."
        elementos = parser.parsear_capitulo(linea)
        parrafos = [e for e in elementos if e.tipo == "parrafo"]
        self.assertTrue(len(parrafos) >= 1)
        html = parrafos[0].contenido_html
        self.assertIn("thought-badge", html)
        self.assertIn("Frank Wilde", html)
        self.assertNotIn("pensó para sí mismo", html)

    def test_10_sole_agent_bridge_continuation(self) -> None:
        """Verifica Rule 5: acción física de agente exclusivo en párrafo puente continúa el hablante."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        parser.dialogo_nlp.interlocutores_activos = ["lin_jie", "frank_wilde"]
        parser.dialogo_nlp.ultimo_hablante = "frank_wilde"

        capitulo_raw = (
            "Frank Wilde se volvió a poner el sombrero, sacó una escultura de piedra y la colocó sobre el mostrador.\n\n"
            "—Gracias por la orientación que me ha brindado. Volveré cuando termine de leerlo.\n\n"
            "Lin Jie asintió con una sonrisa satisfecha."
        )
        elementos = parser.parsear_capitulo(capitulo_raw)
        dialogos = [e for e in elementos if e.tipo == "dialogo"]
        self.assertTrue(len(dialogos) >= 1)
        # El diálogo debe atribuirse a Frank Wilde, no a Lin Jie
        self.assertEqual(dialogos[0].personaje_id, "frank_wilde")
        self.assertIn("c-frank", dialogos[0].contenido_html)

    def test_11_nine_word_book_title_formatting(self) -> None:
        """Verifica Rule 6: títulos bibliográficos de hasta 9 palabras se envuelven en .fx-titulo-obra."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        linea = "Leyó el libro titulado *Secta Devoradora de Cadáveres, Ritos y Ceremonias* en la mesa."
        elementos = parser.parsear_capitulo(linea)
        self.assertTrue(len(elementos) >= 1)
        html = elementos[0].contenido_html
        self.assertIn("fx-titulo-obra", html)
        self.assertIn("«Secta Devoradora de Cadáveres, Ritos y Ceremonias»", html)

    def test_12_liturgical_triad_dogma_grouping(self) -> None:
        """Verifica Rule 7: versos litúrgicos tras dos puntos se agrupan en .fx-letania-dogma sin duplicar párrafos."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        capitulo_raw = (
            "Había tres fes principales en Azir:\n\n"
            "Con el conocimiento como su convicción, la Unión de la Verdad.\n\n"
            "Adoradores de la Luna, la Iglesia de la Cúpula.\n\n"
            "Creyentes de la Niebla Aprisionada, la Iglesia de la Pestilencia.\n\n"
            "Estas tres organizaciones gobernaban la fe."
        )
        elementos = parser.parsear_capitulo(capitulo_raw)
        letanias = [e for e in elementos if e.metadata.get("es_letania_dogma")]
        self.assertEqual(len(letanias), 1)
        html = letanias[0].contenido_html
        self.assertIn("fx-letania-dogma", html)
        self.assertIn("dogma-verso", html)
        self.assertIn("❖", html)
        self.assertIn("☽", html)
        self.assertIn("☣", html)
        self.assertIn("<strong>la Unión de la Verdad</strong>", html)
        self.assertIn("<strong>la Iglesia de la Cúpula</strong>", html)
        self.assertIn("<strong>la Iglesia de la Pestilencia</strong>", html)

        # Verificar que los versos no se duplicaron como párrafos individuales
        parrafos_texto = [e.contenido_raw for e in elementos if e.tipo == "parrafo"]
        self.assertNotIn("Con el conocimiento como su convicción, la Unión de la Verdad.", parrafos_texto)


if __name__ == "__main__":
    unittest.main()
