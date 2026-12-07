"""
tests/test_attribution_audit_and_double_check.py
================================================
Suite de pruebas automatizadas para la auditoría de atribución de diálogo/pensamiento,
fusión de honoríficos canónicos, whitelist estricto de entidades y validador doble-check $0 COP.
"""

import unittest
from core.nlp_dialogo import GestorDialogoNLP, TokenDialogo
from core.ia_descubrimiento_offline import DescubridorOffline
from core.validador_doble_check import ValidadorDobleCheck
from core.parser_texto import ParserTexto


class TestAttributionAuditAndDoubleCheck(unittest.TestCase):

    def setUp(self):
        self.db_personajes = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "alias": ["Lin Jie", "librero"],
                "genero": "M",
                "emoji": "☕",
                "css_alias": "lin"
            },
            "ji_zhixiu": {
                "nombre_mostrar": "Ji Zhixiu",
                "alias": ["Ji Zhixiu", "cazadora"],
                "genero": "F",
                "emoji": "🩸",
                "css_alias": "ji"
            },
            "ruen": {
                "nombre_mostrar": "Ruen",
                "alias": ["Ruen", "Joseph"],
                "genero": "M",
                "emoji": "⚔️",
                "css_alias": "ruen"
            }
        }
        self.db_sitios = {
            "sitios": {},
            "cajas_especiales": {}
        }
        self.nlp = GestorDialogoNLP(
            db_personajes=self.db_personajes,
            verbos_dialogo={}
        )
        self.parser = ParserTexto(
            db_personajes=self.db_personajes,
            db_sitios_y_sistemas=self.db_sitios,
            verbos_dialogo={}
        )

    def test_honorific_fusion_teacher_lin(self):
        """Verifica que entidades descubiertas con prefijo de honorífico (Teacher Lin, Maestro Lin) se fusionen en la entidad base."""
        db_test = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "alias": ["Lin Jie"],
                "genero": "M",
                "emoji": "☕"
            },
            "teacher_lin": {
                "nombre_mostrar": "Teacher Lin",
                "alias": [],
                "genero": "M",
                "emoji": "🔮"
            },
            "maestro_lin": {
                "nombre_mostrar": "Maestro Lin",
                "alias": [],
                "genero": "M",
                "emoji": "🔮"
            },
            "cazadores": {
                "nombre_mostrar": "Cazadores",
                "alias": [],
                "genero": "M",
                "emoji": "🏹"
            }
        }
        limpio, modificado = DescubridorOffline.purgar_entidades_polucionadas(db_test)
        self.assertTrue(modificado)
        # 'cazadores' debe ser purgado por ser sustantivo colectivo
        self.assertNotIn("cazadores", limpio)
        # Los honoríficos deben ser purgados y absorbidos en la entidad base
        self.assertNotIn("teacher_lin", limpio)
        self.assertNotIn("maestro_lin", limpio)
        self.assertIn("lin_jie", limpio)
        self.assertIn("Teacher Lin", limpio["lin_jie"].get("alias", []))

    def test_strict_whitelist_badges(self):
        """Verifica que identidades no registradas en db_personajes jamás generen badges en el HTML."""
        badge_valido = self.parser.generar_badge_personaje("lin_jie")
        self.assertIn("Lin Jie", badge_valido)
        self.assertIn("☕", badge_valido)

        badge_fantasma = self.parser.generar_badge_personaje("teacher_lin")
        self.assertEqual(badge_fantasma, "", "Un personaje no registrado en db_personajes no debe generar badge.")

        badge_anonimo = self.parser.generar_badge_personaje("__ROL_ANONIMO__")
        self.assertEqual(badge_anonimo, "", "Un rol anónimo no debe generar badge.")

        pensamiento_fantasma = self.parser.generar_badge_pensamiento("teacher_lin")
        self.assertEqual(pensamiento_fantasma, "", "Un pensador fantasma no debe generar badge de pensamiento.")

    def test_reporting_verbs_tokenization(self):
        """Verifica que verbos como pidió, consoló, se disculpó y leyó aíslen correctamente la acotación y su hablante."""
        linea_1 = "—Por favor, ayúdeme —pidió Ji Zhixiu."
        tokens_1 = self.nlp.tokenizar_linea_dialogo(linea_1)
        self.assertEqual(len(tokens_1), 2)
        self.assertEqual(tokens_1[1].tipo, "ACOTACION")
        hablante_1, verbo_1 = self.nlp.resolver_acotacion_dialogo(tokens_1[1].contenido)
        self.assertEqual(hablante_1, "ji_zhixiu")
        self.assertEqual(verbo_1, "pidió")

        linea_2 = "—Todo estará bien —lo consoló Wang Shao."
        tokens_2 = self.nlp.tokenizar_linea_dialogo(linea_2)
        self.assertEqual(len(tokens_2), 2)
        self.assertEqual(tokens_2[1].tipo, "ACOTACION")
        hablante_2, verbo_2 = self.nlp.resolver_acotacion_dialogo(tokens_2[1].contenido)
        self.assertEqual(verbo_2, "consoló")

        linea_3 = "—Lamento la tardanza —se disculpó Ji Zhixiu con reverencia."
        tokens_3 = self.nlp.tokenizar_linea_dialogo(linea_3)
        self.assertEqual(len(tokens_3), 2)
        self.assertEqual(tokens_3[1].tipo, "ACOTACION")
        hablante_3, verbo_3 = self.nlp.resolver_acotacion_dialogo(tokens_3[1].contenido)
        self.assertEqual(hablante_3, "ji_zhixiu")
        self.assertEqual(verbo_3, "disculpó")

        linea_4 = "—Este es el reporte —leyó Wang Jin con voz pausada."
        tokens_4 = self.nlp.tokenizar_linea_dialogo(linea_4)
        self.assertEqual(len(tokens_4), 2)
        self.assertEqual(tokens_4[1].tipo, "ACOTACION")
        hablante_4, verbo_4 = self.nlp.resolver_acotacion_dialogo(tokens_4[1].contenido)
        self.assertEqual(verbo_4, "leyó")

    def test_role_anonymity_generic_subjects(self):
        """Verifica que roles genéricos como 'alguien', 'uno de ellos', 'el muchacho' sean clasificados como anónimos."""
        linea = "—¡Deténganse! —gritó alguien en la multitud."
        tokens = self.nlp.tokenizar_linea_dialogo(linea)
        self.assertEqual(len(tokens), 2)
        hablante, verbo = self.nlp.resolver_acotacion_dialogo(tokens[1].contenido)
        self.assertEqual(hablante, "__ROL_ANONIMO__")

        linea_discipulo = "—No podemos cruzar —dijo un discípulo exterior con temor."
        tokens_disc = self.nlp.tokenizar_linea_dialogo(linea_discipulo)
        hablante_disc, verbo_disc = self.nlp.resolver_acotacion_dialogo(tokens_disc[1].contenido)
        self.assertEqual(hablante_disc, "__ROL_ANONIMO__")

    def test_law_2_evaluative_target_veto(self):
        """Verifica que pensamientos con juicios peyorativos (estafador, swindler) veten a la entidad objetivo como pensador."""
        elementos = self.parser.parsear_capitulo(
            "Ruen observó al dueño del mostrador con suspicacia.\n\n*Este tipo es un estafador y un farsante.*"
        )
        html_generado = "".join(e.contenido_html for e in elementos)
        # El pensador NO debe ser lin_jie (dueño)
        self.assertNotIn("Lin Jie", html_generado)

    def test_validador_doble_check_monolingual(self):
        """Verifica que el modo monolingüe ejecute validaciones locales sin consumir llamadas en inglés ($0 COP)."""
        texto_esp = (
            "—Hola —dijo Lin Jie.\n\n"
            "—Mucho gusto —respondió Ji Zhixiu.\n\n"
            "El silencio reinó en la librería."
        )
        resultado = ValidadorDobleCheck.validar_capitulo(
            texto_crudo=texto_esp,
            texto_traducido=None,
            es_ingles=False,
            db_personajes=self.db_personajes
        )
        self.assertEqual(resultado, texto_esp)

    def test_validador_doble_check_bilingual_hallucinated_dashes(self):
        """Verifica que el validador bilingüe remueva guiones inventados en párrafos que eran pura narración en inglés."""
        texto_en = (
            "Haa... Ruen strove to calm himself down.\n\n"
            "\"Thank you very much,\" she whispered."
        )
        texto_es_con_alucinacion = (
            "—Haa... —Ruen se esforzó al máximo por calmarse...—.\n\n"
            "—Muchas gracias —susurró ella."
        )
        resultado = ValidadorDobleCheck.validar_capitulo(
            texto_crudo=texto_en,
            texto_traducido=texto_es_con_alucinacion,
            es_ingles=True,
            db_personajes=self.db_personajes
        )
        lineas = [l for l in resultado.split("\n\n") if l.strip()]
        self.assertFalse(lineas[0].startswith("—"), "El primer párrafo narrativo no debe comenzar con guion.")
        self.assertTrue(lineas[1].startswith("—"), "El segundo párrafo dialógico debe mantener su guion.")


if __name__ == "__main__":
    unittest.main()
