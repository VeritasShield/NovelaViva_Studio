"""
tests/test_ui_layout_viewport_ratios.py - Hermetic $0 COP Playwright layout recovery verification.
Validates cascade neutralization, single-row Studio chrome, native flexflow workbench ratios,
<= 1100px collapse floors, modal flex shielding, dashboard scrolling, .fx-preview-box styling,
embedded .novela-container padding, and A4 page-preview parity.
"""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import threading
import time
from typing import Any, Dict, Iterator, Tuple

from playwright.sync_api import Page, sync_playwright
import pytest
import uvicorn

from core.parser_texto import ElementoTexto
from main import StudioEngine
from ui.server import app_state, create_app

BASE_DIR = Path(__file__).resolve().parent.parent


def _puerto_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _preparar_biblioteca_demo(bib_dir: Path, engine: StudioEngine) -> None:
    novel_dir = bib_dir / "novela_01_layout"
    (novel_dir / "capitulos_crudos").mkdir(parents=True, exist_ok=True)
    (novel_dir / "capitulos_html").mkdir(parents=True, exist_ok=True)
    (novel_dir / "metadata.json").write_text(json.dumps({
        "titulo": "Crónica de Geometría",
        "autor": "Autor Demo",
        "genero": "Fantasía",
        "estilo": "holografico_oscuro",
        "tema_cajas": "default",
    }), encoding="utf-8")
    (novel_dir / "entidades.json").write_text(json.dumps({
        "personajes": {}, "sitios": {}, "cajas_especiales": {},
    }), encoding="utf-8")

    parrafos = [
        f"Párrafo narrativo {idx} de prueba extensa para validar la altura del editor, "
        f"el lector embebido y la paginación A4 completa sin desbordamientos."
        for idx in range(1, 28)
    ]
    (novel_dir / "capitulos_crudos" / "capitulo_1.txt").write_text("\n\n".join(parrafos), encoding="utf-8")
    elems = [ElementoTexto(tipo="h1", contenido_raw="Cap 1", contenido_html="<h1>Capítulo 1 — Prueba</h1>")]
    for p in parrafos:
        elems.append(ElementoTexto(tipo="parrafo", contenido_raw=p, contenido_html=f"<p>{p}</p>"))
    html_cap = engine.generador_html.compilar_html("Crónica de Geometría", "Capítulo 1", elems, {}, cap_actual="capitulo_1")
    engine.generador_html.exportar_archivo_html(html_cap, novel_dir / "capitulos_html" / "capitulo_1.html")

    for i in range(2, 16):
        d = bib_dir / f"novela_{i:02d}_scroll"
        d.mkdir(parents=True, exist_ok=True)
        (d / "metadata.json").write_text(json.dumps({
            "titulo": f"Universo Demo {i}",
            "autor": "Autor Demo",
            "genero": "Fantasía",
            "estilo": "holografico_oscuro",
            "tema_cajas": "default",
        }), encoding="utf-8")
        (d / "entidades.json").write_text(json.dumps({"personajes": {}, "sitios": {}, "cajas_especiales": {}}), encoding="utf-8")


@contextmanager
def _servidor_ui_efimero(tmp_path: Path) -> Iterator[Tuple[int, StudioEngine]]:
    bib_dir = tmp_path / "bib_ui_layout"
    bib_dir.mkdir(parents=True, exist_ok=True)
    prev_testing = os.environ.get("NOVELAVIVA_TESTING")
    os.environ["NOVELAVIVA_TESTING"] = "1"
    engine = StudioEngine(
        base_dir=BASE_DIR,
        biblioteca_path=bib_dir,
        config_path=BASE_DIR / "config.example.json",
        ejecutar_migraciones=False,
    )
    _preparar_biblioteca_demo(bib_dir, engine)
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
        yield port, engine
    finally:
        server.should_exit = True
        thread.join(timeout=3)
        app_state._engine = prev_engine
        if prev_testing is None:
            os.environ.pop("NOVELAVIVA_TESTING", None)
        else:
            os.environ["NOVELAVIVA_TESTING"] = prev_testing


