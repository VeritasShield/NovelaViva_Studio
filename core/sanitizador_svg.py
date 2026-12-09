"""Sanitizador estricto por lista blanca XML para viñetas SVG contextuales (NovelaViva v2.3)."""

from __future__ import annotations

import hashlib
import logging
import math
import re
import xml.etree.ElementTree as ET
from typing import Dict, Optional, Set, Tuple

from core.parser_modelos import PATRON_VINETA_SVG

logger = logging.getLogger("NovelaViva.SanitizadorSVG")

MAX_SVG_BYTES: int = 16 * 1024
MAX_SVG_NODOS: int = 120
SVG_NS: str = "http://www.w3.org/2000/svg"

_PREPARSE_BLOQUEADO_RE = re.compile(
    r'<!\s*(?:doctype|entity)|<\?\s*xml-stylesheet|<!\[cdata\[',
    re.IGNORECASE,
)
_VALOR_PELIGROSO_RE = re.compile(
    r'javascript:|vbscript:|data:|https?:|expression\s*\(|@import|[<>]',
    re.IGNORECASE,
)
_URL_INTERNO_RE = re.compile(r'^url\(\s*#([a-zA-Z_][a-zA-Z0-9_-]*)\s*\)$', re.IGNORECASE)
_ID_SEGURA_RE = re.compile(r'^[a-zA-Z_][a-zA-Z0-9_-]*$')
_TRANSFORM_TOKEN_RE = re.compile(
    r'(?:translate|scale|rotate|skewX|skewY|matrix)\(\s*[-+0-9eE.,\s]+\)',
    re.IGNORECASE,
)

_TAGS_CANONICOS: Dict[str, str] = {
    "svg": "svg",
    "defs": "defs",
    "g": "g",
    "path": "path",
    "circle": "circle",
    "ellipse": "ellipse",
    "rect": "rect",
    "line": "line",
    "polyline": "polyline",
    "polygon": "polygon",
    "lineargradient": "linearGradient",
    "radialgradient": "radialGradient",
    "stop": "stop",
}
_TAGS_VISUALES: Set[str] = {"path", "circle", "ellipse", "rect", "line", "polyline", "polygon"}

_ATRIBUTOS_PERMITIDOS: Set[str] = {
    "viewBox", "preserveAspectRatio", "id",
    "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
    "stroke-dasharray", "stroke-dashoffset", "stroke-opacity", "fill-opacity",
    "fill-rule", "clip-rule", "opacity", "transform",
    "d", "cx", "cy", "r", "rx", "ry", "x", "y", "x1", "y1", "x2", "y2",
    "width", "height", "points",
    "offset", "stop-color", "stop-opacity", "gradientUnits", "gradientTransform",
    "spreadMethod", "fx", "fy",
}
_ATRIBUTOS_LOWER_MAP: Dict[str, str] = {k.lower(): k for k in _ATRIBUTOS_PERMITIDOS}


def _nombre_local_tag(tag: object) -> str:
    if not isinstance(tag, str):
        return ""
    if "}" in tag:
        return tag.rsplit("}", 1)[-1].lower()
    return tag.lower()


def _validar_viewbox(raw_vb: Optional[str]) -> Optional[str]:
    if not raw_vb or not isinstance(raw_vb, str):
        return None
    partes = [p for p in re.split(r'[\s,]+', raw_vb.strip()) if p]
    if len(partes) != 4:
        return None
    nums = []
    for p in partes:
        try:
            val = float(p)
        except ValueError:
            return None
        if not math.isfinite(val):
            return None
        nums.append(val)
    if nums[2] <= 0 or nums[3] <= 0:
        return None
    return " ".join(f"{n:g}" for n in nums)


def _transform_es_seguro(valor: str) -> bool:
    limpio = re.sub(r'[\s,]+', '', _TRANSFORM_TOKEN_RE.sub('', valor))
    return limpio == ""


def _sanitizar_valor_attr(
    nombre_canon: str,
    valor: str,
    mapa_ids: Dict[str, str],
) -> Optional[str]:
    val = valor.strip()
    if not val or _VALOR_PELIGROSO_RE.search(val):
        return None
    if nombre_canon == "id":
        return mapa_ids.get(val)
    if nombre_canon in ("transform", "gradientTransform"):
        return val if _transform_es_seguro(val) else None
    if "url(" in val.lower():
        m = _URL_INTERNO_RE.match(val)
        if not m:
            return None
        nuevo_id = mapa_ids.get(m.group(1))
        return f"url(#{nuevo_id})" if nuevo_id else None
    return val


