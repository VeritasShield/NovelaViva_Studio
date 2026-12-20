"""
core/ia_entidades_visual.py - SSOT de continuidad visual de personajes y sitios (<= 250 LOC).
Esquema simétrico opcional: base visual + lista evolutiva con `desde_capitulo`, filtro anti-efímeros e idempotencia.
"""

import re
import unicodedata
from typing import Any, Dict, List, Optional, Union

MAX_CHARS_VISUAL_BASE: int = 220
MAX_CHARS_EVENTO_VISUAL: int = 120
MAX_EVENTOS_VISUALES: int = 8
MAX_CHARS_GLOSARIO_VISUAL_PERSONAJE: int = 80
MAX_CHARS_GLOSARIO_VISUAL_SITIO: int = 90

_RE_HTML = re.compile(r'<[^>]+>')
_RE_CTRL = re.compile(r'[\x00-\x1f\x7f]+')
_RE_NUM = re.compile(r'(\d+)')
_RE_PROLOGO = re.compile(r'prologo|prologue|prefacio')
_RE_EPILOGO = re.compile(r'epilogo|epilogue')
_RE_PLACEHOLDER = re.compile(
    r'^(?:personaje detectado|nuevo personaje|entidad|sin descripcion|ninguno|n/?a|desconocido|personaje rescatado)\b'
)
_RE_EFIMERO = re.compile(
    r'sangrado nasal|hemorragia nasal|nariz sangr|sangrando ligeramente|rasguno(?:s)? leve|moreton(?:es)?|hematoma|'
    r'golpe reciente|herida leve|cortada leve|bajo la lluvia|empapad[oa]|mojad[oa]|calad[oa] hasta los huesos|'
    r'cubiert[oa] de (?:lluvia|barro|polvo|lodo|nieve)|manchad[oa] de (?:barro|tierra|polvo|salsa|vino)|sucio de barro|'
    r'ropa sucia|sudor|sudando|lagrimas|llorando|ojos llorosos|temblando|sonrojad[oa]|palid[oa] por el susto|'
    r'con el ceno fruncido|sonriendo|frunciendo|mirando hacia|sosteniendo un[ao]? (?:taza|vaso|hoja|carta|pluma|linterna)|'
    r'ropa rasgada temporal|temporalmente|momentaneamente|por un instante|en ese momento'
)


def normalizar_texto_visual(texto: Any) -> str:
    """Normaliza NFKD sin tildes, minúsculas y espacios colapsados para comparar/deduplicar."""
    nfkd = unicodedata.normalize("NFKD", str(texto or ""))
    sin_tildes = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r'\s+', ' ', sin_tildes).strip().lower()


def resolver_limite_capitulo_visual(cap_stem: Optional[str]) -> Union[int, float]:
    """Límite superior de `desde_capitulo` visible: epílogo=inf, prólogo/desconocido=0, capitulo_N=N."""
    s = normalizar_texto_visual(cap_stem)
    if not s:
        return 0
    if _RE_EPILOGO.search(s):
        return float("inf")
    if _RE_PROLOGO.search(s):
        return 0
    m = _RE_NUM.search(s)
    return int(m.group(1)) if m else 0


def extraer_capitulo_delta(nombre_capitulo: Optional[str]) -> int:
    """Número de capítulo con el que se registra un delta permanente (0 si no es numerado)."""
    s = normalizar_texto_visual(nombre_capitulo)
    if not s or _RE_PROLOGO.search(s) or _RE_EPILOGO.search(s):
        return 0
    m = _RE_NUM.search(s)
    return int(m.group(1)) if m else 0


def limpiar_descripcion_visual(valor: Any, max_chars: int = MAX_CHARS_VISUAL_BASE) -> str:
    """Elimina HTML/control, colapsa espacios y trunca de forma limpia."""
    limpio = _RE_CTRL.sub(" ", _RE_HTML.sub(" ", str(valor or "")))
    limpio = re.sub(r'\s+', ' ', limpio).strip()
    if len(limpio) <= max_chars:
        return limpio
    return limpio[: max(1, max_chars - 3)].rstrip() + "..."


def es_detalle_visual_efimero(texto: Any) -> bool:
    """True si el detalle es vacío, placeholder o un estado transitorio de un solo capítulo."""
    norm = normalizar_texto_visual(texto)
    if len(norm) < 6 or _RE_PLACEHOLDER.match(norm):
        return True
    return bool(_RE_EFIMERO.search(norm))


def _es_duplicado(nuevo: str, existentes: List[str]) -> bool:
    toks_n = set(nuevo.split())
    for ex in existentes:
        if nuevo == ex:
            return True
        if min(len(nuevo), len(ex)) >= 15 and (nuevo in ex or ex in nuevo):
            return True
        toks_e = set(ex.split())
        if toks_n and toks_e and len(toks_n & toks_e) / len(toks_n | toks_e) >= 0.85:
            return True
    return False


def _desde_capitulo(item: Any, defecto: int) -> int:
    try:
        return max(0, int(item.get("desde_capitulo", defecto))) if isinstance(item, dict) else max(0, int(defecto))
    except (TypeError, ValueError):
        return max(0, int(defecto))