def _rect(page: Page, selector: str) -> Dict[str, Any]:
    data = page.evaluate("""(sel) => {
        const el = document.querySelector(sel);
        if (!el) return null;
        const r = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        return {
            w: Math.round(r.width), h: Math.round(r.height),
            top: Math.round(r.top), bottom: Math.round(r.bottom),
            display: cs.display, minHeight: cs.minHeight, flexShrink: cs.flexShrink,
            marginTop: cs.marginTop, marginBottom: cs.marginBottom,
            scrollH: el.scrollHeight, clientH: el.clientHeight,
        };
    }""", selector)
    assert data is not None, f"Selector faltante en DOM: {selector}"
    return data


def _medir_hojas_a4(page: Page) -> Dict[str, int]:
    return page.evaluate("""() => {
        const s = document.getElementById('preview-paginas-iframe')?.contentDocument?.querySelectorAll('section.nv-hoja-a4') || [];
        const r = s[0] ? s[0].getBoundingClientRect() : null;
        return { count: s.length, w: r ? Math.round(r.width) : 0, h: r ? Math.round(r.height) : 0 };
    }""")


def test_01_layout_ratios_flexflow_modals_and_novela_container(tmp_path: Path) -> None:
    with _servidor_ui_efimero(tmp_path) as (port, _engine), sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            url = f"http://127.0.0.1:{port}/"

            # 1. Dashboard scrolling check with 15 novels
            dash_page = browser.new_page(viewport={"width": 1366, "height": 768})
            dash_page.goto(url, wait_until="networkidle")
            dash_page.wait_for_timeout(300)
            dash_nav = _rect(dash_page, ".studio-nav")
            dash_hud = _rect(dash_page, "#telemetry-hud")
            assert dash_nav["h"] <= 72
            assert dash_hud["h"] <= 48
            scroll_ok = dash_page.evaluate("""() => {
                const vc = document.querySelector('.view-container');
                vc.scrollTop = 240;
                return { scrollH: vc.scrollHeight, clientH: vc.clientHeight, scrollTop: vc.scrollTop };
            }""")
            assert scroll_ok["scrollH"] > scroll_ok["clientH"]
            assert scroll_ok["scrollTop"] >= 100
            dash_page.close()

            # 2. Workbench desktop & narrow DPI viewports
            viewports = [
                (1920, 1080, 0.60, False),
                (1366, 768, 0.60, False),
                (1280, 620, 0.52, True),
                (1090, 620, 0.0, False),
            ]
            for vw, vh, min_lr_ratio, force_xray in viewports:
                page = browser.new_page(viewport={"width": vw, "height": vh})
                page.goto(url, wait_until="networkidle")
                page.evaluate("() => globalThis.app.abrirNovela('novela_01_layout')")
                page.wait_for_timeout(700)

                if force_xray:
                    page.evaluate("""() => {
                        globalThis.editorWorkbench.compilerPanel.renderizarBarraDiagnostico({
                            origen_traduccion: 'web_bridge',
                            parrafos_curados_memoria: 2,
                            conteo_dialogos: 12,
                            conteo_pensamientos: 4,
                            conteo_fx_aplicados: 8,
                            personajes_en_capitulo: [{emoji: '🐉', nombre: 'Louie'}],
                            propuestas_fx_nuevas: [{id_efecto: 'fx_demo'}],
                        });
                    }""")
                    page.wait_for_timeout(100)
                    assert _rect(page, ".reader-status-strip")["h"] <= 48
                    assert _rect(page, "#xray-diagnostic-bar")["h"] <= 48
                    sibling_ok = page.evaluate("""() => {
                        const x = document.getElementById('xray-diagnostic-bar');
                        const a = document.getElementById('audit-trigger-slot');
                        return Boolean(x && a && !x.contains(a) && x.parentElement === a.parentElement);
                    }""")
                    assert sibling_ok is True

                nav = _rect(page, ".studio-nav")
                title = _rect(page, ".brand-title")
                hud = _rect(page, "#telemetry-hud")
                wb = _rect(page, ".workbench-container")
                lr = _rect(page, "#live-reader")
                ta = _rect(page, "#raw-textarea")
                assert nav["h"] <= 72, f"{vw}x{vh}: nav demasiado alto ({nav['h']}px)"
                assert title["marginTop"] == "0px" and title["marginBottom"] == "0px"
                assert hud["h"] <= 48, f"{vw}x{vh}: hud demasiado alto ({hud['h']}px)"

                if vw > 1100:
                    assert wb["bottom"] <= hud["top"] + 1, f"{vw}x{vh}: workbench solapa HUD"
                    double_scroll = page.evaluate("""() => {
                        const vc = document.querySelector('.view-container');
                        return {
                            docDiff: document.documentElement.scrollHeight - window.innerHeight,
                            vcDiff: vc.scrollHeight - vc.clientHeight,
                        };
                    }""")
                    assert double_scroll["docDiff"] <= 1
                    assert double_scroll["vcDiff"] <= 2
                    vis_lr = max(0, min(lr["bottom"], hud["top"]) - max(lr["top"], 0))
                    assert vis_lr / vh >= min_lr_ratio, f"{vw}x{vh}: live-reader {vis_lr/vh:.3f} < {min_lr_ratio}"
                else:
                    assert lr["h"] >= 420
                    assert ta["h"] >= 300

                # Embedded .novela-container padding recovery check
                inner = page.evaluate("""() => {
                    const fr = document.getElementById('live-reader');
                    const doc = fr.contentDocument;
                    const nc = doc.querySelector('.novela-container');
                    const csb = fr.contentWindow.getComputedStyle(doc.body);
                    const csnc = fr.contentWindow.getComputedStyle(nc);
                    return {
                        padTopTotal: parseFloat(csb.paddingTop) + parseFloat(csnc.paddingTop),
                        ratio: nc.getBoundingClientRect().width / fr.getBoundingClientRect().width,
                    };
                }""")
                assert inner["ratio"] >= 0.85 or vw <= 1100
                assert inner["padTopTotal"] <= 32.0

                # Modals + FX Preview + Page Preview A4 parity on 1366x768
                if (vw, vh) == (1366, 768):
                    modales = [
                        ("#btn-config-ia", "#modal-config-ia"), ("#btn-gestor-entidades", "#modal-gestor-entidades"),
                        ("#btn-estudio-fx", "#modal-estudio-fx"), ("#btn-puente-web", "#modal-web-bridge"),
                        ("#btn-abrir-auditoria", "#modal-auditoria"), ("#btn-ilustraciones-cap", "#modal-ilustraciones"),
                        ("#btn-abrir-scraper", "#modal-scraper"), ("#btn-nueva-novela", "#modal-nueva-novela"),
                    ]
                    for btn_sel, mod_sel in modales:
                        page.click(btn_sel)
                        page.wait_for_timeout(200)
                        mh, mt = _rect(page, f"{mod_sel} .modal-header"), _rect(page, f"{mod_sel} .modal-title")
                        assert mh["h"] <= 76 and mt["marginTop"] == "0px" and mt["marginBottom"] == "0px"
                        body_sel = f"{mod_sel} .modal-body, {mod_sel} .modal-body-scroll"
                        flex_ok = page.evaluate("""(bsel) => {
                            const b = document.querySelector(bsel);
                            const child = b ? Array.from(b.children).find(el => getComputedStyle(el).display !== 'none') : null;
                            return b ? { minH: getComputedStyle(b).minHeight, childShrink: child ? getComputedStyle(child).flexShrink : '0' } : null;
                        }""", body_sel)
                        assert flex_ok["minH"] == "0px" and flex_ok["childShrink"] == "0"
                        if mod_sel == "#modal-estudio-fx":
                            page.click("#tab-fx-catalogo")
                            page.wait_for_timeout(150)
                            fx_ok = page.evaluate("""() => {
                                const box = document.querySelector('#fx-catalogo-container .fx-preview-box');
                                const sp = box ? box.querySelector('.fx-dinamico') : null;
                                return (box && sp) ? { font: getComputedStyle(box).fontFamily, anim: getComputedStyle(sp).animationName } : null;
                            }""")
                            assert fx_ok is not None and "Lora" in fx_ok["font"]
                        page.keyboard.press("Escape")
                        if page.locator(f"{mod_sel}.active").count() > 0:
                            page.click(f"{mod_sel} .modal-close-compact, {mod_sel} .btn-close")
                        page.wait_for_timeout(120)

                    page.click("#btn-vista-previa-paginas")
                    page.wait_for_timeout(900)
                    a4 = _medir_hojas_a4(page)
                    assert a4["count"] >= 2 and a4["w"] == 794 and a4["h"] == 1123
                    page.click("#btn-cerrar-preview-paginas")

                page.close()
        finally:
            browser.close()


