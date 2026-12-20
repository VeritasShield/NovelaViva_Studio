"""
core/ilustraciones_continuidad.py - Continuidad visual dinámica (lectura) para prompts de ilustración (<= 250 LOC).
Reconstruye SIEMPRE el prompt desde (escena, pie) -> idempotente. Nunca filtra `personalidad`/`rol` al generador de imagen.
"""

from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

from core.ia_entidades_visual import (
    MAX_CHARS_EVENTO_VISUAL,
    limpiar_descripcion_visual,
    normalizar_texto_visual,
    obtener_eventos_activos,
)
from core.ilustraciones_editorial import construir_prompt_nano_banana, listar_slots_ilustraciones

MAX_PERSONAJES_PROMPT: int = 4
MAX_SITIOS_PROMPT: int = 2
MAX_EVENTOS_PROMPT: int = 3
_GENERO_ETIQUETA = {"F": "mujer", "M": "hombre"}
_STOPWORDS_SITIO_GENERICAS = frozenset({
    "calle", "casa", "puerta", "sala", "cuarto", "camino", "ciudad", "bosque", "noche", "cielo", "lugar",
    "plaza", "pueblo", "tienda", "habitacion", "interior", "exterior", "mundo", "edificio", "callejon",
    "techo", "piso", "suelo", "ventana", "muro", "pared", "mesa", "silla",
})
_RE_ARTICULO_INICIAL = re.compile(r'^(?:el|la|los|las)\s+')


def _buscar(clave: str, textos: Tuple[str, str]) -> Optional[Tuple[int, int]]:
    """Primera aparición (prioridad, offset) de `clave` con límites de palabra en escena (0) o pie (1)."""
    patron = re.compile(rf'(?<!\w){re.escape(clave)}(?!\w)')
    for prioridad, texto in enumerate(textos):
        m = patron.search(texto)
        if m:
            return prioridad, m.start()
    return None


def _claves_personaje(pdata: Dict[str, Any], dueños_token: Dict[str, int]) -> List[str]:
    nombre = normalizar_texto_visual(pdata.get("nombre_mostrar"))
    candidatos = [nombre] if nombre else []
    for alias in pdata.get("alias") or []:
        a = normalizar_texto_visual(alias)
        if a and (len(a) >= 3 or a == nombre):
            candidatos.append(a)
    claves: List[str] = []
    for c in dict.fromkeys(candidatos):
        if " " not in c and dueños_token.get(c, 0) > 1:
            continue
        claves.append(c)
    return sorted(claves, key=len, reverse=True)


def _cue_personaje(pdata: Dict[str, Any], cap_stem: Optional[str]) -> str:
    """Género explícito + apariencia + rasgos activos. NUNCA personalidad/rol."""
    partes: List[str] = []
    etiqueta = _GENERO_ETIQUETA.get(str(pdata.get("genero") or "").strip().upper())
    if etiqueta:
        partes.append(etiqueta)
    apariencia = limpiar_descripcion_visual(pdata.get("apariencia_visual"), 160)
    if apariencia:
        partes.append(apariencia)
    for rasgo in obtener_eventos_activos(pdata.get("rasgos_evolutivos"), "rasgo", cap_stem, MAX_EVENTOS_PROMPT):
        partes.append(limpiar_descripcion_visual(rasgo, 90))
    if not partes:
        return ""
    nombre = limpiar_descripcion_visual(pdata.get("nombre_mostrar"), 60)
    return f"{nombre} ({'; '.join(partes)})"


def _detectar_personajes(
    textos: Tuple[str, str], db_personajes: Dict[str, Any], cap_stem: Optional[str],
) -> List[str]:
    dueños: Dict[str, int] = {}
    for pdata in db_personajes.values():
        if not isinstance(pdata, dict):
            continue
        toks = {normalizar_texto_visual(pdata.get("nombre_mostrar"))} | {normalizar_texto_visual(a) for a in pdata.get("alias") or []}
        for t in toks:
            if t and " " not in t:
                dueños[t] = dueños.get(t, 0) + 1
    hallados: List[Tuple[Tuple[int, int], str]] = []
    for pdata in db_personajes.values():
        if not isinstance(pdata, dict):
            continue
        mejor: Optional[Tuple[int, int]] = None
        for clave in _claves_personaje(pdata, dueños):
            pos = _buscar(clave, textos)
            if pos is not None and (mejor is None or pos < mejor):
                mejor = pos
        if mejor is not None:
            cue = _cue_personaje(pdata, cap_stem)
            if cue:
                hallados.append((mejor, cue))
    hallados.sort(key=lambda x: x[0])
    return [cue for _, cue in hallados[:MAX_PERSONAJES_PROMPT]]


