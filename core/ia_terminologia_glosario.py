"""
core/ia_terminologia_glosario.py - Rangos de poder (tier 1..5) y glosario EN->ES ligero (<= 240 LOC).
Persiste opcionalmente `rangos` y `glosario_terminos` en db_sitios_y_sistemas.json preservando
paridad exacta `{"sitios": {}, "cajas_especiales": {}}` cuando están vacíos (Zero-State {}).
"""

import re
from typing import Any, Dict, List, Optional, Set

from core.ia_entidades_dedup import limpiar_lista_cadenas, normalizar_slug_entidad
from core.ia_glosario_matching import normalizar_busqueda
from core.ia_terminologia_store import (
    MAX_CLAVES_SISTEMA,
    _clamp_tier,
    _fusionar_lista_unica,
    actualizar_o_crear_sistema_atomico,
    buscar_sistema_canonico,
    eliminar_sistema_atomico,
    es_clave_rango_valida,
    formatear_rangos_y_terminos_glosario,
    fusionar_entrada_sistema,
)

CATEGORIAS_TERMINO_VALIDAS = frozenset({"faccion", "artefacto", "organizacion", "concepto"})
MAX_CHARS_NOMBRE_SISTEMA = 80

_STOPWORDS_TERMINOLOGIA = frozenset({
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "en", "por", "para",
    "con", "sin", "sobre", "tras", "entre", "hasta", "desde", "que", "quien", "como", "cuando",
    "donde", "pero", "mas", "muy", "todo", "toda", "todos", "todas", "otro", "otra", "este",
    "esta", "eso", "esa", "aquel", "aqui", "alli", "ahora", "antes", "despues", "siempre",
    "nunca", "algo", "nada", "alguien", "nadie", "esto", "mismo", "misma", "cosa", "cosas",
    "lugar", "parte", "modo", "forma", "tiempo", "vida", "mundo", "gente", "persona", "hombre",
    "mujer", "dijo", "hizo", "estaba", "estaban", "habia", "habian", "era", "eran", "fue",
    "fueron", "tiene", "tienen", "puede", "pueden", "quiero", "quiere", "sabe", "saben",
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "under", "some",
    "any", "all", "one", "two", "very", "just", "now", "then", "here", "there", "thing",
    "place", "time", "life", "world", "people", "person", "man", "woman", "said", "made",
    "was", "were", "had", "has", "have", "can", "could", "will", "would", "what", "when",
})


def _limpiar_etiqueta(valor: Any, max_chars: int = MAX_CHARS_NOMBRE_SISTEMA) -> str:
    txt = re.sub(r'\s+', ' ', str(valor or "")).strip()
    return txt[:max_chars].strip()


def _es_ruido_terminologico(texto: str, falsos: Optional[Set[str]] = None) -> bool:
    norm = normalizar_busqueda(texto)
    if len(norm) < 3:
        return True
    if norm in _STOPWORDS_TERMINOLOGIA:
        return True
    if falsos and norm in falsos:
        return True
    palabras = [p for p in re.findall(r'[a-z0-9]+', norm) if p]
    if not palabras or all(p in _STOPWORDS_TERMINOLOGIA for p in palabras):
        return True
    return False


