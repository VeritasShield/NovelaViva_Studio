"""
tests/test_fresh_clone_fixes_v2_2.py - Pruebas herméticas ($0 COP) de parches de clon limpio.
Valida:
1. Géneros separados por coma (max_length=200 + normalización SSOT) y slugs NFKD ASCII (ñ->n, ó->o, <=80 chars),
   preservando lectura de carpetas legadas en disco.
2. Reglas anti-colapso Flexbox en 06_modals_entities.css y 08_audit_viewer.css sin doble scroll anidado
   en Etapas del Pipeline, con 0 estilos inline ni tokens var(--*) indefinidos.
3. Arranque limpio sin config.json en modo "unificado", promoción offline->gemini en backend/UI y
   PREAMBULO_EDITORIAL_DEFECTO SSOT garantizado en systemInstruction.
4. Filtro de comillas metafóricas en minúscula en validador_blueprint.py con protección de verbos frasales en inglés.
"""

import json
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest

from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.ia_gemini_config import (
    PREAMBULO_EDITORIAL_DEFECTO,
    construir_config_defecto,
    resolver_modo_descubrimiento_entidades,
)
from core.ia_gemini_prompt import construir_system_instruction_traduccion
from core.seguridad_rutas import _PATRON_SLUG, generar_slug_novela
from core.studio_engine import StudioEngine
from core.validador_blueprint import extraer_blueprint_origen
from core.validador_doble_check import ValidadorDobleCheck
from ui.schemas.novelas_schema import MAX_GENERO_NOVELA_LENGTH, normalizar_genero_novela
from ui.server import app, app_state


def _dyn_fake_key(tag: str) -> str:
    return "".join(["AI", "za", "FreshClone", tag, "0011223344556677"])


def test_01_multi_genre_csv_normalization_and_nfkd_slug_with_legacy_compat(tmp_path: Path) -> None:
    assert MAX_GENERO_NOVELA_LENGTH == 200
    assert normalizar_genero_novela(["LitRPG", " fantasía  oscura ", "litrpg", ""]) == "LitRPG, fantasía oscura"
    assert normalizar_genero_novela("Fantasía / Torre") == "Fantasía / Torre"
    assert normalizar_genero_novela("Fantasía & Aventura") == "Fantasía & Aventura"
    assert normalizar_genero_novela(" , , ") == "Fantasía"

    assert generar_slug_novela("Yo, el Señor Supremo Dragón") == "yo_el_senor_supremo_dragon"
    assert generar_slug_novela("Crónica del Ñandú Épico — Parte 1") == "cronica_del_nandu_epico_parte_1"
    slug_largo = generar_slug_novela("Árbol Ñandú Dragón " * 8)
    assert len(slug_largo) <= 80
    assert _PATRON_SLUG.match(slug_largo)

    bib = tmp_path / "biblioteca"
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(construir_config_defecto()), encoding="utf-8")
    base_dir = Path(__file__).resolve().parent.parent
    eng = StudioEngine(base_dir=base_dir, biblioteca_path=bib, config_path=cfg_path, ejecutar_migraciones=False)

    # Pre-seed legacy folder on disk without NFKD transliteration to verify backward compatibility
    legacy_dir = bib / "yo_el_seor_supremo_dragn"
    (legacy_dir / "capitulos_crudos").mkdir(parents=True)
    (legacy_dir / "capitulos_html").mkdir(parents=True)
    (legacy_dir / "metadata.json").write_text(
        json.dumps({"id": "yo_el_seor_supremo_dragn", "titulo": "Legado Dragón", "genero": "Fantasía"}),
        encoding="utf-8",
    )
    (legacy_dir / "db_personajes.json").write_text("{}", encoding="utf-8")
    (legacy_dir / "db_sitios_y_sistemas.json").write_text(json.dumps({"sitios": {}, "cajas_especiales": {}}), encoding="utf-8")

    prev_eng = app_state._engine
    app_state.engine = eng
    try:
        client = TestClient(app)
        generos_7 = "LitRPG, Fantasía Oscura,  Wuxia,   Misterio, Aventura,   Fantasía Oscura, Artes Marciales, Isekai"
        assert len(generos_7) > 60
        resp_ok = client.post(
            "/api/novelas",
            json={"titulo": "Yo, el Señor Supremo Dragón", "genero": generos_7, "autor": "Autor Demo"},
        )
        assert resp_ok.status_code == 200
        data_ok = resp_ok.json()
        assert data_ok["id"] == "yo_el_senor_supremo_dragon"
        assert data_ok["genero"] == "LitRPG, Fantasía Oscura, Wuxia, Misterio, Aventura, Artes Marciales, Isekai"
        assert len(data_ok["genero"]) <= 200

        # Exceeding 200 chars returns explicit HTTP 422
        resp_422 = client.post(
            "/api/novelas",
            json={"titulo": "Novela Exceso", "genero": ", ".join(f"Genero{i}" for i in range(30))},
        )
        assert resp_422.status_code == 422

        # Existing legacy directory on disk remains listable and loadable
        listed_ids = [n["id"] for n in client.get("/api/novelas").json()]
        assert "yo_el_seor_supremo_dragn" in listed_ids
        assert client.get("/api/novelas/yo_el_seor_supremo_dragn").status_code == 200
    finally:
        app_state.engine = prev_eng


