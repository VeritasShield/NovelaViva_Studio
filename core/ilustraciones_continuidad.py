"""
core/ilustraciones_continuidad.py - Continuidad visual dinámica (lectura) para prompts de ilustración (<= 270 LOC).
Reconstruye SIEMPRE el prompt desde (escena, pie) -> idempotente. Nunca filtra `personalidad`/`rol`.
Emite además metadatos estructurados `continuidad_personajes_meta` / `continuidad_sitios_meta` (sin regex).
"""

from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.ia_entidades_visual import (
    MAX_CHARS_ATUENDO_HABITUAL,
    MAX_CHARS_EVENTO_VISUAL,
    escena_omite_atuendo_habitual,
    limpiar_descripcion_visual,
    normalizar_texto_visual,
    obtener_eventos_activos,
)
from core.ia_glosario_matching import buscar_match_sitio_en_texto, construir_indice_sitios
from core.ilustraciones_editorial import construir_prompt_nano_banana, listar_slots_ilustraciones
from core.ilustraciones_escenario_filtro import es_escena_estrictamente_exterior, filtrar_elementos_fijos_por_escena, truncar_descripcion_clausula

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


def _limpiar_fragmento_cue(valor: Any, max_chars: int) -> str:
    """Limpia un fragmento de continuidad evitando puntuación terminal duplicada antes de `)`."""
    limpio = limpiar_descripcion_visual(valor, max_chars)
    return re.sub(r'(?<!\.\.)[.;,:]+$', '', limpio).strip()


def _cue_personaje(
    pid: str, pdata: Dict[str, Any], cap_stem: Optional[str], incluir_atuendo: bool = True,
) -> Tuple[str, Optional[Dict[str, str]]]:
    """Género explícito + anatomía + rasgos activos + `atuendo_habitual` opcional. NUNCA personalidad/rol."""
    partes: List[str] = []
    gen_code = str(pdata.get("genero") or "O").strip().upper()
    if gen_code not in ("M", "F", "N", "O"):
        gen_code = "O"
    etiqueta = _GENERO_ETIQUETA.get(gen_code)
    if etiqueta:
        partes.append(etiqueta)
    apariencia = _limpiar_fragmento_cue(pdata.get("apariencia_visual"), 160)
    if apariencia:
        partes.append(apariencia)
    for rasgo in obtener_eventos_activos(pdata.get("rasgos_evolutivos"), "rasgo", cap_stem, MAX_EVENTOS_PROMPT):
        r_limp = _limpiar_fragmento_cue(rasgo, 90)
        if r_limp:
            partes.append(r_limp)
    if incluir_atuendo:
        atuendo = _limpiar_fragmento_cue(pdata.get("atuendo_habitual"), MAX_CHARS_ATUENDO_HABITUAL)
        if atuendo:
            partes.append(f"atuendo: {atuendo}")
    if not partes:
        return "", None
    nombre = _limpiar_fragmento_cue(pdata.get("nombre_mostrar") or pid, 60)
    cue = f"{nombre} ({'; '.join(partes)})"
    return cue, {"id": str(pid), "nombre": nombre, "genero": gen_code, "resumen": cue}


def _detectar_personajes(
    textos: Tuple[str, str], db_personajes: Dict[str, Any], cap_stem: Optional[str], incluir_atuendo: bool = True,
) -> Tuple[List[str], List[Dict[str, str]]]:
    dueños: Dict[str, int] = {}
    for pdata in db_personajes.values():
        if not isinstance(pdata, dict):
            continue
        toks = {normalizar_texto_visual(pdata.get("nombre_mostrar"))} | {normalizar_texto_visual(a) for a in pdata.get("alias") or []}
        for t in toks:
            if t and " " not in t:
                dueños[t] = dueños.get(t, 0) + 1
    hallados: List[Tuple[Tuple[int, int], str, Dict[str, str]]] = []
    for pid, pdata in db_personajes.items():
        if not isinstance(pdata, dict):
            continue
        mejor: Optional[Tuple[int, int]] = None
        for clave in _claves_personaje(pdata, dueños):
            pos = _buscar(clave, textos)
            if pos is not None and (mejor is None or pos < mejor):
                mejor = pos
        if mejor is not None:
            cue, meta = _cue_personaje(pid, pdata, cap_stem, incluir_atuendo=incluir_atuendo)
            if cue and meta:
                hallados.append((mejor, cue, meta))
    hallados.sort(key=lambda x: x[0])
    top = hallados[:MAX_PERSONAJES_PROMPT]
    return [c for _, c, _ in top], [m for _, _, m in top]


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


