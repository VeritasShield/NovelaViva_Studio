"""
core/fx_bloque_climax.py - Promoción determinista de expresiones clímax independientes a bloques div.fx-bloque (<= 350 LOC).
Separa Capa A/B (escala y físicas de movimiento) en <div class="fx-bloque ..."> de Capa C (materia/filtros) en <span class="fx-materia ...">.
"""

import logging
import re
from typing import Any, Callable, List, Optional, Tuple

from core.parser_modelos import ElementoTexto, PATRON_REGISTRO_DECLAMATORIO_UNIVERSAL, es_linea_separador_escena
from core.sanitizador_html_css import escapar_html

logger_fx = logging.getLogger("NovelaViva.FxBloque")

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


def _tiene_cierre_guillemet_cercano(lineas: List[str], idx_inicio: int, ventana: int = 12) -> bool:
    """Verifica dentro de una ventana acotada si existe cierre `»` antes de separadores o bloques."""
    balance = 0
    limite = min(len(lineas), idx_inicio + ventana + 1)
    for j in range(idx_inicio, limite):
        cand = lineas[j].strip()
        if j > idx_inicio and (
            es_linea_separador_escena(cand)
            or cand.startswith(("<div", "<figure", "<h1", "<h2", "<h3", "# "))
        ):
            return False
        balance += cand.count("«") - cand.count("»")
        if balance <= 0:
            return True
    return False


def expandir_fx_bloques_climax(
    texto: str,
    resolver_clases_fn: Optional[Callable[[str], Tuple[List[str], List[str]]]] = None,
) -> Tuple[str, int]:
    """
    Promueve marcadores ⟦FX:escala-grito/rugido/colosal...|texto⟧ en línea propia y fuera de <div> o «...»
    a bloques <div> + <span class="fx-materia">. Resetea profundidad de comillas ante separadores o huérfanas.
    """
    if not texto or "⟦FX:" not in texto:
        return texto, 0

    if resolver_clases_fn is None:
        from core.parser_preprocesador import clasificar_capas_fx
        resolver_clases_fn = clasificar_capas_fx

    div_depth = 0
    guillemet_depth = 0
    conteo_bloques = 0
    lineas = texto.splitlines()
    lineas_out: List[str] = []

    for idx, linea in enumerate(lineas):
        s = linea.strip()
        opens = len(_RE_DIV_OPEN.findall(s))
        closes = len(_RE_DIV_CLOSE.findall(s))

        if (
            es_linea_separador_escena(s)
            or opens > 0
            or closes > 0
            or s.startswith(("<div", "<figure", "<h1", "<h2", "<h3", "# "))
        ):
            guillemet_depth = 0

        if (
            div_depth == 0
            and guillemet_depth == 0
            and opens == 0
            and closes == 0
            and s.startswith("⟦FX:")
            and s.endswith("⟧")
        ):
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
        delta_g = s.count("«") - s.count("»")
        if delta_g > 0:
            if guillemet_depth > 0 or _tiene_cierre_guillemet_cercano(lineas, idx):
                guillemet_depth += delta_g
        elif delta_g < 0:
            guillemet_depth = max(0, guillemet_depth + delta_g)

    resultado = "\n".join(lineas_out)
    if texto.endswith("\n") and not resultado.endswith("\n"):
        resultado += "\n"
    return resultado, conteo_bloques


