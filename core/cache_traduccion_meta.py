"""
core/cache_traduccion_meta.py - Metadatos de origen/modelo para caché de traducción y deltas (<= 110 LOC).
Módulo ligero para mantener `gestor_ia_orquestador.py` y `repositorio_cache_traduccion.py` bajo sus techos.
"""

from typing import Any, Dict, Optional, Tuple

MODELO_CACHE_LEGADO: str = "unknown_legacy_cache"


def normalizar_origen_cache_escritura(
    origen_proveedor: Optional[str],
    modelo_efectivo: Optional[str],
) -> Dict[str, str]:
    """Construye campos opcionales de procedencia real al escribir una entrada en caché."""
    campos: Dict[str, str] = {}
    prov = str(origen_proveedor or "").strip()
    mod = str(modelo_efectivo or "").strip()
    if prov:
        campos["origen_proveedor"] = prov
    if mod:
        campos["modelo_efectivo"] = mod
    return campos


def resolver_origen_cache_lectura(datos: Any, es_gemini: bool = True) -> Tuple[Optional[str], str]:
    """Extrae (origen_proveedor, modelo_efectivo) desde disco; legados retornan `unknown_legacy_cache`."""
    if not isinstance(datos, dict):
        return (None, MODELO_CACHE_LEGADO)
    prov_raw = str(datos.get("origen_proveedor") or "").strip()
    mod_raw = str(datos.get("modelo_efectivo") or "").strip()
    if prov_raw == "web_bridge":
        return ("web_bridge", mod_raw or "web_bridge_manual")
    prov = prov_raw or None
    modelo = mod_raw or MODELO_CACHE_LEGADO
    return (prov, modelo)


def guardar_meta_lru(gestor: Any, lru_key: str, origen_proveedor: Optional[str], modelo_efectivo: Optional[str]) -> None:
    """Almacena metadatos LRU sin tocar `gestor_ia.py` (congelado)."""
    store = getattr(gestor, "_cache_meta_lru", None)
    if store is None:
        store = {}
        setattr(gestor, "_cache_meta_lru", store)
    prov = str(origen_proveedor or "").strip() or None
    mod = str(modelo_efectivo or "").strip() or (
        "web_bridge_manual" if prov == "web_bridge" else MODELO_CACHE_LEGADO
    )
    store[lru_key] = (prov, mod)


def leer_meta_lru(gestor: Any, lru_key: str) -> Tuple[Optional[str], str]:
    """Recupera `(origen_proveedor, modelo_efectivo)` de la entrada LRU actual."""
    store = getattr(gestor, "_cache_meta_lru", None)
    if isinstance(store, dict) and lru_key in store:
        val = store[lru_key]
        if isinstance(val, tuple) and len(val) == 2:
            return val[0], str(val[1] or MODELO_CACHE_LEGADO)
    return (None, MODELO_CACHE_LEGADO)


def resolver_auditoria_cache_hit(gestor: Any) -> Tuple[str, str, str, str]:
    """Retorna (proveedor_reporte, proveedor_audit, modelo_audit, etiqueta_calidad) para hits de caché."""
    meta = getattr(gestor, "ultimo_cache_meta", None)
    origen_prov, modelo_ef = (meta[0], meta[1]) if (isinstance(meta, tuple) and len(meta) == 2) else (None, MODELO_CACHE_LEGADO)
    if origen_prov == "web_bridge":
        return ("web_bridge_cache", "web_bridge", modelo_ef or "web_bridge_manual", "Caché Puente Web ($0 COP)")
    return ("gemini_cache", "gemini_cache", modelo_ef or MODELO_CACHE_LEGADO, "Caché Gemini")


def construir_reporte_traduccion(
    proveedor: str, es_fallback: bool, cache_hit: bool, cache_hash: str,
    schema_version: Optional[str], cache_stale: bool, calidad_ia: str, lotes_totales: int = 1,
) -> Dict[str, Any]:
    """Construye el reporte estructurado de traducción para telemetría y UI."""
    return {
        "proveedor_usado": proveedor,
        "es_fallback": es_fallback,
        "cache_hit": cache_hit,
        "cache_hash": cache_hash,
        "prompt_schema_version": schema_version,
        "cache_schema_stale": cache_stale,
        "calidad_ia": calidad_ia,
        "porcentaje_procesado": 100,
        "lotes_totales": lotes_totales,
        "lotes_completados": lotes_totales,
        "advertencias": ["cache_schema_stale"] if cache_stale else [],
    }


def fusionar_deltas_entidades_acum(acum: Dict[str, Any], d_lote: Dict[str, Any]) -> None:
    """Acumula contadores enteros y listas deduplicadas (`cambios_visuales_ids`) entre lotes."""
    for dk, dv in (d_lote or {}).items():
        if isinstance(dv, list):
            prev = list(acum.get(dk) or [])
            for item in dv:
                if item not in prev:
                    prev.append(item)
            acum[dk] = prev
        elif isinstance(dv, (int, float)):
            acum[dk] = acum.get(dk, 0) + dv


def evictar_cache_lru_novela(gestor: Any, slug: str) -> int:
    """Evicta entradas LRU en memoria pertenecientes a `slug` bajo `gestor._lock` sin tocar otras novelas."""
    clean_slug = str(slug or "").strip()
    if gestor is None or not clean_slug:
        return 0
    prefijo = f"{clean_slug}:"
    lock = getattr(gestor, "_lock", None)

    def _purgar() -> int:
        evictados: set[str] = set()
        for attr in ("_cache_traduccion", "_cache_schema_versions", "_cache_meta_lru"):
            mapa = getattr(gestor, attr, None)
            if not isinstance(mapa, dict):
                continue
            claves = [k for k in list(mapa.keys()) if isinstance(k, str) and k.startswith(prefijo)]
            for clave in claves:
                mapa.pop(clave, None)
                evictados.add(clave)
        return len(evictados)

    if lock is not None:
        with lock:
            return _purgar()
    return _purgar()
