"""
core/ia_entidades_dedup.py - Normalización, tombstones y búsqueda canónica de entidades (<= 350 LOC).
SRP: Validación de duplicados y persistencia atómica de entidades_rechazadas.json por novela.
"""

from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple
import unicodedata

from core.ia_identidad_difusa import resolver_identidad_difusa_universal
from core.ia_purga_entidades import CONECTORES_NOMBRE_INTERMEDIOS
from core.repositorio_io import leer_json_con_lock, leer_y_actualizar_json_atomico

ARCHIVO_RECHAZADOS = "entidades_rechazadas.json"
PREFIJOS_APODO = (
    "old", "viejo", "anciano", "joven", "young", "little", "teacher", "maestro", "maestra",
    "master", "elder", "profesor", "profesora", "professor", "doctor", "doctora", "steward",
    "mayordomo", "brother", "hermano", "sister", "hermana", "lord", "lady", "sir", "tio",
    "tia", "uncle", "aunt", "sr", "sra", "mr", "mrs",
)
_ARTICULOS_CONECTORES_NOMBRE = CONECTORES_NOMBRE_INTERMEDIOS | frozenset({
    "the", "of", "van", "von",
})
_TITULOS_GENERICOS_ALIAS = frozenset(PREFIJOS_APODO) | frozenset({
    "capitan", "comandante", "general", "teniente", "sargento", "coronel", "jefe", "jefa",
    "rey", "reina", "principe", "princesa", "emperador", "emperatriz", "duque", "duquesa",
    "conde", "condesa", "baron", "baronesa", "caballero", "guardia", "soldado", "guardian",
    "guardiana", "mercader", "comerciante", "sacerdote", "sacerdotisa", "mago", "maga",
    "sabio", "sabia", "lider", "senor", "senora", "senorita", "don", "dona",
    "captain", "commander", "chief", "king", "queen", "prince", "princess", "guard",
    "merchant", "sage", "wizard", "mage",
})


def _generos_en_conflicto(g1: Any, g2: Any) -> bool:
    """Retorna True cuando ambos géneros explícitos son opuestos (M vs F)."""
    a = str(g1 or "").strip().upper()
    b = str(g2 or "").strip().upper()
    return {a, b} == {"M", "F"}


def _tokens_significativos_nombre(texto: str) -> List[str]:
    """Extrae tokens normalizados excluyendo artículos y conectores preposicionales."""
    slug = normalizar_slug_entidad(texto)
    return [t for t in slug.split("_") if t and t not in _ARTICULOS_CONECTORES_NOMBRE]


def _nombres_compuestos_divergen(nom_a: str, nom_b: str) -> bool:
    """Detecta si dos nombres multi-palabra representan entidades compuestas distintas."""
    toks_a = _tokens_significativos_nombre(nom_a)
    toks_b = _tokens_significativos_nombre(nom_b)
    return len(toks_a) >= 2 and len(toks_b) >= 2 and toks_a != toks_b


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


def _es_snake_crudo(texto: str) -> bool:
    """Indica si una cadena corresponde a un identificador snake_case en minúsculas sin formato legible."""
    return bool(texto and "_" in texto and texto == texto.lower())


def elegir_nombre_legible_sitio(item: Dict[str, Any], sid: str, claves: List[str]) -> str:
    """Selecciona un título legible para un sitio evitando caer en IDs snake_case crudos."""
    for campo in ("nombre_mostrar", "nombre"):
        cand = str(item.get(campo) or "").strip()
        if cand and not _es_snake_crudo(cand):
            return cand
    cands = [str(c).strip() for c in claves if str(c).strip() and "_" not in str(c) and not _es_snake_crudo(str(c).strip())]
    con_mayus = [c for c in cands if any(ch.isupper() for ch in c)]
    if con_mayus:
        exactos_sid = [c for c in con_mayus if normalizar_slug_entidad(c) == sid]
        if exactos_sid:
            return exactos_sid[0]
        return min(con_mayus, key=len)
    if cands:
        return cands[0]
    if sid:
        return " ".join(w.capitalize() for w in sid.split("_") if w)
    return str(item.get("id") or "").strip()


