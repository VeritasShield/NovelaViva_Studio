"""
core/ia_entidades_emoji.py - Validación y sanitización SSOT de emojis de personaje (<= 120 LOC).
Garantiza un único grafema emoji válido (incluyendo ZWJ y selector de variación U+FE0F),
rechazando HTML, texto ASCII/prosa, caracteres de control y múltiples emojis no unidos.
"""

from typing import Any
import unicodedata

_MAX_CODEPOINTS = 12
_MAX_ZWJ_PARTES = 4
_ZWJ = "\u200d"
_VARIATION_SELECTORS = frozenset({"\ufe0e", "\ufe0f"})
_KEYCAP = "\u20e3"
_CHARS_PROHIBIDOS = frozenset({"<", ">", "&", '"', "'"})


def _es_skin_tone(cp: int) -> bool:
    return 0x1F3FB <= cp <= 0x1F3FF


def _es_regional_indicator(cp: int) -> bool:
    return 0x1F1E6 <= cp <= 0x1F1FF


def _es_base_emoji(ch: str) -> bool:
    cp = ord(ch)
    if (
        0x2300 <= cp <= 0x23FF
        or 0x2600 <= cp <= 0x27BF
        or 0x2B00 <= cp <= 0x2BFF
        or 0x1F000 <= cp <= 0x1FAFF
    ):
        return True
    return unicodedata.category(ch) in ("So", "Sk")


def _es_componente_emoji_valido(comp: str) -> bool:
    if not comp:
        return False
    # Secuencia keycap: dígito/#/* + selector opcional + U+20E3
    if comp.endswith(_KEYCAP):
        base = comp[:-1].replace("\ufe0f", "")
        return len(base) == 1 and base in "0123456789#*"

    # Bandera regional de 2 indicadores regionales
    if len(comp) == 2 and all(_es_regional_indicator(ord(c)) for c in comp):
        return True

    bases = 0
    for ch in comp:
        cp = ord(ch)
        if ch in _VARIATION_SELECTORS or _es_skin_tone(cp):
            continue
        if _es_base_emoji(ch):
            bases += 1
            if bases > 1:
                return False
        else:
            return False
    return bases == 1


def es_emoji_valido(valor: Any) -> bool:
    """Retorna True si `valor` es exactamente un único grafema emoji seguro."""
    if not isinstance(valor, str):
        return False
    limpio = valor.strip()
    if not limpio or len(limpio) > _MAX_CODEPOINTS:
        return False
    if any(
        ch in _CHARS_PROHIBIDOS
        or ch.isspace()
        or (ch != _ZWJ and unicodedata.category(ch).startswith("C"))
        for ch in limpio
    ):
        return False
    if _ZWJ in limpio:
        partes = limpio.split(_ZWJ)
        if len(partes) > _MAX_ZWJ_PARTES or any(not p for p in partes):
            return False
        return all(_es_componente_emoji_valido(p) for p in partes)
    return _es_componente_emoji_valido(limpio)


def validar_emoji_entidad(valor: Any, fallback: str = "") -> str:
    """Sanitiza `valor` devolviendo el único grafema emoji válido o `fallback` determinista."""
    if isinstance(valor, str):
        candidato = valor.strip()
        if es_emoji_valido(candidato):
            return candidato
    return fallback
