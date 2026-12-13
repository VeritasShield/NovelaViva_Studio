"""
tests/test_v24_fx_preview_box.py - Pruebas herméticas ($0 COP) para .fx-preview-box en Estudio FX.
Verifica:
1. Vinculación de /global_db/estilos_base.css, /api/efectos/custom.css y filtro SVG #viscosidad-sangre sin style inline.
2. Endpoint /api/efectos/custom.css para propuestas y reglas activas personalizadas sin afectar efectos integrados.
3. Escalas completas en catálogo, higiene DOM segura (0 innerHTML/.style./inline style) y Node ESM de fx_preview_builder.js.
"""

import json
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

from fastapi.testclient import TestClient

from core.fx_estilos_dinamicos import generar_css_efectos_personalizados
from ui.server import app_state, create_app

BASE_DIR = Path(__file__).resolve().parent.parent


def test_01_index_links_reader_fx_custom_css_and_embeds_svg_filter() -> None:
    client = TestClient(create_app())
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.text

    assert 'href="/global_db/estilos_base.css"' in html
    assert 'id="fx-custom-stylesheet" href="/api/efectos/custom.css"' in html
    assert '<filter id="viscosidad-sangre">' in html
    assert '<svg class="fx-svg-defs"' in html
    assert 'style=' not in re.search(r'<svg[^>]*>', html).group(0)
    assert not re.search(r'(?:href|src)\s*=\s*["\']https?://', html, re.IGNORECASE)

    css_resp = client.get("/global_db/estilos_base.css")
    assert css_resp.status_code == 200
    assert "text/css" in css_resp.headers.get("content-type", "").lower()
    for selector in (".fx-dinamico", ".fx-aura-oscura", ".fx-grito", ".fx-sangre", ".escala-rugido", ".escala-colosal"):
        assert selector in css_resp.text


def test_02_custom_fx_css_endpoint_styles_proposed_and_active_custom_classes(tmp_path: Path) -> None:
    gdb = tmp_path / "global_db"
    gdb.mkdir(parents=True)
    (gdb / "lexico_efectos.json").write_text(json.dumps({
        "reglas_combinadas": [
            {
                "id_efecto": "escaneo_genetico",
                "clases_aplicar": ["fx-escaneo-genetico", "fx-aura-oscura"],
                "contexto_previo_requerido": ["escaneo", "sistema"],
                "frases_o_palabras_dialogo": ["compatibilidad genética"],
            },
            {
                "id_efecto": "inyeccion_mala",
                "clases_aplicar": ["fx-mala;color:red"],
                "contexto_previo_requerido": [],
                "frases_o_palabras_dialogo": [],
            },
        ]
    }), encoding="utf-8")
    (gdb / "lexico_efectos_propuestas.json").write_text(json.dumps([
        {
            "id_efecto": "sublimacion_astral",
            "clases_aplicar": ["fx-sublimacion-astral"],
            "contexto_previo_requerido": ["alma", "conciencia"],
            "frases_o_palabras_dialogo": ["sublimado"],
        },
        {
            "id_efecto": "majestad_draconica",
            "clases_aplicar": ["fx-majestad-draconica"],
            "contexto_previo_requerido": ["corona", "adoración"],
            "frases_o_palabras_dialogo": ["majestad"],
        },
    ]), encoding="utf-8")

    fake_engine = SimpleNamespace(global_db_path=gdb, biblioteca_path=tmp_path / "bib", lexico_efectos={})
    prev_eng = app_state._engine
    app_state.engine = fake_engine
    try:
        client = TestClient(create_app())
        resp = client.get("/api/efectos/custom.css")
        assert resp.status_code == 200
        assert "text/css" in resp.headers.get("content-type", "").lower()
        assert "no-store" in resp.headers.get("cache-control", "").lower()
        css = resp.text

        assert ".fx-escaneo-genetico {" in css
        assert ".fx-sublimacion-astral {" in css
        assert ".fx-majestad-draconica {" in css
        assert ".fx-aura-oscura {" not in css
        assert "fx-mala;color:red" not in css
        assert "@media (prefers-reduced-motion: reduce)" in css
        assert not re.search(r'@import|https?://', css, re.IGNORECASE)
    finally:
        app_state.engine = prev_eng

    vacio = generar_css_efectos_personalizados([{"id_efecto": "integrado", "clases_aplicar": ["fx-aura-oscura"]}])
    assert ".fx-aura-oscura {" not in vacio


