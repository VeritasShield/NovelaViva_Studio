"""
NovelaViva Studio - Test Suite for Chapter 4 Fixes & Universal Sanitization (v3)
================================================================================
Verifies all 9 components:
1. No letter-spacing animation in breath-whisper keyframes (avoids reflow).
2. Double shield tag isolation in MotorEfectos and GestorIA.
3. Scanlation editor-note clamping (1 sentence max, manga pill format).
4. Bibliographic context gating for .fx-titulo-obra (protects thoughts).
5. Dialogue trailing narrative split and orphan tags clean up.
6. Coexistence of escala-grito and escala-solemne for >= 23 words with CSS !important.
7. Somatic voice acotaciones recognition (la voz de... se apagó/quebró/desvaneció).
8. Residual comma stripping in thought attributions (, pensó [Nombre]).
9. Contextual universal toponym purging in DescubridorOffline.
"""

import json
from pathlib import Path
import re
import unittest
from typing import Dict, Any

from core.ia_descubrimiento_offline import DescubridorOffline
from core.gestor_ia import GestorIA
from core.motor_efectos import MotorEfectos
from core.nlp_dialogo import GestorDialogoNLP, TokenDialogo
from core.parser_texto import ParserTexto, ElementoTexto
from core.sanitizador_literario import SanitizadorLiterario
from main import StudioEngine
from tests.fixtures_helper import requiere_novela_local