def _texto_evento(item: Any, campo_texto: str) -> str:
    if isinstance(item, dict):
        crudo = item.get(campo_texto) or item.get("rasgo") or item.get("detalle")
    else:
        crudo = item
    return limpiar_descripcion_visual(crudo, MAX_CHARS_EVENTO_VISUAL)


def normalizar_lista_eventos_visuales(raw: Any, campo_texto: str) -> List[Dict[str, Any]]:
    """Valida lista `{campo_texto, desde_capitulo}`: sin vacíos ni duplicados, máximo 8 ítems."""
    if not isinstance(raw, (list, tuple)):
        return []
    salida: List[Dict[str, Any]] = []
    vistos: List[str] = []
    for item in raw:
        texto = _texto_evento(item, campo_texto)
        norm = normalizar_texto_visual(texto)
        if not norm or norm in vistos:
            continue
        vistos.append(norm)
        salida.append({campo_texto: texto, "desde_capitulo": _desde_capitulo(item, 0)})
        if len(salida) >= MAX_EVENTOS_VISUALES:
            break
    return salida


def _fusionar_visual(
    existente: Dict[str, Any], incoming: Dict[str, Any], cap_num: int, permitir_sobrescribir_base: bool,
    campo_base: str, campo_lista: str, campo_texto: str,
) -> bool:
    cambiado = False
    base = limpiar_descripcion_visual(incoming.get(campo_base))
    if base and not es_detalle_visual_efimero(base) and (permitir_sobrescribir_base or not str(existente.get(campo_base) or "").strip()):
        if existente.get(campo_base) != base:
            existente[campo_base] = base
            cambiado = True
    lista_in = incoming.get(campo_lista)
    if not isinstance(lista_in, (list, tuple)):
        return cambiado
    lista_ex = [dict(x) for x in (existente.get(campo_lista) or []) if isinstance(x, dict)]
    vistos = [normalizar_texto_visual(x.get(campo_texto)) for x in lista_ex]
    for item in lista_in:
        if len(lista_ex) >= MAX_EVENTOS_VISUALES:
            break
        texto = _texto_evento(item, campo_texto)
        norm = normalizar_texto_visual(texto)
        if es_detalle_visual_efimero(texto) or _es_duplicado(norm, vistos):
            continue
        lista_ex.append({campo_texto: texto, "desde_capitulo": _desde_capitulo(item, cap_num)})
        vistos.append(norm)
        cambiado = True
    if cambiado and lista_ex:
        existente[campo_lista] = lista_ex
    return cambiado


def fusionar_visual_personaje(
    existente: Dict[str, Any], incoming: Dict[str, Any], cap_num: int = 0, permitir_sobrescribir_base: bool = False,
) -> bool:
    """Backfill de `apariencia_visual` y fusión idempotente de `rasgos_evolutivos`. True si hubo cambio."""
    return _fusionar_visual(
        existente, incoming or {}, cap_num, permitir_sobrescribir_base,
        "apariencia_visual", "rasgos_evolutivos", "rasgo",
    )


def fusionar_visual_sitio(
    existente: Dict[str, Any], incoming: Dict[str, Any], cap_num: int = 0, permitir_sobrescribir_base: bool = False,
) -> bool:
    """Backfill de `descripcion_visual` y fusión idempotente de `cambios_visuales`. True si hubo cambio."""
    return _fusionar_visual(
        existente, incoming or {}, cap_num, permitir_sobrescribir_base,
        "descripcion_visual", "cambios_visuales", "detalle",
    )


def obtener_eventos_activos(lista_raw: Any, campo_texto: str, cap_stem: Optional[str], limite: int = 3) -> List[str]:
    """Textos con `desde_capitulo <= capítulo actual` (los más recientes, orden cronológico)."""
    if not isinstance(lista_raw, (list, tuple)):
        return []
    tope = resolver_limite_capitulo_visual(cap_stem)
    activos = [
        _texto_evento(it, campo_texto) for it in lista_raw
        if isinstance(it, dict) and _desde_capitulo(it, 0) <= tope
    ]
    activos = [a for a in activos if a]
    return activos[-max(0, int(limite)):] if limite > 0 else []


def resumir_visual_para_glosario(entidad: Dict[str, Any], tipo: str, cap_stem: Optional[str] = None) -> str:
    """Resumen compacto filtrado por capítulo para `[GLOSARIO ESTRUCTURADO]` ('' si no hay datos)."""
    if not isinstance(entidad, dict):
        return ""
    es_sitio = tipo == "sitio"
    campo_base, campo_lista, campo_texto = (
        ("descripcion_visual", "cambios_visuales", "detalle") if es_sitio else ("apariencia_visual", "rasgos_evolutivos", "rasgo")
    )
    tope_chars = MAX_CHARS_GLOSARIO_VISUAL_SITIO if es_sitio else MAX_CHARS_GLOSARIO_VISUAL_PERSONAJE
    partes = [limpiar_descripcion_visual(entidad.get(campo_base), tope_chars)]
    partes.extend(obtener_eventos_activos(entidad.get(campo_lista), campo_texto, cap_stem, 3))
    resumen = "; ".join(p for p in partes if p).replace("|", "/")
    if len(resumen) > tope_chars:
        resumen = resumen[: tope_chars - 3].rstrip() + "..."
    return resumen
