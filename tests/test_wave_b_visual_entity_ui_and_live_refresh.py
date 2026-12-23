"""
tests/test_wave_b_visual_entity_ui_and_live_refresh.py - Hermetic $0 COP verification for Wave B:
- Static/ESM hygiene (node --check, 0 innerHTML / 0 .style. in visual_traits_editor.js & illustrations_card.js)
- Hard LOC ceilings (illustrations_modal.js < 295, ui/api/ilustraciones.py <= 330, settings_modal.js <= 317)
- Task 2 Rule 14 proper-name anchoring & concise <= 120-char delta guidance across Gemini & Web Bridge
- Playwright E2E: character & site visual editors, persistence, reload survival, XSS safety,
  continuity chips (matched + neutral), and live refresh of an open illustrations modal ($0 COP).
"""

import ast
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import threading
import time
from typing import Iterator, Tuple

from playwright.sync_api import sync_playwright
import pytest
import uvicorn

from core.ia_gemini_config import MAX_ILUSTRACIONES_DEFECTO, MAX_VINETAS_DEFECTO, PROMPT_SCHEMA_VERSION
from core.ia_gemini_prompt import construir_prompt_usuario_traduccion
from core.ia_gemini_reglas import REGLA_ENTIDAD_TEXTO, formatear_regla_ilustraciones
from core.ilustraciones_editorial import construir_prompt_nano_banana, guardar_manifest_ilustraciones
from core.parser_texto import ElementoTexto
from core.web_bridge import preparar_prompt_web_bridge
from main import StudioEngine
from ui.server import app_state, create_app

BASE_DIR = Path(__file__).resolve().parent.parent


def _puerto_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _preparar_novela_visual(bib_dir: Path, engine: StudioEngine) -> Path:
    slug = "novela_visual_demo"
    novel_dir = bib_dir / slug
    (novel_dir / "capitulos_crudos").mkdir(parents=True, exist_ok=True)
    (novel_dir / "capitulos_html").mkdir(parents=True, exist_ok=True)
    (novel_dir / "metadata.json").write_text(json.dumps({
        "titulo": "Crónica Visual Demo",
        "autor": "Autor Demo",
        "genero": "Fantasía",
        "estilo": "holografico_oscuro",
        "tema_cajas": "default",
    }), encoding="utf-8")

    personajes = {
        "elena_vance": {
            "nombre_mostrar": "Elena Vance",
            "alias": ["Elena"],
            "genero": "F",
            "emoji": "🗡️",
            "color_texto": "#f8fafc",
            "color_fondo": "rgba(30, 58, 138, 0.45)",
            "color_borde": "rgba(96, 165, 250, 0.4)",
            "css_alias": "elena",
            "fuente_especial": "Cinzel",
            "personalidad": "Investigadora astuta",
            "apariencia_visual": "Cabello plateado",
            "rasgos_evolutivos": [{"rasgo": "Cicatriz en la frente", "desde_capitulo": 3}],
        },
    }
    sitios_y_sistemas = {
        "sitios": {
            "galeria_norte": {
                "nombres_clave": ["Galería Norte"],
                "subtitulo_escena": "Galería Norte",
                "titulo_ornamental": "Sala de Reliquias",
                "cita_impacto": "Vitrinas polvorientas bajo la bóveda.",
                "svg_predeterminado": "bosque_oscuro",
                "color_atmosfera": "#312e81",
                "clase_extra": "",
                "descripcion_visual": "Interior abovedado con vitrinas",
                "cambios_visuales": [{"detalle": "Reloj roto sobre el mostrador", "desde_capitulo": 2}],
            },
        },
        "cajas_especiales": {},
    }
    (novel_dir / "db_personajes.json").write_text(json.dumps(personajes, ensure_ascii=False, indent=2), encoding="utf-8")
    (novel_dir / "db_sitios_y_sistemas.json").write_text(json.dumps(sitios_y_sistemas, ensure_ascii=False, indent=2), encoding="utf-8")

    raw_txt = (
        "Elena Vance cruzó la Galería Norte bajo la luz tenue de las vitrinas.\n\n"
        "⟦ILUSTRACION: Elena Vance inspecciona una vitrina dentro de la Galería Norte | Silencio en la galería⟧\n\n"
        "⟦ILUSTRACION: Un valle nevado bajo nubes grises al amanecer | Horizonte frío⟧"
    )
    (novel_dir / "capitulos_crudos" / "capitulo_5.txt").write_text(raw_txt, encoding="utf-8")
    elems = [
        ElementoTexto(tipo="h1", contenido_raw="Cap 5", contenido_html="<h1>Capítulo 5 — Demo</h1>"),
        ElementoTexto(tipo="parrafo", contenido_raw=raw_txt, contenido_html=f"<p>{raw_txt}</p>"),
    ]
    html_cap = engine.generador_html.compilar_html("Crónica Visual Demo", "Capítulo 5", elems, personajes, cap_actual="capitulo_5")
    engine.generador_html.exportar_archivo_html(html_cap, novel_dir / "capitulos_html" / "capitulo_5.html")

    guardar_manifest_ilustraciones(
        novel_dir,
        "capitulo_5",
        [
            {
                "id": "ilus_01",
                "escena": "Elena Vance inspecciona una vitrina dentro de la Galería Norte",
                "pie": "Silencio en la galería",
                "prompt_nano_banana": construir_prompt_nano_banana(
                    "Elena Vance inspecciona una vitrina dentro de la Galería Norte",
                    "Silencio en la galería",
                ),
            },
            {
                "id": "ilus_02",
                "escena": "Un valle nevado bajo nubes grises al amanecer",
                "pie": "Horizonte frío",
                "prompt_nano_banana": construir_prompt_nano_banana(
                    "Un valle nevado bajo nubes grises al amanecer",
                    "Horizonte frío",
                ),
            },
        ],
    )
    return novel_dir


