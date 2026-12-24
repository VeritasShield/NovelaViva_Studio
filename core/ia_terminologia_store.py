"""
core/ia_terminologia_store.py - Formateo selectivo y persistencia atómica de rangos y términos (<= 180 LOC).
Complemento DAG sin ciclos de core/ia_terminologia_glosario.py sobre db_sitios_y_sistemas.json.
"""

from pathlib import Path
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from core.ia_glosario_matching import normalizar_busqueda
from core.repositorio_io import leer_y_actualizar_json_atomico

MAX_CLAVES_SISTEMA = 12
_RE_NOMBRE_CODIGO_RANGO = re.compile(r'^(?:rango|rank|grado|nivel|tier)\s+[a-z0-9]{1,3}$', re.IGNORECASE)


def es_clave_rango_valida(texto: Any) -> bool:
    """Rechaza tokens ambiguos de 1–2 chars (`A`, `S`, `SS`) aceptando claves compuestas (`rango A`, `S-Rank`)."""
    return len(re.sub(r'[^a-z0-9]+', '', normalizar_busqueda(texto))) >= 3


def _clamp_tier(valor: Any, defecto: int = 1) -> int:
    try: return max(1, min(5, int(valor)))
    except (TypeError, ValueError): return defecto


def _fusionar_lista_unica(existentes: Iterable[str], nuevas: Iterable[str], validar_fn: Optional[Callable[[Any], bool]] = None) -> Tuple[List[str], bool]:
    salida = list(existentes)
    vistos = {normalizar_busqueda(x) for x in salida if normalizar_busqueda(x)}
    cambio = False
    for c in nuevas:
        cn = normalizar_busqueda(c)
        if cn and cn not in vistos and (validar_fn is None or validar_fn(c)) and len(salida) < MAX_CLAVES_SISTEMA:
            salida.append(c); vistos.add(cn); cambio = True
    return salida, cambio


def formatear_rangos_y_terminos_glosario(
    texto_norm: Optional[str], db_sitios: Optional[Dict[str, Any]],
) -> Tuple[List[str], Dict[str, Any], Dict[str, Any]]:
    """Formatea selectivamente solo los rangos y términos coincidentes por límite de palabra."""
    lineas: List[str] = []
    meta_r: Dict[str, Any] = {}
    meta_t: Dict[str, Any] = {}
    if not isinstance(db_sitios, dict):
        return lineas, meta_r, meta_t

    def _coincide_any(claves: Iterable[str]) -> bool:
        if texto_norm is None:
            return True
        return any(
            (cn := normalizar_busqueda(c)) and re.search(rf'(?<!\w){re.escape(cn)}(?!\w)', texto_norm)
            for c in claves
        )

    for rid in sorted((db_sitios.get("rangos") or {}).keys()):
        rdata = db_sitios["rangos"].get(rid)
        if not isinstance(rdata, dict):
            continue
        nombre = str(rdata.get("nombre_mostrar") or rid).strip()
        claves = list(dict.fromkeys([nombre, *(str(c).strip() for c in (rdata.get("claves") or []) if str(c).strip())]))
        if not _coincide_any(claves):
            continue
        tier = _clamp_tier(rdata.get("tier"), 1)
        lineas.append(f"- rango_id={rid} | nombre={nombre} | tier={tier} | claves={', '.join(claves)}")
        meta_r[rid] = {"nombre": nombre, "tier": tier, "claves": claves}

    for tid in sorted((db_sitios.get("glosario_terminos") or {}).keys()):
        tdata = db_sitios["glosario_terminos"].get(tid)
        if not isinstance(tdata, dict):
            continue
        termino_es = str(tdata.get("termino_es") or tid).strip()
        claves = list(dict.fromkeys(str(c).strip() for c in (tdata.get("claves_origen") or []) if str(c).strip()))
        if not _coincide_any([termino_es, *claves]):
            continue
        lineas.append(f"- termino_id={tid} | es={termino_es} | claves={', '.join(claves) if claves else '-'}")
        meta_t[tid] = {"termino_es": termino_es, "claves_origen": claves}

    return lineas, meta_r, meta_t


def buscar_sistema_canonico(mapa: Any, seccion: str, item_id: str, datos_norm: Dict[str, Any]) -> Optional[str]:
    """Localiza una entrada existente por slug exacto, nombre canónico o solapamiento de claves (>= 3 chars)."""
    if not isinstance(mapa, dict) or not mapa: return None
    if item_id in mapa and isinstance(mapa[item_id], dict): return item_id
    etiqueta_key = "nombre_mostrar" if seccion == "rangos" else "termino_es"
    claves_key = "claves" if seccion == "rangos" else "claves_origen"
    cand_nom = normalizar_busqueda(datos_norm.get(etiqueta_key))
    cand_keys = {k for c in (datos_norm.get(claves_key) or []) if len(k := normalizar_busqueda(c)) >= 3}
    for eid in sorted(mapa.keys()):
        pdata = mapa.get(eid)
        if not isinstance(pdata, dict): continue
        prev_nom = normalizar_busqueda(pdata.get(etiqueta_key))
        prev_keys = {k for c in (pdata.get(claves_key) or []) if len(k := normalizar_busqueda(c)) >= 3}
        if (len(cand_nom) >= 3 and (cand_nom == prev_nom or cand_nom in prev_keys)) or bool(cand_keys & prev_keys) or (len(prev_nom) >= 3 and prev_nom in cand_keys):
            return eid
    return None


