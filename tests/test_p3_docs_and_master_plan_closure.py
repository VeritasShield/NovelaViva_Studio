"""
tests/test_p3_docs_and_master_plan_closure.py - Pruebas herméticas de cierre Sprint P3 (<= 140 LOC).
Verifica:
1. Cero deriva documental en AI_CONTEXT.md (rutas reales existentes y cero tokens P1.4).
2. Cierre completo [x] de todos los Sprints en PLAN_MAESTRO_REMEDIACION.md.
3. Limpieza de artefactos huérfanos en raíz y existencia de config.example.json sin secretos.
4. Cumplimiento global <= 350 LOC y holgura DRY de core/parser_narrativa_pensamientos.py.
"""

import json
from pathlib import Path
import re
import unittest


class TestP3DocsAndMasterPlanClosure(unittest.TestCase):
    """Pruebas de cierre documental y arquitectónico del Plan Maestro."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent

    def test_01_ai_context_zero_drift_real_paths_and_zero_p14_tokens(self) -> None:
        """AI_CONTEXT.md describe la arquitectura modular real, sin rutas rotas ni tokens P1.4."""
        ai_ctx = self.base_dir / "AI_CONTEXT.md"
        self.assertTrue(ai_ctx.is_file())
        txt = ai_ctx.read_text(encoding="utf-8")

        for esperado in (
            "core/studio_engine.py",
            "ui/web_composer.py",
            "global_db/css/01_tokens_base.css",
            "ui/web/css/parts/",
            '<script type="module" src="/js/app.js">',
            "pytest -q",
        ):
            self.assertIn(esperado, txt)

        # Toda ruta explícita citada con extensión de código/activo debe existir en disco
        path_re = re.compile(
            r"`((?:core|ui|scripts|global_db|tests)/[A-Za-z0-9_./-]+\.(?:py|js|css|html|json))`"
        )
        faltantes = [
            rel for rel in sorted(set(path_re.findall(txt)))
            if not (self.base_dir / rel).is_file()
        ]
        self.assertEqual(faltantes, [], f"Rutas inexistentes citadas en AI_CONTEXT.md: {faltantes}")

        p14_re = re.compile(
            r"\blin_jie\b|\bgongja\b|\bklein\b|\broselle\b|\blord\s+of\s+the\s+mysteries\b|"
            r"\bsss[- ]class\b|\bdemon\s+god's\s+lackey\b",
            re.IGNORECASE,
        )
        self.assertIsNone(p14_re.search(txt))

    def test_02_master_plan_all_sprints_marked_complete(self) -> None:
        """PLAN_MAESTRO_REMEDIACION.md marca [x] del Sprint P0-A al Sprint P3."""
        plan_txt = (self.base_dir / "PLAN_MAESTRO_REMEDIACION.md").read_text(encoding="utf-8")
        tracker_block = plan_txt.split("## 1. Resumen Ejecutivo", 1)[0]
        checked = re.findall(r"^- \[x\] \*\*Sprint ([A-Z0-9-]+)", tracker_block, re.MULTILINE)
        unchecked = re.findall(r"^- \[ \] \*\*Sprint ([A-Z0-9-]+)", tracker_block, re.MULTILINE)
        self.assertEqual(unchecked, [])
        self.assertEqual(checked, ["P0-A", "P0-B", "P1-A", "P1-B", "P2-A", "P2-B", "P2-C", "P3"])

    def test_03_root_orphans_cleaned_and_config_example_present(self) -> None:
        """Basura huérfana de raíz eliminada y config.example.json válido sin secretos."""
        for orphan in (
            "temp_1_100.txt",
            "temp_base_pre.txt",
            "scratch",
            "tests_webp_out",
            "no_soy_vasallo_del_dios_demonio",
        ):
            self.assertFalse((self.base_dir / orphan).exists(), f"Huérfano aún presente: {orphan}")

        cfg_ex = self.base_dir / "config.example.json"
        self.assertTrue(cfg_ex.is_file())
        data = json.loads(cfg_ex.read_text(encoding="utf-8"))
        self.assertEqual(data.get("ia", {}).get("gemini", {}).get("api_key"), "")

    def test_04_final_zero_god_objects_and_parser_narrativa_headroom(self) -> None:
        """Cero archivos fuente >350 LOC y parser_narrativa_pensamientos con holgura DRY <=300 LOC."""
        p_nar = self.base_dir / "core" / "parser_narrativa_pensamientos.py"
        loc_nar = len(p_nar.read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(loc_nar, 300)

        excedidos = []
        archivos = [self.base_dir / "main.py"]
        for carpeta in ("core", "ui", "scripts", "global_db"):
            raiz = self.base_dir / carpeta
            if raiz.exists():
                archivos.extend(
                    p for p in raiz.rglob("*")
                    if p.is_file() and p.suffix in {".py", ".js", ".css", ".html"} and "__pycache__" not in p.parts
                )
        for archivo in sorted(archivos):
            loc = len(archivo.read_text(encoding="utf-8", errors="replace").splitlines())
            if loc > 350:
                excedidos.append(f"{archivo.relative_to(self.base_dir).as_posix()}: {loc}")
        self.assertEqual(excedidos, [])


if __name__ == "__main__":
    unittest.main()