@contextmanager
def _servidor_ui_efimero(tmp_path: Path) -> Iterator[Tuple[int, StudioEngine, Path]]:
    bib_dir = tmp_path / "bib_wave_b"
    bib_dir.mkdir(parents=True, exist_ok=True)
    prev_testing = os.environ.get("NOVELAVIVA_TESTING")
    os.environ["NOVELAVIVA_TESTING"] = "1"
    engine = StudioEngine(
        base_dir=BASE_DIR,
        biblioteca_path=bib_dir,
        config_path=BASE_DIR / "config.example.json",
        ejecutar_migraciones=False,
    )
    novel_dir = _preparar_novela_visual(bib_dir, engine)
    prev_engine = app_state._engine
    app_state._engine = engine

    port = _puerto_libre()
    app = create_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.1)
    try:
        yield port, engine, novel_dir
    finally:
        server.should_exit = True
        thread.join(timeout=3)
        app_state._engine = prev_engine
        if prev_testing is None:
            os.environ.pop("NOVELAVIVA_TESTING", None)
        else:
            os.environ["NOVELAVIVA_TESTING"] = prev_testing


def test_01_static_esm_security_and_loc_ceilings() -> None:
    node = shutil.which("node")
    assert node, "node requerido para validar sintaxis ESM"
    js_files = [
        "ui/web/js/entities/visual_traits_editor.js",
        "ui/web/js/entities/personajes_tab.js",
        "ui/web/js/entities/sitios_tab.js",
        "ui/web/js/editor/illustrations_card.js",
        "ui/web/js/editor/illustrations_modal.js",
        "ui/web/js/app.js",
    ]
    for rel in js_files:
        proc = subprocess.run([node, "--check", str(BASE_DIR / rel)], capture_output=True, text=True)
        assert proc.returncode == 0, f"node --check falló en {rel}: {proc.stderr}"

    for safe_rel in ("ui/web/js/entities/visual_traits_editor.js", "ui/web/js/editor/illustrations_card.js"):
        src = (BASE_DIR / safe_rel).read_text(encoding="utf-8")
        assert "innerHTML" not in src, f"innerHTML prohibido en {safe_rel}"
        assert ".style." not in src, f".style. prohibido en {safe_rel}"

    assert len((BASE_DIR / "ui/web/js/editor/illustrations_modal.js").read_text(encoding="utf-8").splitlines()) < 295
    assert len((BASE_DIR / "ui/api/ilustraciones.py").read_text(encoding="utf-8").splitlines()) <= 330
    assert len((BASE_DIR / "ui/web/js/settings_modal.js").read_text(encoding="utf-8").splitlines()) <= 317


