"""
tests/test_pre_v280_attire_waveb_hardening_and_audit_json.py - Hermetic $0 COP regression suite covering:
1. `atuendo_habitual` arc replacement + anti-situational filter (beach -> city round-trip)
2. Scene-priority suppression vs always-on anatomy (gender, apariencia_visual, rasgos_evolutivos)
3. Clean word-boundary truncation + smart `apariencia_visual` backfill + API/UI PUT round-trip
4. Structured continuity metadata & special-character names (`:` / `(`) in illustrations_card.js
5. `hotReloadLector()` / `cargarSlots()` sequencing & Web Bridge `manifest.json` preservation
6. Compilation Audit JSON P1 (`web_bridge_manual` / `unknown_legacy_cache` / sorted `etapas`)
   & compact P2 telemetry (`cambios_visuales_*`, `sitios_totales_db`, `ilustracion_meta`)
7. SSOT constants, zero internal imports in ia_gemini_reglas.py, zero-seeding & ESM hygiene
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

from core.auditoria_hooks import registrar_elementos_en_auditoria
from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.cache_traduccion_meta import MODELO_CACHE_LEGADO, resolver_auditoria_cache_hit
from core.ia_entidades_unificadas import procesar_deltas_entidades
from core.ia_entidades_visual import (
    MAX_CHARS_ATUENDO_HABITUAL,
    MAX_CHARS_EVENTO_VISUAL,
    fusionar_visual_personaje,
    limpiar_descripcion_visual_con_flag,
    resumir_visual_para_glosario,
)
from core.ia_gemini_config import MAX_ILUSTRACIONES_DEFECTO, MAX_VINETAS_DEFECTO, PROMPT_SCHEMA_VERSION
from core.ia_gemini_prompt import formatear_micro_glosario_estructurado
from core.ia_gemini_reglas import REGLA_ENTIDAD_TEXTO
from core.ilustraciones_continuidad import (
    construir_prompt_ilustracion_con_continuidad,
    enriquecer_slots_con_continuidad,
)
from core.ilustraciones_editorial import construir_prompt_nano_banana, guardar_manifest_ilustraciones
from core.parser_modelos import ElementoTexto
from core.repositorio_cache_traduccion import GestorCacheTraduccion
from core.repositorio_novela import RepositorioNovela
from main import StudioEngine
from ui.server import app_state, create_app

BASE_DIR = Path(__file__).resolve().parent.parent


def _puerto_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@contextmanager
def _servidor_ui_efimero(tmp_path: Path) -> Iterator[Tuple[int, StudioEngine, Path]]:
    bib_dir = tmp_path / "bib_prev280"
    bib_dir.mkdir(parents=True, exist_ok=True)
    slug = "novela_prev280"
    novel_dir = bib_dir / slug
    (novel_dir / "capitulos_crudos").mkdir(parents=True, exist_ok=True)
    (novel_dir / "capitulos_html").mkdir(parents=True, exist_ok=True)
    (novel_dir / "metadata.json").write_text(json.dumps({
        "titulo": "Crónica Pre 280", "autor": "Autor Demo", "genero": "Fantasía",
        "estilo": "holografico_oscuro", "tema_cajas": "default",
    }), encoding="utf-8")

    personajes = {
        "kael_vigia": {
            "nombre_mostrar": "Kael (El Vigía)",
            "alias": ["Kael"],
            "genero": "M",
            "emoji": "🛡️",
            "color_texto": "#f8fafc",
            "color_fondo": "rgba(30, 58, 138, 0.45)",
            "color_borde": "rgba(96, 165, 250, 0.4)",
            "css_alias": "kael",
            "fuente_especial": "Cinzel",
            "personalidad": "Observador sereno",
            "apariencia_visual": "Hombre alto con brazo mecánico izquierdo",
            "atuendo_habitual": "Gabardina azul marino y botas negras",
            "rasgos_evolutivos": [{"rasgo": "Cicatriz en la ceja derecha", "desde_capitulo": 2}],
        },
    }
    sitios = {
        "sitios": {
            "torre_norte": {
                "nombres_clave": ["Torre Norte: Nivel (2)", "Torre Norte"],
                "subtitulo_escena": "Torre Norte: Nivel (2)",
                "titulo_ornamental": "Mirador de Piedra",
                "cita_impacto": "Ventanales altos sobre la niebla.",
                "svg_predeterminado": "bosque_oscuro",
                "color_atmosfera": "#312e81",
                "clase_extra": "",
                "descripcion_visual": "Interior circular de piedra gris con mapas clavados",
                "cambios_visuales": [],
            },
        },
        "cajas_especiales": {},
    }
    (novel_dir / "db_personajes.json").write_text(json.dumps(personajes, ensure_ascii=False, indent=2), encoding="utf-8")
    (novel_dir / "db_sitios_y_sistemas.json").write_text(json.dumps(sitios, ensure_ascii=False, indent=2), encoding="utf-8")
    # Raw chapter intentionally has NO ⟦ILUSTRACION:...⟧ markers (simulating a Web Bridge chapter!)
    raw_txt = "Kael (El Vigía) vigilaba la Torre Norte: Nivel (2) en silencio."
    (novel_dir / "capitulos_crudos" / "capitulo_4.txt").write_text(raw_txt, encoding="utf-8")

    prev_testing = os.environ.get("NOVELAVIVA_TESTING")
    os.environ["NOVELAVIVA_TESTING"] = "1"
    engine = StudioEngine(
        base_dir=BASE_DIR, biblioteca_path=bib_dir,
        config_path=BASE_DIR / "config.example.json", ejecutar_migraciones=False,
    )
    elems = [
        ElementoTexto(tipo="h1", contenido_raw="Cap 4", contenido_html="<h1>Capítulo 4</h1>"),
        ElementoTexto(tipo="parrafo", contenido_raw=raw_txt, contenido_html=f"<p>{raw_txt}</p>"),
    ]
    html_cap = engine.generador_html.compilar_html("Crónica Pre 280", "Capítulo 4", elems, personajes, cap_actual="capitulo_4")
    engine.generador_html.exportar_archivo_html(html_cap, novel_dir / "capitulos_html" / "capitulo_4.html")
    guardar_manifest_ilustraciones(
        novel_dir, "capitulo_4",
        [
            {
                "id": "ilus_01",
                "escena": "Kael (El Vigía) observa el mapa en Torre Norte: Nivel (2)",
                "pie": "Vigilancia nocturna",
                "prompt_nano_banana": construir_prompt_nano_banana("Kael (El Vigía) observa el mapa en Torre Norte: Nivel (2)", "Vigilancia nocturna"),
            },
            {
                "id": "ilus_02",
                "escena": "Kael (El Vigía) camina en la playa con traje de baño azul",
                "pie": "Descanso en la costa",
                "prompt_nano_banana": construir_prompt_nano_banana("Kael (El Vigía) camina en la playa con traje de baño azul", "Descanso en la costa"),
            },
        ],
    )
    prev_engine = app_state._engine
    app_state._engine = engine
    port = _puerto_libre()
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="error"))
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


def test_01_atuendo_habitual_arc_replacement_and_situational_filter(tmp_path: Path) -> None:
    repo = RepositorioNovela(tmp_path / "bib")
    slug = "novela_ropa"
    db_p = {
        "mira": {
            "nombre_mostrar": "Mira Solis", "alias": ["Mira Solis"], "genero": "F",
            "apariencia_visual": "Cabello castaño corto y ojos verdes",
            "atuendo_habitual": "Chaqueta de cuero oscura y pantalones grises",
            "rasgos_evolutivos": [{"rasgo": "Cicatriz en la muñeca izquierda", "desde_capitulo": 1}],
        },
    }
    repo.actualizar_o_crear_personaje(slug, "mira", db_p["mira"], proteger_existente=False)

    # 1. Valid arc replacement updates atuendo_habitual
    deltas_ok = [{"id": "mira", "accion": "atuendo_habitual", "atuendo_habitual": "Túnica de campo verde oliva con cinturón de cuero"}]
    _, stats_ok = procesar_deltas_entidades(deltas_ok, "", db_p, {"sitios": {}}, slug=slug, repositorio=repo, nombre_capitulo="capitulo_5")
    assert stats_ok["cambios_visuales"] == 1
    assert "mira" in stats_ok["cambios_visuales_ids"]
    assert db_p["mira"]["atuendo_habitual"] == "Túnica de campo verde oliva con cinturón de cuero"
    assert repo.leer_personajes(slug)["mira"]["atuendo_habitual"] == "Túnica de campo verde oliva con cinturón de cuero"

    # 2. Situational / temporary attire MUST be rejected and counted
    situacionales = [
        "traje de baño azul en la playa", "pijama de seda", "bata de baño",
        "disfraz de guardia", "traje de gala", "ropa empapada",
    ]
    deltas_bad = [{"id": "mira", "accion": "atuendo_habitual", "atuendo_habitual": s} for s in situacionales]
    _, stats_bad = procesar_deltas_entidades(deltas_bad, "", db_p, {"sitios": {}}, slug=slug, repositorio=repo, nombre_capitulo="capitulo_6")
    assert stats_bad["cambios_visuales_rechazados_efimero"] == len(situacionales)
    assert db_p["mira"]["atuendo_habitual"] == "Túnica de campo verde oliva con cinturón de cuero"

    # 3. Returning to city scene without clothing mentions restores everyday atuendo_habitual
    prompt_city, _ = construir_prompt_ilustracion_con_continuidad(
        "Mira Solis camina por la avenida empedrada al atardecer", "Regreso a la ciudad",
        db_personajes=db_p, cap_stem="capitulo_7",
    )
    assert "Túnica de campo verde oliva con cinturón de cuero" in prompt_city


def test_02_scene_priority_suppression_preserves_anatomy() -> None:
    db_p = {
        "kael": {
            "nombre_mostrar": "Kael", "alias": ["Kael"], "genero": "M",
            "apariencia_visual": "Brazo mecánico izquierdo y cabello negro",
            "atuendo_habitual": "Gabardina azul marino",
            "rasgos_evolutivos": [{"rasgo": "Quemadura en el cuello", "desde_capitulo": 2}],
        },
    }
    for escena in (
        "Kael camina en la playa con traje de baño rojo",
        "Kael empuña una espada con armadura de placas pesada",
    ):
        prompt, _ = construir_prompt_ilustracion_con_continuidad(escena, "", db_personajes=db_p, cap_stem="capitulo_5")
        assert "Gabardina azul marino" not in prompt
        assert "hombre" in prompt
        assert "Brazo mecánico izquierdo y cabello negro" in prompt
        assert "Quemadura en el cuello" in prompt


def test_03_word_boundary_truncation_and_smart_backfill() -> None:
    largo = "viste un traje oscuro de tejido grueso con botones de bronce antiguo y hombreras reforzadas que caen sobre botas altas de cuero gastado"
    trunc, flag = limpiar_descripcion_visual_con_flag(largo, 80)
    assert flag is True
    assert trunc.endswith("...")
    assert len(trunc) <= 80
    # Ensure last word before "..." is a whole token from `largo`
    cuerpo = trunc[:-3]
    ultima_palabra = cuerpo.split()[-1]
    assert ultima_palabra in largo.split()

    # Smart backfill: empty apariencia_visual gets base physical descriptor (<= 220), NOT 120-char rasgos_evolutivos
    p_empty = {"nombre_mostrar": "Sera", "alias": ["Sera"], "genero": "F"}
    tel: dict = {}
    cambiado = fusionar_visual_personaje(
        p_empty,
        {"rasgos_evolutivos": [{"rasgo": "Cabello largo platino, ojos ámbar y complexión atlética", "desde_capitulo": 4}]},
        cap_num=4, telemetria=tel,
    )
    assert cambiado is True
    assert p_empty["apariencia_visual"] == "Cabello largo platino, ojos ámbar y complexión atlética"
    assert not p_empty.get("rasgos_evolutivos")

    # Acquired scar still goes to rasgos_evolutivos and does NOT overwrite non-empty apariencia_visual
    tel2: dict = {}
    fusionar_visual_personaje(
        p_empty,
        {
            "apariencia_visual": "Otra apariencia que no debe sobrescribir",
            "rasgos_evolutivos": [{"rasgo": "Cicatriz profunda en el hombro derecho", "desde_capitulo": 6}],
        },
        cap_num=6, telemetria=tel2,
    )
    assert p_empty["apariencia_visual"] == "Cabello largo platino, ojos ámbar y complexión atlética"
    assert p_empty["rasgos_evolutivos"][0]["rasgo"] == "Cicatriz profunda en el hombro derecho"

    # Duplicate & truncation telemetry
    tel3: dict = {}
    fusionar_visual_personaje(
        p_empty,
        {
            "atuendo_habitual": largo + " " + largo,
            "rasgos_evolutivos": [{"rasgo": "Cicatriz profunda en el hombro derecho", "desde_capitulo": 6}],
        },
        cap_num=6, telemetria=tel3,
    )
    assert len(p_empty["atuendo_habitual"]) <= MAX_CHARS_ATUENDO_HABITUAL
    assert tel3["truncados"] >= 1
    assert tel3["duplicados"] >= 1
    assert "Gabardina" not in resumir_visual_para_glosario(p_empty, "personaje", "capitulo_6")
    assert len(resumir_visual_para_glosario(p_empty, "personaje", "capitulo_6")) <= 80
    assert MAX_CHARS_EVENTO_VISUAL == 120


def test_04_structured_continuity_meta_and_playwright_manifest_hardening(tmp_path: Path) -> None:
    # Unit check structured metadata with ':' and '(' in names
    slots = enriquecer_slots_con_continuidad(
        [{"id": "ilus_01", "escena": "Kael (El Vigía) en Torre Norte: Nivel (2)", "pie": "Alerta"}],
        "capitulo_4",
        db_personajes={"kael_vigia": {"nombre_mostrar": "Kael (El Vigía)", "alias": ["Kael"], "genero": "M", "apariencia_visual": "Ojos grises"}},
        db_sitios={"torre_norte": {"nombres_clave": ["Torre Norte: Nivel (2)"], "subtitulo_escena": "Torre Norte: Nivel (2)", "descripcion_visual": "Interior de piedra"}},
    )
    assert slots[0]["continuidad_personajes_meta"][0]["nombre"] == "Kael (El Vigía)"
    assert slots[0]["continuidad_personajes_meta"][0]["genero"] == "M"
    assert slots[0]["continuidad_sitios_meta"][0]["nombre"] == "Torre Norte: Nivel (2)"

    # Playwright E2E: special-char chips, atuendo_habitual PUT round-trip, hotReloadLector manifest protection
    with _servidor_ui_efimero(tmp_path) as (port, _engine, novel_dir), sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1366, "height": 840})
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.evaluate("""async () => {
                await globalThis.app.abrirNovela('novela_prev280');
                await globalThis.editorWorkbench.cargarCapitulo('capitulo_4');
            }""")
            page.locator("#btn-ilustraciones-cap").click()
            page.wait_for_selector(".ilus-slot-card[data-slot-id='ilus_01']")
            chips_01 = page.locator(".ilus-slot-card[data-slot-id='ilus_01'] .ilus-continuity-chip").all_inner_texts()
            assert "Kael (El Vigía) (M)" in chips_01
            assert "Torre Norte: Nivel (2)" in chips_01
            prompt_01 = page.locator(".ilus-slot-card[data-slot-id='ilus_01'] .ilus-prompt-box").input_value()
            assert "Gabardina azul marino y botas negras" in prompt_01
            # Scene ilus_02 is beach swimsuit -> atuendo_habitual suppressed, anatomy preserved
            prompt_02 = page.locator(".ilus-slot-card[data-slot-id='ilus_02'] .ilus-prompt-box").input_value()
            assert "Gabardina azul marino" not in prompt_02
            assert "brazo mecánico izquierdo" in prompt_02

            # Edit atuendo_habitual in background Entity Manager while #modal-ilustraciones is open
            page.evaluate("document.getElementById('btn-gestor-entidades').click()")
            page.wait_for_selector(".entity-card[data-pid='kael_vigia']", state="attached")
            page.evaluate("""() => {
                const card = document.querySelector(".entity-card[data-pid='kael_vigia']");
                card.querySelector('.field-atuendo-habitual').value = 'Capa gris ceniza con broche de hierro';
                card.querySelector('.btn-save-personaje').click();
            }""")
            page.wait_for_timeout(1000)

            # Assert manifest.json survived hotReloadLector() (even though raw .txt has NO ⟦ILUSTRACION⟧!)
            manifest_data = json.loads((novel_dir / "capitulos_html" / "ilustraciones" / "capitulo_4" / "manifest.json").read_text(encoding="utf-8"))
            assert len(manifest_data["slots"]) == 2
            refreshed_p1 = page.locator(".ilus-slot-card[data-slot-id='ilus_01'] .ilus-prompt-box").input_value()
            assert "Capa gris ceniza con broche de hierro" in refreshed_p1
            saved_p = json.loads((novel_dir / "db_personajes.json").read_text(encoding="utf-8"))["kael_vigia"]
            assert saved_p["atuendo_habitual"] == "Capa gris ceniza con broche de hierro"

            # Verify non-destructive PUT when atuendo_habitual is omitted (None)
            res_status = page.evaluate("""async () => {
                const r = await fetch('/api/entidades/novela_prev280/personajes/kael_vigia', {
                    method: 'PUT', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({nombre_mostrar: 'Kael (El Vigía)', alias: ['Kael'], genero: 'M'})
                });
                return r.status;
            }""")
            assert res_status == 200
            saved_after = json.loads((novel_dir / "db_personajes.json").read_text(encoding="utf-8"))["kael_vigia"]
            assert saved_after["atuendo_habitual"] == "Capa gris ceniza con broche de hierro"
        finally:
            browser.close()


def test_05_audit_json_p1_and_p2_telemetry(tmp_path: Path) -> None:
    bib = tmp_path / "bib_audit"
    cache = GestorCacheTraduccion(bib)
    h_wb = "a" * 64
    h_leg = "b" * 64
    cache.guardar_traduccion_cache(
        "nov_a", h_wb, "Texto traducido largo " * 20, tier="gemini",
        origen_proveedor="web_bridge", modelo_efectivo="web_bridge_manual",
    )
    assert cache.obtener_traduccion_cache("nov_a", h_wb, tier="gemini") is not None
    assert cache.ultimo_cache_meta == ("web_bridge", "web_bridge_manual")

    class _DummyGestor:
        ultimo_cache_meta = cache.ultimo_cache_meta

    assert resolver_auditoria_cache_hit(_DummyGestor()) == (
        "web_bridge_cache", "web_bridge", "web_bridge_manual", "Caché Puente Web ($0 COP)",
    )

    # Legacy cache file without origen_proveedor / modelo_efectivo
    cdir = bib / "nov_a" / ".cache_traduccion"
    (cdir / f"{h_leg}_gemini.json").write_text(json.dumps({
        "tier": "gemini", "hash": h_leg, "texto_traducido": "Legacy " * 30,
        "timestamp": time.time(), "prompt_schema_version": PROMPT_SCHEMA_VERSION,
    }), encoding="utf-8")
    assert cache.obtener_traduccion_cache("nov_a", h_leg, tier="gemini") is not None
    assert cache.ultimo_cache_meta == (None, MODELO_CACHE_LEGADO)
    _DummyGestor.ultimo_cache_meta = cache.ultimo_cache_meta
    assert resolver_auditoria_cache_hit(_DummyGestor())[2] == "unknown_legacy_cache"

    # P1 #2: Chronological sorting of etapas
    col = ColectorAuditoriaCapitulo("nov_a", "capitulo_3")
    col.registrar_etapa("parser_preprocesamiento", 655.0, 20.0)
    col.registrar_etapa("parseo_y_atribucion", 652.0, 50.0)
    datos = col.construir_registro().to_dict()
    assert [e["nombre"] for e in datos["etapas"]] == ["parseo_y_atribucion", "parser_preprocesamiento"]

    # P2: sitios_totales_db & sitios_descartados_sin_match (unmatched site discarded; Wave 2 matches definite EN↔ES bookstore)
    _, gmeta = formatear_micro_glosario_estructurado(
        "The hero entered a quiet tavern.",
        {},
        {"sitios": {"libreria_antigua": {"subtitulo_escena": "Librería Antigua", "nombres_clave": ["La Librería"]}}},
    )
    assert gmeta["sitios_totales_db"] == 1
    assert gmeta["sitios_descartados_sin_match"] == 1

    # P2: compact ilustracion_meta (ZERO full prompt or base64!)
    novel_dir = bib / "nov_a"
    novel_dir.mkdir(parents=True, exist_ok=True)
    (novel_dir / "db_personajes.json").write_text(json.dumps({
        "elena": {"nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F", "apariencia_visual": "Ojos azules"},
    }), encoding="utf-8")
    (novel_dir / "db_sitios_y_sistemas.json").write_text(json.dumps({"sitios": {}}), encoding="utf-8")
    elem = ElementoTexto(
        tipo="ilustracion_slot", contenido_raw="Elena mira el cielo", contenido_html="",
        metadata={
            "novel_dir": str(novel_dir),
            "ilustracion_slot": {
                "id": "ilus_01", "escena": "Elena mira el cielo estrellado", "pie": "Noche calma",
                "prompt_nano_banana": "PROMPT_GIGANTE_NO_SERIALIZAR",
            },
        },
    )
    registrar_elementos_en_auditoria(col, [elem])
    traza_il = col.construir_registro().to_dict()["traza_elementos"][0]["ilustracion_meta"]
    assert traza_il == {"id": "ilus_01", "pie_len": 11, "personajes_ids": ["elena"], "sitios_ids": []}
    assert "PROMPT_GIGANTE_NO_SERIALIZAR" not in json.dumps(traza_il)


def test_06_ssot_zero_seeding_and_esm_hygiene() -> None:
    assert PROMPT_SCHEMA_VERSION == "2.6"
    assert MAX_ILUSTRACIONES_DEFECTO == 2
    assert MAX_VINETAS_DEFECTO == 0
    assert "atuendo_habitual" in REGLA_ENTIDAD_TEXTO
    assert "backfill" in REGLA_ENTIDAD_TEXTO.lower()

    reglas_src = (BASE_DIR / "core/ia_gemini_reglas.py").read_text(encoding="utf-8")
    tree = ast.parse(reglas_src)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("core.", "ui."))
    card_src = (BASE_DIR / "ui/web/js/editor/illustrations_card.js").read_text(encoding="utf-8")
    assert "innerHTML" not in card_src
    assert ".style." not in card_src
    assert "/[(:]/" not in card_src

    node = shutil.which("node")
    assert node
    for rel in ("ui/web/js/editor/illustrations_card.js", "ui/web/js/editor/live_reader.js", "ui/web/js/app.js", "ui/web/js/entities/personajes_tab.js"):
        r = subprocess.run([node, "--check", str(BASE_DIR / rel)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
