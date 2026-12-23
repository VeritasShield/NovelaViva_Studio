"""
tests/test_p2a_backend_and_reader_css.py - Pruebas herméticas Sprint P2-A.
Verifica:
1. Compatibilidad de fachada main.py -> core/studio_engine.py, core/compilador_capitulo.py,
   core/navegacion_capitulos.py y core/cli_interactivo.py.
2. Enrutamiento e inyección de ui/api/novelas.py -> dependencies, novelas_metricas y novelas_portadas.
3. Ensamblado CSS modular offline (global_db/css/01..06), eliminación de estilos_base.css,
   ausencia de @import / Google Fonts, y ruta HTTP de compatibilidad /global_db/estilos_base.css.
4. Cumplimiento estricto <= 350 LOC de módulos nuevos/divididos y reducción a exactamente
   5 God Objects legados diferidos a P2-B.
"""

from pathlib import Path
import re
import unittest

from fastapi.testclient import TestClient


class TestP2ABackendAndReaderCSS(unittest.TestCase):
    """Pruebas de descomposición modular de backend y CSS de lectura."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent

    def test_01_main_facade_exports_and_cli_compatibility(self) -> None:
        """main.py re-exporta StudioEngine, Colores y ejecutar_cli_interactivo tras el split."""
        import main as main_facade
        from core.cli_interactivo import Colores, ejecutar_cli_interactivo
        from core.compilador_capitulo import ejecutar_compilacion_capitulo
        from core.navegacion_capitulos import obtener_vecinos_capitulo
        from core.studio_engine import StudioEngine

        self.assertIs(main_facade.StudioEngine, StudioEngine)
        self.assertIs(main_facade.Colores, Colores)
        self.assertIs(main_facade.ejecutar_cli_interactivo, ejecutar_cli_interactivo)
        self.assertTrue(callable(ejecutar_compilacion_capitulo))
        self.assertTrue(callable(obtener_vecinos_capitulo))
        self.assertTrue(callable(main_facade.main))

    def test_02_novelas_router_routes_and_svg_compatibility(self) -> None:
        """ui/api/novelas.py conserva rutas /api/novelas/*, get_engine y _generar_portada_svg_default."""
        from ui.api.novelas import _generar_portada_svg_default, get_engine, router
        from ui.server import create_app

        rutas = {getattr(r, "path", "") for r in router.routes} | set(create_app().openapi().get("paths", {}).keys())
        for esperada in (
            "/api/novelas",
            "/api/novelas/",
            "/api/novelas/metricas",
            "/api/novelas/{slug}",
            "/api/novelas/{slug}/portada",
            "/api/novelas/{slug}/portada.svg",
            "/api/novelas/{slug}/tema",
        ):
            self.assertIn(esperada, rutas)
        self.assertTrue(callable(get_engine))
        svg = _generar_portada_svg_default("Obra Test", "Fantasía", "Autor X")
        self.assertIn("<svg", svg)
        self.assertIn("Obra Test", svg)

    def test_03_modular_reader_css_assembly_offline_and_cascade_order(self) -> None:
        """global_db/css/01..06 se ensamblan en cascada 100% offline y estilos_base.css ya no existe."""
        from core.generador_html import GeneradorHTML
        from ui.server import create_app

        self.assertFalse((self.base_dir / "global_db" / "estilos_base.css").exists())
        css_dir = self.base_dir / "global_db" / "css"
        esperados = [
            "01_tokens_base.css",
            "02_badges_escalas.css",
            "03_efectos_capas_bc.css",
            "04_efectos_dinamicos.css",
            "04b_cajas_y_bloques.css",
            "05_contenedores_vinetas.css",
            "06_navegacion_print.css",
        ]
        self.assertEqual([p.name for p in sorted(css_dir.glob("*.css"))], esperados)

        ensamblado = GeneradorHTML.leer_css_base_texto(css_dir)
        self.assertNotIn("@import", ensamblado.lower())
        self.assertNotIn("fonts.googleapis.com", ensamblado.lower())
        self.assertNotIn("fonts.gstatic.com", ensamblado.lower())
        self.assertIsNone(re.search(r"https?://", ensamblado, re.IGNORECASE))

        # Orden estricto de cascada (tokens -> escalas -> capas B/C -> dinámicos -> cajas/bloques -> contenedores -> print)
        indices = [
            ensamblado.index("--bg-deep:"),
            ensamblado.index(".escala-solemne"),
            ensamblado.index("@keyframes pulso-sangre"),
            ensamblado.index(".fx-aura-oscura"),
            ensamblado.index(".special-box"),
            ensamblado.index("figure.vineta-escena"),
            ensamblado.rindex("@media print"),
        ]
        self.assertEqual(indices, sorted(indices))
        self.assertIn(".victoriano-box", ensamblado)
        self.assertIn("--font-primary:", ensamblado)
        self.assertIn("--color-oro:", ensamblado)

        app = create_app()
        client = TestClient(app)
        resp = client.get("/global_db/estilos_base.css")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.text, ensamblado)

    def test_04_p2a_loc_ceilings_and_only_5_deferred_frontend_god_objects(self) -> None:
        """Verifica main, novelas y CSS modulares <=350 LOC y solo los 5 God Objects frontend >350 LOC."""
        diferidos_p2b = {
            "ui/web/css/studio_theme.css",
            "ui/web/js/editor.js",
            "ui/web/index.html",
            "ui/web/js/entity_manager.js",
            "ui/web/js/dashboard.js",
        }
        mayores_350 = set()
        archivos = [self.base_dir / "main.py"]
        for carpeta in ("core", "ui", "scripts", "global_db"):
            raiz = self.base_dir / carpeta
            if raiz.exists():
                archivos.extend(
                    p for p in raiz.rglob("*")
                    if p.is_file() and p.suffix in {".py", ".js", ".css", ".html"} and "__pycache__" not in p.parts
                )
        for archivo in archivos:
            rel = archivo.relative_to(self.base_dir).as_posix()
            loc = len(archivo.read_text(encoding="utf-8", errors="replace").splitlines())
            if loc > 350:
                mayores_350.add(rel)

        self.assertTrue(mayores_350.issubset(diferidos_p2b))


if __name__ == "__main__":
    unittest.main()