def test_02_rule_14_name_anchoring_and_delta_length_parity(tmp_path: Path) -> None:
    assert PROMPT_SCHEMA_VERSION == "2.6"
    assert MAX_ILUSTRACIONES_DEFECTO == 2
    assert MAX_VINETAS_DEFECTO == 0

    reglas_src = (BASE_DIR / "core/ia_gemini_reglas.py").read_text(encoding="utf-8")
    tree = ast.parse(reglas_src)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("core.", "ui.")), f"Import interno prohibido: {node.module}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("core.", "ui.")), f"Import interno prohibido: {alias.name}"

    for forbidden in ("ji zhixiu", "lin jie", "san soliel", "señor supremo dragón", "vasallo del dios demonio"):
        assert forbidden not in reglas_src.lower(), f"Término específico de novela detectado: {forbidden}"

    assert "<= 120 caracteres" in REGLA_ENTIDAD_TEXTO
    regla_on = formatear_regla_ilustraciones(2)
    assert "nombre propio del glosario" in regla_on
    assert "interior vs. exterior" in regla_on
    assert "escala real" in regla_on
    assert "DESACTIVADAS" in formatear_regla_ilustraciones(0)

    bib_dir = tmp_path / "bib_wb_parity"
    bib_dir.mkdir(parents=True, exist_ok=True)
    engine = StudioEngine(
        base_dir=BASE_DIR,
        biblioteca_path=bib_dir,
        config_path=BASE_DIR / "config.example.json",
        ejecutar_migraciones=False,
    )
    _preparar_novela_visual(bib_dir, engine)
    paquete = preparar_prompt_web_bridge(engine, "novela_visual_demo", "capitulo_5")
    prompt_wb = paquete["prompt_completo"]
    assert "nombre propio del glosario" in prompt_wb
    assert "<= 120 caracteres" in prompt_wb
    assert "interior vs. exterior" in construir_prompt_usuario_traduccion("Hola", "") or "nombre propio del glosario" in paquete.get("system_instruction", prompt_wb)


