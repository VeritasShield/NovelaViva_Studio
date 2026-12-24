"""
tests/test_v211_wave3_entities_ui_e2e.py - Hermetic $0 COP verification for v2.11.0 Wave 3:
- Static Safe-DOM (0 innerHTML/outerHTML/insertAdjacentHTML in new JS modules),
  0 inline style=/on*= in modal_gestor_entidades.html, Node ESM syntax check (all 39 JS files),
  and tight LOC ceilings.
- Playwright E2E: categorized emoji palette popover, live .c-tag-preview sync BEFORE save,
  1-click auto-harmonize rgba(...) derivation, $0 COP cache-preservation toast,
  hotReloadLector() live reader refresh, and strict cache hash/bytes invariance.
- Playwright E2E: Rangos y Glosario tab full CRUD (create, edit, persist, delete)
  and exact Zero-State {} parity when emptied.
"""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import threading
import time
from typing import Iterator, Tuple

from playwright.sync_api import sync_playwright
import uvicorn

from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_terminos_y_cache import GestorTerminosYCache
from main import StudioEngine
from ui.server import app_state, create_app

BASE_DIR = Path(__file__).resolve().parent.parent


def _puerto_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _preparar_novela_wave3(bib_dir: Path, engine: StudioEngine) -> Tuple[Path, str, str, Path]:
    slug = "novela_ui_wave3_demo"
    novel_dir = bib_dir / slug
    (novel_dir / "capitulos_crudos").mkdir(parents=True, exist_ok=True)
    (novel_dir / "capitulos_html").mkdir(parents=True, exist_ok=True)
    (novel_dir / "metadata.json").write_text(json.dumps({
        "titulo": "Crónica UI Wave 3",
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
            "color_texto": "#fef08a",
            "color_fondo": "rgba(45, 26, 14, 0.6)",
            "color_borde": "rgba(217, 119, 6, 0.4)",
            "css_alias": "elena",
            "fuente_especial": "Cinzel",
            "personalidad": "Investigadora astuta",
            "apariencia_visual": "Cabello plateado",
            "rasgos_evolutivos": [],
        },
    }
    (novel_dir / "db_personajes.json").write_text(json.dumps(personajes, ensure_ascii=False, indent=2), encoding="utf-8")
    (novel_dir / "db_sitios_y_sistemas.json").write_text(
        json.dumps({"sitios": {}, "cajas_especiales": {}}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    raw_txt = (
        "Capítulo 5\n\n"
        "Elena Vance entró en la sala principal.\n\n"
        "⟦H:elena_vance⟧—El sello sigue intacto —murmuró Elena Vance.\n"
    )
    (novel_dir / "capitulos_crudos" / "capitulo_5.txt").write_text(raw_txt, encoding="utf-8")

    pre_hash = GestorTerminosYCache.calcular_hash_capitulo(raw_txt)
    engine.repositorio.guardar_traduccion_cache(
        slug,
        pre_hash,
        raw_txt,
        tier="gemini",
        prompt_schema_version=PROMPT_SCHEMA_VERSION,
        origen_proveedor="web_bridge",
        modelo_efectivo="web_bridge",
    )
    cache_file = novel_dir / ".cache_traduccion" / f"{pre_hash}_gemini.json"
    assert cache_file.exists()

    # Compilación inicial autónoma ($0 COP vía caché determinista)
    html_inicial = (
        "<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'></head>"
        "<body><h1>Capítulo 5</h1><p>Elena Vance entró en la sala principal.</p></body></html>"
    )
    (novel_dir / "capitulos_html" / "capitulo_5.html").write_text(html_inicial, encoding="utf-8")
    return novel_dir, slug, raw_txt, cache_file


@contextmanager
def _servidor_ui_efimero(tmp_path: Path) -> Iterator[Tuple[int, StudioEngine, Path, str, str, Path]]:
    bib_dir = tmp_path / "bib_wave3"
    bib_dir.mkdir(parents=True, exist_ok=True)
    prev_testing = os.environ.get("NOVELAVIVA_TESTING")
    os.environ["NOVELAVIVA_TESTING"] = "1"
    engine = StudioEngine(
        base_dir=BASE_DIR,
        biblioteca_path=bib_dir,
        config_path=BASE_DIR / "config.example.json",
        ejecutar_migraciones=False,
    )
    novel_dir, slug, raw_txt, cache_file = _preparar_novela_wave3(bib_dir, engine)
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
        yield port, engine, novel_dir, slug, raw_txt, cache_file
    finally:
        server.should_exit = True
        thread.join(timeout=3)
        app_state._engine = prev_engine
        if prev_testing is None:
            os.environ.pop("NOVELAVIVA_TESTING", None)
        else:
            os.environ["NOVELAVIVA_TESTING"] = prev_testing


def test_01_static_safe_dom_esm_and_loc_ceilings() -> None:
    node = shutil.which("node")
    assert node, "node requerido para validar sintaxis ESM"

    js_files = sorted((BASE_DIR / "ui" / "web" / "js").rglob("*.js"))
    assert len(js_files) == 40, f"Se esperaban 40 archivos JS, encontrados {len(js_files)}"
    for jf in js_files:
        proc = subprocess.run([node, "--input-type=module", "--check"], stdin=jf.open("rb"), capture_output=True)
        assert proc.returncode == 0, f"ESM inválido en {jf}: {proc.stderr.decode('utf-8', 'replace')}"

    for rel in ("ui/web/js/entities/emoji_color_picker.js", "ui/web/js/entities/rangos_glosario_tab.js"):
        src = (BASE_DIR / rel).read_text(encoding="utf-8")
        for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML"):
            assert banned not in src, f"{banned} prohibido en {rel}"

    modal_html = (BASE_DIR / "ui/web/partials/modal_gestor_entidades.html").read_text(encoding="utf-8")
    assert not re.search(r"\bstyle\s*=", modal_html, re.IGNORECASE), "style= prohibido en modal_gestor_entidades.html"
    assert not re.search(r"\bon[a-z]+\s*=", modal_html, re.IGNORECASE), "on*= prohibido en modal_gestor_entidades.html"

    ceilings = {
        "ui/web/js/entities/emoji_color_picker.js": 160,
        "ui/web/js/entities/personajes_tab.js": 270,
        "ui/web/js/entities/rangos_glosario_tab.js": 240,
        "ui/web/js/entity_manager.js": 186,
        "ui/web/partials/modal_gestor_entidades.html": 32,
        "ui/web/css/parts/06_modals_entities.css": 350,
    }
    for rel, cap in ceilings.items():
        loc = len((BASE_DIR / rel).read_text(encoding="utf-8").splitlines())
        assert loc <= cap, f"{rel} excede techo: {loc} > {cap}"


def test_02_playwright_emoji_picker_auto_harmonize_cache_safe_and_hot_reload(tmp_path: Path) -> None:
    with _servidor_ui_efimero(tmp_path) as (port, _engine, novel_dir, slug, raw_txt, cache_file), sync_playwright() as p:
        pre_hash = GestorTerminosYCache.calcular_hash_capitulo(raw_txt)
        pre_cache_bytes_sha = hashlib.sha256(cache_file.read_bytes()).hexdigest()

        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 840})
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.evaluate(f"""async () => {{
                await globalThis.app.abrirNovela('{slug}');
                await globalThis.editorWorkbench.cargarCapitulo('capitulo_5');
            }}""")
            page.wait_for_timeout(300)

            page.locator("#btn-gestor-entidades").click()
            page.wait_for_selector(".entity-card[data-pid='elena_vance']")
            card = page.locator(".entity-card[data-pid='elena_vance']")

            # Abrir popover de emojis y elegir 🔮 -> preview en vivo ANTES de guardar
            card.locator(".emoji-picker-btn").click()
            page.wait_for_selector(".entity-card[data-pid='elena_vance'] .emoji-popover.is-open")
            card.locator(".emoji-opt-btn[aria-label='🔮']").click()
            assert card.locator(".field-emoji").input_value() == "🔮"
            assert card.locator(".c-tag-preview .c-emoji").inner_text().strip() == "🔮"

            # Cambiar color de texto y ejecutar Auto-armonizar fondo/borde
            card.locator(".field-color-txt").fill("#38bdf8")
            card.locator(".btn-auto-harmonize").click()
            bg_val = card.locator(".field-color-bg").input_value()
            borde_val = card.locator(".field-color-borde").input_value()
            assert re.match(r"^rgba\(\d+,\s*\d+,\s*\d+,\s*0\.55\)$", bg_val), f"Fondo inesperado: {bg_val}"
            assert re.match(r"^rgba\(56,\s*189,\s*248,\s*0\.55\)$", borde_val), f"Borde inesperado: {borde_val}"
            assert "rgb(56, 189, 248)" in card.locator(".c-tag-preview").evaluate("el => getComputedStyle(el).color")

            # Guardar -> toast $0 COP + hotReloadLector() + invariancia de caché
            card.locator(".btn-save-personaje").click()
            page.wait_for_selector("#toast-container .toast-success")
            toast_txt = page.locator("#toast-container .toast-success").last.inner_text()
            assert "$0 COP" in toast_txt
            assert "caché" in toast_txt.lower()
            page.wait_for_timeout(800)

            saved_p = json.loads((novel_dir / "db_personajes.json").read_text(encoding="utf-8"))["elena_vance"]
            assert saved_p["emoji"] == "🔮"
            assert saved_p["color_texto"].lower() == "#38bdf8"

            # Lector iframe actualizado tras hotReloadLector()
            html_compilado = (novel_dir / "capitulos_html" / "capitulo_5.html").read_text(encoding="utf-8")
            assert "🔮" in html_compilado
            assert "#38bdf8" in html_compilado.lower()
            iframe_src = page.locator("#live-reader").get_attribute("src") or ""
            assert f"/api/capitulos/{slug}/html/capitulo_5" in iframe_src

            # Invariancia estricta del hash y bytes de la caché de traducción
            assert GestorTerminosYCache.calcular_hash_capitulo(raw_txt) == pre_hash
            assert hashlib.sha256(cache_file.read_bytes()).hexdigest() == pre_cache_bytes_sha
        finally:
            browser.close()


def test_03_playwright_rangos_glosario_full_crud_and_zero_state_parity(tmp_path: Path) -> None:
    with _servidor_ui_efimero(tmp_path) as (port, _engine, novel_dir, slug, _raw_txt, _cache_file), sync_playwright() as p:
        db_file = novel_dir / "db_sitios_y_sistemas.json"
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 840})
            page.on("dialog", lambda d: d.accept())
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.evaluate(f"""async () => {{
                await globalThis.app.abrirNovela('{slug}');
                await globalThis.editorWorkbench.cargarCapitulo('capitulo_5');
            }}""")
            page.wait_for_timeout(250)

            page.locator("#btn-gestor-entidades").click()
            page.wait_for_selector("#tab-btn-rangos-glosario")
            page.locator("#tab-btn-rangos-glosario").click()

            # Estados vacíos Zero-State {}
            page.wait_for_selector(".sistemas-empty[data-empty='rangos']")
            page.wait_for_selector(".sistemas-empty[data-empty='terminos']")

            # Crear rango (tier 4) y término (faccion)
            page.locator(".input-rango-nombre").fill("Rango Arcano")
            page.locator(".select-rango-tier").select_option("4")
            page.locator(".input-rango-claves").fill("Rango Arcano, Arcane Rank")
            page.locator(".btn-crear-rango").click()
            page.wait_for_selector(".sistemas-row[data-rango-id='rango_arcano']")

            page.locator(".input-termino-es").fill("Orden del Alba")
            page.locator(".select-termino-cat").select_option("faccion")
            page.locator(".input-termino-claves").fill("Order of Dawn, Dawn Order")
            page.locator(".btn-crear-termino").click()
            page.wait_for_selector(".sistemas-row[data-termino-id='orden_del_alba']")

            db_created = json.loads(db_file.read_text(encoding="utf-8"))
            assert db_created["rangos"]["rango_arcano"]["tier"] == 4
            assert "Arcane Rank" in db_created["rangos"]["rango_arcano"]["claves"]
            assert db_created["glosario_terminos"]["orden_del_alba"]["categoria"] == "faccion"

            # Editar rango (tier 5 + clave extra) y término (organizacion)
            row_r = page.locator(".sistemas-row[data-rango-id='rango_arcano']")
            row_r.locator(".field-rango-tier").select_option("5")
            row_r.locator(".field-rango-claves").fill("Rango Arcano, Arcane Rank, Gran Arcano")
            row_r.locator(".btn-save-rango").click()
            page.wait_for_selector(".sistemas-row[data-rango-id='rango_arcano'] .tier-pill-5")

            row_t = page.locator(".sistemas-row[data-termino-id='orden_del_alba']")
            row_t.locator(".field-termino-cat").select_option("organizacion")
            row_t.locator(".btn-save-termino").click()
            page.wait_for_timeout(400)

            db_updated = json.loads(db_file.read_text(encoding="utf-8"))
            assert db_updated["rangos"]["rango_arcano"]["tier"] == 5
            assert "Gran Arcano" in db_updated["rangos"]["rango_arcano"]["claves"]
            assert db_updated["glosario_terminos"]["orden_del_alba"]["categoria"] == "organizacion"

            # Eliminar ambos -> vuelve estado vacío y Zero-State {} exacto
            page.locator(".sistemas-row[data-rango-id='rango_arcano'] .btn-del-rango").click()
            page.wait_for_selector(".sistemas-empty[data-empty='rangos']")
            page.locator(".sistemas-row[data-termino-id='orden_del_alba'] .btn-del-termino").click()
            page.wait_for_selector(".sistemas-empty[data-empty='terminos']")

            assert json.loads(db_file.read_text(encoding="utf-8")) == {"sitios": {}, "cajas_especiales": {}}
        finally:
            browser.close()