def fusionar_entrada_sistema(prev: Dict[str, Any], datos_norm: Dict[str, Any], seccion: str) -> Tuple[Dict[str, Any], bool]:
    """Fusiona claves únicas y enriquece `tier`/`nombre_mostrar` (solo rangos) retornando `(entrada, hubo_cambio)`."""
    es_rango = seccion == "rangos"
    claves_key = "claves" if es_rango else "claves_origen"
    nuevas = list(datos_norm.get(claves_key) or [])
    merged = dict(prev)
    if es_rango:
        prev_nom, in_nom = str(prev.get("nombre_mostrar") or "").strip(), str(datos_norm.get("nombre_mostrar") or "").strip()
        nuevas = [x for x in (prev_nom, in_nom, *nuevas) if x]
        if prev_nom and in_nom and _RE_NOMBRE_CODIGO_RANGO.match(prev_nom) and not _RE_NOMBRE_CODIGO_RANGO.match(in_nom) and es_clave_rango_valida(in_nom):
            merged["nombre_mostrar"] = in_nom
    claves_f, hubo_c = _fusionar_lista_unica(prev.get(claves_key) or [], nuevas, validar_fn=es_clave_rango_valida if es_rango else None)
    merged[claves_key] = claves_f
    if es_rango:
        if merged.get("nombre_mostrar") != prev.get("nombre_mostrar"): hubo_c = True
        tier_prev, tier_new = _clamp_tier(prev.get("tier"), 1), _clamp_tier(datos_norm.get("tier"), 1)
        if tier_new > tier_prev: merged["tier"] = tier_new; hubo_c = True
    return merged, hubo_c


def actualizar_o_crear_sistema_atomico(
    get_novel_dir_fn: Callable[[str, bool], Path], slug: str, seccion: str,
    item_id: str, datos_norm: Dict[str, Any], proteger_existente: bool = False,
) -> bool:
    """Upsert atómico de rango o término en `db_sitios_y_sistemas.json` bajo FileLock."""
    novel_dir = get_novel_dir_fn(slug, True)
    db_file, lock_file = novel_dir / "db_sitios_y_sistemas.json", novel_dir / "db_sitios_y_sistemas.json.lock"

    def _mutador(raw: Any) -> Tuple[Dict[str, Any], bool, bool]:
        d = dict(raw) if isinstance(raw, dict) else {"sitios": {}, "cajas_especiales": {}}
        d.setdefault("sitios", {}); d.setdefault("cajas_especiales", {})
        mapa = dict(d.get(seccion)) if isinstance(d.get(seccion), dict) else {}
        if proteger_existente:
            target_id = buscar_sistema_canonico(mapa, seccion, item_id, datos_norm) or item_id
            prev = mapa.get(target_id)
            if isinstance(prev, dict):
                merged, hubo_c = fusionar_entrada_sistema(prev, datos_norm, seccion)
                if not hubo_c:
                    return d, False, True
                mapa[target_id] = merged
            else:
                mapa[target_id] = dict(datos_norm)
        else:
            mapa[item_id] = dict(datos_norm)
        d[seccion] = mapa
        return d, True, True

    return bool(leer_y_actualizar_json_atomico(db_file, lock_file, _mutador, default_factory=lambda: {"sitios": {}, "cajas_especiales": {}}))


def eliminar_sistema_atomico(
    get_novel_dir_fn: Callable[[str, bool], Path], slug: str, seccion: str, item_id: str,
) -> bool:
    """Elimina un rango o término; remueve la clave contenedora si queda vacía (Zero-State {})."""
    novel_dir = get_novel_dir_fn(slug, False)
    if not novel_dir.exists():
        return False
    db_file, lock_file = novel_dir / "db_sitios_y_sistemas.json", novel_dir / "db_sitios_y_sistemas.json.lock"

    def _mutador(raw: Any) -> Tuple[Dict[str, Any], bool, bool]:
        d = dict(raw) if isinstance(raw, dict) else {"sitios": {}, "cajas_especiales": {}}
        mapa = d.get(seccion)
        if not isinstance(mapa, dict) or item_id not in mapa:
            return d, False, False
        nuevo = {k: v for k, v in mapa.items() if k != item_id}
        d.pop(seccion, None)
        if nuevo:
            d[seccion] = nuevo
        return d, True, True

    return bool(leer_y_actualizar_json_atomico(db_file, lock_file, _mutador, default_factory=lambda: {"sitios": {}, "cajas_especiales": {}}))
