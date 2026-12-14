"""
core/ia_entidades_rescate.py - Red de seguridad de arranque en frío (0 personajes) para modo unificado (<= 350 LOC).
SRP: Nivel A (rescate de tags inline con evidencia de nombre propio) y Nivel B (fallback determinista sin polución).
"""

from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Set

from core.ia_arquetipos_paleta import asignar_arquetipo_unico, generar_css_alias
from core.ia_descubrimiento_offline import DescubridorOffline
from core.ia_entidades_dedup import (
    buscar_personaje_canonico,
    leer_entidades_rechazadas,
    normalizar_slug_entidad,
)
from core.ia_purga_entidades import (
    CONECTORES_NOMBRE_INTERMEDIOS,
    es_nombre_valido,
    get_falsos_amigos,
    purgar_entidades_polucionadas,
)

MAX_RESCATE_INLINE_POR_LOTE: int = 4
MAX_RESCATE_COLD_START: int = 4
_ROLES_H_ESPECIALES = frozenset({"anonimo", "anónimo", "anonymous", "desconocido", "unknown", "incierto"})
_PARTICULAS_NOMBRE = CONECTORES_NOMBRE_INTERMEDIOS | frozenset({"al", "of", "the", "von", "van"})
_RE_BLOQUE_DIV = re.compile(r'<div\b[^>]*>.*?</div>|<figure\b[^>]*>.*?</figure>', re.IGNORECASE | re.DOTALL)
_RE_TAG_HTML = re.compile(r'<[^>]+>')
_RE_TAG_H_INLINE = re.compile(r'⟦H:([^⟧]+)⟧')
_RE_TAG_P_INLINE = re.compile(r'⟦P:([^⟧|]+)\|([^⟧]*)⟧')
_RE_TAG_CUALQUIERA_UNWRAP = re.compile(r'⟦(?:P|FX):[^⟧|]*\|([^⟧]*)⟧')
_RE_TAG_RESIDUAL = re.compile(r'⟦[^⟧]*⟧')
_MAPA_TILDE = {"a": "[aáàä]", "e": "[eéèë]", "i": "[iíìï]", "o": "[oóòö]", "u": "[uúùü]", "n": "[nñ]"}


def limpiar_markup_para_analisis(texto: str) -> str:
    """Elimina bloques HTML/SVG y marcadores inline preservando el texto narrativo limpio."""
    if not texto:
        return ""
    limpio = _RE_BLOQUE_DIV.sub(" ", texto)
    limpio = _RE_TAG_CUALQUIERA_UNWRAP.sub(r'\1', limpio)
    limpio = _RE_TAG_RESIDUAL.sub(" ", limpio)
    limpio = _RE_TAG_HTML.sub(" ", limpio)
    return re.sub(r'[ \t]{2,}', ' ', limpio).strip()


def _patron_token_tolerante(tok: str) -> str:
    return "".join(_MAPA_TILDE.get(ch, re.escape(ch)) for ch in tok)


def _es_ocurrencia_medio_oracion(texto: str, pos_inicio: int) -> bool:
    pref = texto[:pos_inicio].rstrip()
    if not pref:
        return False
    ultimo = pref[-1]
    if ultimo in ".!?\n¡¿…«\"'([":
        return False
    if ultimo in "—–":
        linea_prev = texto[max(0, texto.rfind("\n", 0, pos_inicio) + 1):pos_inicio].strip()
        return bool(re.search(r'[A-Za-zÁÉÍÓÚáéíóúÑñ0-9]\s*[—–]\s*$', linea_prev))
    return True


