"""
test_double_check_and_fx_fixes.py - Suite de pruebas unitarias para las 6 reglas de
ValidadorDobleCheck, NLP de Diálogo, Pensamientos y correcciones de Estudio FX.
"""

import json
import tempfile
import unittest
from pathlib import Path

from core.nlp_pensamientos_y_cajas import GestorPensamientosYCajasNLP
from core.nlp_dialogo import GestorDialogoNLP, PATRON_IDIOMAS_SOMATICOS_BLOQUEADOS
from core.parser_texto import ParserTexto, ElementoTexto
from core.validador_doble_check import ValidadorDobleCheck


class TestDoubleCheckAndFxFixes(unittest.TestCase):
    """Pruebas unitarias de las 6 reglas de endurecimiento lingüístico y FX."""

    def setUp(self) -> None:
        self.db_personajes = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "alias": ["dueño de la librería", "señor Lin", "maestro Lin"],
                "genero": "M",
                "color_texto": "#fef08a",
                "color_fondo": "rgba(30, 27, 75, 0.4)",
                "color_borde": "rgba(254, 240, 138, 0.4)",
                "emoji": "☕"
            },
            "ji_zhixiu": {
                "nombre_mostrar": "Ji Zhixiu",
                "alias": ["cazadora", "señorita Zhixiu", "la joven"],
                "genero": "F",
                "color_texto": "#fca5a5",
                "color_fondo": "rgba(69, 10, 10, 0.4)",
                "color_borde": "rgba(239, 68, 68, 0.4)",
                "emoji": "🩸"
            }
        }
        self.db_sitios = {}
        self.verbos_dialogo = {
            "categorias": {
                "declaracion": ["dijo", "afirmó", "aseguró", "señaló"],
                "pregunta": ["preguntó", "inquirió", "indagó"]
            },
            "somatico": {
                "partes_cuerpo": ["rostro", "garganta", "cabeza", "mirada"],
                "raices_verbos_voz": ["alz", "aclar"]
            }
        }

    def test_01_gemini_tier_thought_isolation(self) -> None:
        """Regla 1: Tier Gemini preserva *...* sin inventar pensamientos por 'sin duda' ni sándwich."""
        gestor_pens = GestorPensamientosYCajasNLP(self.db_sitios)
        texto_gemini = (
            "Y la única hija de Ji Bonong, Ji Zhixiu, era sin duda una joven de cuna noble y altiva.\n\n"
            "Ella exhaló un suspiro. *¡Uf, con suerte esto significa perdón!* Ji Zhixiu aceptó la taza de té."
        )
        # Modo Gemini activo
        resultado = gestor_pens.procesar_pensamientos(texto_gemini, pov_actual_id="lin_jie", es_tier_gemini=True)
        # 'sin duda' no debe ser envuelto en <em>
        self.assertNotIn("<em>Y la única hija", resultado)
        self.assertNotIn("<em>era sin duda", resultado)
        # Asterisco debe convertirse a <em>
        self.assertIn("<em>¡Uf, con suerte esto significa perdón!</em>", resultado)
        # La acción posterior no debe ser absorbida en el <em>
        self.assertIn("</em> Ji Zhixiu aceptó la taza de té.", resultado)

    def test_02_blacklisted_somatic_idioms(self) -> None:
        """Regla 3: 'se aclaró la garganta' y 'alzó el rostro' bloqueados como verbos dicendi."""
        self.assertTrue(PATRON_IDIOMAS_SOMATICOS_BLOQUEADOS.search("se aclaró la garganta"))
        self.assertTrue(PATRON_IDIOMAS_SOMATICOS_BLOQUEADOS.search("Ella alzó el rostro con evidente remordimiento"))
        self.assertTrue(PATRON_IDIOMAS_SOMATICOS_BLOQUEADOS.search("alzó la cabeza y sonrió"))

        gestor_diag = GestorDialogoNLP(self.db_personajes, self.verbos_dialogo)
        # Si la acotación es un modismo somático, resolver_acotacion_dialogo no debe asignar verbo 'alzó' o 'aclaró'
        pid, verbo = gestor_diag.resolver_acotacion_dialogo("alzó el rostro con evidente remordimiento")
        self.assertIsNone(verbo)

    def test_03_introductory_gender_pronoun_audit(self) -> None:
        """Regla 2B: 'Ella alzó el rostro...' se atribuye a la mujer activa, no a Lin Jie previo."""
        gestor_diag = GestorDialogoNLP(self.db_personajes, self.verbos_dialogo)
        gestor_diag.interlocutores_activos = ["lin_jie", "ji_zhixiu"]
        parrafo = "Lin Jie le entregó la taza de té caliente. Ella alzó el rostro con evidente remordimiento:"
        intro = gestor_diag.detectar_introduccion_habla(parrafo)
        self.assertIsNotNone(intro)
        pid, verbo = intro
        self.assertEqual(pid, "ji_zhixiu")
        self.assertEqual(verbo, "dijo")

    def test_04_continuous_multi_paragraph_speech(self) -> None:
        """Regla 4: Múltiples párrafos continuos de relato suspenden Ping-Pong con conectores/elipsis."""
        parser = ParserTexto(
            db_personajes=self.db_personajes,
            db_sitios_y_sistemas=self.db_sitios,
            verbos_dialogo=self.verbos_dialogo,
            gestor_ia=None
        )
        parser._preparar_alias_personajes()
        parser.dialogo_nlp.interlocutores_activos = ["lin_jie", "ji_zhixiu"]
        parser.dialogo_nlp.ultimo_hablante = "ji_zhixiu"

        linea_1 = "—Estuve batallando continuamente con él durante dos días —afirmó Ji Zhixiu."
        l1_rec, p1 = parser.procesar_linea_dialogo(linea_1, linea_siguiente="—Ayer, tras pagar...")
        self.assertEqual(p1, "ji_zhixiu")
        parser.consecutivos_narracion = 0

        linea_2 = "—Ayer, tras pagar un precio altísimo y propinarle un asalto despiadado de cinco horas, destruí su cuartel..."
        l2_rec, p2 = parser.procesar_linea_dialogo(linea_2, linea_siguiente="—Sin embargo, solo entonces...")
        self.assertEqual(p2, "ji_zhixiu")
        parser.consecutivos_narracion = 0

        linea_3 = "—Sin embargo, solo entonces comprendí que había abandonado a sus camaradas y huido en solitario."
        l3_rec, p3 = parser.procesar_linea_dialogo(linea_3)
        self.assertEqual(p3, "ji_zhixiu")

    def test_05_absolute_vocative_veto(self) -> None:
        """Regla 2A: Veto vocativo absoluto: Lin Jie nunca puede ser el emisor de 'señor Lin'."""
        parser = ParserTexto(
            db_personajes=self.db_personajes,
            db_sitios_y_sistemas=self.db_sitios,
            verbos_dialogo=self.verbos_dialogo,
            gestor_ia=None
        )
        parser._preparar_alias_personajes()
        parser.dialogo_nlp.interlocutores_activos = ["lin_jie", "ji_zhixiu"]
        parser.dialogo_nlp.ultimo_hablante = "lin_jie"

        linea_vocativo = "—Lo siento, señor Lin, me volví complaciente."
        # Forzar candidato inicial erróneo 'lin_jie' vía hablante_pendiente_intro
        parser.hablante_pendiente_intro = ("lin_jie", "dijo")
        l_rec, p_final = parser.procesar_linea_dialogo(linea_vocativo)
        # El veto vocativo debe forzar corrección a ji_zhixiu
        self.assertEqual(p_final, "ji_zhixiu")
        self.assertIn("c-ji", l_rec)
        self.assertNotIn("c-lin", l_rec)

    def test_06_late_pipeline_cleanups_and_title_translation(self) -> None:
        """Regla 5: Compuerta final purga notas falsas y traduce títulos en inglés."""
        elementos = [
            ElementoTexto(tipo="h1", contenido_raw="# Capítulo 11: Love Is A Battlefield", contenido_html="<h1>Capítulo 11: Love Is A Battlefield</h1>", metadata={"titulo": "Capítulo 11: Love Is A Battlefield"}),
            ElementoTexto(tipo="editor_note", contenido_raw="Nota", contenido_html='<div class="editor-note">Los secretos de este lugar trascienden la comprensión humana.</div>')
        ]
        notas_editor = ["Los secretos de este lugar trascienden la comprensión humana."]
        vinetas = []

        elem_proc, notas_proc, _ = ValidadorDobleCheck.limpiar_elementos_finales(
            elementos=elementos,
            notas_editor=notas_editor,
            vinetas=vinetas,
            permitir_genericas=False
        )
        self.assertEqual(len(notas_proc), 0)
        self.assertEqual(len(elem_proc), 1)
        self.assertIn("El amor es un campo de batalla", elem_proc[0].contenido_html)
        self.assertIn("El amor es un campo de batalla", elem_proc[0].metadata["titulo"])

    def test_07_api_efectos_gatillos_fallback(self) -> None:
        """Regla 6: API de efectos soporta palabras_gatillo y contexto_requerido de Gemini."""
        from ui.api.efectos import aprobar_propuesta_fx, CatalogoFXResponse
        from main import StudioEngine

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = Path(tmp_dir)
            global_db = tmp_p / "global_db"
            global_db.mkdir(parents=True)
            propuestas_file = global_db / "lexico_efectos_propuestas.json"
            lexico_file = global_db / "lexico_efectos.json"

            propuesta = {
                "id_efecto": "rayo_abismal_test",
                "clases_aplicar": ["fx-rayo-abismal"],
                "palabras_gatillo": ["rayo negro", "trueno abisal"],
                "contexto_requerido": "cuando el cielo se rasga con energía oscura",
                "descripcion": "Efecto eléctrico negro"
            }
            propuestas_file.write_text(json.dumps([propuesta], ensure_ascii=False), encoding="utf-8")
            lexico_file.write_text(json.dumps({"reglas_combinadas": []}), encoding="utf-8")

            engine = StudioEngine()
            engine.biblioteca_path = tmp_p / "biblioteca"
            engine.global_db_path = global_db

            resp = aprobar_propuesta_fx("rayo_abismal_test", engine=engine)
            self.assertEqual(resp.status, "ok")

            usuario_file = global_db / "lexico_efectos_usuario.json"
            self.assertTrue(usuario_file.is_file())
            datos_usr = json.loads(usuario_file.read_text(encoding="utf-8"))
            reglas = datos_usr.get("reglas_combinadas", [])
            self.assertEqual(len(reglas), 1)
            self.assertEqual(reglas[0]["frases_o_palabras_dialogo"], ["rayo negro", "trueno abisal"])
            self.assertEqual(reglas[0]["contexto_previo_requerido"], ["cuando el cielo se rasga con energía oscura"])

            datos_base = json.loads(lexico_file.read_text(encoding="utf-8"))
            self.assertEqual(datos_base.get("reglas_combinadas", []), [])
            self.assertTrue(
                any(r.get("id_efecto") == "rayo_abismal_test" for r in engine.lexico_efectos.get("reglas_combinadas", []))
            )


if __name__ == "__main__":
    unittest.main()