def test_03_catalog_scales_safe_dom_hygiene_and_node_esm_preview_builder() -> None:
    client = TestClient(create_app())
    cat_resp = client.get("/api/efectos/catalogo")
    assert cat_resp.status_code == 200
    escalas = cat_resp.json()["capas_motor"]["escalas_intensidad"]
    clases_escalas = {e["clase"] for e in escalas}
    assert {"escala-susurro", "escala-fuerte", "escala-grito", "escala-rugido", "escala-colosal", "escala-ensordecedor"}.issubset(clases_escalas)

    archivos_ui = [
        BASE_DIR / "ui" / "web" / "js" / "fx_preview_builder.js",
        BASE_DIR / "ui" / "web" / "js" / "fx_catalog_view.js",
        BASE_DIR / "ui" / "web" / "js" / "fx_studio.js",
        BASE_DIR / "ui" / "web" / "partials" / "modal_estudio_fx.html",
    ]
    for path in archivos_ui:
        txt = path.read_text(encoding="utf-8")
        assert "innerHTML" not in txt, f"innerHTML detectado en {path.name}"
        assert "outerHTML" not in txt, f"outerHTML detectado en {path.name}"
        assert "insertAdjacentHTML" not in txt, f"insertAdjacentHTML detectado en {path.name}"
        assert not re.search(r'\bstyle\s*=', txt, re.IGNORECASE), f"style inline detectado en {path.name}"
        assert not re.search(r'\.style\.', txt), f"mutación .style. detectada en {path.name}"

    modal_txt = (BASE_DIR / "ui" / "web" / "partials" / "modal_estudio_fx.html").read_text(encoding="utf-8")
    assert not re.search(r'\bon[a-z]+\s*=', modal_txt, re.IGNORECASE)

    # Validar ESM y construcción DOM real (desacoplamiento Capa A/B + C + fallback semántico)
    node_script = (
        "function mkNode(tag){return{tag,className:'',textContent:'',dataset:{},attrs:{},children:[],"
        "setAttribute(k,v){this.attrs[k]=v;},appendChild(c){this.children.push(c);}};}"
        "globalThis.document={createElement:mkNode,createTextNode:(t)=>({text:t})};"
        "const { construirPreviewBoxFx } = await import('./ui/web/js/fx_preview_builder.js');"
        "const boxComb = construirPreviewBoxFx({clases:'escala-grito fx-terror fx-sangre',texto:'¡Sangre!',esMuestraViva:true});"
        "if(boxComb.className!=='fx-preview-box') throw new Error('box class');"
        "const ext=boxComb.children[0], inn=ext.children[0];"
        "if(!ext.className.includes('escala-grito')||!ext.className.includes('fx-terror')) throw new Error('outer AB');"
        "if(!inn.className.includes('fx-sangre')||!inn.className.includes('sample-preview-text')) throw new Error('inner C');"
        "const boxCust = construirPreviewBoxFx({clases:'fx-efecto-sin-css',texto:'Prueba',compacto:true,contextoMeta:{contexto:['fuego']}});"
        "if(!boxCust.className.includes('fx-preview-box-sm')) throw new Error('compact');"
        "if(!boxCust.children[0].className.includes('fx-calor-magma')) throw new Error('fallback');"
    )
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", node_script],
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"Fallo ESM fx_preview_builder.js:\n{proc.stderr}"
