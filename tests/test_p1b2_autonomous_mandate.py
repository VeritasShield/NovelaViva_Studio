"""
tests/test_p1b2_autonomous_mandate.py - Pruebas herméticas Sprint P1-B2 (P1.4 + cierre P1-B1).
Verifica:
1. Cierre de los 2 ítems P1-B1 (prioridad interlocutores_activos y unificación de caché fallback).
2. Ausencia de auto-siembra en lectura bajo estilo 'victoriano_oscuro'.
3. Simetría bilingüe (preservación de citas legítimas en inglés).
4. Compilación autónoma idempotente desde estado cero ({}) para obras nuevas en español e inglés.
5. Cero hardcoding específico de novelas en core/, global_db/, ui/, scripts/ y config.json.
"""

import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import unittest

from core.gestor_ia import GestorIA
from core.motor_vinetas_onomatopeyas import seleccionar_vinetas_automaticas
from core.nlp_dialogo import GestorDialogoNLP
from core.parser_modelos import ElementoTexto
from core.repositorio_novela import RepositorioNovela
from core.repositorio_sitios_cajas import _sanear_sitios_dict
from main import StudioEngine
from tests.fixtures_helper import crear_entorno_aislado


class TestP1B2AutonomousMandate(unittest.TestCase):
    """Pruebas del Mandato Autónomo Absoluto y compilación Zero-State bilingüe."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls._tmp_env, cls._tmp_bib, cls._tmp_cfg, cls._tmp_logs = crear_entorno_aislado(
            base_dir=cls.base_dir, incluir_reales=False, incluir_sinteticas=False, forzar_offline=True
        )
        cls._prev_env = {
            k: os.environ.get(k)
            for k in ("NOVELAVIVA_TESTING", "NOVELAVIVA_BIBLIOTECA_DIR", "NOVELAVIVA_CONFIG_PATH", "NOVELAVIVA_LOG_DIR")
        }
        os.environ["NOVELAVIVA_TESTING"] = "1"
        os.environ["NOVELAVIVA_BIBLIOTECA_DIR"] = str(cls._tmp_bib)
        os.environ["NOVELAVIVA_CONFIG_PATH"] = str(cls._tmp_cfg)
        os.environ["NOVELAVIVA_LOG_DIR"] = str(cls._tmp_logs)
        cls.engine = StudioEngine(base_dir=cls.base_dir, biblioteca_path=cls._tmp_bib, config_path=cls._tmp_cfg)

    @classmethod
    def tearDownClass(cls) -> None:
        for k, v in cls._prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cls._tmp_env.cleanup()

    def test_01_p1b1_closure_interlocutores_activos_priority(self) -> None:
        """Verifica que interlocutores_activos (ventana estricta de 2) domine sobre cola_ping_pong."""
        db_p = {
            "elena": {"nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F"},
            "mateo": {"nombre_mostrar": "Mateo", "alias": ["Mateo"], "genero": "M"},
            "dario": {"nombre_mostrar": "Darío", "alias": ["Darío"], "genero": "M"},
        }
        nlp = GestorDialogoNLP(db_p, {"morfologia": {"verbos_acotacion": ["dijo"]}})
        nlp.cola_ping_pong = ["elena", "mateo", "dario"]
        nlp.interlocutores_activos = ["elena", "dario"]
        nlp.ultimo_hablante = "dario"
        self.assertEqual(nlp.resolver_hablante_ping_pong(), "elena")

    def test_02_p1b1_closure_fallback_cache_tier_unification(self) -> None:
        """Verifica que tier 'free_httpx' se normalice a 'fallback' en caché sin colisionar con 'gemini'."""
        with tempfile.TemporaryDirectory() as td:
            bib = Path(td)
            nov = bib / "obra_demo"
            nov.mkdir(parents=True)
            repo = RepositorioNovela(bib)
            gestor = GestorIA(config={"ia": {"provider": "offline", "gemini": {"api_key": ""}}}, repositorio=repo)
            gestor._guardar_traduccion_cache("k_mismo", "Texto Gemini", tier="gemini")
            gestor._guardar_traduccion_cache("k_mismo", "Texto Fallback", tier="free_httpx")
            self.assertEqual(gestor._obtener_traduccion_cache("k_mismo", tier="gemini"), "Texto Gemini")
            self.assertEqual(gestor._obtener_traduccion_cache("k_mismo", tier="fallback"), "Texto Fallback")
            self.assertEqual(gestor._obtener_traduccion_cache("k_mismo", tier="free_httpx"), "Texto Fallback")
            self.assertIn("fallback:k_mismo", gestor._cache_traduccion)

    def test_03_zero_read_time_auto_seeding_victoriano_oscuro(self) -> None:
        """leer_sitios_y_sistemas nunca debe auto-sembrar cajas ni crear JSON en lectura."""
        with tempfile.TemporaryDirectory() as td:
            bib = Path(td)
            nov = bib / "victoria_nueva"
            nov.mkdir(parents=True)
            (nov / "metadata.json").write_text(
                json.dumps({"titulo": "Crónica Gótica", "estilo_visual": "victoriano_oscuro"}),
                encoding="utf-8",
            )
            repo = RepositorioNovela(bib)
            leido = repo.leer_sitios_y_sistemas("victoria_nueva")
            self.assertEqual(leido, {"sitios": {}, "cajas_especiales": {}})
            self.assertFalse((nov / "db_sitios_y_sistemas.json").exists())

            (nov / "db_sitios_y_sistemas.json").write_text(
                json.dumps({"sitios": {}, "cajas_especiales": {}}), encoding="utf-8"
            )
            leido_2 = repo.leer_sitios_y_sistemas("victoria_nueva")
            self.assertEqual(leido_2["cajas_especiales"], {})

    def test_04_bilingual_english_quotes_preserved_in_vignettes_and_repo(self) -> None:
        """El saneado de sitios y selector de viñetas deben preservar citas legítimas en inglés."""
        saneado, _ = _sanear_sitios_dict({
            "sitios": {
                "old_fortress": {
                    "nombres_clave": ["Old Fortress"],
                    "subtitulo_escena": "La Fortaleza",
                    "cita_impacto": "The wind carried knowledge from their ancient fortress.",
                }
            },
            "cajas_especiales": {},
        })
        self.assertIn("knowledge from their ancient fortress", saneado["sitios"]["old_fortress"]["cita_impacto"])

        db_s = {"sitios": {
            "observatory": {
                "nombres_clave": ["observatory"],
                "subtitulo_escena": "Ancient Observatory",
                "titulo_ornamental": "Starlight Hall",
                "cita_impacto": "The stars moved silently with their ancient conviction.",
                "svg_predeterminado": "ojo_abisal",
                "color_atmosfera": "#38bdf8",
            }
        }}
        elems = [ElementoTexto(
            tipo="parrafo",
            contenido_raw="Elena stepped into the observatory at midnight.",
            contenido_html="<p>Elena stepped into the observatory at midnight.</p>",
        )]
        vinetas = seleccionar_vinetas_automaticas(elems, self.engine.banco_vinetas, db_s, max_vinetas=2)
        self.assertTrue(vinetas)
        self.assertIn("The stars moved silently", vinetas[0][1])

    def _crear_novela_cero(self, slug: str, idioma: str) -> None:
        nov = self._tmp_bib / slug
        if nov.exists():
            shutil.rmtree(nov)
        (nov / "capitulos_crudos").mkdir(parents=True)
        (nov / "capitulos_html").mkdir(parents=True)
        (nov / "metadata.json").write_text(
            json.dumps({"titulo": f"Obra {slug}", "autor": "Autor Test", "idioma": idioma, "estilo_visual": "victoriano_oscuro"}),
            encoding="utf-8",
        )
        (nov / "db_personajes.json").write_text("{}", encoding="utf-8")
        (nov / "db_sitios_y_sistemas.json").write_text(
            json.dumps({"sitios": {}, "cajas_especiales": {}}), encoding="utf-8"
        )

    def test_05_zero_state_spanish_novel_idempotent_compilation(self) -> None:
        """Novela inédita en español compilada 2 veces desde estado cero ({}) debe ser autónoma e idempotente."""
        slug = "cronica_cero_es"
        self._crear_novela_cero(slug, "es")
        cap_raw = (
            "# Capítulo 1: El Observatorio del Norte\n\n"
            "Valeria Mendoza subió los peldaños de piedra mientras observaba el telescopio.\n\n"
            "—Las lentes muestran una grieta en el horizonte —dijo Valeria Mendoza con voz firme.\n\n"
            "—Debemos calibrar el astrolabio antes del alba —respondió Tomás Roldán.\n\n"
            "<em>¿Cuánto tiempo resistirá la cúpula?</em>"
        )
        res_1 = self.engine.compilar_capitulo(slug, "capitulo_1", texto_crudo=cap_raw)
        res_2 = self.engine.compilar_capitulo(slug, "capitulo_1", texto_crudo=cap_raw)
        self.assertTrue(res_1.ruta_html.exists())
        html_es = res_1.ruta_html.read_text(encoding="utf-8")
        self.assertEqual(html_es, res_2.ruta_html.read_text(encoding="utf-8"))
        self.assertIn("Valeria Mendoza", html_es)
        self.assertIn("Tomás Roldán", html_es)
        self.assertNotIn("Diario de Roselle", html_es)

    def test_06_zero_state_english_novel_idempotent_compilation(self) -> None:
        """Novela inédita en inglés compilada 2 veces desde estado cero ({}) debe ser autónoma e idempotente."""
        slug = "chronicle_zero_en"
        self._crear_novela_cero(slug, "en")
        cap_raw = (
            "# Chapter 1: Lantern over the Harbor\n\n"
            "Clara Bennett walked toward the harbor watchtower before dawn.\n\n"
            "\"The fog signal stopped an hour ago,\" said Clara Bennett calmly.\n\n"
            "\"Then light the brass beacon immediately,\" replied Arthur Hayes."
        )
        res_1 = self.engine.compilar_capitulo(slug, "capitulo_1", texto_crudo=cap_raw)
        res_2 = self.engine.compilar_capitulo(slug, "capitulo_1", texto_crudo=cap_raw)
        self.assertTrue(res_1.ruta_html.exists())
        html_en = res_1.ruta_html.read_text(encoding="utf-8")
        self.assertEqual(html_en, res_2.ruta_html.read_text(encoding="utf-8"))
        self.assertIn("Clara", html_en)
        self.assertIn("Arthur", html_en)

    def test_07_zero_forbidden_novel_tokens_across_codebase(self) -> None:
        """Verifica 0 coincidencias de identificadores de novelas previas en core/, global_db/, ui/, scripts/ y config.json."""
        patrones = [
            r"\blin_jie\b", r"\blin\s+jie\b", r"\bji_zhixiu\b", r"\bji\s+zhixiu\b",
            r"\bnorzin\b", r"\bgongja\b", r"\bklein\b", r"\baudrey\b", r"\bwilde\b",
            r"\broselle\b", r"\bwalpurgis\b", r"\bsirius\b", r"\bmecanismo\s+antirrobo\b",
            r"\bcorpse\s+devouring\b", r"\bemperador_espada\b",
        ]
        rx = re.compile("|".join(patrones), re.IGNORECASE)
        archivos = [self.base_dir / "config.json", self.base_dir / "main.py"]
        sidecars_usuario = {
            "global_db/lexico_efectos_usuario.json",
            "global_db/lexico_efectos_propuestas.json",
        }
        for carpeta in ("core", "global_db", "ui", "scripts"):
            raiz_c = self.base_dir / carpeta
            if raiz_c.exists():
                archivos.extend(
                    p for p in raiz_c.rglob("*")
                    if p.is_file()
                    and p.suffix in {".py", ".json", ".css", ".js", ".html"}
                    and "__pycache__" not in p.parts
                    and p.relative_to(self.base_dir).as_posix() not in sidecars_usuario
                )
        hallazgos = []
        for archivo in archivos:
            for num_linea, linea in enumerate(archivo.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if "api_key" in linea.lower():
                    continue
                if rx.search(linea):
                    hallazgos.append(f"{archivo.relative_to(self.base_dir).as_posix()}:{num_linea}")
        self.assertEqual(hallazgos, [])


if __name__ == "__main__":
    unittest.main()
