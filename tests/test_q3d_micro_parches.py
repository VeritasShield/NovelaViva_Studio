"""
tests/test_q3d_micro_parches.py - Pruebas herméticas $0 COP de Sprint Q3-D.
Valida parlamentos con comillas latinas «...» + acotación, refuerzo de prompt con raya (—),
paridad de conteo del validador de blueprint y reseteo thread-local en -> es.
"""

import json
from pathlib import Path
from typing import Any

from core.auditoria_hooks import registrar_elementos_en_auditoria
from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION, REGLAS_MARCADORES_TRADUCCION
from core.ia_gemini_prompt import construir_system_instruction_traduccion
from core.parser_dialogo_atribucion import normalizar_linea_dialogo_comillas
from core.repositorio_global import repositorio_global
from core.sanitizador_comillas import convertir_comillas_a_rayas
from core.sanitizador_literario import SanitizadorLiterario
from core.validador_doble_check import ValidadorDobleCheck
from tests.fixtures_golden_cases import crear_engine_golden, crear_parser_golden


def test_01_comillas_latinas_con_acotacion_y_autonomas_vs_narrativa() -> None:
    """«Texto» —asintió [Char], ⟦H:id⟧ «Texto» —verbo y parlamentos «...» largos se parsean como diálogo."""
    # Caso directo en sanitizador de comillas (con y sin raya ante verbo SSOT)
    assert convertir_comillas_a_rayas("«Sí» —asintió Elena.") == "—Sí —asintió Elena."
    assert convertir_comillas_a_rayas("«De acuerdo», agregó Marco.") == "—De acuerdo —agregó Marco."

    # Caso directo en ParserTexto (incluyendo cuando llega sin conversión previa)
    aud = ColectorAuditoriaCapitulo("q3d_comillas", "cap_1")
    parser = crear_parser_golden(audit=aud)
    doc = (
        "⟦H:elena⟧ —¿Es una señal segura? —preguntó Elena.\n\n"
        "«Sí» —asintió Marco.\n\n"
        "⟦H:sora⟧ «Tenemos tiempo suficiente» —agregó Sora.\n\n"
        "«Sé que no es nada sencillo y que debemos revisar todo el archivo antes del alba.»\n\n"
        "El cartel decía «Peligro» en rojo.\n\n"
        "El libro se titulaba «Crónica del Alba»."
    )
    elems = parser.parsear_capitulo(doc, es_tier_gemini=True)
    registrar_elementos_en_auditoria(aud, elems)

    dials = [e for e in elems if e.tipo == "dialogo"]
    parrs = [e for e in elems if e.tipo == "parrafo"]
    assert len(dials) == 4
    assert dials[0].personaje_id == "elena"
    assert dials[1].personaje_id == "marco"
    assert dials[2].personaje_id == "sora"
    assert any("revisar todo el archivo" in d.contenido_raw for d in dials)
    assert any("El cartel decía «Peligro» en rojo." in p.contenido_raw for p in parrs)
    assert any("Crónica del Alba" in p.contenido_raw for p in parrs)
    assert normalizar_linea_dialogo_comillas(
        "«La petición de Elena parecía extraña», sospechaba Marco.",
        "",
        parser._regex_verbos_acotacion,
        parser._regex_verbos_percepcion,
        parser.dialogo_nlp.es_texto_acotacion,
    ) is None


def test_02_prompt_refuerza_raya_sobre_comillas_latinas() -> None:
    """systemInstruction nativa prohíbe envolver parlamentos hablados en «...» y exige raya (—)."""
    sys_txt = construir_system_instruction_traduccion({"traduccion_literaria": "Traduce.\n{glosario}\n{texto}"})
    assert "RAYA ESPAÑOLA OBLIGATORIA" in REGLAS_MARCADORES_TRADUCCION
    assert "PROHIBIDO envolver parlamentos hablados en comillas latinas (`«...»`)" in sys_txt
    assert PROMPT_SCHEMA_VERSION == "2.4"


