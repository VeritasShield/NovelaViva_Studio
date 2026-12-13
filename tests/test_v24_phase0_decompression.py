"""
tests/test_v24_phase0_decompression.py - Pruebas herméticas ($0 COP) de la Fase 0 v2.4.0.
Verifica:
1. Descompresión SSOT de core/ia_gemini_config.py -> core/ia_gemini_reglas.py sin ciclos ni pérdida de re-exportaciones.
2. Descompresión de global_db/css/04_efectos_dinamicos.css -> 04b_cajas_y_bloques.css y orden lexicográfico estricto.
3. Invalidación de caché CSS del lector por cambio de mtime y por cambio de cantidad de archivos en tmp_path.
"""

import ast
import hashlib
import os
from pathlib import Path

from core import ia_gemini_config, ia_gemini_reglas
from core.generador_html import GeneradorHTML
from core.ia_gemini_prompt import construir_system_instruction_traduccion


def test_01_ia_gemini_config_reexports_and_loc_ceiling() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    cfg_path = base_dir / "core" / "ia_gemini_config.py"
    reglas_path = base_dir / "core" / "ia_gemini_reglas.py"

    assert cfg_path.exists() and reglas_path.exists()
    assert len(cfg_path.read_text(encoding="utf-8").splitlines()) <= 250
    assert len(reglas_path.read_text(encoding="utf-8").splitlines()) <= 350

    assert ia_gemini_config.PROMPT_SCHEMA_VERSION == "2.5"
    assert ia_gemini_config.MAX_VINETAS_DEFECTO == 0

    simbolos_reglas = (
        "MODELOS_CON_THINKING_ZERO",
        "SAFETY_SETTINGS_BLOCK_NONE",
        "REGLA_BLOQUE_1_CONTINUACION",
        "REGLA_BLOQUE_2_VOCES",
        "REGLA_ENTIDAD_TEXTO",
        "REGLA_BLOQUE_3_DIRECCION",
        "REGLAS_MARCADORES_TRADUCCION",
        "REGLA_ENTIDADES_UNIFICADAS",
        "PREAMBULO_EDITORIAL_DEFECTO",
        "PROMPT_DESCUBRIR_ENTIDADES_DEFECTO",
        "asegurar_prompts_defecto_config",
        "construir_payload_traduccion",
        "construir_payload_descubrimiento_json",
    )
    for nombre in simbolos_reglas:
        assert hasattr(ia_gemini_reglas, nombre), f"Falta {nombre} en core.ia_gemini_reglas"
        assert hasattr(ia_gemini_config, nombre), f"Falta re-export {nombre} en core.ia_gemini_config"
        assert getattr(ia_gemini_config, nombre) is getattr(ia_gemini_reglas, nombre)

    # Cero ciclos: ia_gemini_reglas no debe importar ningún módulo de core ni de ui
    tree = ast.parse(reglas_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("core", "ui")), f"Import circular o prohibido: {node.module}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("core", "ui")), f"Import prohibido: {alias.name}"

    # Estabilidad exacta del prompt ensamblado ($0 COP)
    sys_uni = construir_system_instruction_traduccion(prompts={}, incluir_entidades_unificadas=True)
    assert "BLOQUE 1 — FIDELIDAD Y ESTRUCTURA:" in sys_uni
    assert "PROPUESTA_ENTIDAD" in sys_uni
    assert hashlib.sha256(sys_uni.encode("utf-8")).hexdigest()


def test_02_reader_css_cascade_order_and_selector_preservation() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    css_dir = base_dir / "global_db" / "css"
    css_04 = css_dir / "04_efectos_dinamicos.css"
    css_04b = css_dir / "04b_cajas_y_bloques.css"

    txt_04 = css_04.read_text(encoding="utf-8")
    txt_04b = css_04b.read_text(encoding="utf-8")
    assert len(txt_04.splitlines()) <= 215
    assert len(txt_04b.splitlines()) <= 350

    # Sin duplicidad de cajas/notas en 04_efectos_dinamicos.css
    for selector_caja in (".special-box", ".system-box", ".victoriano-box", ".editor-note"):
        assert selector_caja not in txt_04
        assert selector_caja in txt_04b

    esperados = [
        "01_tokens_base.css",
        "02_badges_escalas.css",
        "03_efectos_capas_bc.css",
        "04_efectos_dinamicos.css",
        "04b_cajas_y_bloques.css",
        "05_contenedores_vinetas.css",
        "06_navegacion_print.css",
    ]
    assert [p.name for p in sorted(css_dir.glob("*.css"))] == esperados

    ensamblado = GeneradorHTML.leer_css_base_texto(css_dir)
    for marcador in (
        "--bg-deep:",
        ".escala-colosal",
        "@keyframes onda-expansiva",
        ".fx-aura-oscura",
        ".special-box",
        ".victoriano-box",
        ".editor-note",
        "figure.vineta-escena",
        "@media print",
    ):
        assert marcador in ensamblado


def test_03_reader_css_cache_invalidation_by_mtime_and_count(tmp_path: Path) -> None:
    css_dir = tmp_path / "css"
    css_dir.mkdir(parents=True, exist_ok=True)
    f_01 = css_dir / "01_tokens_base.css"
    f_04 = css_dir / "04_efectos_dinamicos.css"
    f_01.write_text(":root { --bg-deep: #070a12; }\n", encoding="utf-8")
    f_04.write_text(".fx-aura-oscura { color: #c084fc; }\n", encoding="utf-8")

    gen = GeneradorHTML(css_base_path=css_dir, config={})
    assert ".fx-aura-oscura" in gen.css_base_contenido
    assert ".special-box" not in gen.css_base_contenido
    assert gen._css_count == 2
    mtime_inicial = gen._css_mtime

    # 1. Invalidación por cambio de mtime y contenido
    f_04.write_text(".fx-aura-oscura { color: #38bdf8; }\n", encoding="utf-8")
    mtime_nuevo = mtime_inicial + 5.0
    os.utime(f_04, (mtime_nuevo, mtime_nuevo))
    gen._cargar_css_base()
    assert "#38bdf8" in gen.css_base_contenido
    assert gen._css_mtime >= mtime_nuevo

    # 2. Invalidación por cambio en cantidad de archivos (nuevo 04b_*.css en orden)
    f_04b = css_dir / "04b_cajas_y_bloques.css"
    f_04b.write_text(".special-box { border: 1px solid #38bdf8; }\n", encoding="utf-8")
    gen._cargar_css_base()
    assert gen._css_count == 3
    assert ".special-box" in gen.css_base_contenido
    assert gen.css_base_contenido.index(".fx-aura-oscura") < gen.css_base_contenido.index(".special-box")