def _buscar_nombre_propio_medio_oracion(slug_norm: str, prosa: str) -> Optional[str]:
    """Busca evidencia de nombre propio real (no sustantivo común al inicio de oración)."""
    tokens = [t for t in slug_norm.split("_") if t]
    if not tokens or not prosa:
        return None
    if len(tokens) == 1:
        tok = tokens[0]
        if len(tok) < 3:
            return None
        pat_low = _patron_token_tolerante(tok)
        if re.search(rf'\b(?:el|la|los|las|un|una|este|esta|ese|esa|aquel|aquella|su|mi|tu|the|a|an)\s+{pat_low}\b', prosa):
            return None
    partes_pat = [_patron_token_tolerante(t) for t in tokens]
    pat_busq = re.compile(rf'\b({" ".join(partes_pat)})\b', re.IGNORECASE)
    for m in pat_busq.finditer(prosa):
        cand = " ".join(m.group(1).split())
        palabras = cand.split()
        if not all((p.lower() in _PARTICULAS_NOMBRE and 0 < i < len(palabras) - 1) or (p[0].isupper()) for i, p in enumerate(palabras)):
            continue
        if _es_ocurrencia_medio_oracion(prosa, m.start()):
            return cand
    return None


def _inferir_genero_contexto(nombre: str, prosa: str) -> str:
    entorno = " ".join(
        m.group(0).lower()
        for m in re.finditer(rf'.{{0,90}}\b{re.escape(nombre)}\b.{{0,90}}', prosa, re.IGNORECASE)
    )
    fc = len(re.findall(r'\b(ella|her|she|mujer|chica|dama|cazadora|señora|señorita)\b', entorno))
    mc = len(re.findall(r'\b(él|his|he|him|hombre|joven|muchacho|señor|caballero|anciano|dragón)\b', entorno))
    return "F" if fc > mc else ("M" if mc > fc else "O")


def _registrar_personaje_rescatado(
    ent_id: str, nombre: str, genero: str, aliases: List[str], rol: str,
    db_personajes: Dict[str, Any], emojis_usados: Set[str], colores_usados: Set[str],
    slug: Optional[str], repositorio: Optional[Any],
) -> None:
    estilo = asignar_arquetipo_unico(nombre, rol, emojis_usados, colores_usados)
    emojis_usados.add(estilo["emoji"])
    colores_usados.add(estilo["texto"])
    datos_p = {
        "nombre_mostrar": nombre, "alias": aliases or [nombre], "genero": genero,
        "es_protagonista_1ra_persona": False, "emoji": estilo["emoji"],
        "css_alias": generar_css_alias(ent_id), "color_texto": estilo["texto"],
        "color_fondo": estilo["fondo"], "color_borde": estilo["borde"],
        "fuente_especial": "Cinzel", "personalidad": rol,
    }
    db_personajes[ent_id] = datos_p
    if repositorio and slug:
        repositorio.actualizar_o_crear_personaje(slug, ent_id, datos_p, proteger_existente=True)


