"""
tests/test_v24_special_box_themes.py - Pruebas herméticas ($0 COP) de Fase 1 v2.4.0.
Valida:
1. Lista blanca TEMAS_CAJA_ESPECIAL_PERMITIDOS y rechazo estricto de valores maliciosos/XSS.
2. Precedencia SSOT (data-tema / clase explícita > tema_cajas de novela > default) e idempotencia HTML.
3. Propagación desde metadata.json vía RepositorioNovela -> ParserTexto sin almacenar tema_cajas en db_sitios_y_sistemas.json.
4. Endpoints FastAPI GET/POST /api/novelas, POST /api/novelas/{slug}/tema y GET /api/entidades/{slug}.
5. Contrato CSS tokenizado (--box-*), @media print y cero innerHTML / estilos inline en archivos UI modificados.
"""

import json
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest

from core.caja_especial_formato import normalizar_html_caja_especial
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.repositorio_novela import RepositorioNovela
from core.sanitizador_html_css import TEMAS_CAJA_ESPECIAL_PERMITIDOS, validar_tema_caja_especial
from core.studio_engine import StudioEngine
from core.validador_auditorias_dom import AuditoriasDOM
from ui.server import app, app_state


def test_01_tema_caja_allowlist_and_injection_rejection() -> None:
    assert TEMAS_CAJA_ESPECIAL_PERMITIDOS == frozenset({"default", "sistema", "pergamino", "expediente"})
    assert validar_tema_caja_especial("  SISTEMA  ") == "sistema"
    assert validar_tema_caja_especial("Pergamino") == "pergamino"
    assert validar_tema_caja_especial("desconocido", estricto=False) == "default"
    assert validar_tema_caja_especial(None, estricto=False) == "default"

    for malo in ("sistema\" onclick=\"alert(1)", "../evil", "neon", "<script>"):
        assert validar_tema_caja_especial(malo, estricto=False) == "default"
        with pytest.raises(ValueError):
            validar_tema_caja_especial(malo, estricto=True)