def test_02_audit_viewer_css_anti_collapse_and_no_nested_pipeline_scroll() -> None:
    root = Path(__file__).resolve().parent.parent
    modals_css = (root / "ui" / "web" / "css" / "parts" / "06_modals_entities.css").read_text(encoding="utf-8")
    audit_css = (root / "ui" / "web" / "css" / "parts" / "08_audit_viewer.css").read_text(encoding="utf-8")
    renderers_js = (root / "ui" / "web" / "js" / "editor" / "audit_viewer_renderers.js").read_text(encoding="utf-8")
    modal_nov_html = (root / "ui" / "web" / "partials" / "modal_nueva_novela.html").read_text(encoding="utf-8")
    tokens_css = (root / "ui" / "web" / "css" / "parts" / "01_tokens.css").read_text(encoding="utf-8")

    # Anti-collapse Flexbox guards
    assert "min-height: 0;" in modals_css
    assert "flex-shrink: 0;" in modals_css
    assert ".audit-body > *" in audit_css
    assert "min-height: 0;" in audit_css
    assert "flex-shrink: 0;" in audit_css
    assert ".audit-table-wrap-flow" in audit_css
    assert "overflow-y: visible;" in audit_css
    assert "max-height: none;" in audit_css
    assert "audit-table-wrap audit-table-wrap-flow" in renderers_js

    # Zero inline styles on updated HTML partial and zero undefined CSS var(--*)
    assert re.search(r"\bstyle\s*=", modal_nov_html, re.IGNORECASE) is None
    defined_vars = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", tokens_css))
    used_vars = set(re.findall(r"var\(\s*(--[a-zA-Z0-9_-]+)", modals_css + "\n" + audit_css))
    assert sorted(used_vars - defined_vars) == []


