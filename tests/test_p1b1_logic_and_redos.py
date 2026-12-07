"""
tests/test_p1b1_logic_and_redos.py - Pruebas herméticas Sprint P1-B1 (P1.3 y D4).
Cubre protección anti-ReDoS (5 patrones en tiempo lineal), bugs NLP/parsers/sanitizadores,
IA/paleta/términos/efectos/validador, género 'N' (D4) en migraciones y scraper.
"""

import asyncio
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from bs4 import BeautifulSoup

from core.ia_arquetipos_paleta import asignar_arquetipo_unico
from core.ia_circuit_breaker import CircuitBreaker, NotaEditor
from core.ia_cliente_gemini import (
    MODELOS_CASCADA_DEFECTO,
    MODELOS_CON_THINKING_ZERO,
    async_traducir_lote_literario,
)
from core.ia_terminos_y_cache import GestorTerminosYCache
from core.migraciones import deducir_genero_personaje, migrar_db_personajes
from core.motor_efectos import MotorEfectos
from core.nlp_dialogo import GestorDialogoNLP
from core.nlp_pensamientos_indirectos import ProcesadorPensamientosIndirectos
from core.parser_modelos import (
    PATRON_ACCION_ANTES_EM,
    PATRON_ESCRITURA_EFIMERA_NARRATIVA,
    ElementoTexto,
    TokenDialogo,
)
from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
from core.parser_texto import ParserTexto
from core.sanitizador_comillas import (
    convertir_comillas_a_rayas,
    procesar_comillas_multiparrafos,
)
from core.sanitizador_ocr_scraper import (
    limpiar_ruido_scraper,
    reparar_roturas_ocr_morfologicas,
)
from core.sanitizador_titulos_incisos import restaurar_dialogo_indirecto_coordinado
from core.traduccion_composicional import PATRON_INSTITUCION_OF
from core.validador_doble_check import ValidadorDobleCheck
from scripts.scraper import NovelScraper
from scripts.scraping.strategies import BaseScraperStrategy, RoyalRoadStrategy, StrategyRegistry


