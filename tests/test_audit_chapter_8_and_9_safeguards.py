import unittest
import re
from pathlib import Path

from core.sanitizador_literario import SanitizadorLiterario
from core.parser_texto import ParserTexto, ElementoTexto, PATRON_ARMA_MALDITA_UNIVERSAL, PATRON_CONTEXTO_CORO_TRANSEUNTES, PATRON_ACOTACION_COMPUESTA_DESPRENDIDA
from core.motor_efectos import MotorEfectos, PATRON_HABLA_AGONIA
from core.ia_descubrimiento_offline import DescubridorOffline
from core.nlp_pensamientos_y_cajas import GestorPensamientosYCajasNLP


class TestChapter8And9Safeguards(unittest.TestCase):

    def test_separar_onomatopeya_o_dialogo_de_titulo(self):
        t1 = "# Capítulo 8: Joseph ¡Toc, toc!\n\n—Jefe, he recibido un informe."
        res1 = SanitizadorLiterario.separar_onomatopeya_o_dialogo_de_titulo(t1)
        self.assertIn("# Capítulo 8: Joseph\n\n¡Toc, toc!\n\n—Jefe, he recibido un informe.", res1)

        t2 = "Capítulo 9: Los cazadores nunca retroceden “Haa... Haa...”\n\nRespirando hondo..."
        res2 = SanitizadorLiterario.separar_onomatopeya_o_dialogo_de_titulo(t2)
        self.assertIn("Capítulo 9: Los cazadores nunca retroceden\n\n“Haa... Haa...”\n\nRespirando hondo...", res2)

    def test_restaurar_dialogo_indirecto_coordinado_universal(self):
        t = (
            "Joseph resopló, preguntando de qué había que tener miedo. "
            "Miró detrás de Claude y le inquirió si no había cerrado ya la puerta."
        )
        res = SanitizadorLiterario.restaurar_dialogo_indirecto_coordinado(t)
        self.assertIn("—¿De qué hay que tener miedo? —resopló Joseph.", res)
        self.assertIn("Miró detrás de Claude.", res)
        self.assertTrue("¿Acaso no has cerrado ya la puerta? —inquirió Joseph." in res or "—¿No habías cerrado ya la puerta? —inquirió Joseph." in res)

    def test_patron_arma_maldita_universal(self):
        frase = "Él había sido el portador de la espada demoníaca, Candela."
        parser = ParserTexto(
            db_personajes={},
            db_sitios_y_sistemas={},
            verbos_dialogo={"morfologia": {"raices_verbos_habla": ["dij", "pregunt"]}}
        )
        html = parser._formatear_aura_tabu_y_reliquias(frase)
        self.assertIn('<span class="fx-arma-maldita">la espada demoníaca, Candela</span>', html)

    def test_fx_agonia_y_temblor(self):
        motor = MotorEfectos(
            lexico_efectos={"reglas_combinadas": []},
            verbos_dialogo={"categorias": {"susurros": [], "gritos": [], "fuerte": []}},
            banco_vinetas={},
            db_sitios_y_sistemas={}
        )
        clases, es_grito, es_susurro = motor._evaluar_capas_a_b("Gak...", "profirió Kaji")
        self.assertIn("fx-agonia", clases)
        self.assertIn("fx-temblor", clases)
        self.assertFalse(es_grito)

        clases_h, _, _ = motor._evaluar_capas_a_b("Haaa...", "exhaló Joseph")
        self.assertIn("fx-agonia", clases_h)
        self.assertNotIn("escala-colosal", clases_h)

    def test_rescue_acotacion_compuesta_desprendida(self):
        parser = ParserTexto(
            db_personajes={"ji_zhixiu": {"nombre_mostrar": "Ji Zhixiu", "genero": "F", "alias": ["Ji Zhixiu"]}},
            db_sitios_y_sistemas={},
            verbos_dialogo={
                "categorias": {"normal": ["dijo"], "fuerte": ["gritó"], "susurros": []},
                "morfologia": {"raices_verbos_habla": ["dij", "grit"]}
            }
        )
        texto = (
            "# Capítulo Test\n\n"
            "—¡Respóndeme! ¡¿Dónde está Heris?! ¡¿Se ha ido con el Espejo del Óvulo Mágico?!\n\n"
            "—Ji Zhixiu lo miró fijamente a los ojos y gritó.\n\n"
            "El silencio reinó en la sala."
        )
        elems = parser.parsear_capitulo(texto)
        dialogos = [e for e in elems if e.tipo == "dialogo"]
        self.assertEqual(len(dialogos), 1)
        self.assertEqual(dialogos[0].personaje_id, "ji_zhixiu")
        self.assertIn("gritó", dialogos[0].contenido_html)

    def test_coro_voces_transito_pasillo(self):
        parser = ParserTexto(
            db_personajes={"joseph": {"nombre_mostrar": "Joseph", "genero": "M", "alias": ["Joseph"]}},
            db_sitios_y_sistemas={},
            verbos_dialogo={
                "categorias": {"normal": ["dijo"], "fuerte": ["gritó"], "susurros": []},
                "morfologia": {"raices_verbos_habla": ["dij"]}
            }
        )
        texto = (
            "# Capítulo Test\n\n"
            "Joseph salió a zancadas por la puerta y se dirigió a los ascensores. "
            "La gente que pasaba por los pasillos interiores de la torre saludaba a Joseph al verlo.\n\n"
            "—Buenas tardes, jefe de caballeros.\n\n"
            "—Caballero radiante, señor.\n\n"
            "—Jefe de sección.\n\n"
            "—¿Cómo está?\n\n"
            "Abraham Joseph respiró hondo."
        )
        elems = parser.parsear_capitulo(texto)
        coros = [e for e in elems if e.tipo == "coro_voces"]
        self.assertEqual(len(coros), 1)
        self.assertIn("Voces al pasar", coros[0].contenido_html)
        self.assertIn("Buenas tardes, jefe de caballeros.", coros[0].contenido_html)
        self.assertIn("Caballero radiante, señor.", coros[0].contenido_html)
        # Ensure orphan attribution is never injected
        self.assertNotIn("c-tag", coros[0].contenido_html)

    def test_h2_same_sentence_governance_and_first_appearance(self):
        sitios = {
            "torre_rito_secreto": {
                "subtitulo_escena": "La Torre del Rito Secreto",
                "nombres_clave": ["La Torre del Rito Secreto", "Torre del Rito Secreto"]
            }
        }
        parser = ParserTexto(
            db_personajes={},
            db_sitios_y_sistemas={"sitios": sitios},
            verbos_dialogo={"morfologia": {"raices_verbos_habla": ["dij"]}}
        )
        # First appearance without movement verb
        texto = (
            "# Capítulo Test\n\n"
            "La gente que pasaba por La Torre del Rito Secreto caminaba tranquila.\n\n"
            "Frank Wilde se vio obligado a esconderse. Joseph fue trasladado a La Torre del Rito Secreto.\n\n"
            "El ascensor comenzó a descender."
        )
        elems = parser.parsear_capitulo(texto)
        h2s = [e for e in elems if e.tipo == "h2"]
        # In second paragraph, "esconderse" is in sentence 1, "La Torre" is in sentence 2 -> no h2
        self.assertEqual(len(h2s), 0)

    def test_spatial_vignette_guard_dialogue_exclusion(self):
        motor = MotorEfectos(
            lexico_efectos={"reglas_combinadas": []},
            verbos_dialogo={"categorias": {"susurros": [], "gritos": [], "fuerte": []}},
            banco_vinetas={},
            db_sitios_y_sistemas={
                "sitios": {
                    "libreria": {
                        "nombres_clave": ["librería", "libreria"],
                        "svg_predeterminado": "libreria_noche",
                        "titulo_ornamental": "La Taza del Destino"
                    }
                }
            }
        )
        elems = [
            ElementoTexto(
                tipo="dialogo",
                contenido_raw="—¿Crees que Frank Wilde pasó una hora entera dentro de la librería charlando?",
                contenido_html="<p>...</p>"
            )
        ]
        candidatos = motor.seleccionar_vinetas_automaticas(elems)
        self.assertEqual(len(candidatos), 0)

    def test_fuzzy_identidad_cuatro_letras(self):
        conocidos = {
            "kaiji": {"nombre_mostrar": "Kaiji", "alias": ["Kaiji"]}
        }
        pid = DescubridorOffline.resolver_identidad_difusa_universal("Kaji", conocidos)
        self.assertEqual(pid, "kaiji")

        # Candidate Kaji should not match entity kaiyi
        pid_diff = DescubridorOffline.resolver_identidad_difusa_universal("Kaji", {"kaiyi": {"nombre_mostrar": "Kaiyi", "alias": ["Kaiyi"]}})
        self.assertIsNone(pid_diff)


if __name__ == "__main__":
    unittest.main()
