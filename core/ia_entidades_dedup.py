"""
core/ia_entidades_dedup.py - Normalización, tombstones y búsqueda canónica de entidades (<= 350 LOC).
SRP: Validación de duplicados y persistencia atómica de entidades_rechazadas.json por novela.
"""

from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple
import unicodedata

from core.ia_identidad_difusa import resolver_identidad_difusa_universal
from core.repositorio_io import leer_json_con_lock, leer_y_actualizar_json_atomico

ARCHIVO_RECHAZADOS = "entidades_rechazadas.json"
PREFIJOS_APODO = (
    "old", "viejo", "anciano", "joven", "young", "little", "teacher", "maestro", "maestra",
    "master", "elder", "profesor", "profesora", "professor", "doctor", "doctora", "steward",
    "mayordomo", "brother", "hermano", "sister", "hermana", "lord", "lady", "sir", "tio",
    "tia", "uncle", "aunt", "sr", "sra", "mr", "mrs",
)


def normalizar_slug_entidad(valor: Any) -> str:
    """Normaliza IDs/nombres sin tildes ni puntuación a slug snake_case estable."""
    nfkd = unicodedata.normalize("NFKD", str(valor or ""))
    base = "".join(ch for ch in nfkd if not unicodedata.combining(ch)).strip().lower()
    base = re.sub(r'[-\s]+', '_', base)
    base = re.sub(r'[^a-z0-9_]', '', base)
    return re.sub(r'_+', '_', base).strip('_')


def limpiar_lista_cadenas(raw: Any) -> List[str]:
    """Convierte una cadena o colección en lista ordenada sin duplicados vacíos."""
    items = [raw] if isinstance(raw, str) else (list(raw) if isinstance(raw, (list, tuple, set)) else [])
    return list(dict.fromkeys(str(x).strip() for x in items if str(x).strip()))


def leer_entidades_rechazadas(novel_dir: Optional[Path]) -> List[str]:
    """Lee tombstones de entidades rechazadas para la novela dada sin mutar disco."""
    if not novel_dir:
        return []
    ruta = Path(novel_dir) / ARCHIVO_RECHAZADOS
    if not ruta.exists():
        return []
    raw = leer_json_con_lock(ruta, ruta.with_name(f"{ARCHIVO_RECHAZADOS}.lock"), default=[])
    return [str(x) for x in raw if str(x).strip()] if isinstance(raw, list) else []


def registrar_entidad_rechazada(novel_dir: Optional[Path], ent_id: str) -> bool:
    """Registra un slug normalizado en el archivo tombstone entidades_rechazadas.json."""
    slug = normalizar_slug_entidad(ent_id)
    if not slug or not novel_dir:
        return False
    ndir = Path(novel_dir)
    ndir.mkdir(parents=True, exist_ok=True)
    ruta = ndir / ARCHIVO_RECHAZADOS

    def _mutar(raw: Any) -> Tuple[List[str], bool, bool]:
        lista = [str(x) for x in raw if str(x).strip()] if isinstance(raw, list) else []
        if slug in {normalizar_slug_entidad(x) for x in lista}:
            return lista, False, False
        lista.append(slug)
        return lista, True, True

    return bool(leer_y_actualizar_json_atomico(ruta, ruta.with_name(f"{ARCHIVO_RECHAZADOS}.lock"), _mutar, default_factory=list))


def remover_entidad_rechazada(novel_dir: Optional[Path], ent_id: str) -> bool:
    """Elimina un slug de tombstones si el usuario aprueba la entidad manualmente."""
    slug = normalizar_slug_entidad(ent_id)
    if not slug or not novel_dir:
        return False
    ruta = Path(novel_dir) / ARCHIVO_RECHAZADOS
    if not ruta.exists():
        return False

    def _mutar(raw: Any) -> Tuple[List[str], bool, bool]:
        lista = [str(x) for x in raw if str(x).strip()] if isinstance(raw, list) else []
        filtrada = [x for x in lista if normalizar_slug_entidad(x) != slug]
        if len(filtrada) == len(lista):
            return lista, False, False
        return filtrada, True, True

    return bool(leer_y_actualizar_json_atomico(ruta, ruta.with_name(f"{ARCHIVO_RECHAZADOS}.lock"), _mutar, default_factory=list))


