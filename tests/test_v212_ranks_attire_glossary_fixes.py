"""
tests/test_v212_ranks_attire_glossary_fixes.py - Hermetic $0 COP regression suite (Zero-State {}):
1. BUG R1: in-place `tier-N` enrichment of bare `.fx-rango-poder` inside `fx-dinamico` + CSS contrast reset.
2. BUG R2: `.special-box` / `.system-box` / `.victoriano-box` rank highlighting with safe markup boundaries.
3. `MAX_RANGOS_POR_PARRAFO == 4` unique `rango_id`s per paragraph (dedup repeated mentions, cap 5th).
4. Dedicated `| atuendo=` field in `[GLOSARIO ESTRUCTURADO]` surviving `> 100`-char `apariencia_visual`.
5. Rule 11 directives (atuendo backfill, incremental rank enrichment, 5-band main-realm mapping) & schema 2.6.
6. Safe rank merging (no downgrade, code-name enrichment) & 1–2 char ambiguous key rejection.
"""

from pathlib import Path
from typing import Any, Dict

from core.ia_entidades_visual import (
    MAX_CHARS_GLOSARIO_ATUENDO_PERSONAJE,
    MAX_CHARS_GLOSARIO_VISUAL_PERSONAJE,
    resumir_atuendo_para_glosario,
    resumir_visual_para_glosario,
)
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_prompt import formatear_micro_glosario_estructurado
from core.ia_gemini_reglas import REGLA_ENTIDAD_TEXTO
from core.ia_terminologia_glosario import (
    es_clave_rango_valida,
    fusionar_entrada_sistema,
    normalizar_rango,
    procesar_delta_rango_o_termino,
)
from core.ia_terminos_y_cache import GestorTerminosYCache
from core.motor_rangos_tier import MAX_RANGOS_POR_PARRAFO, aplicar_rangos_tier_capitulo
from core.parser_modelos import ElementoTexto

ROOT = Path(__file__).resolve().parent.parent


def test_01_bug_r1_inplace_tier_enrichment_inside_fx_dinamico_and_css_contrast() -> None:
    db_s = {
        "rangos": {
            "rango_s": {"nombre_mostrar": "Rango S", "tier": 5, "claves": ["Rango S", "zona de rango S"]},
            "rango_p": {"nombre_mostrar": "Pandemonio", "tier": 3, "claves": ["Pandemonio", "rango Pandemonio"]},
        }
    }
    elems = [
        ElementoTexto(
            tipo="dialogo",
            contenido_raw="zona de rango S",
            contenido_html=(
                '<p class="linea-dialogo"><span class="fx-dinamico escala-colosal fx-revelacion">'
                '<span class="fx-oscuridad">zona de <span class="fx-rango-poder">rango S</span></span></span></p>'
            ),
        ),
        ElementoTexto(
            tipo="parrafo",
            contenido_raw="rango Pandemonio",
            contenido_html=(
                '<p><span class="fx-dinamico fx-luz"><span class="fx-rango-poder">rango Pandemonio</span></span> '
                '<span class="fx-dinamico fx-fuego">Rango S</span> '
                '<span class="c-tag c-a">[ 🛡️ rango S ]</span> '
                '<span class="thought-badge c-a">[ 💭 rango Pandemonio ]</span></p>'
            ),
        ),
        ElementoTexto(
            tipo="html_bloque",
            contenido_raw="fx bloque",
            contenido_html='<div class="fx-bloque"><span class="fx-materia"><span class="fx-rango-poder">rango S</span></span></div>',
        ),
    ]
    out = aplicar_rangos_tier_capitulo(elems, db_s)
    assert '<span class="fx-rango-poder tier-5">rango S</span>' in out[0].contenido_html
    assert out[0].contenido_html.count("fx-rango-poder") == 1
    assert '<span class="fx-rango-poder tier-3">rango Pandemonio</span>' in out[1].contenido_html
    assert '<span class="fx-dinamico fx-fuego">Rango S</span>' in out[1].contenido_html
    assert '<span class="c-tag c-a">[ 🛡️ rango S ]</span>' in out[1].contenido_html
    assert '<span class="thought-badge c-a">[ 💭 rango Pandemonio ]</span>' in out[1].contenido_html
    assert "tier-" not in out[2].contenido_html

    css_02 = (ROOT / "global_db" / "css" / "02_badges_escalas.css").read_text(encoding="utf-8")
    assert ".fx-dinamico .fx-rango-poder.tier-5" in css_02
    assert "-webkit-text-fill-color: currentColor;" in css_02
    bloque = css_02[css_02.index(".fx-rango-poder.tier-1"):]
    assert "!important" not in bloque