def test_02_ssot_precedence_and_html_idempotency_end_to_end(tmp_path: Path) -> None:
    base_dir = Path(__file__).resolve().parent.parent
    global_dir = base_dir / "global_db"
    repositorio_global.inicializar(global_dir)
    verbos = repositorio_global.get_verbos_dialogo()

    # 1. Precedencia directa en normalizar_html_caja_especial
    caja_data_explicit = '<div class="special-box" data-tema="expediente">\nRegistro\nClasificado\n</div>'
    res_exp = normalizar_html_caja_especial(caja_data_explicit, tema_novela="pergamino")
    assert "special-box--expediente" in res_exp
    assert "special-box--pergamino" not in res_exp
    assert "<p>Registro</p>" in res_exp and "<p>Clasificado</p>" in res_exp

    caja_cls_explicit = '<div class="special-box special-box--sistema">\nAlerta de sistema\n</div>'
    res_cls = normalizar_html_caja_especial(caja_cls_explicit, tema_novela="pergamino")
    assert "special-box--sistema" in res_cls
    assert "special-box--pergamino" not in res_cls

    caja_def_explicit = '<div class="special-box" data-tema="default">\nNota neutra\n</div>'
    res_def = normalizar_html_caja_especial(caja_def_explicit, tema_novela="pergamino")
    assert "special-box--pergamino" not in res_def
    assert 'data-tema="default"' in res_def

    caja_mal_dt = '<div class="special-box" data-tema="evil\' onclick=x()">\nAviso.\n</div>'
    res_mal = normalizar_html_caja_especial(caja_mal_dt, tema_novela="sistema")
    assert "onclick" not in res_mal
    assert "evil" not in res_mal
    assert "special-box--sistema" in res_mal

    # Cajas .victoriano-box y .system-box intactas
    vic = normalizar_html_caja_especial('<div class="special-box victoriano-box">\nCarta.\n</div>', tema_novela="sistema")
    assert "victoriano-box" in vic and "special-box--sistema" not in vic
    sys_b = normalizar_html_caja_especial('<div class="system-box">\nEstado.\n</div>', tema_novela="pergamino")
    assert "special-box--pergamino" not in sys_b

    # 2. Propagación 3NF end-to-end (metadata.json -> RepositorioNovela -> ParserTexto)
    bib = tmp_path / "biblioteca"
    bib.mkdir(parents=True, exist_ok=True)
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"paths": {"global_db": "global_db", "biblioteca_novelas": str(bib)}, "ia": {"provider": "offline"}}), encoding="utf-8")

    eng = StudioEngine(base_dir=base_dir, biblioteca_path=bib, config_path=cfg_path, ejecutar_migraciones=False)
    slug = eng.crear_novela("Crónica Arcana", "Fantasía", "Autor X", tema_cajas="pergamino")
    meta, _, db_sitios = eng.cargar_datos_novela(slug)
    assert meta["tema_cajas"] == "pergamino"
    assert set(db_sitios.keys()) == {"sitios", "cajas_especiales"}

    # db_sitios_y_sistemas.json en disco NO debe duplicar tema_cajas (SSOT en metadata.json)
    sitios_disco = json.loads((bib / slug / "db_sitios_y_sistemas.json").read_text(encoding="utf-8"))
    assert "tema_cajas" not in sitios_disco

    parser = ParserTexto({}, db_sitios, verbos, slug=slug, biblioteca_path=bib)
    doc = (
        '<div class="special-box">\n'
        'Primera línea del grimorio.\n\n'
        'Segunda línea con ⟦FX:escala-colosal+fx-revelacion+fx-luz|¡Dragón!⟧\n'
        '</div>\n\n'
        '<div class="special-box" data-tema="expediente">\n'
        '<p><strong>Acta:</strong> Preserva HTML existente.</p>\n'
        '<ul>\n<li>Ítem uno</li>\n</ul>\n'
        '</div>'
    )
    elems = AuditoriasDOM.ejecutar_auditorias(parser.parsear_capitulo(doc, es_tier_gemini=True), db_personajes={})
    assert len(elems) == 2
    assert "special-box--pergamino" in elems[0].contenido_html
    assert len(re.findall(r'<p>(.*?)</p>', elems[0].contenido_html, re.DOTALL)) == 2
    assert '<span class="fx-dinamico escala-colosal fx-revelacion"><span class="fx-luz">¡Dragón!</span></span>' in elems[0].contenido_html
    assert "special-box--expediente" in elems[1].contenido_html
    assert "special-box--pergamino" not in elems[1].contenido_html
    assert "<p><p>" not in elems[1].contenido_html and "<p><ul>" not in elems[1].contenido_html

    # 3. Compatibilidad con novela legada sin campo tema_cajas
    repo = RepositorioNovela(bib)
    meta_legacy = dict(meta)
    meta_legacy.pop("tema_cajas", None)
    repo.guardar_metadata(slug, meta_legacy)
    _, _, db_sitios_legacy = eng.cargar_datos_novela(slug)
    assert set(db_sitios_legacy.keys()) == {"sitios", "cajas_especiales"}
    assert ParserTexto({}, db_sitios_legacy, verbos, slug=slug, biblioteca_path=bib).tema_cajas == "default"


