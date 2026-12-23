"""
core/motor_rangos_tier.py - Resaltado determinista de rangos de poder tier-1..tier-5 (<= 220 LOC).
Enriquece in-place spans <span class="fx-rango-poder"> emitidos aguas arriba sin anidar <span>,
respeta tope por párrafo (MAX_RANGOS_POR_PARRAFO = 2) y omite encabezados, notas, badges y FX.
"""

import re
from typing import Any, Dict, List, Optional, Set, Tuple

MAX_RANGOS_POR_PARRAFO: int = 2

_RE_HTML_SPLIT = re.compile(r'(<[^>]+>)')
_RE_TAG_CLASS = re.compile(r'\bclass=["\']([^"\']*)["\']', re.IGNORECASE)
_RE_TIER_CLASS = re.compile(r'\btier-[1-5]\b')
_RE_SPAN_OPEN = re.compile(r'^<span\b', re.IGNORECASE)
_RE_SPAN_CLOSE = re.compile(r'^</span\s*>$', re.IGNORECASE)
_CLASES_SKIP = frozenset({"c-tag", "thought-badge", "fx-dinamico", "fx-bloque"})


def _compilar_entradas_rangos(db_sitios: Optional[Dict[str, Any]]) -> List[Tuple[str, int, str, re.Pattern]]:
    rangos = db_sitios.get("rangos") if isinstance(db_sitios, dict) else None
    if not isinstance(rangos, dict) or not rangos:
        return []
    brutas: List[Tuple[str, int, str]] = []
    for rid, rdata in rangos.items():
        if not isinstance(rdata, dict):
            continue
        try:
            tier = max(1, min(5, int(rdata.get("tier", 1))))
        except (TypeError, ValueError):
            tier = 1
        nombre = str(rdata.get("nombre_mostrar") or "").strip()
        claves = [nombre, *(str(c).strip() for c in (rdata.get("claves") or []) if str(c).strip())]
        for cl in claves:
            if len(cl) >= 3:
                brutas.append((str(rid), tier, cl))
    # Longest-key-first y deduplicación case-insensitive
    brutas.sort(key=lambda t: (-len(t[2]), t[0]))
    vistas: Set[str] = set()
    compiladas: List[Tuple[str, int, str, re.Pattern]] = []
    for rid, tier, clave in brutas:
        k_low = clave.lower()
        if k_low in vistas:
            continue
        vistas.add(k_low)
        pat = re.compile(rf'(?<!\w){re.escape(clave)}(?!\w)', re.IGNORECASE)
        compiladas.append((rid, tier, clave, pat))
    return compiladas


def _clases_de_tag(tag: str) -> Set[str]:
    m = _RE_TAG_CLASS.search(tag)
    if not m:
        return set()
    return {c.strip() for c in m.group(1).split() if c.strip()}


def _buscar_rango_en_texto_completo(
    texto: str, entradas: List[Tuple[str, int, str, re.Pattern]],
) -> Optional[Tuple[str, int]]:
    for rid, tier, _, pat in entradas:
        if pat.search(texto):
            return rid, tier
    return None


def _inyectar_tier_en_span_tag(open_tag: str, tier: int) -> str:
    return _RE_TAG_CLASS.sub(
        lambda m: f'class="{m.group(1).strip()} tier-{tier}"',
        open_tag,
        count=1,
    )


def _envolver_texto_plano(
    segmento: str,
    entradas: List[Tuple[str, int, str, re.Pattern]],
    usados: Set[str],
    conteo: int,
) -> Tuple[str, int]:
    if not segmento or conteo >= MAX_RANGOS_POR_PARRAFO:
        return segmento, conteo

    # Representa fragmentos pendientes: (es_html, texto)
    frags: List[Tuple[bool, str]] = [(False, segmento)]
    for rid, tier, _, pat in entradas:
        if conteo >= MAX_RANGOS_POR_PARRAFO:
            break
        if rid in usados:
            continue
        nuevos_frags: List[Tuple[bool, str]] = []
        marcado = False
        for es_html, txt in frags:
            if es_html or marcado:
                nuevos_frags.append((es_html, txt))
                continue
            m = pat.search(txt)
            if not m:
                nuevos_frags.append((False, txt))
                continue
            if m.start() > 0:
                nuevos_frags.append((False, txt[:m.start()]))
            nuevos_frags.append((True, f'<span class="fx-rango-poder tier-{tier}">{m.group(0)}</span>'))
            if m.end() < len(txt):
                nuevos_frags.append((False, txt[m.end():]))
            usados.add(rid)
            conteo += 1
            marcado = True
        frags = nuevos_frags

    return "".join(t for _, t in frags), conteo