def _cue_sitio(sid: str, sdata: Dict[str, Any], cap_stem: Optional[str], *, solo_exterior: bool = False) -> Tuple[str, Optional[Dict[str, str]]]:
    desc = truncar_descripcion_clausula(sdata.get("descripcion_visual"), 160)
    cambios = [
        _limpiar_fragmento_cue(c, MAX_CHARS_EVENTO_VISUAL)
        for c in obtener_eventos_activos(sdata.get("cambios_visuales"), "detalle", cap_stem, MAX_EVENTOS_PROMPT)
    ]
    cambios = filtrar_elementos_fijos_por_escena([c for c in cambios if c], solo_exterior)
    if not desc and not cambios:
        return "", None
    nombre = _limpiar_fragmento_cue(sdata.get("subtitulo_escena") or sdata.get("titulo_ornamental") or sid, 60)
    partes = [p for p in (desc, f"elementos fijos: {', '.join(cambios)}" if cambios else "") if p]
    cue = f"{nombre} ({'; '.join(partes)})"
    return cue, {"id": str(sid), "nombre": nombre, "resumen": cue}


def _detectar_sitios(
    textos: Tuple[str, str], db_sitios: Dict[str, Any], cap_stem: Optional[str],
    *, db_personajes: Optional[Dict[str, Any]] = None, personajes_activos_ids: Optional[Set[str]] = None,
) -> Tuple[List[str], List[Dict[str, str]]]:
    sitios = db_sitios.get("sitios", db_sitios) if isinstance(db_sitios, dict) else {}
    if not isinstance(sitios, dict) or not sitios:
        return [], []
    indice_sitios = construir_indice_sitios(sitios, db_personajes or {})
    activos = personajes_activos_ids or set()
    solo_ext = es_escena_estrictamente_exterior(textos[0], textos[1])
    hallados: List[Tuple[Tuple[int, int], str, Dict[str, str]]] = []
    for sid, sdata in sitios.items():
        if not isinstance(sdata, dict):
            continue
        cue, meta = _cue_sitio(sid, sdata, cap_stem, solo_exterior=solo_ext)
        if not cue or not meta:
            continue
        mejor = buscar_match_sitio_en_texto(
            sid, sdata, textos, indice_sitios, activos, claves_directas=_claves_sitio(sdata),
        )
        if mejor is not None:
            hallados.append((mejor, cue, meta))
    hallados.sort(key=lambda x: x[0])
    top = hallados[:MAX_SITIOS_PROMPT]
    return [c for _, c, _ in top], [m for _, _, m in top]


def _enmascarar_sitios_en_textos(
    textos: Tuple[str, str], sitios_map: Dict[str, Any], sitios_ids: List[str],
) -> Tuple[str, str]:
    """Enmascara títulos/claves directas de sitios ya detectados (NFKD lower, mayor longitud primero)."""
    claves: List[str] = []
    for sid in sitios_ids:
        sdata = sitios_map.get(sid)
        if isinstance(sdata, dict):
            claves.extend(_claves_sitio(sdata))
    if not claves:
        return textos
    unicas = sorted(dict.fromkeys(claves), key=len, reverse=True)
    esc, pie = textos
    for cl in unicas:
        pat = re.compile(rf'(?<!\w){re.escape(cl)}(?!\w)')
        esc = pat.sub(lambda m: " " * len(m.group(0)), esc)
        pie = pat.sub(lambda m: " " * len(m.group(0)), pie)
    return esc, pie


