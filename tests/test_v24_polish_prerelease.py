"""
tests/test_v24_polish_prerelease.py - Pruebas herméticas ($0 COP) del pulido pre-release v2.4.0:
1. Layout responsivo anti-solapamiento en .pane-header (05_workbench.css) y 0 tokens CSS sin definir.
2. Detección automática conservadora de tema en .special-box + precedencia SSOT + etiquetas "Automático".
3. Dirección viva enriquecida en BLOQUE 3 (8-14 FX, data-tema, PROPUESTA_FX, Nota del Editor) y Schema v2.5.
4. Separadores de escena para líneas aisladas de puntos suspensivos (……, ..., ***, — — —, ~~~) sin falsos positivos.
"""

import json
import re
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from core.caja_especial_formato import detectar_tema_caja_por_contenido, normalizar_html_caja_especial
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION, formatear_regla_notas_editor
from core.ia_gemini_prompt import (
    construir_system_instruction_traduccion,
    proteger_separadores_escena,
)
from core.parser_modelos import es_linea_separador_escena
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.studio_engine import StudioEngine
from core.validador_auditorias_dom import AuditoriasDOM
from ui.server import app, app_state


def test_01_pane_header_responsive_wrap_and_studio_css_tokens() -> None:
    root = Path(__file__).resolve().parent.parent
    parts_dir = root / "ui/web/css/parts"
    parts = sorted(parts_dir.glob("*.css"))
    assert len(parts) == 8

    css_05 = (parts_dir / "05_workbench.css").read_text(encoding="utf-8")
    assert len(css_05.splitlines()) <= 350
    bl_header = css_05.split(".pane-header {")[1].split("}")[0]
    bl_actions = css_05.split(".pane-actions-row {")[1].split("}")[0]
    assert "flex-wrap: wrap" in bl_header
    assert "flex-wrap: wrap" in bl_actions
    assert "flex-shrink: 0" in css_05
    assert "max-width: 100%" in css_05.split("#workbench-novela-titulo {")[1].split("}")[0]

    full_css = "\n".join(p.read_text(encoding="utf-8") for p in parts)
    definidas = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", full_css))
    usadas = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", full_css))
    assert sorted(usadas - definidas) == []


def test_02_auto_special_box_lexical_detection_precedence_and_ui_label() -> None:
    scan_sistema = (
        '<div class="special-box">\n'
        'Criatura desconocida detectada. Solicitando escaneo…\n\n'
        'Compatibilidad genética finalizada al 12,6 %. Conforme al primer criterio, se solicita iniciar el Proyecto Creación.\n\n'
        'Solicitud aprobada; iniciando transformación de especie…\n'
        '</div>'
    )
    res_sys = normalizar_html_caja_especial(scan_sistema, tema_novela="default")
    assert "special-box--sistema" in res_sys
    assert len(re.findall(r'<p>(.*?)</p>', res_sys, re.DOTALL)) == 3

    pergamino = '<div class="special-box">\nDecreto real sellado sobre pergamino antiguo y runas sagradas.\n</div>'
    assert "special-box--pergamino" in normalizar_html_caja_especial(pergamino, tema_novela="default")

    expediente = '<div class="special-box">\nExpediente #09: Informe confidencial y documento clasificado del sujeto A-4.\n</div>'
    assert "special-box--expediente" in normalizar_html_caja_especial(expediente, tema_novela="default")

    neutro = '<div class="special-box">\nAviso breve de cortesía en el vestíbulo.\n</div>'
    res_neutro = normalizar_html_caja_especial(neutro, tema_novela="default")
    assert "special-box--" not in res_neutro
    assert detectar_tema_caja_por_contenido("Nota neutra corta") == "default"

    # Precedencia estricta: data-tema="default" explicito NO dispara autodetección léxica
    explicit_default = scan_sistema.replace('<div class="special-box">', '<div class="special-box" data-tema="default">', 1)
    res_exp_def = normalizar_html_caja_especial(explicit_default, tema_novela="default")
    assert 'data-tema="default"' in res_exp_def
    assert "special-box--sistema" not in res_exp_def

    # Victoriano/System intactas
    vic = normalizar_html_caja_especial('<div class="special-box victoriano-box">\nEscaneo compatibilidad genética sistema.\n</div>', tema_novela="default")
    assert "special-box--sistema" not in vic

    root = Path(__file__).resolve().parent.parent
    modal_html = (root / "ui/web/partials/modal_nueva_novela.html").read_text(encoding="utf-8")
    cajas_js = (root / "ui/web/js/entities/cajas_tab.js").read_text(encoding="utf-8")
    assert '<option value="default">Automático (IA / Detección)</option>' in modal_html
    assert '{ value: "default", label: "Automático (IA / Detección)" }' in cajas_js


