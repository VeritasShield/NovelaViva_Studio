"""
core/caja_especial_formato.py - SSOT para normalización de párrafos y temas en cajas temáticas (.special-box / .system-box).
"""

import re
from typing import Optional

from core.sanitizador_html_css import TEMAS_CAJA_ESPECIAL_PERMITIDOS, validar_tema_caja_especial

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
_RE_ATTR_DATA_TEMA = re.compile(
    r'\s*\bdata-tema\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))',
    re.IGNORECASE,
)
_RE_ATTR_CLASS = re.compile(r'(\bclass\s*=\s*)(["\'])([^"\']*)\2', re.IGNORECASE)


def _aplicar_tema_apertura_caja(apertura: str, tema_novela: str = "default") -> str:
    """Aplica precedencia SSOT (data-tema / clase explícita > tema_novela > default) sin inyecciones."""
    m_cls = _RE_ATTR_CLASS.search(apertura)
    if not m_cls:
        return apertura

    tokens = m_cls.group(3).split()
    m_dt = _RE_ATTR_DATA_TEMA.search(apertura)
    tema_explicito: Optional[str] = None
    if m_dt:
        raw_dt = next((g for g in m_dt.groups() if g is not None), "")
        cand = raw_dt.strip().lower()
        if cand in TEMAS_CAJA_ESPECIAL_PERMITIDOS:
            tema_explicito = cand

        def _reemp_dt(_m: re.Match) -> str:
            return f' data-tema="{tema_explicito}"' if tema_explicito else ""

        apertura = _RE_ATTR_DATA_TEMA.sub(_reemp_dt, apertura, count=1)

    tokens_lower = {t.lower() for t in tokens}
    if "special-box" not in tokens_lower or "victoriano-box" in tokens_lower:
        return apertura

    tema_clase = next(
        (
            t[len("special-box--"):].lower()
            for t in tokens
            if t.lower().startswith("special-box--")
            and t[len("special-box--"):].lower() in TEMAS_CAJA_ESPECIAL_PERMITIDOS
            and t[len("special-box--"):].lower() != "default"
        ),
        None,
    )

    if tema_explicito is not None:
        tema_final = tema_explicito
    elif tema_clase is not None:
        tema_final = tema_clase
    else:
        tema_final = validar_tema_caja_especial(tema_novela, defecto="default")

    tokens_limpios = [t for t in tokens if not t.lower().startswith("special-box--")]
    if tema_final in ("sistema", "pergamino", "expediente"):
        tokens_limpios.append(f"special-box--{tema_final}")

    nueva_clase = " ".join(tokens_limpios)
    return _RE_ATTR_CLASS.sub(
        lambda m: f'{m.group(1)}{m.group(2)}{nueva_clase}{m.group(2)}',
        apertura,
        count=1,
    )


def _envolver_lineas_en_parrafos(interior: str) -> Optional[str]:
    """Envuelve líneas de texto no vacías en etiquetas <p> preservando inline HTML/FX."""
    lineas = [ln.strip() for ln in (interior or "").splitlines() if ln.strip()]
    if not lineas:
        return None
    return "\n".join(f"<p>{ln}</p>" for ln in lineas)


def normalizar_html_caja_especial(html_bloque: str, tema_novela: str = "default") -> str:
    """Normaliza líneas planas a <p> y aplica tema visual SSOT sin duplicar bloques HTML existentes."""
    if not html_bloque or "box" not in html_bloque.lower():
        return html_bloque

    m = _RE_CAJA_TEMATICA.match(html_bloque)
    if not m:
        return html_bloque

    apertura_orig, interior, cierre = m.group(1).strip(), m.group(2), m.group(3).strip()
    apertura = _aplicar_tema_apertura_caja(apertura_orig, tema_novela=tema_novela)
    if not _RE_ETIQUETA_BLOQUE.search(interior):
        envuelto = _envolver_lineas_en_parrafos(interior)
        if envuelto:
            return f"{apertura}\n{envuelto}\n{cierre}"
        return f"{apertura}{interior}{cierre}" if apertura != apertura_orig else html_bloque

    if "box-content" in interior.lower():
        def _norm_box_content(m_bc: re.Match) -> str:
            sub_open, sub_body, sub_close = m_bc.group(1), m_bc.group(2), m_bc.group(3)
            if "\n" not in sub_body or _RE_ETIQUETA_BLOQUE.search(sub_body):
                return m_bc.group(0)
            sub_env = _envolver_lineas_en_parrafos(sub_body)
            return f"{sub_open}\n{sub_env}\n{sub_close}" if sub_env else m_bc.group(0)

        interior_norm = _RE_BOX_CONTENT.sub(_norm_box_content, interior)
        if interior_norm != interior or apertura != apertura_orig:
            return f"{apertura}{interior_norm}{cierre}"

    if apertura != apertura_orig:
        return f"{apertura}{interior}{cierre}"
    return html_bloque
