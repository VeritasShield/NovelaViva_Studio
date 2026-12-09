"""
tests/test_fx_proposals_onomatopoeia_and_rule8.py - Pruebas herméticas ($0 COP) para FX single-call, deduplicación, tombstones, onomatopeyas SSOT y Rule 8 dinámica.
"""

import ast
import asyncio
import json
import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.fx_catalogo_data import ESTILOS_DINAMICOS_ATOMICOS as CORE_ESTILOS
from core.fx_deduplicador import es_propuesta_fx_duplicada_o_rechazada
from core.gestor_ia import GestorIA
from core.ia_circuit_breaker import CircuitBreaker
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.motor_efectos import MotorEfectos
from core.nlp_pensamientos_y_cajas import GestorPensamientosYCajasNLP
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.studio_engine import StudioEngine
from tests.fixtures_golden_cases import crear_parser_golden
from ui.api.efectos_catalogo_data import ESTILOS_DINAMICOS_ATOMICOS as UI_ESTILOS
from ui.server import app_state, create_app


def test_01_layer_boundary_zero_core_imports_ui() -> None:
    core_dir = Path(__file__).resolve().parent.parent / "core"
    violaciones = []
    for py in sorted(core_dir.rglob("*.py")):
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "ui" or alias.name.startswith("ui."):
                        violaciones.append(f"{py.name}:{node.lineno}:{alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod == "ui" or mod.startswith("ui."):
                    violaciones.append(f"{py.name}:{node.lineno}:{mod}")
    assert violaciones == []
    assert CORE_ESTILOS is UI_ESTILOS


def test_02_single_call_prompt_fx_catalog_rule8_gating_and_schema_2_3() -> None:
    assert PROMPT_SCHEMA_VERSION == "2.4"
    repositorio_global.inicializar(Path(__file__).resolve().parent.parent / "global_db")
    captured_payloads = []

    class _FakeResp:
        status = 200

        async def __aenter__(self) -> "_FakeResp":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        async def json(self) -> dict:
            return {"candidates": [{"content": {"parts": [{"text": "⟦H:elena⟧ —Hola."}]}}]}

    class _FakeSess:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_FakeSess":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> _FakeResp:
            captured_payloads.append(json)
            return _FakeResp()

    gestor_cero = GestorIA({
        "ia": {"provider": "gemini", "gemini": {"model": "gemini-3.8-flash", "api_key": "fake"}},
        "compilador": {"max_notas_editor_por_capitulo": 0},
    })
    gestor_dos = GestorIA({
        "ia": {"provider": "gemini", "modo_descubrimiento_entidades": "dos_llamadas", "gemini": {"model": "gemini-3.8-flash", "api_key": "fake"}},
        "compilador": {"max_notas_editor_por_capitulo": 2},
    })

    with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _FakeSess), patch(
        "core.ia_cliente_gemini.esperar_pacing_clave", return_value=None
    ):
        asyncio.run(gestor_cero.async_traducir_lote_literario('Elena said, "Hi."', "id=elena", api_key="k1"))
        asyncio.run(gestor_dos.async_traducir_lote_literario('Elena said, "Hi."', "id=elena", api_key="k1"))

    assert len(captured_payloads) == 2
    sys_cero = captured_payloads[0]["systemInstruction"]["parts"][0]["text"]
    sys_dos = captured_payloads[1]["systemInstruction"]["parts"][0]["text"]

    assert sys_cero.count("NOTAS DE EDITOR:") == 1
    assert "8. NOTAS DE EDITOR: (DESACTIVADAS) PROHIBIDO" in sys_cero
    assert "[FX ACTIVOS]:" in sys_cero
    assert "⟦FX:estilo|texto⟧" in sys_cero
    assert "⟦PROPUESTA_FX:" in sys_cero
    assert "sangre_letal" in sys_cero
    assert "11. ENTIDADES NUEVAS Y ALIAS" in sys_cero

    assert sys_dos.count("NOTAS DE EDITOR:") == 1
    assert "8. NOTAS DE EDITOR: Máximo 2 nota(s)" in sys_dos
    assert "PROPUESTA_ENTIDAD" not in sys_dos


def test_03_deduplicador_normalizacion_tildes_guiones_y_gatillos_vacios() -> None:
    lexico_act = {
        "reglas_combinadas": [
            {
                "id_efecto": "vibracion_vacio",
                "clases_aplicar": ["fx-vacio"],
                "contexto_previo_requerido": ["vacío", "abismo"],
                "frases_o_palabras_dialogo": ["tiembla", "resquebrajó"],
            }
        ]
    }
    dup_slug, r_slug = es_propuesta_fx_duplicada_o_rechazada(
        {"id_efecto": "vibración-vacío", "clases_aplicar": ["fx-otro"]},
        lexico_act,
        [],
        [],
    )
    assert dup_slug and r_slug == "activo_id"

    dup_cls, r_cls = es_propuesta_fx_duplicada_o_rechazada(
        {"id_efecto": "nuevo_slug", "clases_aplicar": ["fx-vacio"]},
        lexico_act,
        [],
        [],
    )
    assert dup_cls and r_cls == "activo_clase"

    dup_gat, r_gat = es_propuesta_fx_duplicada_o_rechazada(
        {
            "id_efecto": "eco_abismal",
            "clases_aplicar": ["fx-eco-abismal"],
            "contexto_previo_requerido": ["vacio", "ABISMO"],
            "frases_o_palabras_dialogo": ["tiembla"],
        },
        lexico_act,
        [],
        [],
    )
    assert dup_gat and r_gat == "activo_gatillos"

    dup_empty, r_empty = es_propuesta_fx_duplicada_o_rechazada(
        {"id_efecto": "efecto_sin_gatillos", "clases_aplicar": ["fx-nuevo-123"], "frases_o_palabras_dialogo": []},
        lexico_act,
        [],
        [],
    )
    assert not dup_empty and r_empty == "ok"