def test_02_bug_r2_special_box_rank_highlighting_and_attribute_heading_safety() -> None:
    db_s = {
        "rangos": {
            "rango_s": {"nombre_mostrar": "Rango S", "tier": 5, "claves": ["Rango S", "zona de rango S"]},
            "rango_d": {"nombre_mostrar": "Destructivo", "tier": 4, "claves": ["Destructivo"]},
        }
    }
    elems = [
        ElementoTexto(
            tipo="html_bloque",
            contenido_raw="box",
            contenido_html=(
                '<div class="special-box special-box--expediente" data-tema="expediente">'
                '<h3 class="box-title">Expediente de Rango S</h3>'
                '<p>Zona de rango S 0113: sector norte clasificado Destructivo.</p>'
                '<svg viewBox="0 0 10 10"><title>Rango S</title></svg>'
                '</div>'
            ),
        ),
        ElementoTexto(
            tipo="html_bloque",
            contenido_raw="system",
            contenido_html='<div class="system-box"><p>Alerta de rango S detectada.</p></div>',
        ),
        ElementoTexto(
            tipo="html_bloque",
            contenido_raw="victoriano",
            contenido_html='<div class="victoriano-box"><p>Archivo de rango S sellado.</p></div>',
        ),
        ElementoTexto(
            tipo="html_bloque",
            contenido_raw="note",
            contenido_html='<div class="editor-note"><p>Nota sobre rango S.</p></div>',
        ),
    ]
    out = aplicar_rangos_tier_capitulo(elems, db_s)
    assert 'data-tema="expediente"' in out[0].contenido_html
    assert '<h3 class="box-title">Expediente de Rango S</h3>' in out[0].contenido_html
    assert '<svg viewBox="0 0 10 10"><title>Rango S</title></svg>' in out[0].contenido_html
    assert '<span class="fx-rango-poder tier-5">Zona de rango S</span>' in out[0].contenido_html
    assert '<span class="fx-rango-poder tier-4">Destructivo</span>' in out[0].contenido_html
    assert '<span class="fx-rango-poder tier-5">rango S</span>' in out[1].contenido_html
    assert '<span class="fx-rango-poder tier-5">rango S</span>' in out[2].contenido_html
    assert "tier-" not in out[3].contenido_html


def test_03_cap_4_unique_ranks_per_paragraph_and_dedup() -> None:
    assert MAX_RANGOS_POR_PARRAFO == 4
    db_s = {
        "rangos": {
            "r1": {"nombre_mostrar": "Iniciado", "tier": 1, "claves": ["Iniciado"]},
            "r2": {"nombre_mostrar": "Anormal", "tier": 2, "claves": ["Anormal"]},
            "r3": {"nombre_mostrar": "Tormenta", "tier": 3, "claves": ["Tormenta"]},
            "r4": {"nombre_mostrar": "Cataclismo", "tier": 4, "claves": ["Cataclismo"]},
            "r5": {"nombre_mostrar": "Supremo", "tier": 5, "claves": ["Supremo"]},
        }
    }
    p4 = ElementoTexto(
        tipo="parrafo",
        contenido_raw="4 ranks",
        contenido_html="<p>Escala: Iniciado, Anormal, Anormal, Tormenta, Cataclismo y Supremo.</p>",
    )
    out = aplicar_rangos_tier_capitulo([p4], db_s)[0].contenido_html
    assert out.count("fx-rango-poder tier-") == 4
    assert out.count("tier-2") == 1  # deduplicado por rango_id


