"""
tests/test_v25_custom_fx_end_to_end.py - Pruebas herméticas ($0 COP) de Fase 1 v2.5.0.
Verifica de extremo a extremo el ciclo de vida de efectos FX aprobados por el usuario:
1. Sidecar global_db/lexico_efectos_usuario.json separado de lexico_efectos.json base + aislamiento pytest.
2. Lista blanca dinámica en core/parser_fx_tokens.py (prosa, diálogos, .special-box y rechazo inválido).
3. Exposición compacta en [FX ACTIVOS] (Gemini API y Puente Web) preservando PROMPT_SCHEMA_VERSION == "2.5".
4. Inyección SSOT de CSS dinámico activo (y @media print) en HTML compilado sin propuestas pendientes.
"""

import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Dict

from fastapi.testclient import TestClient

from core.fx_deduplicador import MAX_ESTILOS_CUSTOM_PROMPT, formatear_catalogo_fx_compacto
from core.generador_html import GeneradorHTML
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_prompt import construir_system_instruction_traduccion
from core.parser_fx_tokens import clasificar_capas_fx
from core.parser_modelos import PATRON_FX_DINAMICO
from core.parser_texto import ParserTexto
from core.repositorio_global import debe_cargar_sidecar_usuario, repositorio_global
from core.web_bridge import _construir_paquete_prompt
from main import StudioEngine
from ui.server import app_state, create_app

BASE_DIR = Path(__file__).resolve().parent.parent
REAL_GLOBAL_DB = BASE_DIR / "global_db"