def rescatar_entidades_desde_tags_inline(
    texto_limpio: str, mapa_remap: Dict[str, str], db_personajes: Dict[str, Any],
    *, slugs_evaluados: Optional[Iterable[str]] = None, slug: Optional[str] = None,
    repositorio: Optional[Any] = None, novel_dir: Optional[Path] = None,
    rechazados: Optional[Iterable[str]] = None,
) -> int:
    """Nivel A: rescata tags ⟦H:slug⟧ / ⟦P:slug|...⟧ omitidos de PROPUESTA_ENTIDAD si tienen evidencia real en prosa."""
    if not texto_limpio or ("⟦H:" not in texto_limpio and "⟦P:" not in texto_limpio):
        return 0
    candidatos_raw: List[str] = []
    for regex in (_RE_TAG_H_INLINE, _RE_TAG_P_INLINE):
        for m in regex.finditer(texto_limpio):
            s_norm = normalizar_slug_entidad(m.group(1))
            if s_norm and s_norm not in candidatos_raw:
                candidatos_raw.append(s_norm)
    if not candidatos_raw:
        return 0

    prosa = limpiar_markup_para_analisis(texto_limpio)
    lista_rech = list(rechazados) if rechazados is not None else leer_entidades_rechazadas(novel_dir)
    rech_norm = {normalizar_slug_entidad(r) for r in lista_rech if normalizar_slug_entidad(r)}
    eval_norm = {normalizar_slug_entidad(s) for s in (slugs_evaluados or ()) if normalizar_slug_entidad(s)}
    existentes_norm = {normalizar_slug_entidad(pid) for pid in db_personajes if normalizar_slug_entidad(pid)}
    falsos = get_falsos_amigos()
    emojis_usados = {p.get("emoji") for p in db_personajes.values() if isinstance(p, dict) and p.get("emoji")}
    colores_usados = {p.get("color_texto") for p in db_personajes.values() if isinstance(p, dict) and p.get("color_texto")}

    rescatadas = 0
    for s_norm in candidatos_raw:
        if rescatadas >= MAX_RESCATE_INLINE_POR_LOTE:
            break
        if s_norm in _ROLES_H_ESPECIALES or s_norm in existentes_norm or s_norm in mapa_remap:
            continue
        if s_norm in eval_norm or s_norm in rech_norm or s_norm.replace("_", " ") in falsos:
            continue
        nombre_real = _buscar_nombre_propio_medio_oracion(s_norm, prosa)
        if not nombre_real or nombre_real.lower() in falsos:
            continue
        canon_pid = buscar_personaje_canonico(s_norm, nombre_real, [nombre_real], db_personajes)
        if canon_pid:
            mapa_remap[s_norm] = canon_pid
            continue
        genero = _inferir_genero_contexto(nombre_real, prosa)
        rol = "Personaje rescatado por tag inline verificado"
        purged, _ = purgar_entidades_polucionadas({s_norm: {"nombre_mostrar": nombre_real, "alias": [nombre_real], "genero": genero, "personalidad": rol}})
        if s_norm not in purged or not es_nombre_valido(nombre_real, texto_completo=prosa):
            continue
        _registrar_personaje_rescatado(s_norm, nombre_real, genero, [nombre_real], rol, db_personajes, emojis_usados, colores_usados, slug, repositorio)
        existentes_norm.add(s_norm)
        rescatadas += 1
    return rescatadas


def rescatar_cold_start_offline(
    texto_limpio: str, db_personajes: Dict[str, Any], *, slug: Optional[str] = None,
    repositorio: Optional[Any] = None, novel_dir: Optional[Path] = None,
    rechazados: Optional[Iterable[str]] = None,
) -> int:
    """Nivel B: recuperación determinista estricta únicamente cuando el capítulo queda con 0 personajes."""
    if db_personajes or not texto_limpio or not texto_limpio.strip():
        return 0
    prosa = limpiar_markup_para_analisis(texto_limpio)
    if not prosa:
        return 0
    lista_rech = list(rechazados) if rechazados is not None else leer_entidades_rechazadas(novel_dir)
    rech_norm = {normalizar_slug_entidad(r) for r in lista_rech if normalizar_slug_entidad(r)}
    descubiertas = DescubridorOffline.descubrir_entidades_offline(prosa, set(), db_personajes=db_personajes)
    emojis_usados: Set[str] = set()
    colores_usados: Set[str] = set()
    rescatadas = 0
    for ent in descubiertas:
        if rescatadas >= MAX_RESCATE_COLD_START:
            break
        ent_id = normalizar_slug_entidad(ent.id)
        if not ent_id or ent_id in _ROLES_H_ESPECIALES or ent_id in rech_norm or ent_id in db_personajes:
            continue
        if normalizar_slug_entidad(ent.nombre_mostrar) in rech_norm:
            continue
        if buscar_personaje_canonico(ent_id, ent.nombre_mostrar, list(ent.alias or []), db_personajes, genero=ent.genero):
            continue
        cand_p = {"nombre_mostrar": ent.nombre_mostrar, "alias": list(ent.alias or [ent.nombre_mostrar]), "genero": ent.genero, "personalidad": ent.personalidad}
        purged, _ = purgar_entidades_polucionadas({ent_id: cand_p})
        if ent_id not in purged or not es_nombre_valido(ent.nombre_mostrar, texto_completo=prosa):
            continue
        _registrar_personaje_rescatado(ent_id, ent.nombre_mostrar, ent.genero, list(ent.alias or [ent.nombre_mostrar]), ent.personalidad, db_personajes, emojis_usados, colores_usados, slug, repositorio)
        rescatadas += 1
    return rescatadas
