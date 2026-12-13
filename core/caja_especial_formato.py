"""
core/caja_especial_formato.py - SSOT para normalización de párrafos y temas en cajas temáticas (.special-box / .system-box).
"""

import logging
import re
from pathlib import Path
from typing import Any, Dict, Optional

from core.repositorio_io import leer_json_sin_lock
from core.sanitizador_html_css import TEMAS_CAJA_ESPECIAL_PERMITIDOS, validar_tema_caja_especial
from core.seguridad_rutas import RutaInseguraError, resolver_directorio_novela, sanitizar_slug

logger = logging.getLogger("NovelaViva.CajaEspecialFormato")


def resolver_tema_cajas_novela(
    db_sitios_y_sistemas: Optional[Dict[str, Any]],
    slug: Optional[str],
    biblioteca_path: Optional[Path],
) -> str:
    """Resuelve tema_cajas desde el dict en memoria o leyendo metadata.json sin mutar db_sitios."""
    if isinstance(db_sitios_y_sistemas, dict) and db_sitios_y_sistemas.get("tema_cajas"):
        return validar_tema_caja_especial(db_sitios_y_sistemas.get("tema_cajas"), defecto="default")
    if slug and biblioteca_path:
        try:
            novel_dir = resolver_directorio_novela(Path(biblioteca_path), sanitizar_slug(slug), debe_existir=False)
            meta_file = novel_dir / "metadata.json"
            if meta_file.exists():
                meta = leer_json_sin_lock(meta_file, default={})
                if isinstance(meta, dict):
                    return validar_tema_caja_especial(meta.get("tema_cajas"), defecto="default")
        except (RutaInseguraError, OSError, ValueError) as err:
            logger.debug("No se pudo resolver tema_cajas desde metadata (%s): %s", slug, err)
    return "default"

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
_RE_ETIQUETAS_HTML = re.compile(r'<[^>]+>')

_SENALES_TEMATICAS_CAJA = {
    "sistema": (
        re.compile(
            r'(?:compatibilidad\s+gen[eé]tica|transformaci[oó]n\s+de\s+especie|notificaci[oó]n\s+del\s+sistema|'
            r'alerta\s+del\s+sistema|ventana\s+de\s+estado|escaneo\s+completado|criatura\s+desconocida\s+detectada|'
            r'habilidad\s+(?:adquirida|desbloqueada)|misi[oó]n\s+(?:completada|actualizada|fallida|aceptada)|'
            r'solicitud\s+aprobada|iniciando\s+(?:escaneo|protocolo|transformaci[oó]n|secuencia)|proyecto\s+creaci[oó]n)',
            re.IGNORECASE,
        ),
        re.compile(
            r'\b(?:escaneo|solicitando|sistema|nivel\s+\d+|hp|mp|xp|estado\s*:|criterio|estad[ií]sticas?|rango\s+[sabcde])\b',
            re.IGNORECASE,
        ),
    ),
    "pergamino": (
        re.compile(
            r'(?:decreto\s+real|edicto\s+imperial|sello\s+antiguo|pergamino\s+(?:antiguo|sagrado|sellado)|'
            r'profec[ií]a\s+(?:antigua|sagrada|olvidada)|juramento\s+de\s+sangre|manuscrito\s+antiguo|'
            r'cr[oó]nica\s+antigua|escrituras?\s+sagradas?|querido\s+diario)',
            re.IGNORECASE,
        ),
        re.compile(
            r'\b(?:pergamino|profec[ií]a|runas?|edicto|decreto|grimorio|altar|bendici[oó]n|maldici[oó]n|atentamente)\b',
            re.IGNORECASE,
        ),
    ),
    "expediente": (
        re.compile(
            r'(?:expediente\s*(?:n[°º.#]|#|\d|confidencial|clasificado|secreto)|informe\s+confidencial|'
            r'documento\s+clasificado|registro\s+forense|caso\s*(?:n[°º.#]|#|\d)|'
            r'archivo\s*(?:clasificado|confidencial|secreto|#\d)|nivel\s+de\s+acceso|autopsia|'
            r'sujeto\s*(?:n[°º.#]|#|\d|[a-z]-?\d))',
            re.IGNORECASE,
        ),
        re.compile(
            r'\b(?:expediente|clasificado|confidencial|forense|evidencia|sospechoso|testigo|incidente|investigaci[oó]n|informe\s+policial)\b',
            re.IGNORECASE,
        ),
    ),
}


def detectar_tema_caja_por_contenido(html_interno: str) -> str:
    """Clasifica de forma conservadora el tema de una .special-box sin tema explícito (sistema/pergamino/expediente)."""
    texto_plano = re.sub(r'\s+', ' ', _RE_ETIQUETAS_HTML.sub(' ', html_interno or "")).strip()
    if len(texto_plano) < 12:
        return "default"

    puntajes: Dict[str, int] = {}
    for tema, (re_fuerte, re_media) in _SENALES_TEMATICAS_CAJA.items():
        fuertes = len(re_fuerte.findall(texto_plano))
        medias = len(re_media.findall(texto_plano))
        total = (fuertes * 2) + medias
        if total >= 2:
            puntajes[tema] = total

    if not puntajes:
        return "default"
    max_pts = max(puntajes.values())
    ganadores = [t for t, pts in puntajes.items() if pts == max_pts]
    return ganadores[0] if len(ganadores) == 1 else "default"


def _aplicar_tema_apertura_caja(apertura: str, tema_novela: str = "default", interior: str = "") -> str:
    """Aplica precedencia SSOT (data-tema / clase explícita > tema_novela > detección léxica > default)."""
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

    tema_novela_norm = validar_tema_caja_especial(tema_novela, defecto="default")
    if tema_explicito is not None:
        tema_final = tema_explicito
    elif tema_clase is not None:
        tema_final = tema_clase
    elif tema_novela_norm != "default":
        tema_final = tema_novela_norm
    else:
        tema_final = detectar_tema_caja_por_contenido(interior)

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
    apertura = _aplicar_tema_apertura_caja(apertura_orig, tema_novela=tema_novela, interior=interior)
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
