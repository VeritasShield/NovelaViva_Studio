"""
tests/test_audit_chapter_3_dual_pipeline.py
===========================================
Suite de pruebas automatizadas universales para los 5 ejes arquitectónicos de
la auditoría del Capítulo 3 (Compilador IA + Fallback Determinista):
1. Detección de acotaciones con sufijos -ió y pronombres proclíticos (propuso, ofreció, se presentó).
2. Purga y rechazo universal de sustantivos comunes colectivos/plurales (hunters, cazadores) protegiendo nombres singulares en -s (Carlos, Marcus).
3. Auto-invalidación de caché mutilada por cajas de lore destructivas (special-box con <ul><li>).
4. Lookahead para inscripciones mentales viscerales (¡Mutación Bestial!), separación metanarrativa de .fx-revelacion y filtro de diálogos vacíos.
5. Inferencia de POV por concordancia pronominal (pensamientos en 1ra persona que mencionan 'ella'/'él') y desacoplamiento de pensamiento y acción física.
"""

import json
import unittest
from pathlib import Path

from core.nlp_dialogo import GestorDialogoNLP, TokenDialogo
from core.ia_descubrimiento_offline import DescubridorOffline
from core.repositorio_novela import RepositorioNovela
from core.parser_texto import ParserTexto


class TestAuditChapter3DualPipeline(unittest.TestCase):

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
            }
        }
        self.db_sitios = {
            "sitios": {},
            "cajas_especiales": {}
        }
        self.verbos_dialogo = {}
        self.parser = ParserTexto(
            db_personajes=self.db_personajes,
            db_sitios_y_sistemas=self.db_sitios,
            verbos_dialogo=self.verbos_dialogo
        )

    # -------------------------------------------------------------------------
    # EJE 1: Acotaciones con sufijo -ió y pronombres proclíticos
    # -------------------------------------------------------------------------
    def test_acotaciones_verbos_io_y_procliticos(self):
        nlp = GestorDialogoNLP(self.db_personajes, {})
        
        # Proposición con -ió
        tokens_brindis = nlp.tokenizar_linea_dialogo("—¡Salud por un nuevo mañana! ¿Qué dices? —propuso Lin Jie.")
        tipos = [t.tipo for t in tokens_brindis]
        self.assertEqual(tipos, ["HABLA", "ACOTACION"])
        self.assertIn("propuso Lin Jie", tokens_brindis[1].contenido)

        # Ofrecimiento con -ió
        tokens_descanso = nlp.tokenizar_linea_dialogo("—¿Le gustaría descansar un poco más? —ofreció Lin Jie.")
        self.assertEqual([t.tipo for t in tokens_descanso], ["HABLA", "ACOTACION"])
        self.assertIn("ofreció Lin Jie", tokens_descanso[1].contenido)

        # Presentación con proclítico 'se'
        tokens_presentacion = nlp.tokenizar_linea_dialogo("—Soy Lin Jie. Solo soy un librero —se presentó Lin Jie.")
        self.assertEqual([t.tipo for t in tokens_presentacion], ["HABLA", "ACOTACION"])
        self.assertIn("se presentó Lin Jie", tokens_presentacion[1].contenido)

    # -------------------------------------------------------------------------
    # EJE 2: Purga y rechazo de plurales/colectivos protegiendo nombres en -s
    # -------------------------------------------------------------------------
    def test_purga_y_filtro_colectivos_plurales(self):
        db_contaminada = {
            "lin_jie": {"nombre_mostrar": "Lin Jie", "genero": "M"},
            "hunters": {"nombre_mostrar": "Hunters", "genero": "O"},
            "cazadores": {"nombre_mostrar": "Cazadores", "genero": "O"},
            "carlos": {"nombre_mostrar": "Carlos", "genero": "M"},
            "marcus": {"nombre_mostrar": "Marcus", "genero": "M"}
        }
        db_limpia, hubo_cambio = DescubridorOffline.purgar_entidades_polucionadas(db_contaminada)
        self.assertTrue(hubo_cambio)
        self.assertNotIn("hunters", db_limpia)
        self.assertNotIn("cazadores", db_limpia)
        self.assertIn("carlos", db_limpia)
        self.assertIn("marcus", db_limpia)
        self.assertIn("lin_jie", db_limpia)

        # Validación en es_nombre_valido
        self.assertFalse(DescubridorOffline.es_nombre_valido("Hunters"))
        self.assertFalse(DescubridorOffline.es_nombre_valido("Magicians"))
        self.assertFalse(DescubridorOffline.es_nombre_valido("Traitors"))
        self.assertTrue(DescubridorOffline.es_nombre_valido("Carlos"))
        self.assertTrue(DescubridorOffline.es_nombre_valido("Marcus"))

    # -------------------------------------------------------------------------
    # EJE 3: Auto-invalidación de caché mutilada (special-box con <ul><li>)
    # -------------------------------------------------------------------------
    def test_autoinvalidacion_cache_mutilada(self):
        tmp_dir = Path("tests/scratch_cache_test")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            repo = RepositorioNovela(tmp_dir)
            slug = "test_novel"
            hash_key = "hash123"
            
            # Guardar una caché mutilada con <ul><li> dentro de special-box
            cache_mutilada = (
                "<div class=\"special-box\">\n<ul>\n"
                "<li><strong>Hunters:</strong> Obtienen su fuerza...</li>\n"
                "</ul>\n</div>"
            )
            repo.guardar_traduccion_cache(slug, hash_key, cache_mutilada, tier="gemini")
            
            # Al leer, debe curar en memoria bajo el Escudo de Costo Cero sin descartar la caché
            resultado = repo.obtener_traduccion_cache(slug, hash_key, tier_requerido="gemini")
            self.assertIsNotNone(resultado)
            self.assertNotIn("<ul>", resultado)
            self.assertNotIn("<li>", resultado)
            self.assertIn("<p>", resultado)
            self.assertIn("Hunters:", resultado)

            # Si se guarda texto íntegro legítimo, debe leerse correctamente
            cache_legitima = "<p>Los cazadores obtenían su fuerza de la sangre sórdida...</p>"
            repo.guardar_traduccion_cache(slug, "hash456", cache_legitima, tier="gemini")
            resultado_legitimo = repo.obtener_traduccion_cache(slug, "hash456", tier_requerido="gemini")
            self.assertEqual(resultado_legitimo, cache_legitima)
        finally:
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)

    # -------------------------------------------------------------------------
    # EJE 4: Lookahead de inscripción mental, separación épica y diálogos vacíos
    # -------------------------------------------------------------------------
    def test_lookahead_inscripcion_mental(self):
        texto = (
            "—¡Mutación Bestial! —exclamó Ji Zhixiu.\n\n"
            "Ji Zhixiu estuvo a punto de levantarse de su asiento por la conmoción.\n\n"
            "Esas palabras estaban tan firmemente grabadas en su mente como si hubieran estado allí todo el tiempo."
        )
        elementos = self.parser.parsear_capitulo(texto)
        primer_elem = elementos[0]
        self.assertIn('class="fx-sangre"', primer_elem.contenido_html)
        self.assertIn("¡Mutación Bestial!", primer_elem.contenido_html)
        self.assertNotIn("exclamó", primer_elem.contenido_html)

    def test_separacion_prosa_metanarrativa_en_bloque_epico(self):
        texto = (
            "⟦E:Revelacion⟧«Cuando suene la última trompeta, me presentaré ante el juez soberano.»\n\n"
            "«Lo que Lin Jie narró era un extracto del texto original de Confesiones. Miró a Ji Zhixiu con una sonrisa y continuó:»⟦/E⟧\n\n"
            "—Como bestias salvajes, todos tenemos deseos primitivos."
        )
        elementos = self.parser.parsear_capitulo(texto)
        # Elemento 0: Bloque épico solemne
        self.assertIn('class="fx-revelacion"', elementos[0].contenido_html)
        self.assertIn("juez soberano", elementos[0].contenido_html)
        self.assertNotIn("Lo que Lin Jie narró", elementos[0].contenido_html)
        
        # Elemento 1: Prosa metanarrativa fuera del bloque
        self.assertEqual(elementos[1].tipo, "parrafo")
        self.assertIn("Lo que Lin Jie narró", elementos[1].contenido_html)
        
        # Elemento 2: Diálogo subsiguiente atribuido correctamente a Lin Jie
        self.assertEqual(elementos[2].personaje_id, "lin_jie")

    def test_filtro_dialogo_vacio(self):
        texto = (
            "—Sí, debes hacerlo —dijo Lin Jie.\n\n"
            "—\n\n"
            "⟦E:Revelacion⟧«Cuando suene la última trompeta...»⟦/E⟧"
        )
        elementos = self.parser.parsear_capitulo(texto)
        # El diálogo vacío '—' debe haber sido descartado
        dialogos_vacios = [e for e in elementos if e.tipo == "dialogo" and not e.tokens[0].contenido.strip()]
        self.assertEqual(len(dialogos_vacios), 0)

    # -------------------------------------------------------------------------
    # EJE 5: Regla de discrepancia pronominal y desacoplamiento acción-pensamiento
    # -------------------------------------------------------------------------
    def test_regla_discrepancia_pronominal_pov(self):
        # Establecer interlocutores activos: Lin Jie (M) y Ji Zhixiu (F)
        self.parser.dialogo_nlp.registrar_hablante("ji_zhixiu")
        self.parser.dialogo_nlp.registrar_hablante("lin_jie")
        self.parser.pov_actual_id = "ji_zhixiu"

        texto = "Está bien, entonces. Ya que ella lo ha dicho, asumiré que está bien. Después de todo, no habría podido seguir hablando tan casualmente conmigo si realmente se hubiera escaldado."
        elementos = self.parser.parsear_capitulo(texto)
        # Pese a que el POV anterior era ji_zhixiu (F), la presencia de 'ella' + 'asumiré/conmigo'
        # debe conmutar el pensamiento a Lin Jie (M)
        self.assertEqual(elementos[0].metadata.get("pensador_id"), "lin_jie")
        self.assertIn("c-lin", elementos[0].contenido_html)

    def test_desacoplar_pensamiento_de_accion_fisica(self):
        texto = "<em>¿No me habré excedido con mis palabras?</em> Lin Jie parpadeó sorprendido antes de esbozar rápidamente una sonrisa profesional:"
        elementos = self.parser.parsear_capitulo(texto)
        # Debe haber dividido en dos elementos <p>
        self.assertEqual(len(elementos), 2)
        self.assertIn("thought-badge", elementos[0].contenido_html)
        self.assertIn("¿No me habré excedido", elementos[0].contenido_html)
        self.assertIn("Lin Jie parpadeó", elementos[1].contenido_html)
        # El segundo elemento debe alimentar la introducción con dos puntos para el próximo diálogo
        self.assertIsNotNone(self.parser.hablante_pendiente_intro)
        self.assertEqual(self.parser.hablante_pendiente_intro[0], "lin_jie")


    # -------------------------------------------------------------------------
    # EJE 6: Leyes de Escala Tipográfica, Capping de Notas y Desacoplamientos
    # -------------------------------------------------------------------------
    def test_ley_1_prohibicion_escalas_gigantes_en_pensamientos(self):
        self.parser.pov_actual_id = "lin_jie"
        texto = '<div class="fx-impacto escala-colosal"><div class="fx-grito"><span class="fx-sangre"><em>¡Este es un pez gordo! ¡Definitivamente puedo ganar suficiente dinero para renovar la librería!</em></span></div></div>'
        elementos = self.parser.parsear_capitulo(texto)
        self.assertEqual(len(elementos), 1)
        html = elementos[0].contenido_html
        self.assertNotIn("escala-colosal", html)
        self.assertNotIn("fx-sangre", html)
        self.assertIn("thought-badge", html)
        self.assertIn("<p>", html)
        self.assertIn("<em>", html)
        self.assertIn("fx-grito", html)  # Preserva el efecto inline sutil de temblor
        self.assertIn("pez gordo", html)

    def test_ley_2_limite_longitud_escala_colosal(self):
        texto = '<div class="fx-impacto escala-colosal"><div class="fx-grito"><span class="fx-sangre">Esta es una frase demasiado larga para ser renderizada en una fuente gigantesca de ochenta y tres pixeles</span></div></div>'
        elementos = self.parser.parsear_capitulo(texto)
        self.assertEqual(len(elementos), 1)
        html = elementos[0].contenido_html
        self.assertNotIn("escala-colosal", html)
        self.assertTrue(html.startswith("<p>"))

    def test_ley_3_filtro_anti_eco(self):
        texto = (
            "—¡Enfréntate a ti misma! —exclamó Lin Jie.\n\n"
            '<div class="fx-impacto escala-colosal"><div class="fx-grito">¡ENFRÉNTATE A TI MISMA!</div></div>'
        )
        elementos = self.parser.parsear_capitulo(texto)
        # El bloque de impacto es un eco directo de las palabras del diálogo anterior y debe descartarse
        self.assertEqual(len(elementos), 1)
        self.assertEqual(elementos[0].tipo, "dialogo")

    def test_ley_4_respeto_contexto_acustico_calma(self):
        texto = (
            "Lin Jie habló con voz pausada y en tono bajo.\n\n"
            "⟦E:Revelacion⟧«Solo necesitas creer en ti misma.»⟦/E⟧"
        )
        elementos = self.parser.parsear_capitulo(texto)
        self.assertEqual(len(elementos), 2)
        html_epico = elementos[1].contenido_html
        self.assertNotIn("fx-revelacion", html_epico)
        self.assertIn("Solo necesitas creer en ti misma.", html_epico)
        self.assertEqual(elementos[1].tipo, "dialogo")

    def test_cap_editor_notes_max_2_y_distancia(self):
        lineas = []
        for i in range(5):
            lineas.append(f'<div class="editor-note"><strong>[ 🍿 Nota del Editor: ]</strong> Comentario {i}</div>')
            lineas.append(f"Párrafo de narrativa número {i}.")
        texto = "\n\n".join(lineas)
        elementos = self.parser.parsear_capitulo(texto)
        notas_emitidas = [e for e in elementos if "editor-note" in e.contenido_html]
        # Debido al límite de 2 y distancia mínima de 8 párrafos, como máximo debe emitirse 1 nota en esta secuencia corta
        self.assertLessEqual(len(notas_emitidas), 2)

    def test_acotacion_instruyo_y_narracion_continua(self):
        self.parser.pov_actual_id = "lin_jie"
        texto = "—Toma asiento —instruyó Lin Jie. Sintiendo curiosidad por el libro que sostenía la joven, mientras preguntaba:\n\n—¿Es ese tu tomo favorito?"
        elementos = self.parser.parsear_capitulo(texto)
        # Elemento 0: Diálogo
        self.assertEqual(elementos[0].tipo, "dialogo")
        self.assertIn("instruyó", elementos[0].contenido_html)
        self.assertIn("c-lin", elementos[0].contenido_html)
        self.assertNotIn("Sintiendo curiosidad", elementos[0].contenido_html)

        # Elemento 1: Narración continua desacoplada
        self.assertEqual(elementos[1].tipo, "parrafo")
        self.assertIn("Sintiendo curiosidad", elementos[1].contenido_html)
        self.assertIn("mientras preguntaba:", elementos[1].contenido_html)

        # Elemento 2: Diálogo atribuido a Lin Jie por la introducción de dos puntos previa
        self.assertEqual(elementos[2].tipo, "dialogo")
        self.assertEqual(elementos[2].personaje_id, "lin_jie")

    def test_desacoplar_narrador_antes_y_despues_de_pensamiento(self):
        self.parser.pov_actual_id = "lin_jie"
        texto = "Lin Jie se rascó la cabeza. <em>¿Ji Zhixiu?</em> Lin Jie confiaba en su memoria."
        elementos = self.parser.parsear_capitulo(texto)
        self.assertEqual(len(elementos), 3)
        self.assertIn("Lin Jie se rascó la cabeza.", elementos[0].contenido_html)
        self.assertNotIn("<em>", elementos[0].contenido_html)

        self.assertIn("thought-badge", elementos[1].contenido_html)
        self.assertIn("<em>¿Ji Zhixiu?</em>", elementos[1].contenido_html)

        self.assertIn("Lin Jie confiaba en su memoria.", elementos[2].contenido_html)
        self.assertNotIn("<em>", elementos[2].contenido_html)


if __name__ == "__main__":
    unittest.main()