def test_03_novelas_api_tema_cajas_crud_and_validation(tmp_path: Path) -> None:
    base_dir = Path(__file__).resolve().parent.parent
    bib = tmp_path / "biblioteca"
    bib.mkdir(parents=True, exist_ok=True)
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"paths": {"global_db": "global_db", "biblioteca_novelas": str(bib)}, "ia": {"provider": "offline"}}), encoding="utf-8")

    eng = StudioEngine(base_dir=base_dir, biblioteca_path=bib, config_path=cfg_path, ejecutar_migraciones=False)
    prev = app_state.engine
    app_state.engine = eng
    try:
        client = TestClient(app)
        resp_create = client.post("/api/novelas", json={
            "titulo": "Estación Órbita",
            "genero": "Ciencia Ficción, LitRPG",
            "autor": "Autor Test",
            "estilo": "holografico_oscuro",
            "tema_cajas": "sistema",
        })
        assert resp_create.status_code == 200
        body = resp_create.json()
        slug = body["id"]
        assert body["tema_cajas"] == "sistema"

        resp_list = client.get("/api/novelas")
        assert resp_list.status_code == 200
        assert any(n["id"] == slug and n["tema_cajas"] == "sistema" for n in resp_list.json())

        resp_ent = client.get(f"/api/entidades/{slug}")
        assert resp_ent.status_code == 200
        assert resp_ent.json()["tema_cajas"] == "sistema"

        # Rechazar creación con tema_cajas malicioso
        resp_bad = client.post("/api/novelas", json={
            "titulo": "Novela Inválida",
            "tema_cajas": "evil<script>",
        })
        assert resp_bad.status_code == 422

        # Actualizar solo tema_cajas conservando estilo_visual
        resp_tc = client.post(f"/api/novelas/{slug}/tema", json={"tema_cajas": "expediente"})
        assert resp_tc.status_code == 200
        assert resp_tc.json()["tema_cajas"] == "expediente"
        assert resp_tc.json()["estilo_visual"] == "holografico_oscuro"

        # Actualizar solo estilo_visual conservando tema_cajas
        resp_vis = client.post(f"/api/novelas/{slug}/tema", json={"tema": "grimdark_sangriento"})
        assert resp_vis.status_code == 200
        assert resp_vis.json()["estilo_visual"] == "grimdark_sangriento"
        assert resp_vis.json()["tema_cajas"] == "expediente"

        # Rechazar tema_cajas inválido en update
        resp_bad_upd = client.post(f"/api/novelas/{slug}/tema", json={"tema_cajas": "bad_theme"})
        assert resp_bad_upd.status_code == 400
    finally:
        app_state.engine = prev


def test_04_reader_css_tokens_print_and_schema_frozen() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    css_04b = (base_dir / "global_db" / "css" / "04b_cajas_y_bloques.css").read_text(encoding="utf-8")
    css_06 = (base_dir / "global_db" / "css" / "06_navegacion_print.css").read_text(encoding="utf-8")

    assert len(css_04b.splitlines()) <= 350
    assert len(css_06.splitlines()) <= 350
    for token in (
        "--box-bg",
        "--box-border",
        "--box-accent",
        "--box-header-color",
        "--box-text-color",
        "--box-font-body",
        "--box-font-header",
        "--box-top-bar",
    ):
        assert token in css_04b

    for cls in (".special-box--sistema", ".special-box--pergamino", ".special-box--expediente"):
        assert cls in css_04b
        assert cls in css_06

    assert "@import" not in css_04b.lower()
    assert re.search(r"https?://", css_04b, re.IGNORECASE) is None
    assert PROMPT_SCHEMA_VERSION == "2.4"


def test_05_studio_ui_hygiene_zero_innerhtml_and_inline_styles() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    html_modal = (base_dir / "ui/web/partials/modal_nueva_novela.html").read_text(encoding="utf-8")
    assert len(html_modal.splitlines()) <= 350
    assert re.search(r'\s(?:style|on[a-z]+)\s*=', html_modal, re.IGNORECASE) is None

    for rel in (
        "ui/web/js/dashboard/create_novel_modal.js",
        "ui/web/js/entities/cajas_tab.js",
    ):
        txt = (base_dir / rel).read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= 350
        for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "window.", ".style."):
            assert prohibido not in txt, f"{prohibido} encontrado en {rel}"
        assert re.search(r'<[^>]*\s(?:style|on[a-z]+)\s*=', txt, re.IGNORECASE) is None, f"Atributo inline en {rel}"
