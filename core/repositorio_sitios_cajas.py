"""
core/repositorio_sitios_cajas.py - Persistencia atómica de sitios escénicos y cajas especiales.
Responsabilidad única: operaciones RMW protegidas con FileLock sobre db_sitios_y_sistemas.json.
"""

import logging
from pathlib import Path
import re
from typing import Any, Callable, Dict, Tuple

from core.ia_entidades_visual import fusionar_visual_sitio
from core.ia_terminologia_store import actualizar_o_crear_sistema_atomico, eliminar_sistema_atomico
from core.repositorio_io import (
    guardar_json_atomico,
    leer_json_con_lock,
    leer_y_actualizar_json_atomico,
)

logger = logging.getLogger("NovelaViva.RepositorioSitiosCajas")


def _sanear_sitios_dict(res: Dict[str, Any], estilo_visual: str = "") -> Tuple[Dict[str, Any], bool]:
    """Normaliza la estructura de sitios y cajas manteniendo la purga de entidades no escénicas."""
    if not isinstance(res, dict):
        res = {"sitios": {}, "cajas_especiales": {}}
    if "sitios" not in res:
        res["sitios"] = {}
    if "cajas_especiales" not in res:
        res["cajas_especiales"] = {}

    hubo_cambio = False

    for sid, sdata in res.get("sitios", {}).items():
        subt = sdata.get("subtitulo_escena")
        if subt and subt.startswith("Encuentro en "):
            sdata["subtitulo_escena"] = subt.replace("Encuentro en ", "").strip()
            hubo_cambio = True
        tit_orn = sdata.get("titulo_ornamental")
        if tit_orn and tit_orn.startswith("Horizontes de "):
            sdata["titulo_ornamental"] = sdata.get("subtitulo_escena", sid.replace("_", " ").title())
            hubo_cambio = True
        cita_imp = sdata.get("cita_impacto")
        if cita_imp and (
            cita_imp.startswith("Un aura imponente")
            or "Las sombras y el misterio convergen en" in cita_imp
        ):
            sdata["cita_impacto"] = None
            hubo_cambio = True
        if sdata.get("svg_predeterminado") == "bosque_oscuro":
            nombres = [s.lower() for s in sdata.get("nombres_clave", [])] + [sid.lower(), str(sdata.get("subtitulo_escena", "")).lower()]
            if not any(re.search(r'\b(?:bosque|arboleda|selva|forest|woods|acacia|acacias)\b', n) for n in nombres):
                sdata["svg_predeterminado"] = None
                hubo_cambio = True

    from core.ia_descubrimiento_offline import DescubridorOffline
    res_limpio, purgado_sitios = DescubridorOffline.purgar_sitios_polucionados(res)
    return res_limpio, (purgado_sitios or hubo_cambio)


def leer_sitios_y_sistemas_atomico(
    get_novel_dir_fn: Callable[[str, bool], Path],
    leer_metadata_fn: Callable[[str], Dict[str, Any]],
    slug: str,
) -> Dict[str, Any]:
    novel_dir = get_novel_dir_fn(slug, False)
    if not novel_dir.exists():
        return {"sitios": {}, "cajas_especiales": {}}
    db_file = novel_dir / "db_sitios_y_sistemas.json"
    lock_file = novel_dir / "db_sitios_y_sistemas.json.lock"
    meta_file = novel_dir / "metadata.json"
    estilo_visual = ""
    if meta_file.exists():
        meta = leer_metadata_fn(slug)
        estilo_visual = meta.get("estilo_visual", "") if isinstance(meta, dict) else ""

    if not db_file.exists():
        return {"sitios": {}, "cajas_especiales": {}}

    def _mutador(datos: Any) -> Tuple[Dict[str, Any], bool, Dict[str, Any]]:
        limpio, hubo_cambio = _sanear_sitios_dict(datos, estilo_visual=estilo_visual)
        return limpio, hubo_cambio, limpio

    return leer_y_actualizar_json_atomico(
        db_file,
        lock_file,
        _mutador,
        default_factory=lambda: {"sitios": {}, "cajas_especiales": {}},
    )


def guardar_sitios_y_sistemas_atomico(
    get_novel_dir_fn: Callable[[str, bool], Path],
    slug: str,
    datos: Dict[str, Any],
) -> None:
    from core.ia_descubrimiento_offline import DescubridorOffline
    datos_limpios, _ = DescubridorOffline.purgar_sitios_polucionados(datos)
    novel_dir = get_novel_dir_fn(slug, True)
    guardar_json_atomico(novel_dir / "db_sitios_y_sistemas.json", novel_dir / "db_sitios_y_sistemas.json.lock", datos_limpios)