def construir_continuidad_slot_detallada(
    escena: str, pie: str = "", db_personajes: Optional[Dict[str, Any]] = None,
    db_sitios: Optional[Dict[str, Any]] = None, cap_stem: Optional[str] = None,
) -> Tuple[str, Dict[str, List[str]], List[Dict[str, str]], List[Dict[str, str]]]:
    """Construye prompt enriquecido + strings compatibles + metadatos estructurados por entidad."""
    textos = (normalizar_texto_visual(escena), normalizar_texto_visual(pie))
    incluir_atuendo = not escena_omite_atuendo_habitual(textos[0], textos[1])
    cues_p, meta_p = (
        _detectar_personajes(textos, db_personajes, cap_stem, incluir_atuendo=incluir_atuendo)
        if isinstance(db_personajes, dict) else ([], [])
    )
    activos_p = {m["id"] for m in meta_p}
    cues_s, meta_s = _detectar_sitios(
        textos, db_sitios or {}, cap_stem, db_personajes=db_personajes, personajes_activos_ids=activos_p,
    )
    if meta_s and isinstance(db_personajes, dict):
        sitios_map = db_sitios.get("sitios", db_sitios) if isinstance(db_sitios, dict) else {}
        textos_p = _enmascarar_sitios_en_textos(textos, sitios_map if isinstance(sitios_map, dict) else {}, [m["id"] for m in meta_s])
        cues_p, meta_p = _detectar_personajes(textos_p, db_personajes, cap_stem, incluir_atuendo=incluir_atuendo)
    if not cues_p and not cues_s:
        return construir_prompt_nano_banana(escena, pie), {"personajes": [], "sitios": []}, [], []
    partes = [construir_prompt_nano_banana(escena, "")]
    if cues_p:
        partes.append(f"Continuidad de personajes: {'; '.join(cues_p)}.")
    if cues_s:
        partes.append(f"Continuidad del escenario: {'; '.join(cues_s)}.")
    pie_limpio = re.sub(r'\s+', ' ', str(pie or "")).strip().rstrip(".")
    if pie_limpio:
        partes.append(f"Atmósfera clave: {pie_limpio}.")
    return " ".join(partes), {"personajes": cues_p, "sitios": cues_s}, meta_p, meta_s


def construir_prompt_ilustracion_con_continuidad(
    escena: str, pie: str = "", db_personajes: Optional[Dict[str, Any]] = None,
    db_sitios: Optional[Dict[str, Any]] = None, cap_stem: Optional[str] = None,
) -> Tuple[str, Dict[str, List[str]]]:
    """Prompt reconstruido desde (escena, pie); interfaz retrocompatible para Wave A."""
    prompt, meta, _, _ = construir_continuidad_slot_detallada(
        escena, pie, db_personajes=db_personajes, db_sitios=db_sitios, cap_stem=cap_stem,
    )
    return prompt, meta


def detectar_ids_continuidad_slot(
    escena: str, pie: str = "", db_personajes: Optional[Dict[str, Any]] = None,
    db_sitios: Optional[Dict[str, Any]] = None, cap_stem: Optional[str] = None,
) -> Tuple[List[str], List[str]]:
    """Retorna únicamente `(personajes_ids, sitios_ids)` compactos para auditoría JSON."""
    _, _, meta_p, meta_s = construir_continuidad_slot_detallada(
        escena, pie, db_personajes=db_personajes, db_sitios=db_sitios, cap_stem=cap_stem,
    )
    return [m["id"] for m in meta_p], [m["id"] for m in meta_s]


def enriquecer_slots_con_continuidad(
    slots: List[Dict[str, Any]], cap_stem: Optional[str],
    db_personajes: Optional[Dict[str, Any]] = None, db_sitios: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Copia los slots con `prompt_nano_banana` enriquecido, strings legacy y arrays `*_meta`."""
    salida: List[Dict[str, Any]] = []
    for slot in slots or []:
        nuevo = dict(slot)
        escena = str(slot.get("escena") or "").strip()
        if escena:
            prompt, meta, meta_p, meta_s = construir_continuidad_slot_detallada(
                escena, str(slot.get("pie") or ""), db_personajes, db_sitios, cap_stem,
            )
            if meta["personajes"] or meta["sitios"] or not str(nuevo.get("prompt_nano_banana") or "").strip():
                nuevo["prompt_nano_banana"] = prompt
            nuevo["continuidad_entidades"] = meta
            nuevo["continuidad_personajes_meta"] = meta_p
            nuevo["continuidad_sitios_meta"] = meta_s
        salida.append(nuevo)
    return salida


def listar_slots_con_continuidad(
    novel_dir: Path, cap_stem: str, slug: Optional[str] = None,
    db_personajes: Optional[Dict[str, Any]] = None, db_sitios: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Lista ranuras del manifest enriqueciendo cada prompt en lectura ($0 COP)."""
    slots = listar_slots_ilustraciones(novel_dir, cap_stem, slug=slug)
    return enriquecer_slots_con_continuidad(slots, cap_stem, db_personajes=db_personajes, db_sitios=db_sitios)