def test_03_fresh_clone_boot_defaults_promotion_and_preamble_ssot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEYS", raising=False)
    base_dir = Path(__file__).resolve().parent.parent

    # 1. Boot without config.json and without env key -> offline provider, but modo="unificado" and full prompts
    missing_cfg = tmp_path / "missing_config.json"
    bib_no_key = tmp_path / "bib_no_key"
    eng_no_key = StudioEngine(base_dir=base_dir, biblioteca_path=bib_no_key, config_path=missing_cfg, ejecutar_migraciones=False)
    assert eng_no_key.config["ia"]["provider"] == "offline"
    assert eng_no_key.config["ia"]["modo_descubrimiento_entidades"] == "unificado"
    assert "Actúa como el Motor Editorial de NovelaViva Studio" in eng_no_key.config["prompts"]["traduccion_literaria"]
    assert "1. FIDELIDAD TOTAL" in eng_no_key.config["prompts"]["traduccion_literaria"]
    assert "2. CAJAS DE SISTEMA" in eng_no_key.config["prompts"]["traduccion_literaria"]

    # 2. Boot without config.json WITH env key -> gemini + modo="unificado"
    monkeypatch.setenv("GEMINI_API_KEY", _dyn_fake_key("Env"))
    eng_with_key = StudioEngine(base_dir=base_dir, biblioteca_path=tmp_path / "bib_env", config_path=tmp_path / "none.json", ejecutar_migraciones=False)
    assert eng_with_key.config["ia"]["provider"] == "gemini"
    assert resolver_modo_descubrimiento_entidades(config=eng_with_key.config) == "unificado"

    # 3. PUT /api/config/ia switching offline -> gemini auto-promotes to "unificado" & seeds prompts on disk
    prev_eng = app_state._engine
    app_state.engine = eng_no_key
    try:
        client = TestClient(app)
        put_res = client.put(
            "/api/config/ia",
            json={"provider": "gemini", "model": "gemini-3.8-flash", "api_key": _dyn_fake_key("Put")},
        )
        assert put_res.status_code == 200
        body = put_res.json()
        assert body["provider"] == "gemini"
        assert body["modo_descubrimiento_entidades"] == "unificado"
        assert body["descubrimiento_entidades_solo_offline"] is False

        saved = json.loads(missing_cfg.read_text(encoding="utf-8"))
        assert saved["ia"]["modo_descubrimiento_entidades"] == "unificado"
        assert "Actúa como el Motor Editorial de NovelaViva Studio" in saved["prompts"]["traduccion_literaria"]

        # Explicit overrides remain honored
        put_off = client.put(
            "/api/config/ia",
            json={"provider": "gemini", "model": "gemini-3.8-flash", "modo_descubrimiento_entidades": "offline"},
        )
        assert put_off.status_code == 200
        assert put_off.json()["modo_descubrimiento_entidades"] == "offline"
    finally:
        app_state.engine = prev_eng

    # 4. systemInstruction always contains PREAMBULO_EDITORIAL_DEFECTO even if prompts missing or blank
    for prompts_in in ({}, {"traduccion_literaria": ""}, None):
        sys_txt = construir_system_instruction_traduccion(prompts_in, incluir_entidades_unificadas=True)
        assert sys_txt.startswith(PREAMBULO_EDITORIAL_DEFECTO)
        assert "11. ENTIDADES NUEVAS Y ALIAS" in sys_txt


def test_04_blueprint_ignores_lowercase_scare_quotes_but_keeps_phrasal_speech_verbs() -> None:
    db = {"elena": {"nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F"}}

    for text_no_dialogue in (
        'The "spaceship" had a perfectly smooth surface and an indescribable color.',
        'The «spaceship» had a perfectly smooth surface and an indescribable color.',
        'Through his "magical core" the light pulsed.',
        'They called it a "spaceship".',
    ):
        assert extraer_blueprint_origen(text_no_dialogue, db) == []

    # Verify zero drift when translated without dialogue dashes
    aud = ColectorAuditoriaCapitulo("scare_quote", "cap_2", "en", "bilingue")
    bp = ValidadorDobleCheck.extraer_blueprint_origen(
        'The «spaceship» had a perfectly smooth surface and an indescribable color.',
        db,
    )
    assert bp == []
    ValidadorDobleCheck.alinear_y_corregir_traduccion(
        "La «nave espacial» tenía una superficie perfectamente lisa y un color indescriptible.",
        bp,
        db,
        audit=aud,
    )
    etapa_v = next(e for e in aud.construir_registro().etapas if e.nombre == "validador_doble_check")
    assert etapa_v.delta_stats["citas_blueprint_en"] == 0
    assert etapa_v.delta_stats["lineas_dialogo_es"] == 0
    assert etapa_v.delta_stats["omitido_por_desfase"] is False

    # Genuine short spoken dialogues, including English phrasal speech verbs, MUST be preserved
    genuine_dialogues = [
        ('"Yes."', "Yes."),
        ('"Wait!"', "Wait!"),
        ('"No," he said.', "No,"),
        ('"What?"', "What?"),
        ('"Wait" John said hastily.', "Wait"),
        ('He shouted "fire" loudly.', "fire"),
        ('She said "no" immediately.', "no"),
        ('He whispered, "run."', "run."),
        ('He called out "help" quickly.', "help"),
        ('She cried out "stop" again.', "stop"),
        ('He shouted back "no" from the ridge.', "no"),
        ('He yelled out "run" across the yard.', "run"),
        ('He blurted out "sorry" immediately.', "sorry"),
        ('He barked out "halt" sharply.', "halt"),
        ('She snapped back "never" coldly.', "never"),
    ]
    for src_line, expected_quote in genuine_dialogues:
        seg = extraer_blueprint_origen(src_line, db)
        assert len(seg) == 1, f"Se esperaba 1 diálogo en: {src_line}"
        assert seg[0].texto_cita == expected_quote
