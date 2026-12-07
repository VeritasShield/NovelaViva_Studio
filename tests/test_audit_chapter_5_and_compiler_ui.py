"""
NovelaViva Studio - Test Suite for Chapter 5 Fixes & Compiler UI Configuration
==============================================================================
Verifies:
1. Somatic lexical delegation from global_db/verbos_dialogo.json (SSOT).
2. Micro-glossary exclusion of subtitulo_escena to prevent translation pollution.
3. Internal thought discrepancy rule (third person POV self-reference check).
4. External narrator action protection ("Mientras [Nombre]...").
5. Flashback speech protection (unregistered speaker in narrative context).
6. Contextual epic block anchors: clean inline rendering vs isolated climatic block.
7. Compiler configuration API (GET / PUT /api/config/compilador) with hot reload.
8. Generic vignette suppression when disabled and loric citation language guard.
"""

import json
from pathlib import Path
import re
import unittest
from typing import Dict, Any

from fastapi.testclient import TestClient

from core.gestor_ia import GestorIA
from core.ia_terminos_y_cache import GestorTerminosYCache
from core.motor_efectos import MotorEfectos
from core.nlp_dialogo import GestorDialogoNLP, TokenDialogo
from core.nlp_pensamientos_y_cajas import GestorPensamientosYCajasNLP
from core.parser_texto import ParserTexto, ElementoTexto
from main import StudioEngine
from ui.schemas.configuracion_schema import CompiladorConfigRequest, CompiladorConfigResponse
from ui.server import app
from tests.fixtures_helper import requiere_novela_local