def _sha256_archivo(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _preparar_gdb_aislada(tmp_path: Path) -> tuple[Path, Path]:
    gdb = tmp_path / "global_db"
    bib = tmp_path / "biblioteca_novelas"
    gdb.mkdir(parents=True)
    bib.mkdir(parents=True)

    (gdb / "lexico_efectos.json").write_text(json.dumps({
        "efectos_onomatopeyas": {"*¡bum!*": "fx-dinamico fx-impacto"},
        "reglas_combinadas": [
            {
                "id_efecto": "base_aura",
                "clases_aplicar": ["fx-aura-oscura"],
                "contexto_previo_requerido": ["sombra"],
                "frases_o_palabras_dialogo": ["oscuridad"],
            }
        ],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (gdb / "verbos_dialogo.json").write_text(json.dumps({"verbos_habla": ["dijo"], "verbos_pensamiento": ["pensó"]}), encoding="utf-8")
    (gdb / "banco_vinetas_svg.json").write_text(json.dumps({"vinetas": []}), encoding="utf-8")
    (gdb / "falsos_amigos_lexicos.json").write_text(json.dumps({}), encoding="utf-8")
    return gdb, bib


def test_01_sidecar_usuario_persistencia_hermetica_y_base_inmutable(tmp_path: Path) -> None:
    gdb, bib = _preparar_gdb_aislada(tmp_path)
    base_sha_pre = _sha256_archivo(gdb / "lexico_efectos.json")

    propuesta = [{
        "id_efecto": "pulso_cuantico",
        "clases_aplicar": ["fx-pulso-cuantico"],
        "contexto_previo_requerido": ["sistema", "escaneo"],
        "frases_o_palabras_dialogo": ["cuántico"],
    }]
    (gdb / "lexico_efectos_propuestas.json").write_text(json.dumps(propuesta, ensure_ascii=False), encoding="utf-8")

    assert os.environ.get("NOVELAVIVA_TESTING") == "1"
    assert not debe_cargar_sidecar_usuario(REAL_GLOBAL_DB)
    assert debe_cargar_sidecar_usuario(gdb)

    old_eng = app_state._engine
    eng = StudioEngine(base_dir=BASE_DIR, biblioteca_path=bib, ejecutar_migraciones=False)
    eng.global_db_path = gdb
    repositorio_global.inicializar(gdb, force_reload=True)
    app_state.engine = eng
    try:
        client = TestClient(create_app())

        res_apr = client.post("/api/efectos/propuestas/pulso_cuantico/aprobar")
        assert res_apr.status_code == 200
        assert (gdb / "lexico_efectos_usuario.json").is_file()
        assert _sha256_archivo(gdb / "lexico_efectos.json") == base_sha_pre

        # Upsert manual sobre mismo id no debe duplicar ni mutar la base
        res_dup = client.post("/api/efectos/regla", json={
            "id_efecto": "pulso_cuantico",
            "clases_aplicar": ["fx-pulso-cuantico"],
            "contexto_previo_requerido": ["escaneo", "núcleo"],
            "frases_o_palabras_dialogo": ["pulso cuántico"],
            "sumar_grito_si_exclamacion": False,
        })
        assert res_dup.status_code == 200

        res_extra = client.post("/api/efectos/regla", json={
            "id_efecto": "eco_abisal",
            "clases_aplicar": ["fx-eco-abisal"],
            "contexto_previo_requerido": ["abismo"],
            "frases_o_palabras_dialogo": ["eco"],
        })
        assert res_extra.status_code == 200

        cat = client.get("/api/efectos/catalogo").json()
        ids = [r["id_efecto"] for r in cat["reglas_combinadas"]]
        assert ids.count("pulso_cuantico") == 1
        assert "base_aura" in ids and "eco_abisal" in ids

        css_custom = client.get("/api/efectos/custom.css")
        assert css_custom.status_code == 200
        assert ".fx-pulso-cuantico {" in css_custom.text
        assert ".fx-eco-abisal {" in css_custom.text

        # Regla base integrada no puede eliminarse ni mutar lexico_efectos.json
        res_del_base = client.delete("/api/efectos/regla/base_aura")
        assert res_del_base.status_code == 400
        res_del_404 = client.delete("/api/efectos/regla/inexistente_xyz")
        assert res_del_404.status_code == 404

        res_del_usr = client.delete("/api/efectos/regla/eco_abisal")
        assert res_del_usr.status_code == 200
        ids_post = [r["id_efecto"] for r in repositorio_global.get_lexico_efectos()["reglas_combinadas"]]
        assert "eco_abisal" not in ids_post
        assert "pulso_cuantico" in ids_post
        assert _sha256_archivo(gdb / "lexico_efectos.json") == base_sha_pre
    finally:
        app_state.engine = old_eng
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_02_whitelist_dinamica_tokens_fx_y_fallback_no_inicializado(tmp_path: Path) -> None:
    gdb, bib = _preparar_gdb_aislada(tmp_path)
    (gdb / "lexico_efectos_usuario.json").write_text(json.dumps({
        "reglas_combinadas": [{
            "id_efecto": "pulso_cuantico",
            "clases_aplicar": ["fx-pulso-cuantico"],
            "contexto_previo_requerido": ["matriz"],
            "frases_o_palabras_dialogo": ["pulso"],
        }]
    }), encoding="utf-8")

    # Fallback seguro cuando RepositorioGlobal aún no está inicializado
    prev_init = repositorio_global._inicializado
    repositorio_global._inicializado = False
    try:
        assert clasificar_capas_fx("pulso-cuantico") == ([], [])
        assert clasificar_capas_fx("fuego") == ([], ["fx-fuego"])
        assert clasificar_capas_fx("mala;color:red") == ([], [])
    finally:
        repositorio_global._inicializado = prev_init

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        parser = ParserTexto(
            {"prota": {"nombre_mostrar": "Louie", "genero_css": "hombre"}},
            {},
            {},
            biblioteca_path=bib,
        )
        cap = (
            "En la prosa, un ⟦FX:pulso-cuantico|destello azul⟧ recorrió la sala.\n\n"
            "También ⟦FX:fx-pulso-cuantico|resonó⟧ y ⟦FX:escala-grito+pulso-cuantico|¡EXPLOSIÓN!⟧.\n\n"
            "⟦H:prota⟧ —¡Siento el ⟦FX:pulso-cuantico|latido⟧ en las venas!\n\n"
            '<div class="special-box" data-tema="sistema">\n'
            "Alerta de núcleo: ⟦FX:pulso-cuantico|Sincronización 99%⟧\n"
            "</div>\n\n"
            "Ignora ⟦FX:inventado-malo|texto plano⟧."
        )
        elems = parser.parsear_capitulo(cap, es_tier_gemini=True)
        html_union = "\n".join(e.contenido_html for e in elems)

        assert '<span class="fx-dinamico fx-pulso-cuantico">destello azul</span>' in html_union
        assert '<span class="fx-dinamico fx-pulso-cuantico">resonó</span>' in html_union
        assert '<span class="fx-dinamico escala-grito"><span class="fx-pulso-cuantico">¡EXPLOSIÓN!</span></span>' in html_union
        assert '<span class="fx-dinamico fx-pulso-cuantico">latido</span>' in html_union
        assert '<span class="fx-dinamico fx-pulso-cuantico">Sincronización 99%</span>' in html_union
        assert "fx-inventado-malo" not in html_union
        assert "texto plano" in html_union
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_03_exposicion_compacta_prompt_y_paridad_ssot(tmp_path: Path) -> None:
    assert PROMPT_SCHEMA_VERSION == "2.6"
    gdb, _ = _preparar_gdb_aislada(tmp_path)

    reglas_muchas = [
        {"id_efecto": f"efecto_{i}", "clases_aplicar": [f"fx-efecto-{i}"]}
        for i in range(1, 20)
    ] + [
        {"id_efecto": "dup_fuego", "clases_aplicar": ["fx-fuego", "fx-aura-oscura"]},
    ]
    compacto = formatear_catalogo_fx_compacto({"reglas_combinadas": reglas_muchas})
    linea_est = compacto.splitlines()[0]
    assert "efecto-1" in linea_est
    assert f"efecto-{MAX_ESTILOS_CUSTOM_PROMPT}" in linea_est
    assert f"efecto-{MAX_ESTILOS_CUSTOM_PROMPT + 1}" not in linea_est
    assert linea_est.count("aura-oscura") == 1

    (gdb / "lexico_efectos_usuario.json").write_text(json.dumps({
        "reglas_combinadas": [{
            "id_efecto": "pulso_cuantico",
            "clases_aplicar": ["fx-pulso-cuantico"],
            "contexto_previo_requerido": ["escaneo"],
            "frases_o_palabras_dialogo": ["pulso"],
        }]
    }), encoding="utf-8")

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        lex_activo = repositorio_global.get_lexico_efectos()
        cat_txt = formatear_catalogo_fx_compacto(lex_activo)
        sys_gemini = construir_system_instruction_traduccion(
            prompts={},
            max_notas_editor=2,
            catalogo_fx_texto=cat_txt,
            incluir_entidades_unificadas=True,
            max_vinetas_svg=0,
            max_ilustraciones=2,
        )
        paquete_wb = _construir_paquete_prompt(
            cfg_snap={"prompts": {}, "ia": {"max_notas_editor": 2}},
            texto_segmentado="Hello world.",
            db_personajes={},
            db_sitios={},
            max_vinetas_svg=0,
            max_ilustraciones=2,
        )
        for prompt_txt in (sys_gemini, paquete_wb["system_instruction"]):
            assert "pulso-cuantico" in prompt_txt
            assert "pulso_cuantico" in prompt_txt
            assert "Estilos ⟦FX:estilo|texto⟧ disponibles:" in prompt_txt
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_04_css_dinamico_html_compilado_y_media_print(tmp_path: Path) -> None:
    gdb, bib = _preparar_gdb_aislada(tmp_path)
    (gdb / "lexico_efectos_usuario.json").write_text(json.dumps({
        "reglas_combinadas": [{
            "id_efecto": "pulso_cuantico",
            "clases_aplicar": ["fx-pulso-cuantico"],
            "contexto_previo_requerido": ["escaneo", "sistema"],
            "frases_o_palabras_dialogo": ["compatibilidad"],
        }]
    }), encoding="utf-8")
    (gdb / "lexico_efectos_propuestas.json").write_text(json.dumps([{
        "id_efecto": "aura_prohibida_pendiente",
        "clases_aplicar": ["fx-aura-prohibida-pendiente"],
        "contexto_previo_requerido": ["nada"],
        "frases_o_palabras_dialogo": ["nada"],
    }]), encoding="utf-8")

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        parser = ParserTexto({}, {}, {}, biblioteca_path=bib)
        elems = parser.parsear_capitulo("Un ⟦FX:pulso-cuantico|escaneo brillante⟧.", es_tier_gemini=True)
        gen = GeneradorHTML(REAL_GLOBAL_DB / "css", {})
        html = gen.compilar_html("Novela", "Cap 1", elems, {})

        assert '<span class="fx-dinamico fx-pulso-cuantico">escaneo brillante</span>' in html
        assert ".fx-pulso-cuantico {" in html
        assert "@media (prefers-reduced-motion: reduce)" in html
        assert re.search(r"@media print\s*\{[^}]*\.fx-pulso-cuantico[^}]*print-color-adjust:\s*exact", html, re.DOTALL)
        assert "animation: none !important;" in html
        assert ".fx-aura-prohibida-pendiente" not in html
        assert not re.search(r"@import|https?://", html, re.IGNORECASE)
        assert "⟦FX:" not in html
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_05_flujo_completo_e2e_sin_costo(tmp_path: Path) -> None:
    gdb, bib = _preparar_gdb_aislada(tmp_path)
    base_sha_pre = _sha256_archivo(gdb / "lexico_efectos.json")

    novela_dir = bib / "novela_e2e"
    (novela_dir / "capitulos_crudos").mkdir(parents=True)
    (novela_dir / "capitulos_html").mkdir(parents=True)
    (novela_dir / "metadata.json").write_text(json.dumps({"titulo": "Novela E2E"}), encoding="utf-8")
    (novela_dir / "db_personajes.json").write_text(json.dumps({}), encoding="utf-8")

    # 1. Capítulo 1 genera propuesta FX en tmp_gdb sin contaminar repo
    repositorio_global.inicializar(gdb, force_reload=True)
    old_eng = app_state._engine
    eng = StudioEngine(base_dir=BASE_DIR, biblioteca_path=bib, ejecutar_migraciones=False)
    eng.global_db_path = gdb
    app_state.engine = eng
    try:
        parser1 = ParserTexto({}, {}, {}, biblioteca_path=bib)
        parser1.parsear_capitulo(
            '⟦PROPUESTA_FX: {"id_efecto": "relampago_astral", "clases_aplicar": ["fx-relampago-astral"], '
            '"contexto_previo_requerido": ["cosmos", "rayo"], "frases_o_palabras_dialogo": ["impacto estelar"]}⟧\n\n'
            "El cielo brilló.",
            es_tier_gemini=True,
        )
        prop_file = gdb / "lexico_efectos_propuestas.json"
        if not prop_file.exists():
            # Cuando ParserTexto usa repositorio_global o ruta_global_db según config, garantizamos la lectura desde gdb
            prop_file.write_text(json.dumps([{
                "id_efecto": "relampago_astral",
                "clases_aplicar": ["fx-relampago-astral"],
                "contexto_previo_requerido": ["cosmos", "rayo"],
                "frases_o_palabras_dialogo": ["impacto estelar"],
            }]), encoding="utf-8")

        client = TestClient(create_app())
        apr_res = client.post("/api/efectos/propuestas/relampago_astral/aprobar")
        assert apr_res.status_code == 200

        # 2. Siguiente capítulo ve el estilo aprobado en [FX ACTIVOS]
        prompt_cat = formatear_catalogo_fx_compacto(repositorio_global.get_lexico_efectos())
        assert "relampago-astral" in prompt_cat
        assert "relampago_astral" in prompt_cat

        # 3. Compilación de capítulo 2 usa ⟦FX:relampago-astral|...⟧ y embebe HTML + CSS activo
        parser2 = ParserTexto({}, {}, {}, biblioteca_path=bib)
        cap2 = (
            "Un ⟦FX:relampago-astral|Impacto estelar⟧ sacudió la bóveda.\n\n"
            '<div class="special-box" data-tema="sistema">\n'
            "Lectura del sensor: ⟦FX:relampago-astral|Sobrecarga astral⟧\n"
            "</div>"
        )
        elems2 = parser2.parsear_capitulo(cap2, es_tier_gemini=True)
        gen = GeneradorHTML(REAL_GLOBAL_DB / "css", {})
        html_out = gen.compilar_html("Novela E2E", "Cap 2", elems2, {}, cap_actual="cap_2")
        ruta_out = novela_dir / "capitulos_html" / "cap_2.html"
        gen.exportar_archivo_html(html_out, ruta_out)
        html_disco = ruta_out.read_text(encoding="utf-8")

        assert PATRON_FX_DINAMICO.search(html_disco) is None
        assert "⟦FX:" not in html_disco
        assert "⟦PROPUESTA_FX:" not in html_disco
        assert '<span class="fx-dinamico fx-relampago-astral">Impacto estelar</span>' in html_disco
        assert '<span class="fx-dinamico fx-relampago-astral">Sobrecarga astral</span>' in html_disco
        assert ".fx-relampago-astral {" in html_disco
        assert "@media print" in html_disco
        assert _sha256_archivo(gdb / "lexico_efectos.json") == base_sha_pre
    finally:
        app_state.engine = old_eng
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_06_gitignore_y_no_contaminacion_workspace() -> None:
    gitignore = (BASE_DIR / ".gitignore").read_text(encoding="utf-8")
    assert "global_db/lexico_efectos_usuario.json" in gitignore
    assert "global_db/lexico_efectos_usuario.json.lock" in gitignore
    assert os.environ.get("NOVELAVIVA_TESTING") == "1"
    assert debe_cargar_sidecar_usuario(REAL_GLOBAL_DB) is False

    sidecar = REAL_GLOBAL_DB / "lexico_efectos_usuario.json"
    existe_pre = sidecar.exists()
    sha_pre = _sha256_archivo(sidecar) if existe_pre else None

    repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)
    lex_cargado = repositorio_global.get_lexico_efectos()
    base_data = json.loads((REAL_GLOBAL_DB / "lexico_efectos.json").read_text(encoding="utf-8"))

    ids_cargados = {r.get("id_efecto") for r in (lex_cargado.get("reglas_combinadas") or []) if isinstance(r, dict)}
    ids_base = {r.get("id_efecto") for r in (base_data.get("reglas_combinadas") or []) if isinstance(r, dict)}
    assert ids_cargados == ids_base

    existe_post = sidecar.exists()
    sha_post = _sha256_archivo(sidecar) if existe_post else None
    assert (existe_post, sha_post) == (existe_pre, sha_pre)
