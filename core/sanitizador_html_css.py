"""
core/sanitizador_html_css.py - Sanitización centralizada de HTML, SVG y propiedades CSS dinámicas.
Previene XSS almacenado e inyección de reglas CSS en generación de capítulos, portadas y schemas.
"""

import html
import re
from typing import Any, FrozenSet, Optional

TEMAS_NOVELA_PERMITIDOS: FrozenSet[str] = frozenset({
    "grimdark_sangriento",
    "victoriano_arcano",
    "celestial_arcano",
    "holografico_oscuro",
    "victoriano_oscuro",
    "cyberpunk",
    "fantasia_epica",
    "pergamino_antiguo",
    "minimalista_tinta",
})

TEMAS_CAJA_ESPECIAL_PERMITIDOS: FrozenSet[str] = frozenset({
    "default",
    "sistema",
    "pergamino",
    "expediente",
})

_PATRON_COLOR_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_PATRON_COLOR_FUNC = re.compile(
    r"^(?:rgb|rgba|hsl|hsla)\(\s*[-+0-9.%\s,/]+\s*\)$",
    re.IGNORECASE,
)
_PATRON_COLOR_VAR = re.compile(r"^var\(\s*--[a-zA-Z0-9_-]+(?:\s*,\s*#[0-9a-fA-F]{3,8})?\s*\)$")
_PATRON_FUENTE_CSS = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9\s_-]{0,45}$")
_PATRON_ID_CSS = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_PATRON_TOKEN_CLASE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]{0,63}$")
_PATRON_TAMANO_FUENTE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(pt|px|rem|em)?\s*$", re.IGNORECASE)


def escapar_html(texto: Optional[Any]) -> str:
    """Escapa caracteres especiales HTML (&, <, >, ", ') para interpolación segura en texto y atributos."""
    if texto is None:
        return ""
    return html.escape(str(texto), quote=True)


def validar_color_css(valor: Optional[str], defecto: str = "#e2e8f0") -> str:
    """Valida que un valor de color CSS sea estrictamente un literal hex, rgb/rgba/hsl/hsla o variable CSS."""
    if not isinstance(valor, str) or not valor.strip():
        return defecto
    limpio = valor.strip()
    if (
        _PATRON_COLOR_HEX.match(limpio)
        or _PATRON_COLOR_FUNC.match(limpio)
        or _PATRON_COLOR_VAR.match(limpio)
    ):
        return limpio
    return defecto


def validar_fuente_css(valor: Optional[str], defecto: str = "Cinzel") -> str:
    """Valida que un nombre de familia tipográfica no contenga comillas, llaves ni punto y coma."""
    if not isinstance(valor, str) or not valor.strip():
        return defecto
    limpio = valor.strip()
    if _PATRON_FUENTE_CSS.match(limpio):
        return limpio
    return defecto


def validar_identificador_css(valor: Optional[str], defecto: str = "") -> str:
    """Valida un sufijo o identificador de clase CSS individual (ej. css_alias, id_efecto)."""
    if not isinstance(valor, str) or not valor.strip():
        return defecto
    limpio = valor.strip()
    if _PATRON_ID_CSS.match(limpio):
        return limpio
    return defecto


def validar_lista_clases_css(valor: Optional[str], defecto: str = "") -> str:
    """Filtra una cadena de clases CSS separadas por espacio conservando solo tokens seguros."""
    if not isinstance(valor, str) or not valor.strip():
        return defecto
    tokens_seguros = [t for t in valor.strip().split() if _PATRON_TOKEN_CLASE.match(t)]
    return " ".join(tokens_seguros) if tokens_seguros else defecto


def validar_tamano_fuente_css(
    valor: Any,
    defecto: str = "18pt",
    min_pt: int = 10,
    max_pt: int = 36
) -> str:
    """Valida y acota un tamaño de fuente CSS dentro de un rango tipográfico seguro."""
    if valor is None:
        return defecto
    m = _PATRON_TAMANO_FUENTE.match(str(valor))
    if not m:
        return defecto
    try:
        numero = float(m.group(1))
    except ValueError:
        return defecto
    unidad = (m.group(2) or "pt").lower()
    if unidad in ("pt", "px"):
        acotado = max(float(min_pt), min(numero, float(max_pt)))
        es_entero = acotado.is_integer()
        num_str = str(int(acotado)) if es_entero else f"{acotado:.1f}"
        return f"{num_str}{unidad}"
    acotado_rem = max(0.75, min(numero, 3.0))
    return f"{acotado_rem:.2f}{unidad}"


def validar_tema_novela(tema: Optional[str], estricto: bool = False, defecto: str = "holografico_oscuro") -> str:
    """Valida que el tema visual pertenezca al catálogo permitido de la biblioteca."""
    if isinstance(tema, str) and tema.strip() in TEMAS_NOVELA_PERMITIDOS:
        return tema.strip()
    if estricto:
        raise ValueError(f"Tema visual no permitido: '{tema}'.")
    return defecto


def validar_tema_caja_especial(tema: Optional[str], estricto: bool = False, defecto: str = "default") -> str:
    """Valida el tema visual de .special-box contra la lista blanca SSOT."""
    if isinstance(tema, str):
        limpio = tema.strip().lower()
        if limpio in TEMAS_CAJA_ESPECIAL_PERMITIDOS:
            return limpio
    if estricto:
        raise ValueError(f"Tema de caja especial no permitido: '{tema}'.")
    return defecto
