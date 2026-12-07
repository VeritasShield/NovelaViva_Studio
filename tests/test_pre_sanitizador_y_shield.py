"""
tests/test_pre_sanitizador_y_shield.py - Pruebas para pre-sanitizador y escudo DOM (<= 350 LOC).
"""

import unittest
from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
from core.parser_modelos import ElementoTexto, PATRON_CIERRE_PENSO_DUAL
from core.validador_auditorias_dom import AuditoriasDOM
from core.parser_texto import ParserTexto


class TestPreSanitizadorYShield(unittest.TestCase):
    """Pruebas unitarias del pre-sanitizador universal y del escudo de auditorías DOM."""

    def setUp(self) -> None:
        self.db_personajes = {
            "lin_jie": {
                "nombre_mostrar": "Lin Jie",
                "alias": ["dueño de la librería", "señor Lin"],
                "genero": "M",
                "color_texto": "#fef08a",
                "color_fondo": "rgba(30, 27, 75, 0.4)",
                "color_borde": "rgba(254, 240, 138, 0.4)",
                "emoji": "☕",
                "css_alias": "lin"
            },
            "ji_zhixiu": {
                "nombre_mostrar": "Ji Zhixiu",
                "alias": ["cazadora", "señorita Zhixiu"],
                "genero": "F",
                "color_texto": "#fca5a5",
                "color_fondo": "rgba(69, 10, 10, 0.4)",
                "color_borde": "rgba(239, 68, 68, 0.4)",
                "emoji": "🩸",
                "css_alias": "jzx"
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

    def test_01_sanitizar_acotacion_con_raya_espuria(self) -> None:
        """Regla 1: Limpia raya espuria antes de antropónimo en acotaciones."""
        raw = "—¿Qué ocurre? —preguntó —Lin Jie con serenidad."
        limpio = sanitizar_rayas_espurias_y_asteriscos(raw)
        self.assertNotIn("—Lin Jie", limpio)
        self.assertIn("—preguntó Lin Jie", limpio)

        raw2 = "—Es verdad —señaló —Ji Zhixiu con firmeza."
        limpio2 = sanitizar_rayas_espurias_y_asteriscos(raw2)
        self.assertNotIn("—Ji Zhixiu", limpio2)
        self.assertIn("—señaló Ji Zhixiu", limpio2)

    def test_02_sanitizar_conectores_con_raya_espuria(self) -> None:
        """Regla 2: Limpia raya antepuesta tras conectores, comas y preposiciones."""
        raw = "Tras investigar, —Lin Jie descubrió la verdad de —Ji Zhixiu."
        limpio = sanitizar_rayas_espurias_y_asteriscos(raw)
        self.assertNotIn(", —Lin Jie", limpio)
        self.assertNotIn("de —Ji Zhixiu", limpio)
        self.assertIn("Tras investigar, Lin Jie", limpio)
        self.assertIn("de Ji Zhixiu", limpio)

    def test_03_sanitizar_inicio_narrativa_con_raya_y_verbo_no_habla(self) -> None:
        """Regla 3 (Ley 3A Universal): Remueve raya espuria al inicio de narrativa con verbo no dicendi."""
        raw1 = "—Lin Jie había oído hablar de esto con anterioridad."
        limpio1 = sanitizar_rayas_espurias_y_asteriscos(raw1)
        self.assertEqual(limpio1, "Lin Jie había oído hablar de esto con anterioridad.")

        raw2 = "—Ji Zhixiu sabía que el peligro era inminente."
        limpio2 = sanitizar_rayas_espurias_y_asteriscos(raw2)
        self.assertEqual(limpio2, "Ji Zhixiu sabía que el peligro era inminente.")

        # Asegura que el diálogo genuino con acotación no se rompa
        dialogo = "—Lin Jie, ten cuidado —advirtió la joven."
        self.assertEqual(sanitizar_rayas_espurias_y_asteriscos(dialogo), dialogo)

    def test_04_sanitizar_cierre_corrupto_y_asteriscos(self) -> None:
        """Reglas 4 y 5: Cierre corrupto con raya y conversión de asteriscos a <em>."""
        raw = "ninguna pista —. *Esta situación parece un tanto seria...*"
        limpio = sanitizar_rayas_espurias_y_asteriscos(raw)
        self.assertNotIn("—.", limpio)
        self.assertIn("ninguna pista.", limpio)
        self.assertIn("<em>Esta situación parece un tanto seria...</em>", limpio)

    def test_05_patron_cierre_penso_dual_con_verbo_somatico(self) -> None:
        """PATRON_CIERRE_PENSO_DUAL captura cláusulas somáticas intermedias antes de pensar."""
        texto = "<em>Esta situación parece un tanto seria.</em> —frunció el ceño Lin Jie mientras pensaba para sus adentros."
        m = PATRON_CIERRE_PENSO_DUAL.search(texto)
        self.assertIsNotNone(m)
        self.assertIn("Lin Jie", m.group(0))

    def test_06_prioridad_cero_etiquetado_directo_pensamiento(self) -> None:
        """Parser procesa prioridad 0 para ⟦P:lin_jie|texto⟧ generando badge y <em>."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.verbos_dialogo)
        texto = "⟦P:lin_jie|Esta situación parece un tanto seria.⟧"
        elementos = parser.parsear_capitulo(texto)
        self.assertEqual(len(elementos), 1)
        html = elementos[0].contenido_html
        self.assertIn("thought-badge", html)
        self.assertIn("Lin Jie", html)
        self.assertIn("<em>Esta situación parece un tanto seria.</em>", html)

    def test_07_prioridad_cero_etiquetado_directo_dialogo(self) -> None:
        """Parser procesa prioridad 0 para ⟦H:lin_jie⟧ atribuyendo el diálogo."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.verbos_dialogo)
        texto = "⟦H:lin_jie⟧—Todo saldrá bien según lo planeado."
        elementos = parser.parsear_capitulo(texto)
        self.assertEqual(len(elementos), 1)
        res = elementos[0]
        self.assertEqual(res.personaje_id, "lin_jie")
        self.assertIn("c-texto-lin", res.contenido_html)
        self.assertIn("Lin Jie", res.contenido_html)

    def test_08_auditoria_dom_split_acotacion_reparacion(self) -> None:
        """Auditoría 1: Repara acotación escindida donde el sujeto quedó en span de habla."""
        html_corrupto = (
            '—¿Qué te trae por aquí? '
            '<span class="acotacion">—preguntó—</span> '
            '<span class="dialogo-habla">Lin Jie con una sonrisa.</span>'
        )
        elem = ElementoTexto(
            tipo="dialogo",
            contenido_raw="—¿Qué te trae por aquí? —preguntó— Lin Jie con una sonrisa.",
            contenido_html=html_corrupto,
            personaje_id="__ROL_ANONIMO__"
        )
        elementos = AuditoriasDOM.ejecutar_auditorias([elem], self.db_personajes)
        self.assertEqual(len(elementos), 1)
        res = elementos[0]
        self.assertEqual(res.personaje_id, "lin_jie")
        self.assertIn("—preguntó", res.contenido_html)
        self.assertIn("Lin Jie", res.contenido_html)
        self.assertIn("con una sonrisa.", res.contenido_html)
        self.assertNotIn("—preguntó—", res.contenido_html)

    def test_09_auditoria_dom_narrativa_disfrazada_de_dialogo(self) -> None:
        """Auditoría 2: Rescata párrafos narrativos estructurados erróneamente como diálogo."""
        raw = '—Lin Jie había oído hablar de esto antes y asintió.'
        elem = ElementoTexto(
            tipo="dialogo",
            contenido_raw=raw,
            contenido_html=raw,
            personaje_id="__ROL_ANONIMO__"
        )
        elementos = AuditoriasDOM.ejecutar_auditorias([elem], self.db_personajes)
        self.assertEqual(len(elementos), 1)
        res = elementos[0]
        self.assertEqual(res.tipo, "parrafo")
        self.assertFalse(res.contenido_html.startswith("—"))
        self.assertIn("Lin Jie había oído hablar de esto", res.contenido_html)

    def test_10_auditoria_dom_narrativa_con_dos_puntos_atribuye_siguiente_dialogo(self) -> None:
        """Auditoría 2: Narrativa que introduce habla con ':' atribuye el siguiente turno."""
        raw1 = '—Lin Jie asintió y se aclaró la garganta:'
        raw2 = '<p class="linea-dialogo">—<span class="dialogo-habla">En efecto, las cosas son así.</span></p>'
        narr = ElementoTexto(
            tipo="dialogo",
            contenido_raw=raw1,
            contenido_html=raw1,
            personaje_id="__ROL_ANONIMO__"
        )
        dial = ElementoTexto(
            tipo="dialogo",
            contenido_raw='—En efecto, las cosas son así.',
            contenido_html=raw2,
            personaje_id="__ROL_ANONIMO__"
        )
        elementos = AuditoriasDOM.ejecutar_auditorias([narr, dial], self.db_personajes)
        self.assertEqual(len(elementos), 2)
        self.assertEqual(elementos[0].tipo, "parrafo")
        self.assertEqual(elementos[1].tipo, "dialogo")
        self.assertEqual(elementos[1].personaje_id, "lin_jie")
        self.assertIn("c-texto-lin", elementos[1].contenido_html)

    def test_11_auditoria_dom_limpieza_residuos(self) -> None:
        """Auditoría 3: Elimina residuos de ⟦P:...⟧ o asteriscos sin convertir en el DOM."""
        raw = 'Texto normal con ⟦P:lin_jie|pensamiento residual⟧ y *otro residuo*.'
        elem = ElementoTexto(
            tipo="parrafo",
            contenido_raw=raw,
            contenido_html=raw,
            personaje_id=None
        )
        elementos = AuditoriasDOM.ejecutar_auditorias([elem], self.db_personajes)
        res_html = elementos[0].contenido_html
        self.assertNotIn("⟦P:", res_html)
        self.assertNotIn("*otro residuo*", res_html)
        self.assertIn("<em>otro residuo</em>", res_html)

    def test_12_sanitizar_dos_puntos_con_dialogo_pegado(self) -> None:
        """Regla 1 (Separar dos puntos): 'decepción: —Sí, fracasé' -> 'decepción:\n\n—Sí, fracasé'."""
        raw = "murmurando con ira y decepción: —Sí, fracasé..."
        limpio = sanitizar_rayas_espurias_y_asteriscos(raw)
        self.assertEqual(limpio, "murmurando con ira y decepción:\n\n—Sí, fracasé...")

    def test_13_sanitizar_raya_tras_em_antes_de_cognitivo(self) -> None:
        """Regla 6: Elimina raya espuria entre </em> y verbo somático/cognitivo."""
        raw = "<em>Esta situación parece seria.</em> —frunció el ceño Lin Jie mientras pensaba."
        limpio = sanitizar_rayas_espurias_y_asteriscos(raw)
        self.assertEqual(limpio, "<em>Esta situación parece seria.</em> frunció el ceño Lin Jie mientras pensaba.")

    def test_14_auditoria_dom_limpia_cola_dijo_duplicada(self) -> None:
        """Auditoría 1: Elimina acotación duplicada '—dijo [...].' al final si ya se reparó la acotación."""
        html_duplicado = (
            '—¿Qué te trae por aquí? '
            '<span class="acotacion">—preguntó—</span> '
            '<span class="dialogo-habla">Lin Jie con calma.</span>'
            '<span class="acotacion">—dijo <span class="c-tag c-lin">[ ☕ Lin Jie ]</span>.</span>'
        )
        elem = ElementoTexto(
            tipo="dialogo",
            contenido_raw=html_duplicado,
            contenido_html=html_duplicado,
            personaje_id="__ROL_ANONIMO__"
        )
        elementos = AuditoriasDOM.ejecutar_auditorias([elem], self.db_personajes)
        self.assertEqual(len(elementos), 1)
        res = elementos[0]
        self.assertNotIn("—dijo", res.contenido_html)
        self.assertIn("—preguntó", res.contenido_html)

    def test_15_sanitizar_multi_h_y_colon_desacople(self) -> None:
        """Separa : ⟦H:id⟧ — y marcadores ⟦H:id⟧ encadenados en una misma línea."""
        raw = "observó las manchas: ⟦H:lin_jie⟧ —Ya lo has cumplido. ⟦H:lin_jie⟧ —Sí."
        limpio = sanitizar_rayas_espurias_y_asteriscos(raw)
        self.assertIn("observó las manchas:\n\n⟦H:lin_jie⟧ —Ya lo has cumplido.", limpio)
        self.assertIn("\n\n⟦H:lin_jie⟧ —Sí.", limpio)

    def test_16_sanitizar_narrativa_tras_guion_cierre_y_comillas(self) -> None:
        """Separa narrativa tras guion cerrado y convierte comillas latinas a guiones estándar."""
        raw1 = "—Ya lo has cumplido. —Todo tipo de pensamientos acudieron a su mente."
        limpio1 = sanitizar_rayas_espurias_y_asteriscos(raw1)
        self.assertEqual(limpio1, "—Ya lo has cumplido.\n\nTodo tipo de pensamientos acudieron a su mente.")

        raw2 = "«De acuerdo», asintió Lin Jie."
        limpio2 = sanitizar_rayas_espurias_y_asteriscos(raw2)
        self.assertEqual(limpio2, "—De acuerdo —asintió Lin Jie.")

    def test_17_sanitizar_respuestas_manchas_y_pensamiento_tras_si(self) -> None:
        """Desacopla pensamiento pegado tras '—Sí.' y formatea respuestas de manchas a «...»."""
        raw = "⟦H:lin_jie⟧ —Sí. Solo buenas vibras, es directo y conciso."
        limpio = sanitizar_rayas_espurias_y_asteriscos(raw)
        self.assertEqual(limpio, "«Sí.»\n\n<em>Solo buenas vibras, es directo y conciso.</em>")

        raw_m = "Las manchas de agua formaron un «No»."
        limpio_m = sanitizar_rayas_espurias_y_asteriscos(raw_m)
        self.assertEqual(limpio_m.strip(), "«No.»")

    def test_18_patron_penso_dual_pre_narrativa_y_subordinada(self) -> None:
        """PATRON_CIERRE_PENSO_DUAL desglosa pre-narrativa, pensamiento y subordinada en 3 párrafos."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.verbos_dialogo)
        texto = "Lin Jie suspiró aliviado. <em>Esto debería ser todo el negocio por hoy,</em> pensó Lin Jie para sus adentros mientras observaba la lluvia torrencial afuera."
        elementos = parser.parsear_capitulo(texto)
        self.assertEqual(len(elementos), 3)
        self.assertIn("Lin Jie suspiró aliviado", elementos[0].contenido_html)
        self.assertIn("thought-badge", elementos[1].contenido_html)
        self.assertIn("Lin Jie", elementos[1].contenido_html)
        self.assertIn("Esto debería ser todo el negocio por hoy.", elementos[1].contenido_html)
        self.assertIn("observaba la lluvia torrencial afuera.", elementos[2].contenido_html)

    def test_19_in_place_appellative_replacement_y_eviccion_escena(self) -> None:
        """Sustituye apelativos descriptivos in-situ y desaloja personaje saliente de la escena."""
        db_p = dict(self.db_personajes)
        db_p["frank_wilde"] = {
            "nombre_mostrar": "Frank Wilde", "alias": ["el anciano", "viejo Wil"], "genero": "M",
            "color_texto": "#93c5fd", "color_fondo": "rgba(30,58,138,0.4)", "color_borde": "rgba(96,165,250,0.4)",
            "emoji": "🐍", "css_alias": "frank"
        }
        parser = ParserTexto(db_p, self.db_sitios, self.verbos_dialogo)
        texto = "⟦H:frank_wilde⟧ —Estarás complacido —comentó el anciano con una sonrisa antes de abandonar la librería."
        elementos = parser.parsear_capitulo(texto)
        self.assertEqual(len(elementos), 1)
        html = elementos[0].contenido_html
        self.assertIn("—comentó <span class=\"c-tag c-frank\">[ 🐍 Frank Wilde ]</span> con una sonrisa", html)
        self.assertNotIn("el anciano", html)
        self.assertNotIn("frank_wilde", parser.personajes_en_escena_actual)
        self.assertNotIn("frank_wilde", parser.dialogo_nlp.interlocutores_activos)

    def test_20_purga_entidades_colectivas_y_soberano_juez(self) -> None:
        """purgar_entidades_polucionadas elimina 'grupo_de_cazadores' y 'soberano_juez' de la DB."""
        from core.ia_descubrimiento_offline import DescubridorOffline
        db_polluted = {
            "lin_jie": {"nombre_mostrar": "Lin Jie", "genero": "M"},
            "grupo_de_cazadores": {"nombre_mostrar": "Grupo de Cazadores", "genero": "M"},
            "soberano_juez": {"nombre_mostrar": "Soberano Juez", "genero": "M"}
        }
        db_clean, modificado = DescubridorOffline.purgar_entidades_polucionadas(db_polluted)
        self.assertTrue(modificado)
        self.assertIn("lin_jie", db_clean)
        self.assertNotIn("grupo_de_cazadores", db_clean)
        self.assertNotIn("soberano_juez", db_clean)


if __name__ == "__main__":
    unittest.main()
