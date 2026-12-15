"""
core/parser_fx_tokens.py - Lista blanca SSOT y formato seguro de marcadores ⟦FX:...⟧ (<= 350 LOC).
Separa Capa A/B (escala y físicas de movimiento) de Capa C (materia y estilos atómicos) para preservar animaciones.
"""

import re
from typing import AbstractSet, Any, Dict, Iterable, Optional, Tuple

from core.fx_catalogo_data import ESTILOS_DINAMICOS_ATOMICOS
from core.repositorio_global import RepositorioGlobalError, repositorio_global
from core.sanitizador_html_css import escapar_html, validar_identificador_css

MAX_PROPUESTAS_FX_CAPITULO: int = 4
MAX_PALABRAS_FX_BLOQUE_INLINE: int = 5
MAX_CHARS_FX_BLOQUE_INLINE: int = 33
_CLASES_FX_RESERVADAS = frozenset({"fx-dinamico", "fx-bloque", "fx-materia", "fx-flujo"})
_RE_HTML_TAG = re.compile(r'<[^>]+>')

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


def _obtener_clases_fx_custom_activas() -> frozenset[str]:
    """Obtiene clases CSS fx-* validadas desde las reglas activas en RepositorioGlobal."""
    try:
        lexico = repositorio_global.get_lexico_efectos()
    except RepositorioGlobalError:
        return frozenset()

    reglas = lexico.get("reglas_combinadas") if isinstance(lexico, dict) else None
    if not isinstance(reglas, list):
        return frozenset()

    clases: set[str] = set()
    for regla in reglas:
        if not isinstance(regla, dict):
            continue
        raw_clases = regla.get("clases_aplicar") or ()
        lista = raw_clases if isinstance(raw_clases, (list, tuple, set)) else [raw_clases]
        for raw_cls in lista:
            cls_val = validar_identificador_css(str(raw_cls or ""), "")
            if (
                cls_val
                and cls_val.startswith("fx-")
                and cls_val != "fx-dinamico"
                and cls_val not in _ESCALAS_FX_PERMITIDAS
                and cls_val not in _CAPA_B_FX_PERMITIDAS
            ):
                clases.add(cls_val)
    return frozenset(clases)


def _clasificar_token_fx(
    raw_tok: str,
    capa_c_permitidas: Optional[frozenset[str]] = None,
) -> Tuple[Optional[str], Optional[str]]:
    permitidas_c = capa_c_permitidas if capa_c_permitidas is not None else (
        _CAPA_C_FX_PERMITIDAS | _obtener_clases_fx_custom_activas()
    )
    tok = validar_identificador_css(raw_tok, "dinamico")
    if tok in _ESCALAS_FX_PERMITIDAS:
        return "AB", tok
    if not raw_tok.lower().startswith(("fx-", "escala-")):
        pref = f"fx-{tok}"
        if pref in _CAPA_B_FX_PERMITIDAS:
            return "AB", pref
        if pref in permitidas_c:
            return "C", pref
    if tok in _CAPA_B_FX_PERMITIDAS:
        return "AB", tok
    if tok in permitidas_c:
        return "C", tok
    return None, None


def extraer_clases_fx_propuestas_capitulo(
    propuestas: Iterable[Dict[str, Any]],
    max_propuestas: int = MAX_PROPUESTAS_FX_CAPITULO,
) -> frozenset[str]:
    """Valida y acota clases fx-* declaradas via PROPUESTA_FX dentro del capítulo actual."""
    clases: set[str] = set()
    aceptadas = 0
    limite = max(0, int(max_propuestas))
    for prop in propuestas or ():
        if aceptadas >= limite:
            break
        if not isinstance(prop, dict):
            continue
        raw_clases = prop.get("clases_aplicar")
        if raw_clases:
            lista = raw_clases if isinstance(raw_clases, (list, tuple, set)) else [raw_clases]
        else:
            id_ef = str(prop.get("id_efecto") or "").strip().replace("_", "-")
            lista = [f"fx-{id_ef}"] if id_ef else []
        agregada_en_prop = False
        for raw_cls in lista:
            cls_val = validar_identificador_css(str(raw_cls or ""), "")
            if (
                cls_val
                and cls_val.startswith("fx-")
                and cls_val not in _CLASES_FX_RESERVADAS
                and cls_val not in _ESCALAS_FX_PERMITIDAS
                and cls_val not in _CAPA_B_FX_PERMITIDAS
            ):
                clases.add(cls_val)
                agregada_en_prop = True
        if agregada_en_prop:
            aceptadas += 1
    return frozenset(clases)


def clasificar_capas_fx(
    style_str: str,
    extra_capa_c: Optional[AbstractSet[str]] = None,
) -> Tuple[Tuple[str, ...], Tuple[str, ...]] | Any:
    """Resuelve tokens combinables ⟦FX:...⟧ por lista blanca SSOT separando Capa A/B y Capa C."""
    raw_tokens = [t for t in re.split(r'[+\s]+', str(style_str or "").strip()) if t]
    capa_c_permitidas = _CAPA_C_FX_PERMITIDAS | _obtener_clases_fx_custom_activas()
    if extra_capa_c:
        capa_c_permitidas = capa_c_permitidas | frozenset(extra_capa_c)
    capa_ab = []
    capa_c = []
    for raw_tok in raw_tokens:
        capa, cls_val = _clasificar_token_fx(raw_tok, capa_c_permitidas=capa_c_permitidas)
        if capa == "AB" and cls_val and cls_val not in capa_ab:
            capa_ab.append(cls_val)
        elif capa == "C" and cls_val and cls_val not in capa_c:
            capa_c.append(cls_val)
    return capa_ab, capa_c


def _es_fx_flujo_multipalabra(texto: str) -> bool:
    """Retorna True si el texto plano (sin tags HTML) corresponde a prosa multilínea (>33 chars o >=5 palabras con >28 chars)."""
    texto_plano = re.sub(r'\s+', ' ', _RE_HTML_TAG.sub('', str(texto or ""))).strip()
    if not texto_plano:
        return False
    palabras = [w for w in texto_plano.split() if w]
    return len(texto_plano) > MAX_CHARS_FX_BLOQUE_INLINE or (len(palabras) >= MAX_PALABRAS_FX_BLOQUE_INLINE and len(texto_plano) > 28)


def formatear_fx_dinamico_match(
    m: re.Match,
    extra_capa_c: Optional[AbstractSet[str]] = None,
) -> str:
    """Valida tokens combinables ⟦FX:...⟧ por lista blanca y separa capas A/B y C en nodos anidados."""
    capa_ab, capa_c = clasificar_capas_fx(m.group("style"), extra_capa_c=extra_capa_c)
    raw_text = m.group("text")
    es_flujo = _es_fx_flujo_multipalabra(raw_text)
    texto_seguro = escapar_html(raw_text)
    if not capa_ab and not capa_c:
        return texto_seguro
    flujo_suf = " fx-flujo" if es_flujo else ""
    if capa_ab and capa_c:
        return (
            f'<span class="fx-dinamico {" ".join(capa_ab)}{flujo_suf}">'
            f'<span class="{" ".join(capa_c)}">{texto_seguro}</span></span>'
        )
    clases = " ".join(capa_ab or capa_c)
    return f'<span class="fx-dinamico {clases}{flujo_suf}">{texto_seguro}</span>'


_formatear_fx_dinamico_match = formatear_fx_dinamico_match
