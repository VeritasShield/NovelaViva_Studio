"""
tests/test_nlp_fragmentation_and_chapter_7_fixes.py - Test suite para fragmentación de NLP y correcciones Cap. 7 (<= 350 LOC).
"""

import unittest
from core.nlp_dialogo import GestorDialogoNLP, TokenDialogo, PATRON_SUJETO_ROL_GENERICO
from core.nlp_lexico_dialogo import compilar_lexico_verbos
from core.nlp_entidades_menciones import distancia_edicion_levenshtein, es_objeto_preposicional
from core.nlp_hablante_intro import detectar_introduccion_habla
from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
from core.parser_modelos import PATRON_CIERRE_PENSO_DUAL, PATRON_ESCRITURA_EFIMERA_NARRATIVA
from core.motor_efectos import PATRON_HABLA_AGONIA
from tests.fixtures_helper import requiere_novela_local


class MockContexto:
    def __init__(self):
        self.db_personajes = {
            "lin_jie": {"nombre_mostrar": "Lin Jie", "personalidad": "dueño de la librería", "genero": "M"},
            "frank_wilde": {"nombre_mostrar": "Frank Wilde", "alias": ["viejo wil", "old wil", "anciano"], "genero": "M"}
        }
        self.dialogo_nlp = GestorDialogoNLP(self.db_personajes, {"categorias": {"normal": ["comentó"]}})
        self.ultimo_hablante_por_genero = {}
        self.mapa_primera_a_tercera = {}
        self.protagonista_id = None
        self._regex_enclitico_1ra = type("Re", (), {"search": lambda s, t: None})()
        self._regex_pronombre_postpuesto = type("Re", (), {"search": lambda s, t: None})()
        self._regex_verbos_acotacion = type("Re", (), {"search": lambda s, t: None})()

    def generar_badge_personaje(self, pid: str) -> str:
        if pid == "frank_wilde":
            return '<span class="c-tag c-frank">[ 🐍 Frank Wilde ]</span>'
        elif pid == "lin_jie":
            return '<span class="c-tag c-lin">[ ☕ Lin Jie ]</span>'
        return ""