def test_03_blueprint_conteo_honesto_sin_tope_y_sin_bullets() -> None:
    """Validador alinea conteo excluyendo listas declarativas e incluyendo «Texto» —verbo, preservando != 0."""
    global_dir = Path(__file__).resolve().parent.parent / "global_db"
    repositorio_global.inicializar(global_dir)
    db = {
        "elena": {"nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F"},
        "marco": {"nombre_mostrar": "Marco", "alias": ["Marco"], "genero": "M"},
    }
    raw_en = (
        'Elena looked at the board and said, "Line one."\n\n'
        'Marco replied, "Line two."'
    )
    bp = ValidadorDobleCheck.extraer_blueprint_origen(raw_en, db)
    assert len(bp) == 2

    # Si un texto traducido tiene 2 diálogos reales + 2 ítems de lista declarativa, drift == 0 (no 2 vs 4)
    trad_con_bullets = (
        "Registro:\n\n"
        "—Fecha de registro.\n\n"
        "—Nivel: 3.\n\n"
        "⟦H:elena⟧ —Línea uno.\n\n"
        "—Línea dos."
    )
    aud_ok = ColectorAuditoriaCapitulo("q3d_bp", "cap_ok", "en", "bilingue")
    res_ok = ValidadorDobleCheck.alinear_y_corregir_traduccion(trad_con_bullets, bp, db, texto_crudo=raw_en, audit=aud_ok)
    assert res_ok
    st_ok = next(e for e in aud_ok.construir_registro().etapas if e.nombre == "validador_doble_check")
    assert st_ok.delta_stats["lineas_dialogo_es"] == 2
    assert st_ok.delta_stats["omitido_por_desfase"] is False

    # Desfase real 2 EN vs 4 ES (similar al patrón Novel B / cap 1) mantiene conteo honesto 4 y omitido_por_desfase=True
    trad_4 = "—Uno.\n\n—Dos.\n\n—Tres.\n\n—Cuatro."
    aud_desf = ColectorAuditoriaCapitulo("q3d_bp", "cap_desf", "en", "bilingue")
    _ = ValidadorDobleCheck.alinear_y_corregir_traduccion(trad_4, bp, db, texto_crudo=raw_en, audit=aud_desf)
    st_desf = next(e for e in aud_desf.construir_registro().etapas if e.nombre == "validador_doble_check")
    assert st_desf.delta_stats["citas_blueprint_en"] == 2
    assert st_desf.delta_stats["lineas_dialogo_es"] == 4
    assert st_desf.delta_stats["omitido_por_desfase"] is True


def test_04_reuso_engine_en_a_es_limpia_reporte_traduccion_y_cache_stale(tmp_path: Path) -> None:
    """Reusar un mismo StudioEngine en en -> es no filtra reporte ni flags de caché EN al capítulo español."""
    engine, slug = crear_engine_golden(tmp_path, gemini=True, api_key="")
    raw_en = '# Chapter 1: Rain\n\nElena looked at the door before the storm and said, "Close it now."'
    (engine.biblioteca_path / slug / "capitulos_crudos" / "cap_en.txt").write_text(raw_en, encoding="utf-8")

    seg = SanitizadorLiterario.segmentar_bloques_narrativos(SanitizadorLiterario.limpiar_ruido_scraper(raw_en))
    h_en = engine.gestor_ia.calcular_hash_traduccion(seg)
    cache_dir = engine.biblioteca_path / slug / ".cache_traduccion"
    cache_dir.mkdir(parents=True, exist_ok=True)
    # Caché legada sin prompt_schema_version => cache_schema_stale=True
    (cache_dir / f"{h_en}_gemini.json").write_text(
        json.dumps({"tier": "gemini", "hash": h_en, "texto_traducido": "# Capítulo 1: Lluvia\n\n—Ciérrala ahora."}),
        encoding="utf-8",
    )

    res_en = engine.compilar_capitulo(slug, "cap_en", generar_auditoria=True)
    assert res_en.reporte_traduccion["proveedor_usado"] == "gemini_cache"
    assert res_en.reporte_traduccion["cache_schema_stale"] is True

    # Compilación inmediata en español nativo usando exactamente la misma instancia de StudioEngine
    raw_es = "# Capítulo 2: Calma\n\n—Todo está en orden —dijo Marco."
    res_es = engine.compilar_capitulo(slug, "cap_es", texto_crudo=raw_es, generar_auditoria=True)
    assert res_es.diagnostico_motor["origen_traduccion"] == "nativo_espanol"
    assert res_es.reporte_traduccion["proveedor_usado"] == "nativo_espanol"
    assert res_es.reporte_traduccion["cache_hit"] is False
    assert res_es.reporte_traduccion["cache_schema_stale"] is False
    assert engine.gestor_ia.ultimo_cache_schema_version is None
    assert engine.gestor_ia.ultimo_cache_schema_stale is False
