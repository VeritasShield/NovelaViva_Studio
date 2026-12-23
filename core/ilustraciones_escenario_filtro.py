"""
core/ilustraciones_escenario_filtro.py - Truncado por cláusula y filtro exterior de elementos fijos (<= 140 LOC).
Complemento puro y universal de core/ilustraciones_continuidad.py (Zero-State {}).
"""

import re
from typing import Any, List

from core.ia_entidades_visual import limpiar_descripcion_visual, normalizar_texto_visual

_PALABRAS_COLGANTES = frozenset({
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al", "a", "en",
    "con", "sin", "por", "para", "sobre", "tras", "hacia", "desde", "entre", "bajo", "que",
    "y", "e", "o", "u", "ni", "su", "sus", "mi", "mis", "tu", "tus", "muy", "mas", "medio",
    "media", "medios", "medias", "casi", "todo", "toda", "todos", "todas", "este", "esta",
    "estos", "estas", "ese", "esa",
})

_RE_FIN_ORACION = re.compile(r'\.(?=\s|$)')
_RE_FIN_CLAUSULA = re.compile(r'[;,](?=\s|$)')
_RE_PUNTUACION_FINAL = re.compile(r'(?<!\.\.)[.;,:]+$')

_PATRON_PUNTO_VISTA_INTERIOR = re.compile(
    r'\b(?:plano\s+interior|toma\s+interior|vista\s+interior|dentro\s+de|en\s+el\s+interior|'
    r'desde\s+el\s+interior|hacia\s+el\s+interior|tras\s+el\s+mostrador|entre\s+las\s+estanterias|'
    r'al\s+fondo\s+del\s+local|interior\s+de\s+la|interior\s+del)\b'
)

_PATRON_ESCENA_EXTERIOR_FUERTE = re.compile(
    r'\b(?:plano\s+exterior|vista\s+exterior|toma\s+exterior|'
    r'exterior\s+(?:nocturn[oa]|diurn[oa]|lluvios[oa]|urbano|despejado)|'
    r'frente\s+a\s+la\s+fachada|ante\s+la\s+fachada|sobre\s+la\s+acera|en\s+la\s+acera|'
    r'en\s+plena\s+calle|desde\s+afuera|en\s+el\s+exterior|al\s+aire\s+libre)\b'
)

_PATRON_ELEMENTO_INTERIOR = re.compile(
    r'\b(?:mostrador|estanterias?|estantes?|repisas?|escritorio|mesas?|sillas?|'
    r'sillon(?:es)?|sofas?|camas?|techo|cielo\s+raso|barra\s+interior|'
    r'pared\s+interior|muro\s+interior|piso\s+interior|suelo\s+interior|interior)\b'
)

_PATRON_ELEMENTO_EXTERIOR_EXPLICITO = re.compile(
    r'\b(?:fachada|letrero\s+exterior|rotulo\s+exterior|escaparate|vitrina\s+exterior|'
    r'reja\s+de\s+hierro|porton|patio|jardin|balcon|cornisa|alero|acera|calle|exterior)\b'
)


def truncar_descripcion_clausula(valor: Any, max_chars: int = 160) -> str:
    """Trunca descripciones de escenario en frontera de oración/cláusula o palabra limpia con `…`."""
    limpio = limpiar_descripcion_visual(valor, 600)
    if not limpio:
        return ""
    if len(limpio) <= max_chars:
        return _RE_PUNTUACION_FINAL.sub("", limpio).strip()

    pref = limpio[:max_chars]
    min_cut = int(max_chars * 0.40)

    oraciones = [m.start() for m in _RE_FIN_ORACION.finditer(pref) if m.start() >= min_cut]
    if oraciones:
        return _RE_PUNTUACION_FINAL.sub("", pref[:oraciones[-1]]).strip()

    clausulas = [m.start() for m in _RE_FIN_CLAUSULA.finditer(pref) if m.start() >= min_cut]
    if clausulas:
        return _RE_PUNTUACION_FINAL.sub("", pref[:clausulas[-1]]).strip()

    limite = max(1, max_chars - 1)
    corte = limpio[:limite]
    if limite < len(limpio) and not limpio[limite].isspace():
        idx_sp = corte.rfind(" ")
        if idx_sp >= min_cut:
            corte = corte[:idx_sp]
    palabras = corte.strip().split()
    while len(palabras) > 3 and normalizar_texto_visual(palabras[-1].rstrip(".,;:")) in _PALABRAS_COLGANTES:
        palabras.pop()
    base = _RE_PUNTUACION_FINAL.sub("", " ".join(palabras)).strip()
    return f"{base}…" if base else ""


def es_escena_estrictamente_exterior(escena_norm: str, pie_norm: str = "") -> bool:
    """True solo ante encuadre exterior explícito sin punto de vista interior activo."""
    texto = f"{escena_norm or ''} {pie_norm or ''}".strip()
    if not texto or _PATRON_PUNTO_VISTA_INTERIOR.search(texto):
        return False
    return bool(_PATRON_ESCENA_EXTERIOR_FUERTE.search(texto))


def es_elemento_fijo_solo_interior(detalle: str) -> bool:
    """True si el elemento fijo está anclado a mobiliario o superficie interior."""
    norm = normalizar_texto_visual(detalle)
    if not norm or not _PATRON_ELEMENTO_INTERIOR.search(norm):
        return False
    if "interior" in norm:
        return True
    return not bool(_PATRON_ELEMENTO_EXTERIOR_EXPLICITO.search(norm))


def filtrar_elementos_fijos_por_escena(cambios: List[str], solo_exterior: bool) -> List[str]:
    """Filtra elementos fijos exclusivamente interiores cuando la escena es estrictamente exterior."""
    if not solo_exterior:
        return cambios
    return [c for c in cambios if not es_elemento_fijo_solo_interior(c)]