def test_02_narrow_preview_cap_migrated_modals_and_partial_hygiene(tmp_path: Path) -> None:
    partials = sorted((BASE_DIR / "ui" / "web" / "partials").glob("*.html"))
    assert len(partials) == 11
    for p in partials:
        txt = p.read_text(encoding="utf-8")
        assert re.search(r"\bstyle\s*=", txt, re.IGNORECASE) is None, f"style= residual en {p.name}"
        assert re.search(r"\son[a-z]+\s*=", txt, re.IGNORECASE) is None, f"handler inline en {p.name}"

    with _servidor_ui_efimero(tmp_path) as (port, _engine), sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 860, "height": 700})
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.evaluate("() => globalThis.app.abrirNovela('novela_01_layout')")
            page.wait_for_timeout(700)

            page.click("#btn-vista-previa-paginas")
            page.wait_for_timeout(900)
            sidebar = _rect(page, "#modal-preview-paginas .preview-controls-panel")
            iframe = _rect(page, "#preview-paginas-iframe")
            assert sidebar["h"] <= 155
            assert iframe["h"] >= 360
            a4 = _medir_hojas_a4(page)
            assert a4["count"] >= 2 and a4["w"] == 794 and a4["h"] == 1123
            page.click("#btn-cerrar-preview-paginas")
            page.wait_for_timeout(120)

            # Verificar visibilidad dinámica de los modales migrados con JS intacto
            page.click("#btn-config-ia")
            page.wait_for_timeout(150)
            assert _rect(page, "#panel-config-compilador")["display"] == "none"
            page.click("#tab-btn-config-compilador")
            assert _rect(page, "#panel-config-compilador")["display"] == "block"
            page.click("#tab-btn-config-ia")
            assert _rect(page, "#panel-config-ia")["display"] == "block"
            page.click("#btn-cerrar-modal-config-ia")

            page.click("#btn-abrir-scraper")
            page.wait_for_timeout(150)
            assert _rect(page, "#scraper-campos-range")["display"] == "none"
            page.select_option("#scraper-modo", "range")
            assert _rect(page, "#scraper-campos-range")["display"] == "grid"
            page.click("#btn-cerrar-modal-scraper")

            page.click("#btn-gestor-entidades")
            page.wait_for_timeout(200)
            assert _rect(page, "#panel-gestor-propuestas")["display"] == "none"
            page.click("#tab-btn-propuestas")
            assert _rect(page, "#panel-gestor-propuestas")["display"] == "block"
            page.click("#btn-cerrar-gestor-entidades")
        finally:
            browser.close()