def test_04_tombstone_rechazados_aislado_y_limpieza_regla_manual(tmp_path: Path) -> None:
    tmp_bib = tmp_path / "biblioteca_novelas"
    tmp_gdb = tmp_path / "global_db"
    tmp_bib.mkdir(parents=True)
    tmp_gdb.mkdir(parents=True)
    lex_src = Path(__file__).resolve().parent.parent / "global_db" / "lexico_efectos.json"
    (tmp_gdb / "lexico_efectos.json").write_text(lex_src.read_text(encoding="utf-8"), encoding="utf-8")
    propuesta = [{"id_efecto": "trueno_solar", "clases_aplicar": ["fx-trueno-solar"], "frases_o_palabras_dialogo": ["trueno"]}]
    (tmp_gdb / "lexico_efectos_propuestas.json").write_text(json.dumps(propuesta), encoding="utf-8")

    old_eng = app_state.engine
    eng = StudioEngine(base_dir=Path(__file__).resolve().parent.parent, biblioteca_path=tmp_bib, ejecutar_migraciones=False)
    eng.global_db_path = tmp_gdb
    app_state.engine = eng
    try:
        client = TestClient(create_app())
        del_res = client.delete("/api/efectos/propuestas/trueno_solar")
        assert del_res.status_code == 200
        assert (tmp_gdb / "lexico_efectos_rechazados.json").is_file()

        parser = ParserTexto({}, {}, {}, biblioteca_path=tmp_bib)
        parser.parsear_capitulo(
            '⟦PROPUESTA_FX: {"id_efecto": "trueno-solar", "clases_aplicar": ["fx-trueno-solar"], "frases_o_palabras_dialogo": ["trueno"]}⟧\n\nTexto.'
        )
        assert json.loads((tmp_gdb / "lexico_efectos_propuestas.json").read_text(encoding="utf-8")) == []

        post_res = client.post(
            "/api/efectos/regla",
            json={"id_efecto": "trueno_solar", "clases_aplicar": ["fx-trueno-solar"], "frases_o_palabras_dialogo": ["trueno"]},
        )
        assert post_res.status_code == 200
        assert "trueno_solar" not in json.loads((tmp_gdb / "lexico_efectos_rechazados.json").read_text(encoding="utf-8"))
    finally:
        app_state.engine = old_eng


def test_05_onomatopeyas_cursivas_ssot_y_recarga_mtime(tmp_path: Path) -> None:
    lexico = json.loads((Path(__file__).resolve().parent.parent / "global_db" / "lexico_efectos.json").read_text(encoding="utf-8"))
    motor_fx = MotorEfectos(lexico_efectos=lexico, verbos_dialogo={}, banco_vinetas={}, db_sitios_y_sistemas={})
    parser = crear_parser_golden()

    doc = (
        "Elena miró la puerta.\n\n"
        "*¡Campanada!*\n\n"
        "*¡Pum!*\n\n"
        "*¡Bang!*\n\n"
        "*¡Slam!*\n\n"
        "*¡Maldición!*\n\n"
        "*¡No puede ser!*"
    )
    elems = motor_fx.procesar_elementos_capitulo(parser.parsear_capitulo(doc, es_tier_gemini=True))
    por_texto = {e.contenido_raw: e for e in elems}

    for ono in ("¡Campanada!", "¡Pum!", "¡Bang!", "¡Slam!"):
        assert por_texto[ono].tipo == "html_bloque"
        assert por_texto[ono].metadata.get("pensador_id") is None

    for thought_raw in ("<em>¡Maldición!</em>", "<em>¡No puede ser!</em>"):
        assert por_texto[thought_raw].tipo == "parrafo"
        assert por_texto[thought_raw].metadata.get("pensador_id") == "elena"

    lex_tmp = tmp_path / "lexico_custom.json"
    lex_tmp.write_text(json.dumps({"onomatopeyas": {"custom": {"palabras": ["zzz"]}}}), encoding="utf-8")
    assert GestorPensamientosYCajasNLP.es_onomatopeya_o_sonido_puro("<em>¡Zzz!</em>", ruta_lexico=lex_tmp)
    assert not GestorPensamientosYCajasNLP.es_onomatopeya_o_sonido_puro("<em>¡Bzz!</em>", ruta_lexico=lex_tmp)
    lex_tmp.write_text(json.dumps({"onomatopeyas": {"custom": {"palabras": ["zzz", "bzz"]}}}), encoding="utf-8")
    os.utime(lex_tmp, ns=(lex_tmp.stat().st_atime_ns, lex_tmp.stat().st_mtime_ns + 5_000_000))
    assert GestorPensamientosYCajasNLP.es_onomatopeya_o_sonido_puro("<em>¡Bzz!</em>", ruta_lexico=lex_tmp)
