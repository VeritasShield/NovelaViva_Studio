"""
core/ia_terminologia_store.py - Formateo selectivo y persistencia atómica de rangos y términos (<= 130 LOC).
Complemento DAG sin ciclos de core/ia_terminologia_glosario.py sobre db_sitios_y_sistemas.json.
"""

from pathlib import Path
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from core.ia_glosario_matching import normalizar_busqueda
from core.repositorio_io import leer_y_actualizar_json_atomico

MAX_CLAVES_SISTEMA = 12


def _clamp_tier(valor: Any, defecto: int = 1) -> int:
    try:
        return max(1, min(5, int(valor)))
    except (TypeError, ValueError):
        return defecto


def _fusionar_lista_unica(existentes: Iterable[str], nuevas: Iterable[str]) -> Tuple[List[str], bool]:
    salida = list(existentes)
    vistos = {normalizar_busqueda(x) for x in salida if normalizar_busqueda(x)}
    cambio = False
    for c in nuevas:
        cn = normalizar_busqueda(c)
        if cn and cn not in vistos and len(salida) < MAX_CLAVES_SISTEMA:
            salida.append(c)
            vistos.add(cn)
            cambio = True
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


def actualizar_o_crear_sistema_atomico(
    get_novel_dir_fn: Callable[[str, bool], Path], slug: str, seccion: str,
    item_id: str, datos_norm: Dict[str, Any], proteger_existente: bool = False,
) -> bool:
    """Upsert atómico de rango o término en `db_sitios_y_sistemas.json` bajo FileLock."""
    novel_dir = get_novel_dir_fn(slug, True)
    db_file, lock_file = novel_dir / "db_sitios_y_sistemas.json", novel_dir / "db_sitios_y_sistemas.json.lock"
    claves_key = "claves" if seccion == "rangos" else "claves_origen"

    def _mutador(raw: Any) -> Tuple[Dict[str, Any], bool, bool]:
        d = dict(raw) if isinstance(raw, dict) else {"sitios": {}, "cajas_especiales": {}}
        d.setdefault("sitios", {}); d.setdefault("cajas_especiales", {})
        mapa = dict(d.get(seccion)) if isinstance(d.get(seccion), dict) else {}
        prev = mapa.get(item_id)
        if proteger_existente and isinstance(prev, dict):
            claves_f, _ = _fusionar_lista_unica(prev.get(claves_key) or [], datos_norm.get(claves_key) or [])
            merged = {**prev, claves_key: claves_f}
            if seccion == "rangos":
                merged["tier"] = max(_clamp_tier(prev.get("tier"), 1), _clamp_tier(datos_norm.get("tier"), 1))
            mapa[item_id] = merged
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
