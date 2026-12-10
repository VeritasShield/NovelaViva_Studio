"""
core/caja_especial_formato.py - SSOT para normalización de párrafos en cajas temáticas (.special-box / .system-box).
"""

import re
from typing import Optional

_RE_CAJA_TEMATICA = re.compile(
    r'^(\s*<div\b[^>]*\bclass\s*=\s*["\'][^"\']*\b(?:special-box|system-box|victoriano-box)\b[^"\']*["\'][^>]*>)([\s\S]*?)(</div>\s*)$',
    re.IGNORECASE,
)
_RE_ETIQUETA_BLOQUE = re.compile(
    r'<(?:p|ul|ol|li|div|h[1-6]|table|blockquote|pre|hr|figure|section|article)\b',
    re.IGNORECASE,
)
_RE_BOX_CONTENT = re.compile(
    r'(<div\b[^>]*\bclass\s*=\s*["\'][^"\']*\bbox-content\b[^"\']*["\'][^>]*>)([\s\S]*?)(</div>)',
    re.IGNORECASE,
)


def _envolver_lineas_en_parrafos(interior: str) -> Optional[str]:
    """Envuelve líneas de texto no vacías en etiquetas <p> preservando inline HTML/FX."""
    lineas = [ln.strip() for ln in (interior or "").splitlines() if ln.strip()]
    if not lineas:
        return None
    return "\n".join(f"<p>{ln}</p>" for ln in lineas)


def normalizar_html_caja_especial(html_bloque: str) -> str:
    """Envuelve líneas planas en <p> dentro de .special-box/.system-box sin duplicar bloques HTML existentes."""
    if not html_bloque or "box" not in html_bloque.lower():
        return html_bloque

    m = _RE_CAJA_TEMATICA.match(html_bloque)
    if not m:
        return html_bloque

    apertura, interior, cierre = m.group(1).strip(), m.group(2), m.group(3).strip()
    if not _RE_ETIQUETA_BLOQUE.search(interior):
        envuelto = _envolver_lineas_en_parrafos(interior)
        return f"{apertura}\n{envuelto}\n{cierre}" if envuelto else html_bloque

    if "box-content" in interior.lower():
        def _norm_box_content(m_bc: re.Match) -> str:
            sub_open, sub_body, sub_close = m_bc.group(1), m_bc.group(2), m_bc.group(3)
            if "\n" not in sub_body or _RE_ETIQUETA_BLOQUE.search(sub_body):
                return m_bc.group(0)
            sub_env = _envolver_lineas_en_parrafos(sub_body)
            return f"{sub_open}\n{sub_env}\n{sub_close}" if sub_env else m_bc.group(0)

        interior_norm = _RE_BOX_CONTENT.sub(_norm_box_content, interior)
        if interior_norm != interior:
            return f"{apertura}{interior_norm}{cierre}"

    return html_bloque