def buscar_personaje_canonico(
    slug_norm: str, nombre: str, aliases: List[str], db_personajes: Dict[str, Any],
) -> Optional[str]:
    """Resuelve un personaje existente por slug, nombre/alias exacto, apodo honorífico o Levenshtein."""
    if not db_personajes:
        return None
    for pid in db_personajes:
        if slug_norm and normalizar_slug_entidad(pid) == slug_norm:
            return pid
    candidatos_low = {s.strip().lower() for s in [nombre, *aliases] if s and s.strip()}
    for pid, pdata in db_personajes.items():
        if not isinstance(pdata, dict):
            continue
        existentes = {str(pdata.get("nombre_mostrar") or "").strip().lower()} | {
            str(a).strip().lower() for a in (pdata.get("alias") or []) if str(a).strip()
        }
        if candidatos_low & existentes:
            return pid
    for pref in PREFIJOS_APODO:
        if slug_norm.startswith(f"{pref}_"):
            raiz = slug_norm[len(pref) + 1:]
            if len(raiz) >= 3:
                for pid, pdata in db_personajes.items():
                    tokens_pid = set(normalizar_slug_entidad(pid).split("_"))
                    alias_norm = {normalizar_slug_entidad(a) for a in (pdata.get("alias") or [])} if isinstance(pdata, dict) else set()
                    if raiz in tokens_pid or any(raiz in an.split("_") for an in alias_norm):
                        return pid
    for cand in [nombre, *aliases]:
        if cand and len(cand.strip()) >= 4:
            pid_dif = resolver_identidad_difusa_universal(cand, db_personajes)
            if pid_dif:
                return pid_dif
    return None


def buscar_sitio_canonico(slug_norm: str, nombre: str, claves: List[str], db_sitios: Dict[str, Any]) -> Optional[str]:
    """Resuelve un sitio existente por ID normalizado, título o claves."""
    sitios = db_sitios.get("sitios", {}) if isinstance(db_sitios, dict) else {}
    if not isinstance(sitios, dict):
        return None
    for sid in sitios:
        if slug_norm and normalizar_slug_entidad(sid) == slug_norm:
            return sid
    cands = {s.strip().lower() for s in [nombre, *claves] if s and s.strip()}
    for sid, sdata in sitios.items():
        if not isinstance(sdata, dict):
            continue
        refs = {
            str(sdata.get("subtitulo_escena") or "").strip().lower(),
            str(sdata.get("titulo_ornamental") or "").strip().lower(),
        } | {str(c).strip().lower() for c in (sdata.get("nombres_clave") or []) if str(c).strip()}
        if cands & (refs - {""}):
            return sid
    return None


def es_propuesta_entidad_duplicada_o_rechazada(
    prop_data: Dict[str, Any],
    db_personajes: Optional[Dict[str, Any]],
    db_sitios: Optional[Dict[str, Any]],
    pendientes: List[Dict[str, Any]],
    rechazados: Iterable[str],
) -> Tuple[bool, str]:
    """Valida si una propuesta de entidad ya existe, está en cola o fue rechazada."""
    if not isinstance(prop_data, dict):
        return True, "payload_invalido"
    nom = str(prop_data.get("nombre_mostrar") or prop_data.get("nombre") or prop_data.get("id") or "").strip()
    slug_norm = normalizar_slug_entidad(prop_data.get("id") or nom)
    if not slug_norm or not nom:
        return True, "id_vacio"
    rech_norm = {normalizar_slug_entidad(r) for r in (rechazados or ()) if normalizar_slug_entidad(r)}
    if slug_norm in rech_norm or normalizar_slug_entidad(nom) in rech_norm:
        return True, "rechazado"
    for pend in pendientes or ():
        if isinstance(pend, dict) and normalizar_slug_entidad(pend.get("id") or pend.get("nombre_mostrar")) == slug_norm:
            return True, "pendiente"
    tipo = str(prop_data.get("tipo") or "personaje").strip().lower()
    if tipo == "sitio":
        if buscar_sitio_canonico(slug_norm, nom, limpiar_lista_cadenas(prop_data.get("claves") or prop_data.get("alias")), db_sitios or {}):
            return True, "sitio_existente"
    else:
        if buscar_personaje_canonico(slug_norm, nom, limpiar_lista_cadenas(prop_data.get("alias")), db_personajes or {}):
            return True, "personaje_existente"
    return False, "ok"