def actualizar_o_crear_sitio_atomico(
    get_novel_dir_fn: Callable[[str, bool], Path],
    slug: str,
    sid: str,
    datos_s: Dict[str, Any],
    proteger_existente: bool = False,
) -> bool:
    from core.ia_descubrimiento_offline import DescubridorOffline
    test_sitios, fue_purgado = DescubridorOffline.purgar_sitios_polucionados({"sitios": {sid: datos_s}, "cajas_especiales": {}})
    if fue_purgado and sid not in test_sitios.get("sitios", {}):
        logger.info(f"Gatekeeper bloqueó persistencia de sitio no escénico: {sid}")
        return False

    novel_dir = get_novel_dir_fn(slug, True)
    db_file, lock_file = novel_dir / "db_sitios_y_sistemas.json", novel_dir / "db_sitios_y_sistemas.json.lock"

    def _mutador(datos: Any) -> Tuple[Dict[str, Any], bool, bool]:
        d = datos if isinstance(datos, dict) else {"sitios": {}, "cajas_especiales": {}}
        nuevo = test_sitios["sitios"].get(sid, datos_s)
        previo = d.setdefault("sitios", {}).get(sid)
        if proteger_existente and isinstance(previo, dict):
            claves = list(dict.fromkeys([*(previo.get("nombres_clave") or []), *(nuevo.get("nombres_clave") or [])]))
            previo["nombres_clave"] = claves
            for campo in ("subtitulo_escena", "titulo_ornamental", "cita_impacto"):
                val_prev = str(previo.get(campo) or "").strip()
                if (not val_prev or ("_" in val_prev and val_prev == val_prev.lower())) and nuevo.get(campo):
                    previo[campo] = nuevo[campo]
            fusionar_visual_sitio(previo, nuevo)
        else:
            d["sitios"][sid] = nuevo
        d, _ = DescubridorOffline.purgar_sitios_polucionados(d)
        return d, True, sid in d.get("sitios", {})

    return bool(leer_y_actualizar_json_atomico(db_file, lock_file, _mutador, default_factory=lambda: {"sitios": {}, "cajas_especiales": {}}))


def eliminar_sitio_atomico(
    get_novel_dir_fn: Callable[[str, bool], Path],
    slug: str,
    sid: str,
) -> bool:
    novel_dir = get_novel_dir_fn(slug, False)
    if not novel_dir.exists():
        return False
    db_file, lock_file = novel_dir / "db_sitios_y_sistemas.json", novel_dir / "db_sitios_y_sistemas.json.lock"

    def _mutador(datos: Any) -> Tuple[Dict[str, Any], bool, bool]:
        d = datos if isinstance(datos, dict) else {"sitios": {}, "cajas_especiales": {}}
        sitios = d.get("sitios", {})
        if sid in sitios:
            del sitios[sid]
            d["sitios"] = sitios
            return d, True, True
        return d, False, False

    return leer_y_actualizar_json_atomico(db_file, lock_file, _mutador, default_factory=lambda: {"sitios": {}, "cajas_especiales": {}})


def actualizar_o_crear_caja_atomico(
    get_novel_dir_fn: Callable[[str, bool], Path],
    slug: str,
    cid: str,
    datos_c: Dict[str, Any],
) -> None:
    novel_dir = get_novel_dir_fn(slug, True)
    db_file, lock_file = novel_dir / "db_sitios_y_sistemas.json", novel_dir / "db_sitios_y_sistemas.json.lock"

    def _mutador(datos: Any) -> Tuple[Dict[str, Any], bool, None]:
        d = datos if isinstance(datos, dict) else {"sitios": {}, "cajas_especiales": {}}
        d.setdefault("cajas_especiales", {})[cid] = datos_c
        return d, True, None

    leer_y_actualizar_json_atomico(db_file, lock_file, _mutador, default_factory=lambda: {"sitios": {}, "cajas_especiales": {}})


def eliminar_caja_atomico(
    get_novel_dir_fn: Callable[[str, bool], Path],
    slug: str,
    cid: str,
) -> bool:
    novel_dir = get_novel_dir_fn(slug, False)
    if not novel_dir.exists():
        return False
    db_file, lock_file = novel_dir / "db_sitios_y_sistemas.json", novel_dir / "db_sitios_y_sistemas.json.lock"

    def _mutador(datos: Any) -> Tuple[Dict[str, Any], bool, bool]:
        d = datos if isinstance(datos, dict) else {"sitios": {}, "cajas_especiales": {}}
        cajas = d.get("cajas_especiales", {})
        if cid in cajas:
            del cajas[cid]
            d["cajas_especiales"] = cajas
            return d, True, True
        return d, False, False

    return leer_y_actualizar_json_atomico(db_file, lock_file, _mutador, default_factory=lambda: {"sitios": {}, "cajas_especiales": {}})


def actualizar_o_crear_rango_atomico(get_novel_dir_fn: Callable[[str, bool], Path], slug: str, rid: str, datos_r: Dict[str, Any], proteger_existente: bool = False) -> bool:
    return actualizar_o_crear_sistema_atomico(get_novel_dir_fn, slug, "rangos", rid, datos_r, proteger_existente)


def eliminar_rango_atomico(get_novel_dir_fn: Callable[[str, bool], Path], slug: str, rid: str) -> bool:
    return eliminar_sistema_atomico(get_novel_dir_fn, slug, "rangos", rid)


def actualizar_o_crear_termino_atomico(get_novel_dir_fn: Callable[[str, bool], Path], slug: str, tid: str, datos_t: Dict[str, Any], proteger_existente: bool = False) -> bool:
    return actualizar_o_crear_sistema_atomico(get_novel_dir_fn, slug, "glosario_terminos", tid, datos_t, proteger_existente)


def eliminar_termino_atomico(get_novel_dir_fn: Callable[[str, bool], Path], slug: str, tid: str) -> bool:
    return eliminar_sistema_atomico(get_novel_dir_fn, slug, "glosario_terminos", tid)