def aplicar_leyes_bloque_impacto(
    html_completo: str,
    *,
    ctx: Any,
    lineas: List[str],
    curr: int,
    total_lineas: int,
    elementos: List[ElementoTexto],
    estado: Any,
) -> Optional[int]:
    """Aplica Leyes 1–4 y Filtro Anti-Eco en bloques fx-impacto; retorna curr si consumió el bloque."""
    texto_puro_impacto = re.sub(r'<[^>]+>', '', html_completo).strip()
    tokens_echo = re.findall(r'[a-zA-ZáéíóúñÁÉÍÓÚÑ]+', texto_puro_impacto.lower())
    texto_previo = estado.ultimo_parrafo_narrativo or ""
    tokens_previos = re.findall(r'[a-zA-ZáéíóúñÁÉÍÓÚÑ]+', texto_previo.lower())

    # Ley 3: Filtro Anti-Eco
    if len(tokens_echo) >= 2 and tokens_previos and " ".join(tokens_echo) in " ".join(tokens_previos):
        return curr

    # Ley 1: Prohibición absoluta de escalas gigantes en pensamientos internos
    es_pensamiento_interno = (
        "<em>" in html_completo
        or bool(re.search(r'\b(?:quiero\s+decir|es\s+decir|para\s+(?:sus|mis)\s+adentros)\b', texto_puro_impacto, re.IGNORECASE))
    )
    if es_pensamiento_interno:
        m_em = re.search(r'<em>([\s\S]*?)</em>', html_completo)
        texto_pensamiento = m_em.group(1).strip() if m_em else texto_puro_impacto
        inline_efecto = "fx-grito" if ("fx-grito" in html_completo or "fx-temblor" in html_completo) else ("fx-luz" if "fx-luz" in html_completo else "")
        cuerpo_em = f'<span class="{inline_efecto}">{texto_pensamiento}</span>' if inline_efecto else texto_pensamiento
        pensador_id = ctx.pov_actual_id or ctx.ultimo_pensador_id
        badge_html = ctx.generar_badge_pensamiento(pensador_id) if pensador_id else ""
        prefix = f"{badge_html} " if badge_html else ""
        elementos.append(ElementoTexto(
            tipo="parrafo",
            contenido_raw=texto_puro_impacto,
            contenido_html=f'<p>{prefix}<em>{cuerpo_em}</em></p>',
            metadata={"es_narracion": True, "pensador_id": pensador_id},
        ))
        estado.total_parrafos_emitidos += 1
        ctx.ultimo_pensador_id = pensador_id
        estado.ultimo_parrafo_narrativo = texto_puro_impacto
        return curr

    palabras_impacto = texto_puro_impacto.split()
    if len(palabras_impacto) >= 23:
        if "escala-solemne" not in html_completo:
            html_completo = re.sub(r'class="([^"]*fx-impacto[^"]*)"', r'class="\1 escala-solemne"', html_completo)
        elementos.append(ElementoTexto(tipo="html_bloque", contenido_raw=html_completo, contenido_html=html_completo))
        estado.total_parrafos_emitidos += 1
        estado.ultimo_parrafo_narrativo = texto_puro_impacto
        return curr

    # Ley 2: Límites de longitud para .escala-colosal y .escala-rugido
    if ("escala-colosal" in html_completo or "escala-rugido" in html_completo) and (len(palabras_impacto) > 5 or len(texto_puro_impacto) > 35):
        elementos.append(ElementoTexto(tipo="parrafo", contenido_raw=html_completo, contenido_html=f'<p>{texto_puro_impacto}</p>', metadata={"es_narracion": True}))
        estado.total_parrafos_emitidos += 1
        estado.ultimo_parrafo_narrativo = texto_puro_impacto
        return curr

    # Ley 4: Respeto al contexto acústico de calma / voz baja
    patron_acustica_calma = re.compile(r'\b(tono\s+bajo|voz\s+baja|voz\s+pausada|susurr[oó]|murmur[oó]|con\s+calma|tono\s+suave)\b', re.IGNORECASE)
    lineas_proximas = [lineas[k].strip() for k in range(curr, min(total_lineas, curr + 3)) if lineas[k].strip()]
    if (patron_acustica_calma.search(texto_previo) or patron_acustica_calma.search(" ".join(lineas_proximas))) and not PATRON_REGISTRO_DECLAMATORIO_UNIVERSAL.search(texto_puro_impacto):
        elementos.append(ElementoTexto(tipo="parrafo", contenido_raw=html_completo, contenido_html=f'<p>{texto_puro_impacto}</p>', metadata={"es_narracion": True}))
        estado.total_parrafos_emitidos += 1
        estado.ultimo_parrafo_narrativo = texto_puro_impacto
        return curr

    return None