@requiere_novela_local("no_soy_vasallo_del_dios_demonio", "db_personajes.json")
class TestAuditChapter4Fixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.studio = StudioEngine(base_dir=cls.base_dir)

    def test_01_whisper_keyframes_no_letter_spacing(self) -> None:
        """Verifica que @keyframes breath-whisper no anime letter-spacing para prevenir reflow."""
        from core.generador_html import GeneradorHTML
        css_dir = self.base_dir / "global_db" / "css"
        self.assertTrue(css_dir.is_dir(), "global_db/css no existe")
        css_content = GeneradorHTML.leer_css_base_texto(css_dir)

        # Extraer el bloque @keyframes breath-whisper
        match_kf = re.search(r"@keyframes\s+breath-whisper\s*\{([^}]+)\}", css_content)
        self.assertIsNotNone(match_kf, "No se encontró @keyframes breath-whisper en estilos_base.css")
        kf_body = match_kf.group(1)

        self.assertNotIn(
            "letter-spacing",
            kf_body,
            "@keyframes breath-whisper no debe animar letter-spacing (causa reflow infinito)"
        )

        # Verificar que .fx-susurro tenga letter-spacing estático
        match_susurro = re.search(r"\.fx-susurro\s*\{([^}]+)\}", css_content)
        self.assertIsNotNone(match_susurro, "No se encontró regla .fx-susurro en estilos_base.css")
        self.assertIn("letter-spacing", match_susurro.group(1))

    def test_02_double_shield_tag_isolation(self) -> None:
        """Verifica que MotorEfectos y GestorIA aíslen el tag <p class="linea-dialogo"> al procesar diálogos con puntos suspensivos."""
        _, db_personajes, db_sitios = self.studio.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")
        motor = MotorEfectos(
            lexico_efectos=self.studio.lexico_efectos,
            verbos_dialogo=self.studio.verbos_dialogo,
            banco_vinetas=self.studio.banco_vinetas,
            db_sitios_y_sistemas=db_sitios
        )
        elem = ElementoTexto(
            tipo="dialogo",
            contenido_raw="—... Frank Wilde... —dijo.",
            contenido_html='<p class="linea-dialogo">—... Frank Wilde... —dijo.</p>',
            metadata={"personaje": "frank_wilde", "es_dialogo": True}
        )
        res = motor.procesar_elementos_capitulo([elem])
        html_out = res[0].contenido_html or ""
        self.assertNotIn('linea<span', html_out, "Tag de diálogo corrompido en MotorEfectos")
        self.assertTrue(html_out.startswith('<p class="linea-dialogo'), "El tag <p class='linea-dialogo'> debe conservarse intacto")

        # Probar GestorIA atribuir_dialogos_huerfanos
        gestor = self.studio.gestor_ia
        personajes = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "emoji": "☕",
                "alias": ["Dueño Lin"]
            }
        }
        elem_huerfano = ElementoTexto(
            tipo="dialogo",
            contenido_raw="—... ¿Dónde está el libro? —preguntó Lin Jie.",
            contenido_html='<p class="linea-dialogo">—... ¿Dónde está el libro? —preguntó Lin Jie.</p>',
            metadata={"es_dialogo": True}
        )
        res_gestor = gestor.atribuir_dialogos_huerfanos([elem_huerfano], personajes)
        html_gestor = res_gestor[0].contenido_html or ""
        self.assertNotIn('linea<span', html_gestor, "Tag de diálogo corrompido en GestorIA.atribuir_dialogos_huerfanos")
        self.assertTrue(html_gestor.startswith('<p class="linea-dialogo'), "El tag <p class='linea-dialogo'> debe conservarse intacto en GestorIA")

    def test_03_scanlation_editor_note_clamping(self) -> None:
        """Verifica que ParserTexto clampee notas de editor extensas a una única oración concisa."""
        _, db_personajes, db_sitios = self.studio.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")
        parser = ParserTexto(db_personajes, db_sitios, self.studio.verbos_dialogo)
        texto_nota = '<div class="editor-note">Nota larga del scanlation. Segunda frase que explica el chiste. Tercera frase redundante.</div>'
        elems = parser.parsear_capitulo(texto_nota)
        self.assertEqual(len(elems), 1)
        html_nota = elems[0].contenido_html or ""
        self.assertIn('<strong class="editor-title"><span class="editor-icon">🍿</span> Nota del Editor:</strong>', html_nota)
        self.assertEqual(html_nota.count("Editor"), 1)
        self.assertIn("Nota larga del scanlation.", html_nota)
        self.assertNotIn("Segunda frase", html_nota)
        self.assertNotIn("Tercera frase", html_nota)

    def test_04_fx_titulo_obra_gated_by_bibliographic_context(self) -> None:
        """Verifica que .fx-titulo-obra se aplique solo ante contexto bibliográfico explícito y no en pensamientos tras dos puntos."""
        _, db_personajes, db_sitios = self.studio.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")
        parser = ParserTexto(db_personajes, db_sitios, self.studio.verbos_dialogo)

        # Caso A: Con contexto bibliográfico ("libro")
        texto_libro = "Sostuvo con fuerza el libro *Cien años de soledad* entre sus manos."
        elems_libro = parser.parsear_capitulo(texto_libro)
        self.assertEqual(len(elems_libro), 1)
        self.assertIn('<span class="fx-titulo-obra">«Cien años de soledad»</span>', elems_libro[0].contenido_html or "")

        # Caso B: Sin contexto bibliográfico (pensamiento tras dos puntos)
        texto_pensamiento = "Miró con sorpresa la puerta cerrada: <em>Ya están aquí.</em>"
        elems_pensamiento = parser.parsear_capitulo(texto_pensamiento)
        self.assertEqual(len(elems_pensamiento), 1)
        html_p = elems_pensamiento[0].contenido_html or ""
        self.assertNotIn("fx-titulo-obra", html_p)
        self.assertIn("<em>Ya están aquí.</em>", html_p)

    def test_05_split_dialogue_trailing_narrative_and_clean_orphan_tags(self) -> None:
        """Verifica que diálogos al final de párrafos narrativos se separen en nueva línea y no dejen tags huérfanos."""
        # SanitizadorLiterario pre-pass
        sanitizador = SanitizadorLiterario()
        linea_raw = 'Tomó una taza de té sobre la mesa. “You seem a little down today, Frank Wilde,” said Lin Jie.'
        linea_convertida = sanitizador.convertir_comillas_a_rayas(linea_raw)
        self.assertIn("\n\n—You seem a little down today, Frank Wilde", linea_convertida)

        # ParserTexto trailing dialogue con <em> previo
        _, db_personajes, db_sitios = self.studio.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")
        parser = ParserTexto(db_personajes, db_sitios, self.studio.verbos_dialogo)
        texto_mixto = "El hombre respiró hondo. <em>Era el fin</em> —Todo ha terminado —susurró."
        elems = parser.parsear_capitulo(texto_mixto)
        self.assertGreaterEqual(len(elems), 2, "El diálogo posterior debe segmentarse en un elemento separado")
        self.assertEqual(elems[-1].tipo, "dialogo")
        self.assertFalse(elems[-1].contenido_html.endswith("</em>"), "No debe haber tags </em> huérfanos al final del diálogo")

    def test_06_escala_grito_and_escala_solemne_coexistence(self) -> None:
        """Verifica que bloques épicos solemnes (>= 23 palabras) contengan tanto escala-grito como escala-solemne, y CSS tenga !important."""
        _, db_personajes, db_sitios = self.studio.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")
        parser = ParserTexto(db_personajes, db_sitios, self.studio.verbos_dialogo)
        texto_epico = (
            "⟦E:Revelacion⟧«Cuando las sombras cubran la totalidad del reino caído y los antiguos dioses despierten de su letargo abismal, "
            "ningún mortal podrá escapar al juicio irrevocable del verdadero creador de la eternidad.»⟦/E⟧"
        )
        elems = parser.parsear_capitulo(texto_epico)
        self.assertEqual(len(elems), 1)
        html_epico = elems[0].contenido_html or ""
        self.assertIn("escala-grito", html_epico, "Debe preservar escala-grito para compatibilidad de tests")
        self.assertIn("escala-solemne", html_epico, "Debe añadir escala-solemne para sobreescritura visual solemne")

        # Verificar que el CSS modular tenga !important en .escala-solemne
        from core.generador_html import GeneradorHTML
        css_content = GeneradorHTML.leer_css_base_texto(self.base_dir / "global_db" / "css")
        match_solemne = re.search(r"\.escala-solemne\s*\{([^}]+)\}", css_content)
        self.assertIsNotNone(match_solemne)
        solemne_body = match_solemne.group(1)
        self.assertIn("font-size: 1.18rem !important", solemne_body)
        self.assertIn("line-height: 1.55 !important", solemne_body)

    def test_07_somatic_voice_acotacion_detection(self) -> None:
        """Verifica que acotaciones somáticas ('la voz de... se apagó') sean reconocidas y no dupliquen verbos."""
        nlp = GestorDialogoNLP(self.studio.repositorio.leer_personajes("no_soy_vasallo_del_dios_demonio") or {}, self.studio.verbos_dialogo)
        acotacion_somatica = "la voz de Frank Wilde se apagó"
        self.assertTrue(nlp.es_texto_acotacion(acotacion_somatica), "Debe reconocer acotación somática")

        linea_dialogo = "—Todo fue en vano —la voz de Frank Wilde se apagó."
        tokens = nlp.tokenizar_linea_dialogo(linea_dialogo)
        self.assertGreaterEqual(len(tokens), 2)
        self.assertEqual(tokens[0].tipo, "HABLA")
        self.assertEqual(tokens[1].tipo, "ACOTACION")
        self.assertIn("la voz de Frank Wilde se apagó", tokens[1].contenido)
        self.assertNotIn("dijo", tokens[1].contenido)

    def test_08_residual_comma_stripping_in_thoughts(self) -> None:
        """Verifica que la coma residual tras </em> en pensamientos ', pensó [Nombre].' se elimine limpiamente."""
        _, db_personajes, db_sitios = self.studio.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")
        parser = ParserTexto(db_personajes, db_sitios, self.studio.verbos_dialogo)
        texto_pensamiento = "<em>—¿Podría ser acaso que todo esto fuera un malentendido?</em>, pensó Ji Zhixiu."
        elems = parser.parsear_capitulo(texto_pensamiento)
        self.assertEqual(len(elems), 1)
        html_out = elems[0].contenido_html or ""
        self.assertIn('thought-badge', html_out)
        self.assertNotIn(",</em>", html_out, "No debe quedar coma antes del cierre </em>")
        self.assertNotIn("</em>,", html_out, "No debe quedar coma tras </em>")

    def test_09_contextual_universal_toponym_purge(self) -> None:
        """Verifica que topónimos e instituciones se purguen contextualmente de db_personajes sin hardcoding."""
        db_mock: Dict[str, Any] = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "rol": "protagonista"
            },
            "ji_zhixiu": {
                "nombre_mostrar": "Ji Zhixiu",
                "rol": "cazadora"
            },
            "azir": {
                "nombre_mostrar": "Azir",
                "rol": "desconocido"
            },
            "ciudad_norzin": {
                "nombre_mostrar": "Ciudad Norzin",
                "rol": "desconocido"
            },
            "el_centro": {
                "nombre_mostrar": "El Centro",
                "rol": "desconocido"
            }
        }

        texto_contexto = (
            "En toda Azir no existía un poder semejante. Los viajeros transitaban por el centro "
            "sin prestar atención a los letreros. Lin Jie dijo que abriría la librería al amanecer, "
            "mientras Ji Zhixiu desenvainó su espada."
        )

        db_limpia, modificado = DescubridorOffline.purgar_entidades_polucionadas(db_mock, texto_contexto)
        self.assertTrue(modificado, "Debe reportar que la base de datos fue modificada")
        self.assertNotIn("azir", db_limpia)
        self.assertNotIn("ciudad_norzin", db_limpia)
        self.assertNotIn("el_centro", db_limpia)
        self.assertIn("lin_jie", db_limpia)
        self.assertIn("ji_zhixiu", db_limpia)


if __name__ == "__main__":
    unittest.main()
