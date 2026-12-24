"""
tests/test_v212_fx_studio_wave2_api_ui.py - Suite hermética ($0 COP) para Wave 2:
API y UI de Estudio FX aislados por novela, modo etiqueta/automatico, Global/Legado,
promoción, asignación de legado y recarga dinámica de /api/efectos/custom.css?novela_slug=.
"""

from contextlib import contextmanager
import json
from pathlib import Path
import re
import socket
import threading
import time
from typing import Iterator

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
import uvicorn

from core.fx_repositorio_novela import (
    guardar_propuestas_fx_novela,
    guardar_regla_fx_novela,
    leer_fx_novela,
    leer_propuestas_fx_novela,
    leer_rechazados_fx_novela,
)
from core.repositorio_global import repositorio_global
from core.studio_engine import StudioEngine
from ui.server import app_state, create_app

BASE_DIR = Path(__file__).resolve().parent.parent
REAL_GLOBAL_DB = BASE_DIR / "global_db"


def _preparar_entorno(tmp_path: Path) -> tuple[StudioEngine, Path, Path, str, str]:
    gdb = tmp_path / "global_db"
    bib = tmp_path / "biblioteca_novelas"
    gdb.mkdir(parents=True, exist_ok=True)
    bib.mkdir(parents=True, exist_ok=True)
    (gdb / "lexico_efectos.json").write_bytes((REAL_GLOBAL_DB / "lexico_efectos.json").read_bytes())
    (gdb / "verbos_dialogo.json").write_bytes((REAL_GLOBAL_DB / "verbos_dialogo.json").read_bytes())
    (gdb / "banco_vinetas_svg.json").write_bytes((REAL_GLOBAL_DB / "banco_vinetas_svg.json").read_bytes())
    (gdb / "falsos_amigos_lexicos.json").write_text("{}", encoding="utf-8")
    (gdb / "lexico_efectos_propuestas.json").write_text("[]", encoding="utf-8")
    (gdb / "lexico_efectos_usuario.json").write_text(json.dumps({
        "reglas_combinadas": [
            {
                "id_efecto": "estilo_legado_viejo",
                "clases_aplicar": ["fx-estilo-legado-viejo"],
                "contexto_previo_requerido": ["niebla"],
                "frases_o_palabras_dialogo": ["susurro viejo"],
            },
            {
                "id_efecto": "estilo_global_explicito",
                "alcance": "global",
                "modo_aplicacion": "etiqueta",
                "clases_aplicar": ["fx-estilo-global-explicito"],
                "contexto_previo_requerido": ["cielo"],
                "frases_o_palabras_dialogo": ["resplandor global"],
            },
        ]
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"ia": {"provider": "offline"}}), encoding="utf-8")
    engine = StudioEngine(base_dir=BASE_DIR, biblioteca_path=bib, config_path=cfg, ejecutar_migraciones=False)
    engine.global_db_path = gdb
    repositorio_global.inicializar(gdb, force_reload=True)
    slug_a = engine.crear_novela(titulo="Novela Uno", genero="Fantasia", autor="Test")
    slug_b = engine.crear_novela(titulo="Novela Dos", genero="SciFi", autor="Test")

    guardar_regla_fx_novela(bib / slug_a, {
        "id_efecto": "brillo_alfa",
        "clases_aplicar": ["fx-brillo-alfa"],
        "contexto_previo_requerido": ["runa"],
        "frases_o_palabras_dialogo": ["destello alfa"],
        "modo_aplicacion": "etiqueta",
    })
    guardar_regla_fx_novela(bib / slug_b, {
        "id_efecto": "pulso_beta",
        "clases_aplicar": ["fx-pulso-beta"],
        "contexto_previo_requerido": ["sensor"],
        "frases_o_palabras_dialogo": ["pulso beta"],
        "modo_aplicacion": "automatico",
    })
    guardar_propuestas_fx_novela(bib / slug_a, [
        {
            "id_efecto": "eco_propuesto_alfa",
            "clases_aplicar": ["fx-eco-propuesto-alfa"],
            "contexto_previo_requerido": ["eco"],
            "frases_o_palabras_dialogo": ["resuena"],
        },
        {
            "id_efecto": "ruido_descartar_alfa",
            "clases_aplicar": ["fx-ruido-descartar-alfa"],
            "contexto_previo_requerido": ["ruido"],
            "frases_o_palabras_dialogo": ["chasquido"],
        },
    ])
    return engine, gdb, bib, slug_a, slug_b


