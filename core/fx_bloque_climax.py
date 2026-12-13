"""
core/fx_bloque_climax.py - Promoción determinista de expresiones clímax independientes a bloques div.fx-bloque (<= 350 LOC).
Separa Capa A/B (escala y físicas de movimiento) en <div class="fx-bloque ..."> de Capa C (materia/filtros) en <span class="fx-materia ...">.
"""

import re
from typing import Callable, List, Optional, Tuple

from core.sanitizador_html_css import escapar_html

ESCALAS_BLOQUE_CLIMAX = frozenset({
    "escala-grito",
    "escala-rugido",
    "escala-colosal",
})
MAX_PALABRAS_FX_BLOQUE: int = 8
MAX_CHARS_FX_BLOQUE: int = 65

_RE_LINEA_FX_UNICA = re.compile(
    r'^⟦FX:(?P<style>[a-zA-Z0-9_+ \t-]+)\|(?P<text>[^⟧]+)⟧$'
)
_RE_DIV_OPEN = re.compile(r'<div\b[^>]*>', re.IGNORECASE)
_RE_DIV_CLOSE = re.compile(r'</div>', re.IGNORECASE)
_RE_LINEA_FX_BLOQUE_HTML = re.compile(
    r'^<div\b[^>]*\bclass="fx-bloque(?:\s+[^"]*)?"[^>]*>'
    r'<span\b[^>]*\bclass="fx-materia(?:\s+[^"]*)?"[^>]*>[^\n]*</span></div>$',
    re.IGNORECASE,
)


def es_linea_fx_bloque(linea: str) -> bool:
    """Retorna True si la línea ya expandida es un bloque independiente <div class='fx-bloque ...'>."""
    if not linea or "\n" in linea or "fx-bloque" not in linea:
        return False
    return bool(_RE_LINEA_FX_BLOQUE_HTML.match(linea.strip()))


def expandir_fx_bloques_climax(
    texto: str,
    resolver_clases_fn: Optional[Callable[[str], Tuple[List[str], List[str]]]] = None,
) -> Tuple[str, int]:
    """
    Promueve marcadores ⟦FX:escala-grito/rugido/colosal...|texto⟧ en línea propia y fuera de <div>
    a bloques <div> + <span class="fx-materia">. Marcadores inline, largos o anidados quedan intactos.
    """
    if not texto or "⟦FX:" not in texto:
        return texto, 0

    if resolver_clases_fn is None:
        from core.parser_preprocesador import clasificar_capas_fx
        resolver_clases_fn = clasificar_capas_fx

    div_depth = 0
    conteo_bloques = 0
    lineas_out: List[str] = []

    for linea in texto.splitlines():
        s = linea.strip()
        opens = len(_RE_DIV_OPEN.findall(s))
        closes = len(_RE_DIV_CLOSE.findall(s))

        if div_depth == 0 and opens == 0 and closes == 0 and s.startswith("⟦FX:") and s.endswith("⟧"):
            m = _RE_LINEA_FX_UNICA.match(s)
            if m:
                texto_interior = m.group("text").strip()
                palabras = [w for w in texto_interior.split() if w]
                if (
                    1 <= len(palabras) <= MAX_PALABRAS_FX_BLOQUE
                    and len(texto_interior) <= MAX_CHARS_FX_BLOQUE
                    and "⟦" not in texto_interior
                ):
                    capa_ab, capa_c = resolver_clases_fn(m.group("style"))
                    if any(cls in ESCALAS_BLOQUE_CLIMAX for cls in capa_ab):
                        clases_ext = " ".join(["fx-bloque", *capa_ab])
                        clases_int = " ".join(["fx-materia", *capa_c]) if capa_c else "fx-materia"
                        texto_seguro = escapar_html(texto_interior)
                        lineas_out.append(
                            f'<div class="{clases_ext}" role="presentation">'
                            f'<span class="{clases_int}">{texto_seguro}</span></div>'
                        )
                        conteo_bloques += 1
                        continue

        lineas_out.append(linea)
        div_depth = max(0, div_depth + opens - closes)

    resultado = "\n".join(lineas_out)
    if texto.endswith("\n") and not resultado.endswith("\n"):
        resultado += "\n"
    return resultado, conteo_bloques