def test_04_dedicated_atuendo_field_survives_long_apariencia_visual() -> None:
    assert MAX_CHARS_GLOSARIO_VISUAL_PERSONAJE == 80
    assert MAX_CHARS_GLOSARIO_ATUENDO_PERSONAJE == 70
    db_p: Dict[str, Any] = {
        "viajero_uno": {
            "nombre_mostrar": "Dario Vance",
            "alias": ["Dario"],
            "genero": "M",
            "personalidad": "Explorador metódico",
            "apariencia_visual": (
                "Hombre alto de complexión marcada con cabello castaño ondulado, ojos gris tormenta, "
                "cicatriz fina junto al pómulo derecho y manos curtidas por el frío."
            ),
            "atuendo_habitual": "Abrigo largo azul medianoche con solapas oscuras y botas altas de cuero",
        },
        "sin_ropa": {
            "nombre_mostrar": "Nora Reyes",
            "alias": ["Nora"],
            "genero": "F",
            "personalidad": "Cartógrafa",
            "apariencia_visual": "Mujer joven de cabello oscuro trenzado.",
        },
    }
    vis = resumir_visual_para_glosario(db_p["viajero_uno"], "personaje", "capitulo_5")
    atu = resumir_atuendo_para_glosario(db_p["viajero_uno"])
    assert len(vis) <= 80 and "Abrigo" not in vis
    assert len(atu) <= 70 and "Abrigo largo azul medianoche" in atu

    glos, _ = formatear_micro_glosario_estructurado("Dario Vance y Nora Reyes entraron al puerto.", db_p, {})
    linea_dario = next(ln for ln in glos.splitlines() if "id=viajero_uno" in ln)
    linea_nora = next(ln for ln in glos.splitlines() if "id=sin_ropa" in ln)
    assert "| visual=" in linea_dario and "| atuendo=Abrigo largo azul medianoche" in linea_dario
    assert "| atuendo=" not in linea_nora


def test_05_rule_11_directives_and_schema_2_6_cache_invariance() -> None:
    assert PROMPT_SCHEMA_VERSION == "2.6"
    regla_low = REGLA_ENTIDAD_TEXTO.lower()
    assert "atuendo=" in regla_low and "backfill" in regla_low
    assert "enriquecerlo sin duplicarlo" in regla_low
    assert "más de 5 niveles o subniveles" in regla_low
    assert "solo el reino o rango principal" in regla_low
    assert "evitando inflación temprana" in regla_low

    h1 = GestorTerminosYCache.calcular_hash_capitulo("Capítulo 1\n\nTexto estable.")
    h2 = GestorTerminosYCache.calcular_hash_capitulo("Capítulo 1\n\nTexto estable.")
    assert h1 == h2


def test_06_safe_rank_merge_enrichment_and_1_2_char_key_guard() -> None:
    for invalido in ("A", "P", "D", "S", "SS", "S.", "  a "):
        assert es_clave_rango_valida(invalido) is False
    for valido in ("rango A", "rango S", "rango SSS", "S-Rank", "Alma Naciente"):
        assert es_clave_rango_valida(valido) is True

    norm = normalizar_rango({"nombre_mostrar": "Rango S", "tier": 5, "claves": ["S", "SS", "rango S", "S-Rank"]}, "rango_s")
    assert norm is not None
    assert "S" not in norm["claves"] and "SS" not in norm["claves"]
    assert any(c.lower() == "rango s" for c in norm["claves"]) and "S-Rank" in norm["claves"]
    assert normalizar_rango({"nombre_mostrar": "SS", "tier": 5, "claves": ["S"]}, "rango_ss") is None

    # Enriquecimiento seguro: código -> nombre descriptivo preserva código en claves
    merged_up, cambio_up = fusionar_entrada_sistema(
        norm, {"nombre_mostrar": "Supremo", "tier": 5, "claves": ["Supremo", "rango Supremo", "S"]}, "rangos",
    )
    assert cambio_up is True
    assert merged_up["nombre_mostrar"] == "Supremo"
    assert "Rango S" in merged_up["claves"] and "rango Supremo" in merged_up["claves"]
    assert "S" not in merged_up["claves"]

    # Nunca degradar nombre descriptivo a código más corto
    merged_down, _ = fusionar_entrada_sistema(
        merged_up, {"nombre_mostrar": "Rango S", "tier": 5, "claves": ["Rango S", "S-Class"]}, "rangos",
    )
    assert merged_down["nombre_mostrar"] == "Supremo"
    assert "S-Class" in merged_down["claves"]

    # Integración procesar_delta_rango_o_termino
    db_s: Dict[str, Any] = {"sitios": {}, "cajas_especiales": {}, "rangos": {"rango_s": norm}}
    stats = {"auto_registradas": 0, "alias_fusionados": 0, "descartadas": 0}
    procesar_delta_rango_o_termino(
        {"nombre_mostrar": "Supremo", "tier": 5, "claves": ["rango Supremo", "Supreme"]},
        "rango", "rango_s", db_s, None, None, stats, set(), set(),
    )
    assert stats["alias_fusionados"] == 1
    assert db_s["rangos"]["rango_s"]["nombre_mostrar"] == "Supremo"
    assert "Supreme" in db_s["rangos"]["rango_s"]["claves"]