def normalizar_rango(
    item: Dict[str, Any], rid: str = "", falsos: Optional[Set[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Valida y normaliza una entrada de rango de poder (`tier` 1..5)."""
    if not isinstance(item, dict):
        return None
    nombre = _limpiar_etiqueta(item.get("nombre_mostrar") or item.get("nombre") or rid.replace("_", " ").title())
    if not nombre or not es_clave_rango_valida(nombre) or _es_ruido_terminologico(nombre, falsos):
        return None
    tier = _clamp_tier(item.get("tier"), defecto=1)
    claves_raw = limpiar_lista_cadenas(item.get("claves") or item.get("alias"))
    claves: List[str] = []
    vistos: Set[str] = set()
    for c in [nombre, *claves_raw]:
        c_limp = _limpiar_etiqueta(c)
        c_norm = normalizar_busqueda(c_limp)
        if not es_clave_rango_valida(c_limp) or c_norm in _STOPWORDS_TERMINOLOGIA or c_norm in vistos:
            continue
        vistos.add(c_norm)
        claves.append(c_limp)
        if len(claves) >= MAX_CLAVES_SISTEMA:
            break
    if not claves:
        return None
    return {
        "nombre_mostrar": nombre,
        "tier": tier,
        "claves": claves,
        "categoria": "rango",
    }


def normalizar_termino(
    item: Dict[str, Any], tid: str = "", falsos: Optional[Set[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Valida y normaliza un término EN->ES ligero (sin estilo visual ni resaltado)."""
    if not isinstance(item, dict):
        return None
    termino_es = _limpiar_etiqueta(item.get("termino_es") or item.get("nombre_mostrar") or item.get("nombre") or "")
    if not termino_es or _es_ruido_terminologico(termino_es, falsos):
        return None
    claves_raw = limpiar_lista_cadenas(item.get("claves_origen") or item.get("claves") or item.get("alias"))
    term_norm = normalizar_busqueda(termino_es)
    claves_origen: List[str] = []
    vistos: Set[str] = set()
    tiene_par_distinto = False
    for c in claves_raw:
        c_limp = _limpiar_etiqueta(c)
        c_norm = normalizar_busqueda(c_limp)
        if len(c_norm) < 3 or c_norm in _STOPWORDS_TERMINOLOGIA or (falsos and c_norm in falsos) or c_norm in vistos:
            continue
        vistos.add(c_norm)
        claves_origen.append(c_limp)
        if c_norm != term_norm:
            tiene_par_distinto = True
        if len(claves_origen) >= MAX_CLAVES_SISTEMA:
            break

    es_multipalabra = len(termino_es.split()) >= 2
    es_propio_capitalizado = len(term_norm) >= 4 and termino_es[0].isupper()
    if not (es_multipalabra or tiene_par_distinto or es_propio_capitalizado):
        return None
    cat_raw = str(item.get("categoria") or "concepto").strip().lower()
    categoria = cat_raw if cat_raw in CATEGORIAS_TERMINO_VALIDAS else "concepto"
    return {
        "termino_es": termino_es,
        "claves_origen": claves_origen,
        "categoria": categoria,
    }


def preservar_claves_sistemas_opcionales(origen: Any, destino: Dict[str, Any]) -> Dict[str, Any]:
    """Copia `rangos` y `glosario_terminos` solo cuando no están vacíos (Zero-State {} exacto)."""
    if not isinstance(origen, dict):
        return destino
    raw_rangos = origen.get("rangos")
    if isinstance(raw_rangos, dict) and raw_rangos:
        limpios_r: Dict[str, Dict[str, Any]] = {}
        for rid, rdata in raw_rangos.items():
            slug_r = normalizar_slug_entidad(str(rid))
            norm_r = normalizar_rango(rdata, slug_r)
            if slug_r and norm_r:
                limpios_r[slug_r] = norm_r
        if limpios_r:
            destino["rangos"] = limpios_r
    raw_term = origen.get("glosario_terminos")
    if isinstance(raw_term, dict) and raw_term:
        limpios_t: Dict[str, Dict[str, Any]] = {}
        for tid, tdata in raw_term.items():
            slug_t = normalizar_slug_entidad(str(tid))
            norm_t = normalizar_termino(tdata, slug_t)
            if slug_t and norm_t:
                limpios_t[slug_t] = norm_t
        if limpios_t:
            destino["glosario_terminos"] = limpios_t
    return destino


def procesar_delta_rango_o_termino(
    item: Dict[str, Any], tipo: str, ent_id: str, db_sitios: Dict[str, Any],
    slug: Optional[str], repositorio: Optional[Any], stats: Dict[str, Any],
    rech_norm: Set[str], falsos: Set[str], max_auto: int = 8,
) -> None:
    """Ingiere deltas `tipo in ('rango', 'termino')` en `db_sitios_y_sistemas.json` con anti-polución."""
    es_rango = tipo == "rango"
    norm = normalizar_rango(item, ent_id, falsos=falsos) if es_rango else normalizar_termino(item, ent_id, falsos=falsos)
    etiqueta_key = "nombre_mostrar" if es_rango else "termino_es"
    seccion = "rangos" if es_rango else "glosario_terminos"
    if not norm or ent_id in rech_norm or normalizar_slug_entidad(norm[etiqueta_key]) in rech_norm:
        stats["descartadas"] += 1
        return
    mapa = db_sitios.get(seccion)
    canon_id = buscar_sistema_canonico(mapa, seccion, ent_id, norm)
    if canon_id is None and repositorio and slug and hasattr(repositorio, "leer_sitios_y_sistemas"):
        disco_mapa = (repositorio.leer_sitios_y_sistemas(slug) or {}).get(seccion)
        canon_disco = buscar_sistema_canonico(disco_mapa, seccion, ent_id, norm)
        if canon_disco and isinstance(disco_mapa, dict):
            mapa = db_sitios.setdefault(seccion, {})
            mapa[canon_disco] = dict(disco_mapa[canon_disco])
            canon_id = canon_disco
    if canon_id is not None and isinstance(mapa, dict):
        merged, hubo_c = fusionar_entrada_sistema(mapa[canon_id], norm, seccion)
        if hubo_c:
            mapa[canon_id] = merged
            if repositorio and slug:
                repositorio.actualizar_o_crear_rango(slug, canon_id, merged, proteger_existente=True) if es_rango else repositorio.actualizar_o_crear_termino(slug, canon_id, merged, proteger_existente=True)
            stats["alias_fusionados"] += 1
        return
    if stats.get("auto_registradas", 0) >= max_auto:
        stats["descartadas"] += 1
        return
    if repositorio and slug:
        ok = repositorio.actualizar_o_crear_rango(slug, ent_id, norm, proteger_existente=True) if es_rango else repositorio.actualizar_o_crear_termino(slug, ent_id, norm, proteger_existente=True)
        if not ok:
            stats["descartadas"] += 1
            return
    db_sitios.setdefault(seccion, {})[ent_id] = norm
    stats["auto_registradas"] += 1


__all__ = [
    "CATEGORIAS_TERMINO_VALIDAS",
    "MAX_CHARS_NOMBRE_SISTEMA",
    "MAX_CLAVES_SISTEMA",
    "actualizar_o_crear_sistema_atomico",
    "buscar_sistema_canonico",
    "eliminar_sistema_atomico",
    "es_clave_rango_valida",
    "formatear_rangos_y_terminos_glosario",
    "fusionar_entrada_sistema",
    "normalizar_rango",
    "normalizar_termino",
    "preservar_claves_sistemas_opcionales",
    "procesar_delta_rango_o_termino",
]