def _recolectar_defs_ids(elem: ET.Element, en_defs: bool, prefijo: str, mapa_ids: Dict[str, str]) -> None:
    tag_low = _nombre_local_tag(elem.tag)
    if tag_low not in _TAGS_CANONICOS:
        return
    dentro = en_defs or (tag_low == "defs")
    if dentro:
        raw_id = (elem.attrib.get("id") or "").strip()
        if raw_id and _ID_SEGURA_RE.match(raw_id) and raw_id not in mapa_ids:
            mapa_ids[raw_id] = f"{prefijo}{raw_id}"
    for hijo in elem:
        _recolectar_defs_ids(hijo, dentro, prefijo, mapa_ids)


def _clonar_limpio(
    elem: ET.Element,
    mapa_ids: Dict[str, str],
    contador: list[int],
    tiene_visual: list[bool],
) -> Optional[ET.Element]:
    tag_low = _nombre_local_tag(elem.tag)
    tag_canon = _TAGS_CANONICOS.get(tag_low)
    if not tag_canon:
        return None
    contador[0] += 1
    if contador[0] > MAX_SVG_NODOS:
        return None
    if tag_low in _TAGS_VISUALES:
        tiene_visual[0] = True

    nuevo = ET.Element(tag_canon)
    for k, v in elem.attrib.items():
        if "}" in k:
            continue
        k_canon = _ATRIBUTOS_LOWER_MAP.get(k.lower())
        if not k_canon or k_canon == "viewBox":
            continue
        v_limpio = _sanitizar_valor_attr(k_canon, str(v), mapa_ids)
        if v_limpio is not None:
            nuevo.set(k_canon, v_limpio)

    for hijo in elem:
        hijo_limpio = _clonar_limpio(hijo, mapa_ids, contador, tiene_visual)
        if contador[0] > MAX_SVG_NODOS:
            return None
        if hijo_limpio is not None:
            nuevo.append(hijo_limpio)
    return nuevo


def sanitizar_svg_contextual(raw_svg: str, indice: int = 0) -> Optional[str]:
    """Valida, limpia y aisla un bloque <svg> bajo lista blanca XML estricta."""
    if not isinstance(raw_svg, str) or not raw_svg.strip():
        return None
    bruto = raw_svg.strip()
    if len(bruto.encode("utf-8")) > MAX_SVG_BYTES or _PREPARSE_BLOQUEADO_RE.search(bruto):
        return None
    try:
        raiz = ET.fromstring(bruto)
    except (ET.ParseError, ValueError) as exc:
        logger.warning(f"[SanitizadorSVG] XML inválido descartado: {type(exc).__name__}")
        return None

    if _nombre_local_tag(raiz.tag) != "svg":
        return None
    vb_valido = _validar_viewbox(raiz.attrib.get("viewBox") or raiz.attrib.get("viewbox"))
    if not vb_valido:
        return None

    h8 = hashlib.sha256(bruto.encode("utf-8")).hexdigest()[:8]
    mapa_ids: Dict[str, str] = {}
    _recolectar_defs_ids(raiz, False, f"nv-svg-{indice}-{h8}-", mapa_ids)

    contador = [0]
    tiene_visual = [False]
    limpio = _clonar_limpio(raiz, mapa_ids, contador, tiene_visual)
    if limpio is None or contador[0] > MAX_SVG_NODOS or not tiene_visual[0]:
        return None

    limpio.set("xmlns", SVG_NS)
    limpio.set("viewBox", vb_valido)
    limpio.set("role", "img")
    return ET.tostring(limpio, encoding="unicode")


def envolver_vineta_solo_imagen(svg_limpio: str) -> str:
    """Envuelve un SVG validado en figura solo-imagen sin titulo ni figcaption."""
    return f'<figure class="vineta-escena vineta-solo-imagen" data-vineta-contextual="1">{svg_limpio}</figure>'


def procesar_vinetas_svg_en_texto(texto: str, max_vinetas: int = 0) -> Tuple[str, Dict[str, int]]:
    """Extrae, valida y aplica el cupo maximo de bloques ⟦VINETA_SVG:...⟧ en el texto."""
    stats = {"aceptadas": 0, "rechazadas_seguridad": 0, "descartadas_limite": 0}
    if not texto or "⟦VINETA_SVG:" not in texto:
        return texto, stats
    limite = max(0, int(max_vinetas or 0))

    def _reemplazar(m: re.Match) -> str:
        if stats["aceptadas"] >= limite:
            stats["descartadas_limite"] += 1
            return ""
        svg_limpio = sanitizar_svg_contextual(m.group("svg"), indice=stats["aceptadas"])
        if not svg_limpio:
            stats["rechazadas_seguridad"] += 1
            return ""
        stats["aceptadas"] += 1
        return f"\n\n{envolver_vineta_solo_imagen(svg_limpio)}\n\n"

    salida = PATRON_VINETA_SVG.sub(_reemplazar, texto)
    if "⟦VINETA_SVG:" in salida:
        salida = re.sub(r'⟦VINETA_SVG:[^⟧]*⟧', '', salida)
    return salida, stats