class TestP1B1LogicAndReDoS(unittest.TestCase):
    """Pruebas herméticas para correcciones de lógica P1.3, D4 y mitigación ReDoS."""

    def _crear_parser_demo(self) -> ParserTexto:
        db_p = {
            "alice": {"nombre_mostrar": "Alice", "alias": ["Alice"], "genero": "F", "emoji": "🌸", "color_texto": "#f472b6"},
            "bob": {"nombre_mostrar": "Bob", "alias": ["Bob"], "genero": "M", "emoji": "🗡️", "color_texto": "#38bdf8"},
        }
        verbos = {
            "morfologia": {"verbos_acotacion": ["dijo", "preguntó", "respondió", "asintió", "exclamó", "gritó", "murmuró"]},
            "conversion_primera_a_tercera": {"dije": "dijo", "pregunté": "preguntó"},
            "categorias": {"gritos": ["gritó"], "susurros": ["murmuró"], "fuerte": ["exclamó"], "mando": []},
        }
        return ParserTexto(db_p, {"sitios": {}, "cajas_especiales": {}}, verbos)

    def test_01_redos_linear_time_execution(self) -> None:
        """Los 5 patrones refactorizados deben ejecutarse en <0.5s con entradas adversarias."""
        proc_pens = ProcesadorPensamientosIndirectos()
        adv_em = "<em>" * 600 + "pensamiento sin cierre " * 200
        t0 = time.perf_counter()
        res_em = proc_pens.desacoplar_narrador_de_em(adv_em)
        self.assertLess(time.perf_counter() - t0, 0.5)
        self.assertEqual(res_em.count("<em>"), 1)

        adv_efim = "manchas de agua " * 400 + "formaron palabras sin cierre"
        t0 = time.perf_counter()
        self.assertIsNone(PATRON_ESCRITURA_EFIMERA_NARRATIVA.match(adv_efim))
        self.assertLess(time.perf_counter() - t0, 0.5)

        adv_accion = "Ella dejó " * 400 + "mucho texto sin etiqueta"
        t0 = time.perf_counter()
        self.assertIsNone(PATRON_ACCION_ANTES_EM.match(adv_accion))
        self.assertLess(time.perf_counter() - t0, 0.5)

        adv_presan = ("palabra\n" * 400) + ("—dijo Alice.\n" * 200) + "<em>¡Qué!</em> " + ("estaba " * 200)
        t0 = time.perf_counter()
        _ = sanitizar_rayas_espurias_y_asteriscos(adv_presan)
        self.assertLess(time.perf_counter() - t0, 0.5)

    def test_02_nlp_dialogo_pingpong_enclitics_and_preposicional(self) -> None:
        """Prioridad interlocutores_activos, exclusión __ROL_ANONIMO__, acotación y enclíticos."""
        db_p = {
            "alice": {"nombre_mostrar": "Alice", "alias": ["Alice"], "genero": "F"},
            "bob": {"nombre_mostrar": "Bob", "alias": ["Bob"], "genero": "M"},
        }
        nlp = GestorDialogoNLP(db_p, {"morfologia": {"verbos_acotacion": ["dijo", "preguntó"]}})
        nlp.registrar_hablante("alice", "Hola")
        nlp.registrar_hablante("bob", "Qué tal")
        nlp.registrar_hablante("__ROL_ANONIMO__", "Paso por aquí")
        self.assertEqual(nlp.ultimo_hablante, "bob")
        self.assertNotIn("__ROL_ANONIMO__", nlp.cola_ping_pong)
        self.assertEqual(nlp.resolver_hablante_ping_pong(), "alice")

        nlp.reiniciar_cola_ping_pong()
        self.assertIsNone(nlp.ultimo_texto_hablado)

        self.assertFalse(nlp.es_texto_acotacion("le importa mucho"))
        self.assertFalse(nlp.es_texto_acotacion("su mente estaba tranquila"))
        self.assertFalse(nlp.es_texto_acotacion("mira esto ahora"))
        self.assertTrue(nlp.es_texto_acotacion("dijo con calma"))

        parser = self._crear_parser_demo()
        parser.db_personajes["alice"]["es_protagonista_1ra_persona"] = True
        parser.protagonista_id = "alice"
        acot_encl, pid_encl = parser.resolver_acotacion_dialogo("dijome con firmeza.")
        self.assertEqual(pid_encl, "alice")
        self.assertIn("le dijo", acot_encl)

        _, pid_obj = parser.resolver_acotacion_dialogo("suspiró mirando a Bob.")
        self.assertIsNone(pid_obj)

    def test_03_dialogo_linea_vocativo_bloques_y_narrativa(self) -> None:
        """Veto vocativo seguro sin contraparte, lookahead estricto, <div> anidados y estado limpio."""
        parser = self._crear_parser_demo()
        parser.registrar_hablante("bob", "Hola")
        linea_veto, pid_veto = parser.procesar_linea_dialogo("—Bob, escúchame.", linea_siguiente="—Nunca.")
        self.assertIsNone(pid_veto)
        self.assertNotIn("c-bob", linea_veto)

        html_div = '<div class="externa">\n<div class="interna">Texto</div>\n</div>'
        elems = parser.parsear_capitulo(html_div)
        self.assertEqual(len(elems), 1)
        self.assertIn("</div>", elems[0].contenido_html)
        self.assertEqual(elems[0].contenido_html.count("</div>"), 2)

        elems_balance = parser.parsear_capitulo("—<em>Palabras exactas</em>")
        self.assertTrue(elems_balance)
        self.assertIn("<em>Palabras exactas</em>", elems_balance[0].contenido_html)

        elems_acot_pura = parser.parsear_capitulo("—Asintió con calma.")
        self.assertEqual(len(elems_acot_pura), 1)

        # Estado limpio entre capítulos (2da llamada limpia pov_actual_id y cola NLP)
        parser.pov_actual_id = "alice"
        parser.parsear_capitulo("Alice habló.\n\n—Hola.")
        self.assertEqual(parser.propuestas_fx_emitidas, [])
        parser.parsear_capitulo("Un párrafo neutro sin hablantes.")
        self.assertIsNone(parser.pov_actual_id)
        self.assertEqual(parser.dialogo_nlp.interlocutores_activos, [])

    def test_04_sanitizadores_ocr_comillas_incisos_y_presanitizer(self) -> None:
        """OCR sin fusiones falsas, Footer anclado, protección HTML/paréntesis y signos ?/!."""
        ocr = reparar_roturas_ocr_morfologicas("He was able to reach Rank S in Siglo X.")
        self.assertIn("was able", ocr)
        self.assertIn("Rank S", ocr)
        self.assertIn("Siglo X", ocr)

        cleaned = limpiar_ruido_scraper("Párrafo uno.\n\nIf you find any errors please report.\n\nEl capítulo sigue.")
        self.assertIn("El capítulo sigue.", cleaned)
        self.assertNotIn("If you find any errors", cleaned)

        comillas = convertir_comillas_a_rayas('Texto <span class="nota">x</span> y (‘Pensamiento.’)')
        self.assertIn('class="nota"', comillas)
        self.assertIn('(<em>Pensamiento.</em>)', comillas)

        multip = procesar_comillas_multiparrafos('"Hola." siguió.\n\n"Adiós."')
        self.assertEqual(len(multip.split("\n\n")), 2)

        inc = restaurar_dialogo_indirecto_coordinado("Bob bufó, preguntando qué estaba haciendo. Tomó el libro y preguntó si había visto algo.")
        self.assertIn("estaba haciendo", inc)
        self.assertNotIn("estás", inc)

        presan_q = sanitizar_rayas_espurias_y_asteriscos("—¿En serio?\n\nAlice preguntó en voz baja.")
        self.assertIn("—¿En serio? —preguntó Alice", presan_q)

        presan_em = sanitizar_rayas_espurias_y_asteriscos("<em>uno</em> y <em>dos</em>")
        self.assertNotIn("«y»", presan_em)

        presan_nl = sanitizar_rayas_espurias_y_asteriscos("frase terminada\n\notra frase aparte")
        self.assertIn("\n\n", presan_nl)

    def test_05_ia_paleta_terms_efectos_d4_validador_y_scraper(self) -> None:
        """Paleta >360, ENT_1 vs ENT_10, Capa C grito, género N (D4), Validador, Gemini 429 y Scraper."""
        from core.ia_arquetipos_paleta import PALETA_ARQUETIPOS
        colores = {f"hsl({h}, 85%, 75%)" for h in range(360)} | {p["texto"].upper() for p in PALETA_ARQUETIPOS} | {"#ABCDEF"}
        colores_antes = {c.lower() for c in colores}
        arq = asignar_arquetipo_unico("Extra", "un desconocido", set(), colores)
        self.assertTrue(arq["texto"])
        self.assertNotIn(arq["texto"].lower(), colores_antes)

        rest = GestorTerminosYCache.restaurar_terminos("⟦ENT_1⟧ y ⟦ENT_10⟧", {"⟦ENT_1⟧": "Uno", "⟦ENT_10⟧": "Diez"})
        self.assertEqual(rest, "Uno y Diez")

        self.assertIsNone(PATRON_INSTITUCION_OF.search("order of darkness"))
        self.assertIsNotNone(PATRON_INSTITUCION_OF.search("Order of Darkness"))

        motor = MotorEfectos(
            lexico_efectos={"reglas_combinadas": [{
                "id_efecto": "sangre", "clases_aplicar": ["fx-sangre"],
                "contexto_previo_requerido": ["herida"], "frases_o_palabras_dialogo": ["sangre"],
                "sumar_grito_si_exclamacion": True,
            }]},
            verbos_dialogo={"categorias": {}}, banco_vinetas={}, db_sitios_y_sistemas={},
        )
        t_no = [TokenDialogo("HABLA", "¡Hola!"), TokenDialogo("ACOTACION", "dijo.")]
        e_no = ElementoTexto("dialogo", "—¡Hola! —dijo.", '<p class="linea-dialogo"><span class="speaker-badge">[B]</span> —<span class="dialogo-habla">¡Hola!</span></p>', tokens=t_no)
        res_no = motor.procesar_elementos_capitulo([ElementoTexto("parrafo", "Todo tranquilo.", "<p>Todo tranquilo.</p>"), e_no])
        self.assertNotIn("fx-grito", res_no[1].metadata.get("clases_ab", []))

        t_si = [TokenDialogo("HABLA", "Escucha. "), TokenDialogo("ACOTACION", "dijo. ", True), TokenDialogo("HABLA", "¡Mira esa sangre!")]
        e_si = ElementoTexto("dialogo", "—Escucha. —dijo— ¡Mira esa sangre!", '<p class="linea-dialogo"><span class="speaker-badge">[B]</span> —<span class="dialogo-habla">Escucha.</span></p>', tokens=t_si)
        res_si = motor.procesar_elementos_capitulo([ElementoTexto("parrafo", "Tenía una herida.", "<p>Tenía una herida.</p>"), e_si])
        self.assertIn("fx-grito", res_si[1].metadata.get("clases_ab", []))
        self.assertIn("fx-sangre", res_si[1].metadata.get("clases_c", []))
        self.assertIn('class="speaker-badge"', res_si[1].contenido_html)

        # D4: género N preservado en deducir_genero_personaje y migrar_db_personajes
        self.assertEqual(deducir_genero_personaje("ent_n", {"genero": "n"}), "N")
        with tempfile.TemporaryDirectory() as td:
            nov = Path(td) / "n1"
            nov.mkdir()
            (nov / "db_personajes.json").write_text(json.dumps({"ent": {"nombre_mostrar": "Ent", "genero": "N"}}), encoding="utf-8")
            mig_res = migrar_db_personajes(Path(td))
            self.assertEqual(mig_res["personajes_actualizados"], 0)
            self.assertEqual(json.loads((nov / "db_personajes.json").read_text(encoding="utf-8"))["ent"]["genero"], "N")

        # Validador: NotaEditor.texto y preservación ⟦H:...⟧
        _, notas_f, _ = ValidadorDobleCheck.limpiar_elementos_finales(
            [], [NotaEditor(indice_parrafo=0, titulo="N1", texto="Los secretos de este lugar trascienden la comprensión humana.")], []
        )
        self.assertEqual(notas_f, [])
        bp = ValidadorDobleCheck.extraer_blueprint_origen('"Hi," said Alice.', {"alice": {"nombre_mostrar": "Alice", "alias": ["Alice"]}, "bob": {"nombre_mostrar": "Bob", "alias": ["Bob"]}})
        alin = ValidadorDobleCheck.alinear_y_corregir_traduccion("⟦H:alice⟧ —Hola —dijo Bob.", bp, {"alice": {"nombre_mostrar": "Alice", "alias": ["Alice"]}, "bob": {"nombre_mostrar": "Bob", "alias": ["Bob"]}}, texto_crudo='"Hi," said Alice.')
        self.assertTrue(alin.startswith("⟦H:alice⟧"))

        # Gemini 429 key rotation + sin modelos 3.5/3.6
        self.assertFalse(any("3.5" in m or "3.6" in m for m in list(MODELOS_CASCADA_DEFECTO) + list(MODELOS_CON_THINKING_ZERO)))

        class _FakeResp:
            def __init__(self, status: int, body: dict):
                self.status = status
                self._body = body
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            async def json(self): return self._body
            async def text(self): return json.dumps(self._body)

        class _FakeSession:
            def __init__(self, *a, **kw): self.calls = []
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            def post(self, url, json=None):
                self.calls.append(url)
                if "key=k1" in url:
                    return _FakeResp(429, {"error": "rate"})
                return _FakeResp(200, {"candidates": [{"content": {"parts": [{"text": "Traducción OK."}]}}]})

        with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _FakeSession), patch("core.ia_cliente_gemini.esperar_pacing_clave", return_value=None):
            txt_g, _, err_g = asyncio.run(async_traducir_lote_literario("Hello", "", CircuitBreaker(), ["k1", "k2"], "gemini-3-flash-preview", {}, {}))
        self.assertEqual(txt_g, "Traducción OK.")
        self.assertIsNone(err_g)

        # Scraper delay + next_url antes de clean + :-soup-contains + priority=False
        reg = StrategyRegistry()
        class _CustomStrat(BaseScraperStrategy):
            def can_handle(self, u: str) -> bool: return "custom.example" in u
            def extract(self, s, u, custom_selector=None): raise NotImplementedError
        custom = _CustomStrat()
        reg.register(custom, priority=False)
        self.assertIs(reg.get_strategy("https://custom.example/ch1"), custom)

        rr = RoyalRoadStrategy()
        soup_rr = BeautifulSoup('<html><body><h1 class="font-white">Ch 1</h1><div class="chapter-inner chapter-content"><p>Contenido narrativo suficientemente largo.</p><nav class="chapter-nav"><a href="/chapter/2">Next Chapter</a></nav></div></body></html>', "html.parser")
        chap_rr = rr.extract(soup_rr, "https://www.royalroad.com/fiction/1/x/chapter/1")
        self.assertEqual(chap_rr.next_url, "https://www.royalroad.com/chapter/2")

        with tempfile.TemporaryDirectory() as td:
            scraper = NovelScraper(biblioteca_dir=Path(td))
            scraper.client.get = MagicMock(return_value='<html/>')
            with patch.object(scraper, "scrape_url", return_value=(Path(td) / "c.txt", MagicMock(next_url=None, title="T"))) as m_su:
                scraper.scrape_range("https://example.com/ch-{}", "nov", 1, 1, delay=2.5)
                self.assertEqual(m_su.call_args.kwargs.get("delay"), 2.5)
                scraper.scrape_crawl("https://example.com/ch-1", "nov", max_chapters=1, delay=3.0)
                self.assertEqual(m_su.call_args.kwargs.get("delay"), 3.0)


if __name__ == "__main__":
    unittest.main()
