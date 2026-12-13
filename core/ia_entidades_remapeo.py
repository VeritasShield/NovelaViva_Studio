"""
core/ia_entidades_remapeo.py - Extracción de deltas ⟦PROPUESTA_ENTIDAD⟧ y remapeo/degradación inline (<= 350 LOC).
SRP: Parsing limpio de payloads JSON y sustitución segura de ⟦H:...⟧ / ⟦P:...|...⟧ sobre el texto traducido.
"""

import json
import logging
import re
from typing import Any, Dict, List, Tuple

from core.ia_entidades_dedup import normalizar_slug_entidad
from core.parser_modelos import PATRON_PROPUESTA_ENTIDAD

logger = logging.getLogger("NovelaViva.EntidadesRemapeo")

_TRAD_COMILLAS_JSON = str.maketrans("«»“”‘’", '""""\'\'')
_ROLES_H_ESPECIALES = frozenset({"anonimo", "anónimo", "anonymous", "desconocido", "unknown", "incierto"})
_RE_TAG_ENTIDAD_CUALQUIERA = re.compile(r'⟦PROPUESTA_ENTIDAD:[^⟧]*⟧')
_RE_MARCADOR_PROP_INI = re.compile(r'⟦PROPUESTA_ENTIDAD:')
_RE_TAG_H_INLINE = re.compile(r'⟦H:([^⟧]+)⟧')
_RE_TAG_P_INLINE = re.compile(r'⟦P:([^⟧|]+)\|([^⟧]*)⟧')


def extraer_y_limpiar_deltas_entidades(texto: str) -> Tuple[str, List[Dict[str, Any]], int]:
    """Extrae y elimina ⟦PROPUESTA_ENTIDAD:...⟧ (incluidas malformadas) de la respuesta LLM."""
    if not texto or "PROPUESTA_ENTIDAD" not in texto:
        return texto or "", [], 0
    total_markers = len(_RE_MARCADOR_PROP_INI.findall(texto))
    deltas: List[Dict[str, Any]] = []
    for m in PATRON_PROPUESTA_ENTIDAD.finditer(texto):
        try:
            raw_j = m.group("propuesta").translate(_TRAD_COMILLAS_JSON)
            parsed = json.loads(raw_j)
            if isinstance(parsed, dict):
                deltas.append(parsed)
        except Exception as err:
            logger.warning(f"[UnifiedEntities] Delta malformado descartado: {err}")
    malformadas = max(0, total_markers - len(deltas))
    limpio = _RE_TAG_ENTIDAD_CUALQUIERA.sub("", texto)
    limpio = re.sub(r'⟦PROPUESTA_ENTIDAD:[^\n]*', '', limpio)
    limpio = re.sub(r'\n{3,}', '\n\n', limpio).strip()
    return limpio, deltas, malformadas


def remapear_slugs_entidades_en_texto(
    texto: str, mapa_remap: Dict[str, str], db_personajes: Dict[str, Any]
) -> Tuple[str, int]:
    """Remapea slugs duplicados a IDs canónicos y degrada slugs no registrados sin filtrar markup."""
    if not texto or ("⟦H:" not in texto and "⟦P:" not in texto):
        return texto or "", 0
    valid_by_norm = {normalizar_slug_entidad(pid): pid for pid in (db_personajes or {}) if normalizar_slug_entidad(pid)}
    remaps = 0

    def _sub_h(m: re.Match) -> str:
        nonlocal remaps
        raw_id = m.group(1).strip()
        if raw_id.lower() in _ROLES_H_ESPECIALES:
            return m.group(0)
        norm = normalizar_slug_entidad(raw_id)
        if norm in mapa_remap:
            remaps += 1
            return f"⟦H:{mapa_remap[norm]}⟧"
        if raw_id in (db_personajes or {}):
            return m.group(0)
        if norm in valid_by_norm:
            remaps += 1
            return f"⟦H:{valid_by_norm[norm]}⟧"
        remaps += 1
        return "⟦H:desconocido⟧"

    def _sub_p(m: re.Match) -> str:
        nonlocal remaps
        raw_id, cuerpo = m.group(1).strip(), m.group(2)
        norm = normalizar_slug_entidad(raw_id)
        if norm in mapa_remap:
            remaps += 1
            return f"⟦P:{mapa_remap[norm]}|{cuerpo}⟧"
        if raw_id in (db_personajes or {}):
            return m.group(0)
        if norm in valid_by_norm:
            remaps += 1
            return f"⟦P:{valid_by_norm[norm]}|{cuerpo}⟧"
        remaps += 1
        return f"<em>{cuerpo}</em>"

    out = _RE_TAG_H_INLINE.sub(_sub_h, texto)
    out = _RE_TAG_P_INLINE.sub(_sub_p, out)
    return out, remaps
