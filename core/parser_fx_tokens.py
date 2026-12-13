"""
core/parser_fx_tokens.py - Lista blanca SSOT y formato seguro de marcadores ⟦FX:...⟧ (<= 350 LOC).
Separa Capa A/B (escala y físicas de movimiento) de Capa C (materia y estilos atómicos) para preservar animaciones.
"""

import re
from typing import Any, Optional, Tuple

from core.fx_catalogo_data import ESTILOS_DINAMICOS_ATOMICOS
from core.sanitizador_html_css import escapar_html, validar_identificador_css

_ESCALAS_FX_PERMITIDAS = frozenset({
    "escala-susurro", "escala-fuerte", "escala-grito",
    "escala-solemne", "escala-rugido", "escala-colosal",
})
_CAPA_B_FX_PERMITIDAS = frozenset({
    "fx-grito", "fx-terror", "fx-impacto",
    "fx-revelacion", "fx-locura", "fx-susurro",
})
_CAPA_C_FX_PERMITIDAS = frozenset({
    "fx-sangre", "fx-corte", "fx-fuego",
    "fx-hielo", "fx-veneno", "fx-luz", "fx-oscuridad",
}) | frozenset(
    item["clase"] for item in ESTILOS_DINAMICOS_ATOMICOS
    if isinstance(item, dict) and isinstance(item.get("clase"), str)
)


def _clasificar_token_fx(raw_tok: str) -> Tuple[Optional[str], Optional[str]]:
    tok = validar_identificador_css(raw_tok, "dinamico")
    if tok in _ESCALAS_FX_PERMITIDAS:
        return "AB", tok
    if not raw_tok.lower().startswith(("fx-", "escala-")):
        pref = f"fx-{tok}"
        if pref in _CAPA_B_FX_PERMITIDAS:
            return "AB", pref
        if pref in _CAPA_C_FX_PERMITIDAS:
            return "C", pref
    if tok in _CAPA_B_FX_PERMITIDAS:
        return "AB", tok
    if tok in _CAPA_C_FX_PERMITIDAS:
        return "C", tok
    return None, None


def clasificar_capas_fx(style_str: str) -> Tuple[Tuple[str, ...], Tuple[str, ...]] | Any:
    """Resuelve tokens combinables ⟦FX:...⟧ por lista blanca SSOT separando Capa A/B y Capa C."""
    raw_tokens = [t for t in re.split(r'[+\s]+', str(style_str or "").strip()) if t]
    capa_ab = []
    capa_c = []
    for raw_tok in raw_tokens:
        capa, cls_val = _clasificar_token_fx(raw_tok)
        if capa == "AB" and cls_val and cls_val not in capa_ab:
            capa_ab.append(cls_val)
        elif capa == "C" and cls_val and cls_val not in capa_c:
            capa_c.append(cls_val)
    return capa_ab, capa_c


def formatear_fx_dinamico_match(m: re.Match) -> str:
    """Valida tokens combinables ⟦FX:...⟧ por lista blanca y separa capas A/B y C en nodos anidados."""
    capa_ab, capa_c = clasificar_capas_fx(m.group("style"))
    texto_seguro = escapar_html(m.group("text"))
    if not capa_ab and not capa_c:
        return texto_seguro
    if capa_ab and capa_c:
        return (
            f'<span class="fx-dinamico {" ".join(capa_ab)}">'
            f'<span class="{" ".join(capa_c)}">{texto_seguro}</span></span>'
        )
    clases = " ".join(capa_ab or capa_c)
    return f'<span class="fx-dinamico {clases}">{texto_seguro}</span>'


_formatear_fx_dinamico_match = formatear_fx_dinamico_match