def test_03_bloque3_creative_richness_ssot_editor_note_and_web_bridge_parity(tmp_path: Path, monkeypatch) -> None:
    root = Path(__file__).resolve().parent.parent
    assert PROMPT_SCHEMA_VERSION == "2.6"
    assert len((root / "core/ia_gemini_prompt.py").read_text(encoding="utf-8").splitlines()) < 300
    assert len((root / "core/ia_gemini_config.py").read_text(encoding="utf-8").splitlines()) <= 250

    sys_on = construir_system_instruction_traduccion(
        {}, max_notas_editor=2, max_vinetas_svg=0, max_ilustraciones=2, incluir_entidades_unificadas=True
    )
    assert "8 a 14 marcas" in sys_on
    assert 'data-tema="sistema|pergamino|expediente"' in sys_on
    assert "1 a 2 líneas al final: `⟦PROPUESTA_FX:" in sys_on
    assert "mordaz o divertido" in sys_on
    assert "Nota del Editor:</strong>" in sys_on
    assert "VIÑETAS SVG" not in sys_on

    sys_off = construir_system_instruction_traduccion({}, max_notas_editor=0, max_vinetas_svg=0)
    assert formatear_regla_notas_editor(0) in sys_off
    assert "mordaz o divertido" not in sys_off

    # Paridad Puente Web
    global_tmp = tmp_path / "global_db"
    shutil.copytree(root / "global_db", global_tmp)
    repositorio_global.inicializar(global_tmp)
    bib_dir = tmp_path / "bib"
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({
        "paths": {"global_db": str(global_tmp), "biblioteca_novelas": str(bib_dir)},
        "ia": {"provider": "offline", "modo_descubrimiento_entidades": "offline"},
        "compilador": {"max_vinetas_por_capitulo": 0, "max_notas_editor_por_capitulo": 2, "max_ilustraciones_por_capitulo": 2},
    }), encoding="utf-8")
    eng = StudioEngine(base_dir=root, biblioteca_path=bib_dir, config_path=cfg_path, ejecutar_migraciones=False)
    slug = eng.crear_novela("Prueba Bloque 3", "Fantasía")
    (bib_dir / slug / "capitulos_crudos" / "capitulo_1.txt").write_text("System scan ready.\n\n……\n\nEnd.", encoding="utf-8")

    monkeypatch.setattr(app_state, "_engine", eng)
    client = TestClient(app)
    r_wb = client.post("/api/web-bridge/prompt", json={"novela_slug": slug, "nombre_capitulo": "capitulo_1"})
    assert r_wb.status_code == 200
    prompt_txt = r_wb.json()["prompt_completo"]
    assert "8 a 14 marcas" in prompt_txt
    assert "mordaz o divertido" in prompt_txt
    assert "<hr class=\"scene-break\" />" in prompt_txt


def test_04_standalone_ellipsis_and_separators_converted_without_breaking_prose_or_dialogs() -> None:
    root = Path(__file__).resolve().parent.parent
    repositorio_global.inicializar(root / "global_db")
    verbos = repositorio_global.get_verbos_dialogo()
    parser = ParserTexto({"louie": {"nombre_mostrar": "Louie", "alias": ["Louie"], "genero": "M", "css_alias": "louie"}}, {}, verbos)

    for sep in ("……", "…", "...", "***", "* * *", "---", "— — —", "~~~"):
        assert es_linea_separador_escena(sep) is True

    for no_sep in ("—...No quise decir eso.", "El sonido... ⟦FX:escala-susurro+fx-susurro+fx-oscuridad|murió⟧", "⟦P:louie|¿Será verdad?...⟧", "Y finalmente cayó……"):
        assert es_linea_separador_escena(no_sep) is False

    doc = (
        "Primer párrafo de la escena.\n\n"
        "……\n\n"
        "Segundo párrafo tras el salto.\n\n"
        "***\n\n"
        '<div class="special-box">\n'
        'Línea uno.\n'
        '……\n'
        '</div>\n\n'
        "—...Escucha con atención.\n\n"
        "⟦P:louie|¿Seguiremos aquí?...⟧\n\n"
        "Ella suspiró y murmuró……\n"
    )
    elems = AuditoriasDOM.ejecutar_auditorias(parser.parsear_capitulo(doc, es_tier_gemini=True), db_personajes={})
    seps = [e for e in elems if e.tipo == "separador"]
    assert len(seps) == 2
    assert all(e.contenido_html == '<div class="separador-escena">✦ ✦ ✦</div>' for e in seps)
    assert not any("<p><div class=\"separador-escena\">" in (e.contenido_html or "") for e in elems)
    assert any("<p>……</p>" in (e.contenido_html or "") for e in elems if "special-box" in (e.contenido_html or ""))
    assert any("Escucha con atención" in (e.contenido_html or "") for e in elems)
    assert any("Ella suspiró y murmuró……" in (e.contenido_html or "") for e in elems)

    prot = proteger_separadores_escena('Texto.\n\n……\n\n<div class="special-box">\n……\n</div>\n\n—...Hola.')
    assert '<hr class="scene-break" />' in prot
    assert prot.count('<hr class="scene-break" />') == 1
    assert '—...Hola.' in prot