def aplicar_rangos_tier_en_html(
    html: str, entradas: List[Tuple[str, int, str, re.Pattern]],
) -> str:
    """Enriquece spans `.fx-rango-poder` sin tier-* in-place y envuelve menciones en texto plano."""
    if not html or not entradas or ("editor-note" in html) or ("fx-bloque" in html):
        return html

    partes = _RE_HTML_SPLIT.split(html)
    out: List[str] = []
    skip_stack: List[bool] = []  # True si el <span> abierto está protegido
    skip_depth = 0
    usados: Set[str] = set()
    conteo = 0
    i = 0
    n = len(partes)

    while i < n:
        tok = partes[i]
        if i % 2 == 1:
            if _RE_SPAN_OPEN.match(tok):
                clases = _clases_de_tag(tok)
                es_fx_rango = "fx-rango-poder" in clases
                ya_tiene_tier = any(_RE_TIER_CLASS.match(c) for c in clases)

                # Enriquecimiento in-place de <span class="fx-rango-poder"> sin tier-*
                if es_fx_rango and not ya_tiene_tier and skip_depth == 0 and (i + 2 < n) and _RE_SPAN_CLOSE.match(partes[i + 2]):
                    texto_int = partes[i + 1]
                    hallado = _buscar_rango_en_texto_completo(texto_int, entradas)
                    if hallado and conteo < MAX_RANGOS_POR_PARRAFO and hallado[0] not in usados:
                        rid_h, tier_h = hallado
                        out.append(_inyectar_tier_en_span_tag(tok, tier_h))
                        out.append(texto_int)
                        out.append(partes[i + 2])
                        usados.add(rid_h)
                        conteo += 1
                        i += 3
                        continue
                    # Si no coincide con ningún rango registrado o alcanzó el tope, dejar intacto sin anidar
                    out.append(tok)
                    out.append(texto_int)
                    out.append(partes[i + 2])
                    i += 3
                    continue

                protegido = bool(clases & _CLASES_SKIP) or (es_fx_rango and ya_tiene_tier)
                skip_stack.append(protegido)
                if protegido:
                    skip_depth += 1
                out.append(tok)
            elif _RE_SPAN_CLOSE.match(tok):
                if skip_stack:
                    if skip_stack.pop():
                        skip_depth = max(0, skip_depth - 1)
                out.append(tok)
            else:
                out.append(tok)
        else:
            if skip_depth == 0 and conteo < MAX_RANGOS_POR_PARRAFO and tok:
                nuevo_seg, conteo = _envolver_texto_plano(tok, entradas, usados, conteo)
                out.append(nuevo_seg)
            else:
                out.append(tok)
        i += 1

    return "".join(out)


def aplicar_rangos_tier_capitulo(
    elementos: List[Any], db_sitios: Optional[Dict[str, Any]],
) -> List[Any]:
    """Aplica resaltado/enriquecimiento de rangos tier-1..tier-5 a párrafos y diálogos del capítulo."""
    entradas = _compilar_entradas_rangos(db_sitios)
    if not entradas or not elementos:
        return elementos
    for elem in elementos:
        if getattr(elem, "tipo", None) not in ("parrafo", "dialogo"):
            continue
        html = getattr(elem, "contenido_html", "")
        if not html:
            continue
        nuevo_html = aplicar_rangos_tier_en_html(html, entradas)
        if nuevo_html != html:
            elem.contenido_html = nuevo_html
    return elementos
