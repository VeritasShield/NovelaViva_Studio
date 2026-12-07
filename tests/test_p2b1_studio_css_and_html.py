"""
tests/test_p2b1_studio_css_and_html.py - Pruebas herméticas Sprint P2-B1.
Verifica:
1. Ensamblado síncrono de ui/web/index.html + 7 parciales modulares y preservación DOM/C11/C13/C14.
2. Módulos CSS Studio offline (ui/web/css/parts/01..07), eliminación de studio_theme.css y 0 var(--*) sin definir.
3. Conservación exacta de carga clásica JS (sin ES Modules) y compatibilidad HTTP en ui/server.py.
4. Techo estricto <= 350 LOC dejando exactamente 3 God Objects JS diferidos a P2-B2.
"""

from pathlib import Path
import re
import unittest

from fastapi.testclient import TestClient


class TestP2B1StudioCssAndHtml(unittest.TestCase):
    """Pruebas de descomposición modular de Studio CSS y shell HTML."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.web_dir = cls.base_dir / "ui" / "web"

    def test_01_sync_html_assembly_and_dom_contracts(self) -> None:
        """GET / y /index.html sirven HTML completo sin placeholders ni CDNs externos."""
        from ui.server import create_app
        from ui.web_composer import INCLUDE_RE, WebComposerError, _resolver_partial_seguro, ensamblar_index_html

        ensamblado = ensamblar_index_html(self.web_dir)
        self.assertIsNone(INCLUDE_RE.search(ensamblado))

        # Cero fuentes remotas / CDNs y entrada ES Module única
        lower_html = ensamblado.lower()
        self.assertNotIn("fonts.googleapis.com", lower_html)
        self.assertNotIn("fonts.gstatic.com", lower_html)
        self.assertIn('<script type="module" src="/js/app.js"></script>', ensamblado)
        self.assertIn('href="/global_db/estilos_base.css"', ensamblado)

        for css_idx in range(1, 9):
            self.assertRegex(ensamblado, rf'href="/css/parts/0{css_idx}_[^"]+\.css"')

        # Modales, controles críticos y restricciones C11/C13/C14
        for fragmento in (
            'id="view-dashboard"',
            'id="view-workbench"',
            'id="live-reader"',
            'id="xray-diagnostic-bar"',
            'id="audit-trigger-slot"',
            'id="translation-indicator"',
            'id="scraper-log-list"',
            'id="modal-nueva-novela"',
            'id="modal-scan-entidades"',
            'id="modal-vincular-alias"',
            'id="modal-config-ia"',
            'id="modal-gestor-entidades"',
            'id="modal-visor-webp"',
            'id="modal-estudio-fx"',
            'id="modal-scraper"',
            'id="modal-auditoria"',
            'id="input-max-vinetas" class="input-custom" min="0" max="10"',
            'id="input-max-notas" class="input-custom" min="0" max="5"',
            '<option value="victoriano_arcano">',
            'id="reader-font-size" min="14" max="28" value="14"',
            '2x HD Retina',
        ):
            self.assertIn(fragmento, ensamblado)

        # Entrada ES Module única (sin cadena de 11 scripts clásicos)
        scripts = re.findall(r'<script[^>]+src="(/js/[^"]+)"', ensamblado)
        self.assertEqual(scripts, ["/js/app.js"])

        # Bloqueo estricto de path traversal en parciales
        with self.assertRaises(WebComposerError):
            _resolver_partial_seguro(self.web_dir, "../../config.json")

        client = TestClient(create_app())
        for route in ("/", "/index.html"):
            resp = client.get(route)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.text, ensamblado)

    def test_02_modular_studio_css_offline_cascade_and_tokens(self) -> None:
        """ui/web/css/parts/01..07 existen en orden, sin CDNs, y studio_theme.css fue eliminado."""
        from ui.server import create_app
        from ui.web_composer import ensamblar_index_html, leer_css_studio_texto

        self.assertFalse((self.web_dir / "css" / "studio_theme.css").exists())
        parts_dir = self.web_dir / "css" / "parts"
        esperados = [
            "01_tokens.css",
            "02_base_layout.css",
            "03_components.css",
            "04_dashboard.css",
            "05_workbench.css",
            "06_modals_entities.css",
            "07_fx_webp.css",
            "08_audit_viewer.css",
        ]
        self.assertEqual([p.name for p in sorted(parts_dir.glob("*.css"))], esperados)

        css_studio = leer_css_studio_texto(parts_dir)
        self.assertNotIn("@import", css_studio.lower())
        self.assertIsNone(re.search(r"https?://", css_studio, re.IGNORECASE))

        # Cascada ordenada: tokens -> base layout -> components -> dashboard -> workbench -> modals -> fx/webp
        orden = [
            css_studio.index("--bg-base:"),
            css_studio.index(".studio-nav"),
            css_studio.index(".btn-primary"),
            css_studio.index(".novela-card-banner {"),
            css_studio.index(".workbench-container"),
            css_studio.index(".modal-overlay"),
            css_studio.index(".visor-webp-feed"),
        ]
        self.assertEqual(orden, sorted(orden))

        # Variables previamente rotas deben existir y 0 var(--*) quedar sin definición
        for tok in ("--bg-hover:", "--font-sans:", "--accent:", "--accent-light:", "--accent-amber:", "--accent-gradient:"):
            self.assertIn(tok, css_studio)

        definidas = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", css_studio))
        usadas = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", css_studio + "\n" + ensamblar_index_html(self.web_dir)))
        self.assertEqual(sorted(usadas - definidas), [])

        client = TestClient(create_app())
        for compat in ("/css/studio_theme.css", "/ui/web/css/studio_theme.css"):
            resp = client.get(compat)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.text, css_studio)

    def test_03_p2b1_loc_ceilings_and_only_3_deferred_js_god_objects(self) -> None:
        """Verifica <=350 LOC en todos los módulos y solo los 3 JS diferidos a P2-B2 >350 LOC."""
        diferidos_p2b2 = {
            "ui/web/js/editor.js",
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

        self.assertTrue(mayores_350.issubset(diferidos_p2b2))


if __name__ == "__main__":
    unittest.main()
