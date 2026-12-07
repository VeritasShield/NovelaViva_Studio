"""
tests/test_p2b2_js_esm_and_zero_god_objects.py - Pruebas herméticas Sprint P2-B2.
Verifica:
1. Carga única <script type="module" src="/js/app.js"> sin scripts clásicos ni URLs externas.
2. Tipo MIME válido para módulos ES en FastAPI, imports relativos .js existentes y bus WS único en telemetry.js.
3. Parseo estricto Node ES Module en todos los .js, 0 catches silenciosos y 0 acoplamiento inter-módulo window.*.
4. CERO archivos fuente de aplicación (>350 LOC) restantes en todo el repositorio.
5. config.json excluido de Git (.gitignore / git ls-files vacío) y preservado intacto en disco.
"""

from pathlib import Path
import re
import subprocess
import unittest

from fastapi.testclient import TestClient


class TestP2B2JsEsmAndZeroGodObjects(unittest.TestCase):
    """Pruebas de cierre Sprint P2-B2: ES Modules nativos y 0 God Objects."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.js_dir = cls.base_dir / "ui" / "web" / "js"

    def test_01_index_loads_single_native_es_module_entrypoint(self) -> None:
        """GET / sirve exclusivamente <script type='module' src='/js/app.js'> sin CDNs externos."""
        from ui.server import create_app

        client = TestClient(create_app())
        resp = client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.text

        scripts_js = re.findall(r"<script[^>]*src=[\"']([^\"']+)[\"'][^>]*>", html, re.IGNORECASE)
        self.assertEqual(scripts_js, ["/js/app.js"])
        self.assertIn('<script type="module" src="/js/app.js"></script>', html)
        self.assertNotIn("fonts.googleapis.com", html.lower())
        self.assertNotIn("fonts.gstatic.com", html.lower())

    def test_02_all_js_modules_served_with_valid_mime_and_resolve_imports(self) -> None:
        """Todos los /js/**/*.js devuelven 200 MIME JS válido, imports .js existentes y 1 solo WebSocket."""
        from ui.server import create_app

        client = TestClient(create_app())
        js_files = sorted(self.js_dir.rglob("*.js"))
        self.assertGreaterEqual(len(js_files), 15)

        import_re = re.compile(r"""^\s*import\s+(?:[^'"]+from\s+)?['"](\.[^'"]+)['"]""", re.MULTILINE)
        ws_owners = {}

        for js_file in js_files:
            rel_js = js_file.relative_to(self.base_dir / "ui" / "web").as_posix()
            resp = client.get(f"/{rel_js}")
            self.assertEqual(resp.status_code, 200, f"Fallo sirviendo /{rel_js}")
            ctype = resp.headers.get("content-type", "").lower()
            self.assertTrue(
                "javascript" in ctype,
                f"Content-Type inválido para /{rel_js}: {ctype}",
            )

            txt = js_file.read_text(encoding="utf-8")
            for imp in import_re.findall(txt):
                self.assertTrue(imp.endswith(".js"), f"Import relativo sin .js en {rel_js}: {imp}")
                target = (js_file.parent / imp).resolve()
                self.assertTrue(target.is_file(), f"Import roto en {rel_js}: {imp}")

            ws_count = len(re.findall(r"\bnew\s+WebSocket\b", txt))
            if ws_count:
                ws_owners[js_file.name] = ws_count

        self.assertEqual(ws_owners, {"telemetry.js": 1})

    def test_03_node_esm_syntax_zero_silent_catches_and_no_intermodule_window_nv(self) -> None:
        """Parseo estricto ES Module en Node v22, 0 catches silenciosos y 0 window.NV* / acoplamiento."""
        js_files = sorted(self.js_dir.rglob("*.js"))
        js_rel_list = [p.relative_to(self.base_dir).as_posix() for p in js_files]

        script_node = (
            "import fs from 'node:fs'; import vm from 'node:vm';"
            "const files = JSON.parse(process.argv[1]);"
            "for (const f of files) {"
            "  const src = fs.readFileSync(f, 'utf8');"
            "  new vm.SourceTextModule(src, { identifier: f });"
            "}"
        )
        import json
        proc = subprocess.run(
            ["node", "--experimental-vm-modules", "--input-type=module", "-e", script_node, json.dumps(js_rel_list)],
            cwd=str(self.base_dir),
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, f"Error de sintaxis ESM en Node:\n{proc.stderr}")

        silent_re = re.compile(
            r"catch\s*(?:\([^)]*\))?\s*\{\s*\}|\.catch\(\s*(?:\([^)]*\)|[a-zA-Z_$][\w$]*)\s*=>\s*(?:null|undefined|\{\s*\})\s*\)"
        )
        forbidden_window_re = re.compile(
            r"\bwindow\.(?:NV\w*|dashboard|entityManager|entityModal|entityProposals|fxStudio|fxCatalogView|telemetry|actualizarIndicadorCB|ejecutarAccionBoton|escapeHtml)\b"
        )
        for js_file in js_files:
            txt = js_file.read_text(encoding="utf-8")
            rel = js_file.relative_to(self.base_dir).as_posix()
            self.assertIsNone(silent_re.search(txt), f"Catch silencioso en {rel}")
            self.assertIsNone(forbidden_window_re.search(txt), f"Acoplamiento window.* prohibido en {rel}")
            if js_file.name != "app.js":
                self.assertIsNone(
                    re.search(r"\bwindow\.(?:app|editorWorkbench)\b", txt),
                    f"Uso indebido de window.app/editorWorkbench en {rel}",
                )

    def test_04_zero_god_objects_remaining_across_entire_repo(self) -> None:
        """Gate global P2-B2: CERO archivos fuente de aplicación (>350 LOC) en todo el repositorio."""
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

    def test_05_config_json_untracked_in_git_and_preserved_on_disk(self) -> None:
        """config.json debe estar ignorado por Git, no rastreado y config.example.json presente."""
        gitignore = (self.base_dir / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("config.json", [ln.strip() for ln in gitignore])
        self.assertTrue((self.base_dir / "config.example.json").is_file())
        cfg_local = self.base_dir / "config.json"
        if cfg_local.exists():
            self.assertTrue(cfg_local.is_file())
        ls = subprocess.check_output(["git", "ls-files", "config.json"], cwd=str(self.base_dir), text=True).strip()
        self.assertEqual(ls, "")


if __name__ == "__main__":
    unittest.main()