@contextmanager
def _servidor_efimero(engine: StudioEngine) -> Iterator[int]:
    old_eng = app_state._engine
    app_state.engine = engine
    app = create_app()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    hilo = threading.Thread(target=server.run, daemon=True)
    hilo.start()
    try:
        for _ in range(80):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)
        yield port
    finally:
        server.should_exit = True
        hilo.join(timeout=5)
        app_state.engine = old_eng


def test_01_api_catalogo_y_custom_css_aislados_por_novela(tmp_path: Path) -> None:
    engine, _, _, slug_a, slug_b = _preparar_entorno(tmp_path)
    old_eng = app_state._engine
    app_state.engine = engine
    try:
        client = TestClient(create_app())

        # Retrocompatibilidad sin novela_slug
        cat_glob = client.get("/api/efectos/catalogo")
        assert cat_glob.status_code == 200
        assert cat_glob.json()["novela_slug"] is None

        # Aislamiento estricto novela_a vs novela_b
        cat_a = client.get(f"/api/efectos/catalogo?novela_slug={slug_a}").json()
        por_id_a = {r["id_efecto"]: r for r in cat_a["reglas_combinadas"]}
        assert por_id_a["brillo_alfa"]["alcance"] == "novela"
        assert por_id_a["brillo_alfa"]["modo_aplicacion"] == "etiqueta"
        assert por_id_a["estilo_global_explicito"]["alcance"] == "global"
        assert por_id_a["estilo_legado_viejo"]["alcance"] == "legado"
        assert por_id_a["sangre_letal"]["alcance"] == "base"
        assert "pulso_beta" not in por_id_a
        assert cat_a["conteo_pendientes"] == 2

        css_a = client.get(f"/api/efectos/custom.css?novela_slug={slug_a}")
        css_b = client.get(f"/api/efectos/custom.css?novela_slug={slug_b}")
        assert "no-store" in css_a.headers.get("cache-control", "").lower()
        assert ".fx-brillo-alfa {" in css_a.text
        assert ".fx-estilo-global-explicito {" in css_a.text
        assert ".fx-pulso-beta" not in css_a.text
        assert ".fx-estilo-legado-viejo" not in css_a.text
        assert ".fx-pulso-beta {" in css_b.text
        assert ".fx-brillo-alfa" not in css_b.text

        # Traversal / novela inexistente
        assert client.get("/api/efectos/catalogo?novela_slug=../escape").status_code == 400
        assert client.get("/api/efectos/catalogo?novela_slug=novela_inexistente_xyz").status_code == 404
    finally:
        app_state.engine = old_eng
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_02_api_aprobar_rechazar_modo_promover_asignar_y_eliminar(tmp_path: Path) -> None:
    engine, gdb, bib, slug_a, slug_b = _preparar_entorno(tmp_path)
    old_eng = app_state._engine
    app_state.engine = engine
    try:
        client = TestClient(create_app())

        # Aprobar en novela -> alcance="novela", modo="etiqueta" por defecto
        r_apr = client.post(f"/api/efectos/propuestas/eco_propuesto_alfa/aprobar?novela_slug={slug_a}")
        assert r_apr.status_code == 200
        assert r_apr.json()["alcance"] == "novela"
        assert r_apr.json()["modo_aplicacion"] == "etiqueta"
        assert any(r["id_efecto"] == "eco_propuesto_alfa" for r in leer_fx_novela(bib / slug_a))
        assert all(p["id_efecto"] != "eco_propuesto_alfa" for p in leer_propuestas_fx_novela(bib / slug_a))

        # Rechazar en novela -> tombstone en fx_rechazados.json
        r_del_p = client.delete(f"/api/efectos/propuestas/ruido_descartar_alfa?novela_slug={slug_a}")
        assert r_del_p.status_code == 200
        assert "ruido_descartar_alfa" in leer_rechazados_fx_novela(bib / slug_a)

        # Toggle modo etiqueta <-> automatico
        r_modo1 = client.patch(
            f"/api/efectos/regla/brillo_alfa/modo?novela_slug={slug_a}",
            json={"modo_aplicacion": "automatico", "alcance": "novela"},
        )
        assert r_modo1.status_code == 200
        assert r_modo1.json()["regla"]["modo_aplicacion"] == "automatico"
        assert client.patch("/api/efectos/regla/sangre_letal/modo", json={"modo_aplicacion": "etiqueta"}).status_code == 400

        # Promover regla de novela -> global sin duplicado fantasma
        r_prom = client.post(f"/api/efectos/regla/brillo_alfa/promover?novela_slug={slug_a}")
        assert r_prom.status_code == 200
        assert all(r["id_efecto"] != "brillo_alfa" for r in leer_fx_novela(bib / slug_a))
        usr_data = json.loads((gdb / "lexico_efectos_usuario.json").read_text(encoding="utf-8"))
        usr_by_id = {r["id_efecto"]: r for r in usr_data["reglas_combinadas"]}
        assert usr_by_id["brillo_alfa"]["alcance"] == "global"

        # Asignar regla legado -> novela_b y eliminarla del sidecar global
        r_asig = client.post("/api/efectos/regla/estilo_legado_viejo/asignar-novela", json={"novela_slug": slug_b})
        assert r_asig.status_code == 200
        assert any(r["id_efecto"] == "estilo_legado_viejo" for r in leer_fx_novela(bib / slug_b))
        usr_post = json.loads((gdb / "lexico_efectos_usuario.json").read_text(encoding="utf-8"))
        assert all(r["id_efecto"] != "estilo_legado_viejo" for r in usr_post["reglas_combinadas"])

        # Eliminar regla de novela_b
        r_del_r = client.delete(f"/api/efectos/regla/estilo_legado_viejo?novela_slug={slug_b}&alcance=novela")
        assert r_del_r.status_code == 200
        assert all(r["id_efecto"] != "estilo_legado_viejo" for r in leer_fx_novela(bib / slug_b))
    finally:
        app_state.engine = old_eng
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_03_safe_dom_y_playwright_e2e_estudio_fx_aislado(tmp_path: Path) -> None:
    patron_inseguro = re.compile(r"\binnerHTML\b|\bouterHTML\b|\binsertAdjacentHTML\b|\bwindow\.|\.style\.")
    for rel in (
        "ui/web/js/app.js",
        "ui/web/js/fx_studio_api.js",
        "ui/web/js/fx_studio.js",
        "ui/web/js/fx_preview_builder.js",
    ):
        src = (BASE_DIR / rel).read_text(encoding="utf-8")
        assert not patron_inseguro.search(src), f"Patrón DOM inseguro en {rel}"

    modal_html = (BASE_DIR / "ui/web/partials/modal_estudio_fx.html").read_text(encoding="utf-8")
    assert "style=" not in modal_html.lower()
    assert not re.search(r"\bon[a-z]+\s*=", modal_html, re.IGNORECASE)

    engine, _, bib, slug_a, slug_b = _preparar_entorno(tmp_path)
    try:
        with _servidor_efimero(engine) as port, sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(viewport={"width": 1366, "height": 840})
                page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
                page.wait_for_function("() => Boolean(globalThis.app)")

                page.evaluate(f"async () => {{ await globalThis.app.abrirNovela('{slug_a}'); }}")
                href_a = page.locator("#fx-custom-stylesheet").get_attribute("href") or ""
                assert f"novela_slug={slug_a}" in href_a

                page.locator("#btn-estudio-fx").click()
                page.wait_for_selector("#modal-estudio-fx.active")
                assert slug_a in (page.locator("#fx-scope-indicator").text_content() or "")

                page.locator("#tab-fx-disparadores").click()
                page.wait_for_selector(".regla-item[data-id='brillo_alfa']")

                # Filtrar por Legado muestra solo legado
                page.locator('[data-fx-scope-filter="legado"]').click()
                visibles_leg = page.evaluate("""() => [...document.querySelectorAll('.regla-item')].filter(el => !el.classList.contains('hidden')).map(el => el.dataset.id)""")
                assert visibles_leg == ["estilo_legado_viejo"]

                # Asignar regla legado a novela_a desde UI
                page.locator('.regla-item[data-id="estilo_legado_viejo"] [data-fx-action="asignar-legado"]').click()
                page.wait_for_function("() => Boolean(document.querySelector('.regla-item[data-id=\"estilo_legado_viejo\"][data-alcance=\"novela\"]'))")
                assert any(r["id_efecto"] == "estilo_legado_viejo" for r in leer_fx_novela(bib / slug_a))

                # Filtrar por Novela y alternar modo etiqueta -> automatico
                page.locator('[data-fx-scope-filter="novela"]').click()
                page.locator('.regla-item[data-id="brillo_alfa"] [data-fx-action="toggle-modo-regla"]').click()
                page.wait_for_function("() => document.querySelector('.regla-item[data-id=\"brillo_alfa\"]')?.dataset.modo === 'automatico'")

                # Cambiar a novela_b actualiza dinámicamente #fx-custom-stylesheet
                page.locator("#btn-cerrar-modal-fx").click()
                page.evaluate(f"async () => {{ await globalThis.app.abrirNovela('{slug_b}'); }}")
                href_b = page.locator("#fx-custom-stylesheet").get_attribute("href") or ""
                assert f"novela_slug={slug_b}" in href_b
            finally:
                browser.close()
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)
