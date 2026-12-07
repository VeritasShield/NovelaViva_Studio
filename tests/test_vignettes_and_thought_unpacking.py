"""
Unit tests validating:
1. Universal English paragraph detection (PATRON_PARRAFO_INGLES_SIN_TRADUCIR) and in-memory cache healing.
2. Speech verb vs cognitive verb classification (sighed/murmured vs brooded/'to himself').
3. Dual-branch PATRON_CIERRE_PENSO_DUAL supporting 'para sus adentros' in direct and inverted syntax.
4. Preceding period support for cognitive verbs (e.g. '...Wil. Lin Jie reflexionaba.').
5. Non-greedy Vocal Rescue Rule converting vocal verbs to <p class="linea-dialogo">.
6. Pre-pass dash-period split ('—.' -> '.\n\n—').
7. Nested <em> collapsing.
8. Backward-compatible db_sitios_y_sistemas.json sanitization on load.
9. Dynamic FX tags (⟦FX:style|text⟧) and sidecar proposal extraction.
"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from main import StudioEngine
from core.sanitizador_literario import SanitizadorLiterario
from core.parser_texto import ParserTexto, PATRON_CIERRE_PENSO_DUAL, PATRON_VOCAL_RESCUE
from core.repositorio_novela import RepositorioNovela, PATRON_PARRAFO_INGLES_SIN_TRADUCIR


class TestVignettesAndThoughtUnpacking(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.studio = StudioEngine(base_dir=cls.base_dir)

    def setUp(self) -> None:
        self.parser = ParserTexto(
            db_personajes={
                "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie"], "emoji": "☕", "css_alias": "lin", "color_texto": "#93c5fd", "color_fondo": "rgba(30,58,138,0.45)"},
                "ji_zhixiu": {"nombre_mostrar": "Ji Zhixiu", "alias": ["Ji Zhixiu"], "emoji": "🩸", "css_alias": "ji", "color_texto": "#f472b6", "color_fondo": "rgba(136,19,55,0.45)"}
            },
            db_sitios_y_sistemas={},
            verbos_dialogo={"dijo": "declarativo", "suspiró": "vocal", "murmuró": "vocal", "preguntó": "inquisitivo"}
        )

    def test_01_speech_verbs_and_cognitive_exclusion(self) -> None:
        """Verifica que sighed/murmured se conviertan a diálogo y brooded/'to himself' se preserven como pensamiento."""
        # 1. sighed -> Diálogo con raya
        t1 = '"Yet another lackluster day of business," sighed Lin Jie as he poured tea.'
        c1 = SanitizadorLiterario.convertir_comillas_a_rayas(t1)
        self.assertTrue(c1.startswith("—") or "\n\n—" in c1)
        self.assertIn("—Yet another lackluster day of business —sighed Lin Jie", c1)

        # 2. abashedly murmured -> Diálogo con raya
        t2 = '"I am sorry to have disappointed you," Ji Zhixiu abashedly murmured as she sat down.'
        c2 = SanitizadorLiterario.convertir_comillas_a_rayas(t2)
        self.assertTrue(c2.startswith("—"))
        self.assertIn("—I am sorry to have disappointed you —Ji Zhixiu abashedly murmured", c2)

        # 3. mused ... to himself -> Veto por modificador interno (NO convertir a raya)
        t3 = '"Ah, but it is all thanks to her that I can live comfortably," mused Lin Jie to himself.'
        c3 = SanitizadorLiterario.convertir_comillas_a_rayas(t3)
        self.assertFalse(c3.startswith("—"))

        # 4. brooded -> No está en la lista de verbos de habla
        t4 = '"Promoting academic works is tough," Lin Jie brooded.'
        c4 = SanitizadorLiterario.convertir_comillas_a_rayas(t4)
        self.assertFalse(c4.startswith("—"))

    def test_02_pre_pass_dash_period_split(self) -> None:
        """Verifica que 'sospecha—. ¿Una librería?' se desacople limpiamente en narración + diálogo."""
        t = "Ruen entró inspeccionando el lugar con sospecha—. ¿Una librería? —preguntó Ruen."
        c = SanitizadorLiterario.convertir_comillas_a_rayas(t)
        self.assertIn("sospecha.\n\n—¿Una librería?", c)

    def test_03_dual_branch_cierre_penso_with_para_sus_adentros(self) -> None:
        """Verifica que 'para sus adentros' se soporte y se limpie en ramas directa e invertida."""
        # Rama 1: verbo + sujeto + para sus adentros
        t1 = "<em>De verdad no tengo idea de dónde estaría ahora,</em> reflexionó Lin Jie para sus adentros."
        m1 = PATRON_CIERRE_PENSO_DUAL.search(t1)
        self.assertIsNotNone(m1)

        elems1 = self.parser.parsear_capitulo(t1)
        self.assertTrue(any("thought-badge" in e.contenido_html and "Lin Jie" in e.contenido_html for e in elems1))
        # No debe quedar el crutch phrase en el HTML final
        html1 = "".join(e.contenido_html for e in elems1)
        self.assertNotIn("para sus adentros", html1)

        # Rama 2: sujeto + verbo + para sus adentros
        t2 = "<em>De verdad no tengo idea de dónde estaría ahora,</em> Lin Jie reflexionó para sus adentros."
        m2 = PATRON_CIERRE_PENSO_DUAL.search(t2)
        self.assertIsNotNone(m2)

        elems2 = self.parser.parsear_capitulo(t2)
        self.assertTrue(any("thought-badge" in e.contenido_html and "Lin Jie" in e.contenido_html for e in elems2))

    def test_04_vocal_rescue_rule(self) -> None:
        """Verifica que oraciones en <em> con verbos vocales sin modificadores internos se conviertan a línea de diálogo."""
        # 1. Lin Jie suspiró
        t1 = "<em>Otro día más de ventas mediocres,</em> suspiró Lin Jie mientras se servía una taza de té."
        m1 = PATRON_VOCAL_RESCUE.match(t1)
        self.assertIsNotNone(m1)
        self.assertEqual(m1.group("texto"), "Otro día más de ventas mediocres")

        elems1 = self.parser.parsear_capitulo(t1)
        html1 = "".join(e.contenido_html for e in elems1)
        self.assertIn('class="linea-dialogo"', html1)
        self.assertNotIn("thought-badge", html1)
        self.assertIn("c-texto-lin", html1)

        # 2. Ji Zhixiu murmuró preservando el texto legítimo 'y se sentía' sin reemplazo corrupto
        t2 = "<em>Lamento haberlo decepcionado,</em> murmuró Ji Zhixiu apenada mientras avanzaba hacia el mostrador y se sentía."
        elems2 = self.parser.parsear_capitulo(t2)
        html2 = "".join(e.contenido_html for e in elems2)
        self.assertIn('class="linea-dialogo"', html2)
        self.assertNotIn("thought-badge", html2)
        self.assertIn("y se sentía", html2)
        self.assertNotIn("y se sentó", html2)

    def test_05_preceding_period_cognitive_verb(self) -> None:
        """Verifica que párrafos sin <em> terminados en periodo + Nombre reflexionaba se envuelvan en <em> con badge."""
        t = "Promover trabajos académicos como estos es una tarea difícil. Hay muy pocas personas que tienen especialización como el Viejo Wil. Lin Jie reflexionaba."
        elems = self.parser.parsear_capitulo(t)
        html = "".join(e.contenido_html for e in elems)
        self.assertIn("thought-badge c-lin", html)
        self.assertIn("<em>Promover trabajos académicos como estos es una tarea difícil. Hay muy pocas personas que tienen especialización como el Viejo Wil.</em>", html)

    def test_06_nested_em_collapsing(self) -> None:
        """Verifica que tags <em> anidados sin cierre intermedio se colapsen a uno solo."""
        t = "<em>Hablando del rey de Roma. <em>Otro cliente habitual aparece justo cuando estaba recordando al Viejo Wil.</em>"
        elems = self.parser.parsear_capitulo(t)
        html = "".join(e.contenido_html for e in elems)
        self.assertNotIn("<em><em>", html)
        self.assertNotIn("<em>Hablando del rey de Roma. <em>", html)
        self.assertIn("<em>Hablando del rey de Roma.", html)

    def test_07_unpacking_trailing_3rd_person_narrator(self) -> None:
        """Verifica que oraciones en 3ra persona al final de <em> se expulsen fuera de la etiqueta."""
        t = (
            "<em>Haa... Probablemente esté ocupada con sus estudios. "
            "Pero dado que pudo registrar mi tienda sin licencia, significa que probablemente sea una joven adinerada. "
            "No ha habido clientes en este clima horrible y la entidad desconocida no volvió a aparecer. "
            "Lin Jie comenzó a sentirse de nuevo como una persona ociosa.</em>"
        )
        elems = self.parser.parsear_capitulo(t)
        html = "".join(e.contenido_html for e in elems)
        # El pensamiento debe cerrarse tras la reflexión en primera persona
        self.assertIn("</em>", html)
        # Las oraciones narrativas de acción externa deben quedar fuera de <em>
        self.assertTrue("Lin Jie comenzó a sentirse de nuevo como una persona ociosa." in html)
        idx_cierre = html.find("</em>")
        idx_narracion = html.find("Lin Jie comenzó a sentirse")
        self.assertTrue(idx_narracion > idx_cierre, "La narración en 3ra persona debe quedar fuera de <em>")

    def test_08_dynamic_fx_tags_and_sidecar_proposals(self) -> None:
        """Verifica que ⟦FX:style|text⟧ se transforme a span CSS y ⟦PROPUESTA_FX:...⟧ se purgue sin mutar global_db real."""
        t = (
            "El aire vibró con un ⟦FX:aura-oscura|poder invisible y aterrador⟧ que congeló su aliento.\n\n"
            "⟦PROPUESTA_FX: {\"id_efecto\": \"vibracion_vacio\", \"clases_aplicar\": [\"fx-vacio\"], \"palabras_gatillo\": [\"vibró\", \"vacio\"]}⟧"
        )
        prev_bib = self.parser.biblioteca_path
        with tempfile.TemporaryDirectory(prefix="nv_fx_prop_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            tmp_bib = tmp_root / "biblioteca_novelas"
            tmp_gdb = tmp_root / "global_db"
            tmp_bib.mkdir(parents=True, exist_ok=True)
            tmp_gdb.mkdir(parents=True, exist_ok=True)
            self.parser.biblioteca_path = tmp_bib
            try:
                elems = self.parser.parsear_capitulo(t)
            finally:
                self.parser.biblioteca_path = prev_bib
            prop_path = tmp_gdb / "lexico_efectos_propuestas.json"
            self.assertTrue(prop_path.is_file())
            self.assertEqual(json.loads(prop_path.read_text(encoding="utf-8"))[0]["id_efecto"], "vibracion_vacio")

        html = "".join(e.contenido_html for e in elems)
        self.assertIn('<span class="fx-dinamico fx-aura-oscura">poder invisible y aterrador</span>', html)
        self.assertNotIn("PROPUESTA_FX", html)
        self.assertNotIn("⟦", html)

    def test_09_database_cleansing_on_load(self) -> None:
        """Verifica que leer_sitios_y_sistemas purgue automáticamente Horizontes de... y Un aura imponente..."""
        tmp_dir = Path("tests/scratch_repo_test")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            slug = "test_novel_cleanse"
            nov_dir = tmp_dir / slug
            nov_dir.mkdir(parents=True, exist_ok=True)
            db_file = nov_dir / "db_sitios_y_sistemas.json"

            datos_sucios = {
                "sitios": {
                    "23rd_avenue": {
                        "nombres_clave": ["23rd Avenue"],
                        "subtitulo_escena": "23rd Avenue",
                        "titulo_ornamental": "Horizontes de 23rd Avenue",
                        "cita_impacto": "Un aura imponente envolvía 23rd Avenue.",
                        "svg_predeterminado": "bosque_oscuro"
                    }
                }
            }
            with open(db_file, "w", encoding="utf-8") as f:
                json.dump(datos_sucios, f)

            repo = RepositorioNovela(tmp_dir)
            datos_leidos = repo.leer_sitios_y_sistemas(slug)

            s_limpio = datos_leidos["sitios"]["23rd_avenue"]
            self.assertEqual(s_limpio["titulo_ornamental"], "23rd Avenue")
            self.assertIsNone(s_limpio["cita_impacto"])
            self.assertIsNone(s_limpio["svg_predeterminado"])

            # Comprobar persistencia atómica en disco
            with open(db_file, "r", encoding="utf-8") as f:
                disco = json.load(f)
            self.assertEqual(disco["sitios"]["23rd_avenue"]["titulo_ornamental"], "23rd Avenue")
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_10_universal_english_paragraph_detection_and_healing(self) -> None:
        """Verifica que PATRON_PARRAFO_INGLES_SIN_TRADUCIR detecte y cure párrafos en inglés al leer la caché."""
        tmp_dir = Path("tests/scratch_cache_heal_test")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            slug = "test_novel_heal"
            nov_dir = tmp_dir / slug / ".cache_traduccion"
            nov_dir.mkdir(parents=True, exist_ok=True)

            hash_key = "hash_leak_123"
            texto_con_leak = (
                "Capítulo 10: Prueba\n\n"
                "Este párrafo está perfectamente traducido al español.\n\n"
                "Lin Jie was pleasantly surprised. He glanced at Ji Zhixiu and asked nervously.\n\n"
                "—Todo está bien —dijo Lin Jie."
            )
            cache_file = nov_dir / f"{hash_key}_gemini.json"
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump({"texto_traducido": texto_con_leak, "tier": "gemini"}, f)

            repo = RepositorioNovela(tmp_dir)
            with patch.object(
                repo,
                "_traducir_parrafo_ingles",
                return_value="Lin Jie se sorprendió gratamente. Miró a Ji Zhixiu y preguntó nerviosamente."
            ):
                recuperado = repo.obtener_traduccion_cache(slug, hash_key, tier_requerido="gemini")
                self.assertIsNotNone(recuperado)
                self.assertNotIn("was pleasantly surprised", recuperado)
                self.assertIn("se sorprendió gratamente", recuperado)

                # Verificar persistencia en disco de la versión curada
                with open(cache_file, "r", encoding="utf-8") as f:
                    disco = json.load(f)
                self.assertIn("se sorprendió gratamente", disco["texto_traducido"])
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