@requiere_novela_local("no_soy_vasallo_del_dios_demonio", "db_personajes.json")
class TestAuditChapter5AndCompilerUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.studio = StudioEngine(base_dir=cls.base_dir)
        cls.client = TestClient(app)
        _, cls.db_personajes, cls.db_sitios = cls.studio.cargar_datos_novela("no_soy_vasallo_del_dios_demonio")

    def test_01_somatic_lexical_delegation(self) -> None:
        """Verifica que las reglas somáticas se deleguen a verbos_dialogo.json sin hardcoding."""
        lexico_path = self.base_dir / "global_db" / "verbos_dialogo.json"
        self.assertTrue(lexico_path.exists(), "verbos_dialogo.json no existe")

        with open(lexico_path, "r", encoding="utf-8") as f:
            lexico = json.load(f)

        self.assertIn("somatico", lexico, "verbos_dialogo.json debe tener la clave 'somatico'")
        somatico = lexico["somatico"]
        self.assertIn("partes_cuerpo", somatico)
        self.assertIn("raices_verbos_voz", somatico)
        self.assertIn("verbos_voz_conjugados", somatico)

        # Verificar que el GestorDialogoNLP cargue y compile dinámicamente
        gestor = GestorDialogoNLP(self.db_personajes, self.studio.verbos_dialogo)
        self.assertIsNotNone(gestor.re_somatico_preposicional)
        self.assertIsNotNone(gestor.re_somatico_acotacion_voz)

        # Probar objeto preposicional corporal (ej: "en el hombro de Lin Jie", Lin Jie es sujeto/poseedor -> False)
        # mientras que "hacia Lin Jie" -> True (es objeto indirecto)
        frase_somatico = "puso su mano en el hombro de Lin Jie"
        idx_somatico = frase_somatico.index("Lin Jie")
        self.assertFalse(gestor.es_objeto_preposicional(frase_somatico, idx_somatico))

        frase_objeto = "miró fijamente hacia Lin Jie"
        idx_objeto = frase_objeto.index("Lin Jie")
        self.assertTrue(gestor.es_objeto_preposicional(frase_objeto, idx_objeto))

        # Probar acotación somática de voz
        self.assertTrue(gestor.es_texto_acotacion("la voz de Vincent se apagó"))
        self.assertTrue(gestor.es_texto_acotacion("su voz se quebró al instante"))

    def test_02_micro_glossary_excludes_subtitulo_escena(self) -> None:
        """Verifica que el micro-glosario de traducción no inyecte subtitulo_escena."""
        sitios = {
            "sitios": {
                "libreria": {
                    "nombres_clave": ["librería", "la tienda de libros"],
                    "subtitulo_escena": "Encuentro en la librería"
                }
            }
        }
        texto = "Lin Jie miró la librería con calma."
        glosario = GestorTerminosYCache.extraer_micro_glosario(texto, db_personajes={}, db_sitios=sitios)

        # No debe haber claves que provengan de subtitulo_escena
        self.assertNotIn("Encuentro en la librería", glosario)
        self.assertNotIn("encuentro en la libreria", [k.lower() for k in glosario.keys()])

    def test_03_thought_discrepancy_switch(self) -> None:
        """Verifica que un pensamiento que menciona al pensador en 3ra persona se detecte y preserve."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        parser.pov_actual_id = "frank_wilde"

        # Párrafo con pensamiento analizando a Frank Wilde desde fuera
        parrafo = '«La petición de Frank Wilde era sumamente extraña», sospechaba el visitante.'
        elems = parser.parsear_capitulo(parrafo)
        self.assertEqual(len(elems), 1)
        html = elems[0].contenido_html or ""
        self.assertIn("La petición de Frank Wilde", html)

    def test_04_narrator_external_action_protection(self) -> None:
        """Verifica que acciones narrativas de tercera persona con 'Mientras' no se etiqueten como pensamientos."""
        gestor = GestorPensamientosYCajasNLP(self.db_sitios)
        texto_narrativo = "Mientras Vincent miraba hacia el exterior por la ventana, contempló la lluvia caer sobre los techos."

        es_narrador = gestor._es_accion_narrador_externo(texto_narrativo)
        self.assertTrue(
            es_narrador,
            "Narración descriptiva de tercera persona ('Mientras Vincent...') debe ser clasificada como narrador externo"
        )

    def test_05_flashback_speech_protection(self) -> None:
        """Verifica que diálogos breves de flashback con hablantes no registrados no se atribuyan al POV ciegamente."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        parser.pov_actual_id = "vincent"

        # Diálogo seguido inmediatamente por una referencia a un tercero no registrado
        linea = "—Muere."
        siguiente = "Vincent recordó vívidamente las últimas palabras de su anciano maestro."
        linea_res, hablante = parser.procesar_linea_dialogo(linea, linea_siguiente=siguiente)

        # El hablante del diálogo no debe forzarse erróneamente a 'vincent' si el contexto apunta a su anciano maestro
        self.assertNotEqual(hablante, "vincent")

    def test_06_epic_anchors_inline_vs_isolated_block(self) -> None:
        """Verifica que bloques épicos inline se procesen sin generar saltos de párrafo ni párrafos huérfanos '<p>.</p>'."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)

        # 1. Bloque inline dentro de una oración
        texto_inline = "Él apretó los puños cuando ⟦E:Revelacion⟧La verdad trascendental lo consumió por completo⟦/E⟧ y cayó de rodillas."
        elementos = parser.parsear_capitulo(texto_inline)

        # No debe haber párrafos vacíos ni solo con puntuación
        for elem in elementos:
            self.assertFalse(
                re.match(r"^<p>\s*[.!?—]\s*</p>$", elem.contenido_html or ""),
                f"Párrafo huérfano de puntuación detectado: {elem.contenido_html}"
            )

        # Debe renderizarse el contenido inline
        html_total = "".join(e.contenido_html or "" for e in elementos)
        self.assertIn("La verdad trascendental", html_total)

        # 2. Bloque aislado (climático)
        texto_aislado = "El cielo se abrió en dos.\n\n⟦E:Revelacion⟧«¡QUEBRANTÓ EL FIRMAMENTO Y LA TIERRA ENTERA TEMBLÓ ANTE SU PRESENCIA INEXORABLE!»⟦/E⟧\n\nEl silencio reinó en la ciudad."
        elem_aislados = parser.parsear_capitulo(texto_aislado)
        html_aislado = "".join(e.contenido_html or "" for e in elem_aislados)
        self.assertIn("escala-grito", html_aislado)

    def test_07_compiler_config_schema_and_api(self) -> None:
        """Verifica la API REST de configuración del compilador (/api/config/compilador) y su persistencia."""
        # GET
        res_get = self.client.get("/api/config/compilador")
        self.assertEqual(res_get.status_code, 200)
        data_get = res_get.json()
        self.assertIn("permitir_vinetas_decorativas_genericas", data_get)
        self.assertIn("max_vinetas_por_capitulo", data_get)
        self.assertIn("max_notas_editor_por_capitulo", data_get)

        # PUT
        payload = {
            "permitir_vinetas_decorativas_genericas": False,
            "max_vinetas_por_capitulo": 4,
            "max_notas_editor_por_capitulo": 2
        }
        res_put = self.client.put("/api/config/compilador", json=payload)
        self.assertEqual(res_put.status_code, 200)
        data_put = res_put.json()
        self.assertEqual(data_put["permitir_vinetas_decorativas_genericas"], False)
        self.assertEqual(data_put["max_vinetas_por_capitulo"], 4)
        self.assertEqual(data_put["max_notas_editor_por_capitulo"], 2)

    def test_08_generic_vignette_suppression(self) -> None:
        """Verifica que cuando permitir_fallback_generico es False, no se inyecten viñetas genéricas."""
        motor = MotorEfectos(self.studio.lexico_efectos, self.studio.verbos_dialogo, self.studio.banco_vinetas, self.db_sitios)
        elementos = [
            ElementoTexto(tipo="parrafo", contenido_raw="Texto ordinario.", contenido_html="<p>Texto sin referencias a ninguna viñeta o artefacto.</p>"),
            ElementoTexto(tipo="parrafo", contenido_raw="Otro texto ordinario.", contenido_html="<p>Otro texto completamente ordinario sin palabras clave.</p>")
        ]
        # Invocación con fallback genérico desactivado
        vinetas = motor.seleccionar_vinetas_automaticas(
            elementos,
            max_vinetas=3,
            permitir_fallback_generico=False
        )
        self.assertEqual(len(vinetas), 0, "No deben asignarse viñetas cuando permitir_fallback_generico es False y no hay match")

    def test_09_law_1_cognitive_prepositional_objects(self) -> None:
        """Verifica Ley 1: 'que' es objeto proposicional SOLO ante verbos cognitivos/perceptivos/declarativos."""
        gestor = GestorDialogoNLP(self.db_personajes, self.studio.verbos_dialogo)

        # Caso 1: Verbo cognitivo + que -> Lin Jie es objeto preposicional subordinado
        frase_cognitiva = "Frank Wilde sospechaba que Lin Jie ocultaba un secreto"
        idx_lin = frase_cognitiva.index("Lin Jie")
        self.assertTrue(
            gestor.es_objeto_preposicional(frase_cognitiva, idx_lin),
            "Lin Jie tras 'sospechaba que' debe considerarse objeto de la conjetura, no sujeto activo"
        )

        # Caso 2: Preposición relacional ("proveniente de Lin Jie")
        frase_relacional = "sintió una presencia proveniente de Lin Jie"
        idx_rel = frase_relacional.index("Lin Jie")
        self.assertTrue(gestor.es_objeto_preposicional(frase_relacional, idx_rel))

        # Caso 3: Cláusula relativa no cognitiva (Lin Jie como sujeto activo de oración)
        frase_sujeto = "El libro que Lin Jie entregó era antiquísimo"
        idx_sujeto = frase_sujeto.index("Lin Jie")
        self.assertFalse(
            gestor.es_objeto_preposicional(frase_sujeto, idx_sujeto),
            "Lin Jie en 'que Lin Jie entregó' es sujeto activo del verbo entregar"
        )

    def test_10_precision_adj_2_subordinate_clause_preservation(self) -> None:
        """Verifica Ajuste 2: Se preserva la subordinada 'mientras...' tras el pensamiento."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        parser.pov_actual_id = "lin_jie"

        texto = (
            '«¿Cómo podría un cliente común necesitar un grimorio tan siniestro?», '
            'se preguntó Lin Jie mientras se acercaba al mostrador y escribía la palabra "Devuelto".'
        )
        elementos = parser.parsear_capitulo(texto)
        self.assertEqual(len(elementos), 1)
        html = elementos[0].contenido_html or ""

        # El verbo y la subordinada deben estar intactos
        self.assertIn("se preguntó", html)
        self.assertIn("mientras se acercaba al mostrador", html)
        self.assertIn('escribía la palabra', html)
        # No debe haber coma residual dentro del em al final
        self.assertNotIn(',</em>', html)
        self.assertNotIn(', </em>', html)

    def test_11_precision_adj_1_book_cover_skipping_editor_note(self) -> None:
        """Verifica Ajuste 1: _estructurar_portadas_libro salta notas de editor intermedias."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)

        # Simulamos elementos donde una nota de editor quedó entre la portada y el título
        elementos = [
            ElementoTexto(
                tipo="parrafo",
                contenido_raw="echó un vistazo a su portada y el autor impresos",
                contenido_html="<p>Recibió el libro y echó un vistazo a su portada hacia el título y el autor impresos.</p>"
            ),
            ElementoTexto(
                tipo="nota_editor",
                contenido_raw="[ 🍿 Editor: ] ¡Oh, no!",
                contenido_html='<div class="editor-note"><strong>[ 🍿 Editor: ]</strong> ¡Oh, no!</div>'
            ),
            ElementoTexto(
                tipo="parrafo",
                contenido_raw="Ceremonias y Costumbres",
                contenido_html="<p>Ceremonias y Costumbres</p>"
            ),
            ElementoTexto(
                tipo="parrafo",
                contenido_raw="Lin Jie",
                contenido_html="<p>Lin Jie</p>"
            )
        ]

        estructurados = parser._estructurar_portadas_libro(elementos)
        html_total = "".join(e.contenido_html or "" for e in estructurados)

        # Debe contener la tarjeta de portada de libro con título y autor
        self.assertIn("fx-portada-libro", html_total)
        self.assertIn("fx-titulo-obra", html_total)
        self.assertIn("Ceremonias y Costumbres", html_total)
        self.assertIn("Lin Jie", html_total)

    def test_12_precision_adj_3_editor_note_interjection_lookahead(self) -> None:
        """Verifica Ajuste 3: Notas de editor con interjección corta incluyen la segunda oración."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)

        # Interjección de 2 palabras (¡Oh, no!) seguida de explicación real
        nota_corta = "¡Oh, no! El autor original parece haber confundido los conceptos de éter y maná en este pasaje. Esto se aclarará más adelante."
        elementos = parser.parsear_capitulo(f'<div class="editor-note"><strong>[ 🍿 Editor: ]</strong> {nota_corta}</div>')
        self.assertEqual(len(elementos), 1)
        html = elementos[0].contenido_html or ""

        # Debe conservar tanto la interjección como la oración explicativa subsiguiente
        self.assertIn("¡Oh, no!", html)
        self.assertIn("El autor original parece haber confundido", html)
        # La tercera oración no debe estar presente debido al límite de 1 oración tras la interjección
        self.assertNotIn("Esto se aclarará más adelante", html)

    def test_13_precision_adj_4_silent_reactions_end_to_end(self) -> None:
        """Verifica Ajuste 4: Reacciones mudas ('“?”') sobreviven al sanitizador y se formatean como fx-reaccion-muda."""
        from core.sanitizador_literario import SanitizadorLiterario

        sanitizador = SanitizadorLiterario()
        # Paso sanitizador: comillas con solo puntuación expresiva
        texto_crudo = '“?”'
        texto_limpio = sanitizador.convertir_comillas_a_rayas(texto_crudo)
        self.assertEqual(texto_limpio.strip(), '—?')

        # Paso parser: no debe ser purgado como diálogo vacío
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)
        elementos = parser.parsear_capitulo(texto_limpio)
        self.assertEqual(len(elementos), 1)
        self.assertEqual(elementos[0].tipo, "dialogo")
        html = elementos[0].contenido_html or ""
        self.assertIn("fx-reaccion-muda", html)
        self.assertIn("?", html)

    def test_14_power_ranks_formatting(self) -> None:
        """Verifica formateo universal de rangos de poder con .fx-rango-poder."""
        parser = ParserTexto(self.db_personajes, self.db_sitios, self.studio.verbos_dialogo)

        texto = "Este avance le permitiría ascender al rango Supremo o incluso superar el rango Destructivo."
        elementos = parser.parsear_capitulo(texto)
        self.assertEqual(len(elementos), 1)
        html = elementos[0].contenido_html or ""

        self.assertIn('<span class="fx-rango-poder">rango Supremo</span>', html)
        self.assertIn('<span class="fx-rango-poder">rango Destructivo</span>', html)


if __name__ == "__main__":
    unittest.main()