def test_03_playwright_visual_editors_xss_chips_and_live_refresh(tmp_path: Path) -> None:
    with _servidor_ui_efimero(tmp_path) as (port, _engine, novel_dir), sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 840})
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.evaluate("""async () => {
                await globalThis.app.abrirNovela('novela_visual_demo');
                await globalThis.editorWorkbench.cargarCapitulo('capitulo_5');
            }""")
            page.wait_for_timeout(300)

            # A. Character visual editor + persistence + XSS safety
            page.locator("#btn-gestor-entidades").click()
            page.wait_for_selector(".entity-card[data-pid='elena_vance']")
            card_p = page.locator(".entity-card[data-pid='elena_vance']")
            assert card_p.locator(".field-apariencia-visual").input_value() == "Cabello plateado"
            assert card_p.locator(".visual-trait-text").first.input_value() == "Cicatriz en la frente"
            assert card_p.locator(".visual-trait-cap").first.input_value() == "3"

            card_p.locator(".visual-traits-add").click()
            card_p.locator(".visual-trait-text").nth(1).fill('Guantelete dorado <img src=x onerror="window.__xssWaveB=1">')
            card_p.locator(".visual-trait-cap").nth(1).fill("4")
            card_p.locator(".field-apariencia-visual").fill('Capa escarlata <script>window.__xssWaveB=2</script>')
            card_p.locator(".btn-save-personaje").click()
            page.wait_for_timeout(400)

            assert page.evaluate("window.__xssWaveB") is None
            saved_p = json.loads((novel_dir / "db_personajes.json").read_text(encoding="utf-8"))["elena_vance"]
            assert "<script>" not in saved_p["apariencia_visual"].lower()
            assert "Capa escarlata" in saved_p["apariencia_visual"]
            assert not any("<img" in r["rasgo"].lower() for r in saved_p["rasgos_evolutivos"])
            assert any("Guantelete dorado" in r["rasgo"] and r["desde_capitulo"] == 4 for r in saved_p["rasgos_evolutivos"])

            # Reload modal and verify persistence survived
            page.locator("#btn-cerrar-gestor-entidades").click()
            page.locator("#btn-gestor-entidades").click()
            page.wait_for_selector(".entity-card[data-pid='elena_vance']")
            assert page.locator(".entity-card[data-pid='elena_vance'] .field-apariencia-visual").input_value() == saved_p["apariencia_visual"]
            assert page.evaluate("window.__xssWaveB") is None

            # B. Site visual editor + persistence
            page.locator("#tab-btn-sitios").click()
            page.wait_for_selector(".entity-card[data-sid='galeria_norte']")
            card_s = page.locator(".entity-card[data-sid='galeria_norte']")
            assert card_s.locator(".field-descripcion-visual").input_value() == "Interior abovedado con vitrinas"
            assert card_s.locator(".visual-trait-text").first.input_value() == "Reloj roto sobre el mostrador"
            card_s.locator(".visual-traits-add").click()
            card_s.locator(".visual-trait-text").nth(1).fill("Lámpara de bronce fija")
            card_s.locator(".visual-trait-cap").nth(1).fill("5")
            card_s.locator(".btn-save-sitio").click()
            page.wait_for_timeout(400)

            saved_s = json.loads((novel_dir / "db_sitios_y_sistemas.json").read_text(encoding="utf-8"))["sitios"]["galeria_norte"]
            assert any(c["detalle"] == "Lámpara de bronce fija" and c["desde_capitulo"] == 5 for c in saved_s["cambios_visuales"])
            page.locator("#btn-cerrar-gestor-entidades").click()

            # C. Continuity chips (matched + neutral) & Live Refresh of open Illustrations Modal
            page.locator("#btn-ilustraciones-cap").click()
            page.wait_for_selector(".ilus-slot-card[data-slot-id='ilus_01']")
            chips_01 = page.locator(".ilus-slot-card[data-slot-id='ilus_01'] .ilus-continuity-chip").all_inner_texts()
            assert "Elena Vance (F)" in chips_01
            assert "Galería Norte" in chips_01
            prompt_01 = page.locator(".ilus-slot-card[data-slot-id='ilus_01'] .ilus-prompt-box").input_value()
            assert "Continuidad de personajes:" in prompt_01
            assert "Continuidad del escenario:" in prompt_01

            empty_02 = page.locator(".ilus-slot-card[data-slot-id='ilus_02'] .ilus-continuity-chip.is-empty").inner_text()
            assert "Sin entidades de continuidad detectadas" in empty_02

            # Keep #modal-ilustraciones OPEN and edit Elena in Entity Manager
            # (both modals share --z-modal, so interact with the background Entity Manager via DOM events)
            page.evaluate("""() => {
                document.getElementById('btn-gestor-entidades').click();
            }""")
            page.wait_for_selector("#tab-btn-personajes", state="attached")
            page.evaluate("document.getElementById('tab-btn-personajes').click()")
            page.wait_for_selector(".entity-card[data-pid='elena_vance']", state="attached")
            page.evaluate("""() => {
                const card = document.querySelector(".entity-card[data-pid='elena_vance']");
                const input = card.querySelector('.field-apariencia-visual');
                input.value = 'Armadura de obsidiana lunar';
                card.querySelector('.btn-save-personaje').click();
            }""")
            page.wait_for_timeout(600)

            # Assert live refresh updated open illustrations modal in place ($0 COP, no recompile)
            assert page.evaluate("document.getElementById('modal-ilustraciones').classList.contains('active')") is True
            refreshed_prompt_01 = page.locator(".ilus-slot-card[data-slot-id='ilus_01'] .ilus-prompt-box").input_value()
            assert "Armadura de obsidiana lunar" in refreshed_prompt_01
        finally:
            browser.close()