def buscar_personaje_canonico(
    slug_norm: str, nombre: str, aliases: List[str], db_personajes: Dict[str, Any],
    *, permitir_difuso: bool = True, genero: Optional[str] = None,
) -> Optional[str]:
    """Resuelve un personaje existente bloqueando colisiones por alias cortos, títulos o géneros opuestos."""
    if not db_personajes:
        return None
    for pid in db_personajes:
        if slug_norm and normalizar_slug_entidad(pid) == slug_norm:
            return pid

    freq_alias_uni: Dict[str, int] = {}
    for pid, pdata in db_personajes.items():
        if not isinstance(pdata, dict):
            continue
        refs_p = {
            normalizar_slug_entidad(pdata.get("nombre_mostrar") or ""),
            normalizar_slug_entidad(pdata.get("nombre") or ""),
        } | {normalizar_slug_entidad(a) for a in (pdata.get("alias") or []) if normalizar_slug_entidad(a)}
        for ref in refs_p:
            if ref and "_" not in ref:
                freq_alias_uni[ref] = freq_alias_uni.get(ref, 0) + 1

    nom_norm = normalizar_slug_entidad(nombre)
    candidatos_norm = {normalizar_slug_entidad(s) for s in [slug_norm, nombre, *aliases] if normalizar_slug_entidad(s)}
    for pid, pdata in db_personajes.items():
        if not isinstance(pdata, dict) or _generos_en_conflicto(genero, pdata.get("genero")):
            continue
        nom_exist = str(pdata.get("nombre_mostrar") or pdata.get("nombre") or "").strip()
        nom_exist_norm = normalizar_slug_entidad(nom_exist)
        if nom_norm and nom_exist_norm and nom_norm == nom_exist_norm:
            return pid
        existentes_norm = {
            normalizar_slug_entidad(pid),
            nom_exist_norm,
        } | {normalizar_slug_entidad(a) for a in (pdata.get("alias") or []) if normalizar_slug_entidad(a)}
        existentes_norm.discard("")
        comunes = (candidatos_norm & existentes_norm) - _TITULOS_GENERICOS_ALIAS
        if not comunes:
            continue
        if _nombres_compuestos_divergen(nombre, nom_exist):
            if (nom_norm and nom_norm in existentes_norm) or any("_" in c for c in comunes):
                return pid
            continue
        if any("_" in c or freq_alias_uni.get(c, 0) <= 1 for c in comunes):
            return pid

    if not permitir_difuso:
        return None

    for pref in PREFIJOS_APODO:
        if slug_norm.startswith(f"{pref}_"):
            raiz = slug_norm[len(pref) + 1:]
            if len(raiz) >= 3 and raiz not in _TITULOS_GENERICOS_ALIAS:
                coincidencias: List[str] = []
                for pid, pdata in db_personajes.items():
                    if not isinstance(pdata, dict) or _generos_en_conflicto(genero, pdata.get("genero")):
                        continue
                    nom_exist = str(pdata.get("nombre_mostrar") or pdata.get("nombre") or "").strip()
                    if _nombres_compuestos_divergen(nombre, nom_exist):
                        continue
                    tokens_pid = set(normalizar_slug_entidad(pid).split("_"))
                    alias_norm = {normalizar_slug_entidad(a) for a in (pdata.get("alias") or [])}
                    if raiz in tokens_pid or any(raiz in an.split("_") for an in alias_norm):
                        coincidencias.append(pid)
                if len(coincidencias) == 1:
                    return coincidencias[0]

    es_nombre_compuesto = len(_tokens_significativos_nombre(nombre)) >= 2
    cands_difusos = (
        [nombre, *(a for a in aliases if len(_tokens_significativos_nombre(a)) >= 2)]
        if es_nombre_compuesto else [nombre, *aliases]
    )
    for cand in cands_difusos:
        if cand and len(cand.strip()) >= 4:
            pid_dif = resolver_identidad_difusa_universal(cand, db_personajes)
            if pid_dif:
                pdata_dif = db_personajes.get(pid_dif) or {}
                nom_dif = str(pdata_dif.get("nombre_mostrar") or pdata_dif.get("nombre") or "").strip()
                if not _generos_en_conflicto(genero, pdata_dif.get("genero")) and not _nombres_compuestos_divergen(nombre, nom_dif):
                    return pid_dif
    return None


def buscar_sitio_canonico(slug_norm: str, nombre: str, claves: List[str], db_sitios: Dict[str, Any]) -> Optional[str]:
    """Resuelve un sitio existente por ID normalizado, título o claves (case/accent-insensitive)."""
    sitios = db_sitios.get("sitios", {}) if isinstance(db_sitios, dict) else {}
    if not isinstance(sitios, dict):
        return None
    for sid in sitios:
        if slug_norm and normalizar_slug_entidad(sid) == slug_norm:
            return sid
    cands_low = {s.strip().lower() for s in [nombre, *claves] if s and s.strip()}
    cands_norm = {normalizar_slug_entidad(s) for s in [slug_norm, nombre, *claves] if normalizar_slug_entidad(s)}
    for sid, sdata in sitios.items():
        if not isinstance(sdata, dict):
            continue
        refs_raw = [
            str(sdata.get("subtitulo_escena") or "").strip(),
            str(sdata.get("titulo_ornamental") or "").strip(),
            str(sdata.get("nombre") or "").strip(),
            *(str(c).strip() for c in (sdata.get("nombres_clave") or []) if str(c).strip()),
        ]
        refs_low = {r.lower() for r in refs_raw if r}
        refs_norm = {normalizar_slug_entidad(sid)} | {normalizar_slug_entidad(r) for r in refs_raw if normalizar_slug_entidad(r)}
        if (cands_low & refs_low) or (cands_norm & refs_norm):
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
    extras = limpiar_lista_cadenas(prop_data.get("claves") or prop_data.get("alias"))
    cands_norm = {normalizar_slug_entidad(x) for x in [slug_norm, nom, *extras] if normalizar_slug_entidad(x)}
    for pend in pendientes or ():
        if not isinstance(pend, dict):
            continue
        pend_extras = limpiar_lista_cadenas(pend.get("claves") or pend.get("alias"))
        pend_norm = {
            normalizar_slug_entidad(x)
            for x in [pend.get("id"), pend.get("nombre_mostrar"), pend.get("nombre"), *pend_extras]
            if normalizar_slug_entidad(x)
        }
        if cands_norm & pend_norm:
            return True, "pendiente"
    tipo = str(prop_data.get("tipo") or "personaje").strip().lower()
    if tipo == "sitio":
        if buscar_sitio_canonico(slug_norm, nom, extras, db_sitios or {}):
            return True, "sitio_existente"
    else:
        if buscar_personaje_canonico(
            slug_norm, nom, limpiar_lista_cadenas(prop_data.get("alias")),
            db_personajes or {}, genero=prop_data.get("genero"),
        ):
            return True, "personaje_existente"
    return False, "ok"