def _claves_sitio(sdata: Dict[str, Any]) -> List[str]:
    crudas = [sdata.get("subtitulo_escena"), sdata.get("titulo_ornamental"), *(sdata.get("nombres_clave") or [])]
    variantes: List[str] = []
    for cruda in crudas:
        n = normalizar_texto_visual(cruda)
        if not n:
            continue
        for v in dict.fromkeys([n, _RE_ARTICULO_INICIAL.sub("", n)]):
            if " " not in v and (len(v) < 4 or v in _STOPWORDS_SITIO_GENERICAS):
                continue
            variantes.append(v)
    return sorted(dict.fromkeys(variantes), key=len, reverse=True)


def _cue_sitio(sid: str, sdata: Dict[str, Any], cap_stem: Optional[str]) -> str:
    desc = limpiar_descripcion_visual(sdata.get("descripcion_visual"), 160)
    cambios = [
        limpiar_descripcion_visual(c, MAX_CHARS_EVENTO_VISUAL)
        for c in obtener_eventos_activos(sdata.get("cambios_visuales"), "detalle", cap_stem, MAX_EVENTOS_PROMPT)
    ]
    if not desc and not cambios:
        return ""
    nombre = limpiar_descripcion_visual(sdata.get("subtitulo_escena") or sdata.get("titulo_ornamental") or sid.replace("_", " "), 60)
    partes = [p for p in (desc, f"elementos fijos: {', '.join(cambios)}" if cambios else "") if p]
    return f"{nombre} ({'; '.join(partes)})"


def _detectar_sitios(textos: Tuple[str, str], db_sitios: Dict[str, Any], cap_stem: Optional[str]) -> List[str]:
    sitios = db_sitios.get("sitios", {}) if isinstance(db_sitios, dict) else {}
    hallados: List[Tuple[Tuple[int, int], str]] = []
    for sid, sdata in (sitios.items() if isinstance(sitios, dict) else []):
        if not isinstance(sdata, dict):
            continue
        cue = _cue_sitio(sid, sdata, cap_stem)  # Pre-filtro: solo sitios con contenido visual activo
        if not cue:
            continue
        mejor: Optional[Tuple[int, int]] = None
        for clave in _claves_sitio(sdata):
            pos = _buscar(clave, textos)
            if pos is not None and (mejor is None or pos < mejor):
                mejor = pos
        if mejor is not None:
            hallados.append((mejor, cue))
    hallados.sort(key=lambda x: x[0])
    return [cue for _, cue in hallados[:MAX_SITIOS_PROMPT]]


def construir_prompt_ilustracion_con_continuidad(
    escena: str, pie: str = "", db_personajes: Optional[Dict[str, Any]] = None,
    db_sitios: Optional[Dict[str, Any]] = None, cap_stem: Optional[str] = None,
) -> Tuple[str, Dict[str, List[str]]]:
    """Prompt reconstruido desde (escena, pie); sin coincidencias devuelve el prompt base byte a byte."""
    textos = (normalizar_texto_visual(escena), normalizar_texto_visual(pie))
    cues_p = _detectar_personajes(textos, db_personajes, cap_stem) if isinstance(db_personajes, dict) else []
    cues_s = _detectar_sitios(textos, db_sitios or {}, cap_stem)
    if not cues_p and not cues_s:
        return construir_prompt_nano_banana(escena, pie), {"personajes": [], "sitios": []}
    partes = [construir_prompt_nano_banana(escena, "")]
    if cues_p:
        partes.append(f"Continuidad de personajes: {'; '.join(cues_p)}.")
    if cues_s:
        partes.append(f"Continuidad del escenario: {'; '.join(cues_s)}.")
    pie_limpio = re.sub(r'\s+', ' ', str(pie or "")).strip()
    if pie_limpio:
        partes.append(f"Atmósfera clave: {pie_limpio}.")
    return " ".join(partes), {"personajes": cues_p, "sitios": cues_s}


def enriquecer_slots_con_continuidad(
    slots: List[Dict[str, Any]], cap_stem: Optional[str],
    db_personajes: Optional[Dict[str, Any]] = None, db_sitios: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Copia los slots con `prompt_nano_banana` enriquecido (idempotente) y `continuidad_entidades`."""
    salida: List[Dict[str, Any]] = []
    for slot in slots or []:
        nuevo = dict(slot)
        escena = str(slot.get("escena") or "").strip()
        if escena:
            prompt, meta = construir_prompt_ilustracion_con_continuidad(
                escena, str(slot.get("pie") or ""), db_personajes, db_sitios, cap_stem,
            )
            if meta["personajes"] or meta["sitios"] or not str(nuevo.get("prompt_nano_banana") or "").strip():
                nuevo["prompt_nano_banana"] = prompt
            nuevo["continuidad_entidades"] = meta
        salida.append(nuevo)
    return salida


def listar_slots_con_continuidad(
    novel_dir: Path, cap_stem: str, slug: Optional[str] = None,
    db_personajes: Optional[Dict[str, Any]] = None, db_sitios: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Lista ranuras del manifest enriqueciendo cada prompt en lectura ($0 COP)."""
    slots = listar_slots_ilustraciones(novel_dir, cap_stem, slug=slug)
    return enriquecer_slots_con_continuidad(slots, cap_stem, db_personajes=db_personajes, db_sitios=db_sitios)