class TestNLPFragmentationAndChapter7Fixes(unittest.TestCase):

    def setUp(self):
        self.db = {
            "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": [], "personalidad": "dueño librería", "genero": "M"},
            "frank_wilde": {"nombre_mostrar": "Frank Wilde", "alias": ["Viejo Wil", "Old Wil"], "personalidad": "anciano erudito", "genero": "M"}
        }
        self.verbos_cfg = {
            "categorias": {
                "normal": ["dijo", "respondió", "preguntó", "averiguó", "confirmó", "cuestionó", "reveló"]
            },
            "morfologia": {
                "espanol": {"raices_verbos_habla": ["averigu", "confirm", "cuestion", "revel"]}
            }
        }
        self.nlp = GestorDialogoNLP(self.db, self.verbos_cfg)

    def test_01_nlp_facade_and_submodules_cohesion(self):
        self.assertIsNotNone(self.nlp.re_verbo_habla.search("averiguó"))
        self.assertIsNotNone(self.nlp.re_verbo_habla.search("confirmó"))
        self.assertIsNotNone(self.nlp.re_verbo_habla.search("cuestionó"))
        self.assertIsNotNone(self.nlp.re_verbo_habla.search("reveló"))
        self.assertEqual(distancia_edicion_levenshtein("Frank", "Frannk"), 1)
        self.assertTrue(self.nlp.es_objeto_preposicional("miró a Lin Jie", 7))
        self.assertFalse(self.nlp.es_objeto_preposicional("El rostro de Lin Jie palideció", 16))

    def test_02_in_situ_appellative_replacement(self):
        from core.parser_dialogo_acotacion import ResolvedorAcotaciones
        ctx = MockContexto()
        ctx.dialogo_nlp.interlocutores_activos = ["lin_jie", "frank_wilde"]
        res = ResolvedorAcotaciones(ctx)

        acot = "—comentó el anciano con un brillo en los ojos antes de girarse y abandonar la librería."
        mod, pid = res.resolver_acotacion_dialogo(acot)
        self.assertEqual(pid, "frank_wilde")
        self.assertIn('<span class="c-tag c-frank">[ 🐍 Frank Wilde ]</span>', mod)
        self.assertNotIn("el anciano", mod)
        self.assertNotIn("  ", mod)

    def test_03_anonymous_role_does_not_replace_with_empty(self):
        from core.parser_dialogo_acotacion import ResolvedorAcotaciones
        ctx = MockContexto()
        ctx.dialogo_nlp.interlocutores_activos = []
        ctx.db_personajes = {}
        res = ResolvedorAcotaciones(ctx)

        acot = "—comentó un hombre misterioso desde la sombra."
        mod, pid = res.resolver_acotacion_dialogo(acot)
        self.assertEqual(pid, "__ROL_ANONIMO__")
        self.assertIn("un hombre misterioso", mod)

    def test_04_pre_sanitizer_water_stains_and_decoupling(self):
        txt_intro = "A continuación, Lin Jie observó con sorpresa cómo se formaban las manchas de agua: ⟦H:lin_jie⟧ —Ya lo has logrado. Me he despertado —reveló la voz. Toda clase de pensamientos inundaron la mente de Lin Jie."
        s1 = sanitizar_rayas_espurias_y_asteriscos(txt_intro)
        self.assertIn("«Ya lo has logrado. Me he despertado»", s1)
        self.assertIn("cómo se formaban las manchas de agua:\n\n", s1)
        self.assertIn("\n\nToda clase de pensamientos", s1)

        txt_resp = "⟦H:frank_wilde⟧ —Sí —respondió Frank Wilde. ⟦H:lin_jie⟧ —... —Lin Jie tamborileó con los dedos."
        s2 = sanitizar_rayas_espurias_y_asteriscos(txt_resp)
        self.assertIn("«Sí.»", s2)
        self.assertNotIn("respondió Frank Wilde", s2)

    def test_05_pre_sanitizer_vocal_rescue_and_echo_strip(self):
        txt_hang = "<em>¿Así que has estado durmiendo?</em> ⟦H:lin_jie⟧ —preguntó Lin Jie."
        s_resc = sanitizar_rayas_espurias_y_asteriscos(txt_hang)
        self.assertIn("⟦H:lin_jie⟧ —¿Así que has estado durmiendo? —preguntó Lin Jie.", s_resc)

        txt_echo = "—¿Qué necesitas que haga? —exigió Lin Jie.\n\nExigió Lin Jie. Se sentó erguido con los brazos cruzados."
        s_echo = sanitizar_rayas_espurias_y_asteriscos(txt_echo)
        self.assertNotIn("Exigió Lin Jie. Se sentó", s_echo)
        self.assertIn("—exigió Lin Jie.\n\nSe sentó", s_echo)

    def test_06_modelos_patron_cierre_penso_dual(self):
        linea = '<em>«Sí, eso pensé también. Los demonios no son tan descuidados»</em>, se quejó Lin Jie para sus adentros.'
        m = PATRON_CIERRE_PENSO_DUAL.search(linea)
        self.assertIsNotNone(m)
        self.assertEqual(m.group("pensamiento"), "«Sí, eso pensé también. Los demonios no son tan descuidados»")
        self.assertEqual(m.group("autor1"), "Lin Jie")

    def test_07_motor_efectos_no_false_agonia(self):
        self.assertFalse(bool(PATRON_HABLA_AGONIA.match("¡Haa... entonces no hay absolutamente ningún problema!")))
        self.assertTrue(bool(PATRON_HABLA_AGONIA.match("Urgh... ¡Gasp!")))

    @requiere_novela_local("no_soy_vasallo_del_dios_demonio", "db_personajes.json")
    def test_08_chapter_7_water_stains_and_spoken_dialogue_e2e(self):
        from pathlib import Path
        import json
        from bs4 import BeautifulSoup
        from main import StudioEngine
        from core.parser_texto import ParserTexto

        studio = StudioEngine(base_dir=Path("."))
        metadata, db_personajes, db_sitios = studio.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")
        parser = ParserTexto(db_personajes, db_sitios, studio.verbos_dialogo)

        cache_path = studio.biblioteca_path / "no_soy_vasallo_del_dios_demonio" / ".cache_traduccion" / "df960b401986d17e906d4eff3e82dd9b9c58bcd7ee693487f91e1866341280ee_gemini.json"
        if cache_path.exists():
            with open(cache_path, "r", encoding="utf-8") as f:
                raw_cached = json.load(f)["texto_traducido"]

            from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
            texto_sanitizado = sanitizar_rayas_espurias_y_asteriscos(raw_cached)
            elementos = parser.parsear_capitulo(texto_sanitizado)

            html_total = "\n".join(e.contenido_html for e in elementos)
            soup = BeautifulSoup(html_total, "html.parser")
            efimeras = soup.find_all(class_="fx-escritura-efimera")

            self.assertEqual(len(efimeras), 8, f"Se esperaban exactamente 8 elementos de escritura efímera, encontrados: {len(efimeras)}")
            textos_efimeras = [e.get_text(strip=True) for e in efimeras]
            self.assertIn("💧«Ha pasado un tiempo»", textos_efimeras)
            self.assertIn("💧«No.»", textos_efimeras)
            self.assertIn("💧«Ya lo has cumplido. Me he despertado»", textos_efimeras)
            self.assertIn("💧«...»", textos_efimeras)

            # Verificar que P34 no contenga acotación alucinada redundante
            p34_html = [
                e.contenido_html for e in elementos
                if "no son tan negligentes" in e.contenido_raw or "no son tan descuidados" in e.contenido_raw
            ]
            self.assertTrue(len(p34_html) > 0)
            self.assertNotIn("—dijo", p34_html[0])
            self.assertTrue("se quejó" in p34_html[0] or "thought-badge" in p34_html[0])


if __name__ == "__main__":
    unittest.main()

