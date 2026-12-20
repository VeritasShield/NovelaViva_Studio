"""
core/ia_entidades_unificadas.py - Ingesta delta, auto-registro y remapeo/degradación de slugs (<= 350 LOC).
Re-exporta deduplicación y tombstones de core.ia_entidades_dedup para preservar la interfaz SSOT.
"""

import logging
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from core.ia_arquetipos_paleta import asignar_arquetipo_unico, generar_css_alias
from core.ia_entidades_dedup import (
    buscar_personaje_canonico,
    buscar_sitio_canonico,
    elegir_nombre_legible_sitio,
    es_propuesta_entidad_duplicada_o_rechazada,
    leer_entidades_rechazadas,
    limpiar_lista_cadenas,
    normalizar_slug_entidad,
    registrar_entidad_rechazada,
    remover_entidad_rechazada,
)
from core.ia_entidades_remapeo import (
    _ROLES_H_ESPECIALES,
    extraer_y_limpiar_deltas_entidades,
    remapear_slugs_entidades_en_texto,
)
from core.ia_entidades_rescate import (
    rescatar_cold_start_offline,
    rescatar_entidades_desde_tags_inline,
)
from core.ia_entidades_visual import (
    extraer_capitulo_delta,
    fusionar_visual_personaje,
    fusionar_visual_sitio,
)
from core.ia_purga_entidades import (
    es_alias_polucionado,
    es_nombre_valido,
    get_falsos_amigos,
    purgar_entidades_polucionadas,
    purgar_sitios_polucionados,
)

logger = logging.getLogger("NovelaViva.EntidadesUnificadas")

MAX_AUTO_REGISTRO_POR_LOTE: int = 8
MAX_PROPUESTAS_POR_LOTE: int = 12


def _delta_visual(item: Dict[str, Any], base: str, lista: str, singular: Tuple[str, ...], cap_num: int) -> Dict[str, Any]:
    """Normaliza campos visuales de un delta (base + `atuendo_habitual` + lista + singular) para fusionar."""
    crudo = item.get(lista)
    inc: Dict[str, Any] = {base: item.get(base), lista: list(crudo) if isinstance(crudo, list) else []}
    if base == "apariencia_visual" and (item.get("atuendo_habitual") or item.get("atuendo")):
        inc["atuendo_habitual"] = item.get("atuendo_habitual") or item.get("atuendo")
    unico = next((item.get(k) for k in singular if item.get(k)), None)
    if unico:
        inc[lista].append({singular[0]: unico, "desde_capitulo": cap_num})
    return inc


def _acumular_vis_tel(stats: Dict[str, Any], tel: Dict[str, int], ent_id: Optional[str] = None) -> None:
    stats["cambios_visuales_rechazados_efimero"] += tel.get("rechazados_efimero", 0)
    stats["cambios_visuales_duplicados"] += tel.get("duplicados", 0)
    stats["cambios_visuales_truncados"] += tel.get("truncados", 0)
    if ent_id:
        ids = stats.setdefault("cambios_visuales_ids", [])
        if ent_id not in ids:
            ids.append(ent_id)


def _encolar_propuesta(
    prop: Dict[str, Any], repositorio: Optional[Any], slug: Optional[str],
    db_personajes: Dict[str, Any], db_sitios: Dict[str, Any], rechazados: Iterable[str],
) -> bool:
    if not (repositorio and slug):
        return True
    try:
        def _mutar(raw: Any) -> Tuple[List[Dict[str, Any]], bool, bool]:
            pendientes = list(raw) if isinstance(raw, list) else []
            dup, _ = es_propuesta_entidad_duplicada_o_rechazada(prop, db_personajes, db_sitios, pendientes, rechazados)
            if dup:
                return pendientes, False, False
            pendientes.append(prop)
            return pendientes, True, True

        return bool(repositorio.actualizar_propuestas_entidades(slug, _mutar))
    except Exception as err:
        logger.warning(f"[UnifiedEntities] No se pudo encolar propuesta '{prop.get('id')}': {err}")
        return False


def _extraer_cita_sitio(texto_limpio: str, claves: List[str]) -> Optional[str]:
    for cl in claves:
        if cl and len(cl) >= 3 and (m := re.search(rf'([^\n.!?]*\b{re.escape(cl)}\b[^\n.!?]*)', texto_limpio, re.IGNORECASE)):
            cita = m.group(1).strip()
            return (cita[:127].rsplit(" ", 1)[0] + "...") if len(cita) > 130 else cita
    return None


def _procesar_delta_sitio(
    item: Dict[str, Any], sid: str, db_sitios: Dict[str, Any],
    slug: Optional[str], repositorio: Optional[Any], rechazados: Iterable[str],
    stats: Dict[str, int], rech_norm: Set[str], falsos: Set[str], texto_limpio: str = "", cap_num: int = 0,
) -> None:
    claves_raw = limpiar_lista_cadenas(item.get("claves") or item.get("alias"))
    nombre = elegir_nombre_legible_sitio(item, sid, claves_raw)
    claves = list(dict.fromkeys([nombre, *claves_raw])) if nombre else claves_raw
    accion = str(item.get("accion") or "").strip().lower()
    if not nombre or sid in rech_norm or normalizar_slug_entidad(nombre) in rech_norm or nombre.lower() in falsos or len(nombre) < 3:
        stats["descartadas"] += 1
        return
    canon_sid = buscar_sitio_canonico(sid, nombre, claves, db_sitios)
    if canon_sid:
        sitio_act = db_sitios.setdefault("sitios", {}).get(canon_sid, {})
        claves_act = list(sitio_act.get("nombres_clave") or [])
        exist_low = {str(c).lower() for c in claves_act}
        exist_norm = {normalizar_slug_entidad(c) for c in claves_act if normalizar_slug_entidad(c)}
        nuevas_c = [] if accion == "cambio_visual" else [
            c for c in claves
            if c.lower() not in exist_low and (not normalizar_slug_entidad(c) or normalizar_slug_entidad(c) not in exist_norm)
        ]
        modificado = False
        vis_tel: Dict[str, int] = {}
        if fusionar_visual_sitio(sitio_act, _delta_visual(item, "descripcion_visual", "cambios_visuales", ("detalle", "cambio"), cap_num), cap_num, telemetria=vis_tel):
            modificado = True
            stats["cambios_visuales"] = stats.get("cambios_visuales", 0) + 1
            _acumular_vis_tel(stats, vis_tel, canon_sid)
        else:
            _acumular_vis_tel(stats, vis_tel)
        if nuevas_c:
            sitio_act["nombres_clave"] = [*claves_act, *nuevas_c]
            modificado = True
            stats["alias_fusionados"] += 1
        for campo in ("subtitulo_escena", "titulo_ornamental"):
            val_act = str(sitio_act.get(campo) or "").strip()
            if (not val_act or ("_" in val_act and val_act == val_act.lower())) and "_" not in nombre:
                sitio_act[campo] = nombre
                modificado = True
        if modificado and repositorio and slug:
            repositorio.actualizar_o_crear_sitio(slug, canon_sid, sitio_act, proteger_existente=True)
        return
    if accion == "cambio_visual":
        stats["descartadas"] += 1
        return
    cita_sitio = item.get("cita_impacto") or _extraer_cita_sitio(texto_limpio, claves)
    datos_s = {
        "nombres_clave": claves or [nombre], "subtitulo_escena": nombre, "titulo_ornamental": nombre,
        "cita_impacto": cita_sitio, "svg_predeterminado": None,
        "color_atmosfera": "#1e1b4b", "clase_extra": "",
    }
    vis_tel_n: Dict[str, int] = {}
    if fusionar_visual_sitio(datos_s, _delta_visual(item, "descripcion_visual", "cambios_visuales", ("detalle", "cambio"), cap_num), cap_num, telemetria=vis_tel_n):
        _acumular_vis_tel(stats, vis_tel_n, sid)
    else:
        _acumular_vis_tel(stats, vis_tel_n)
    test_s, fue_purgado = purgar_sitios_polucionados({"sitios": {sid: datos_s}, "cajas_especiales": {}}, texto_contexto=texto_limpio)
    if fue_purgado and sid not in test_s.get("sitios", {}):
        stats["descartadas"] += 1
        return
    if accion != "propuesta" and stats["auto_registradas"] < MAX_AUTO_REGISTRO_POR_LOTE:
        db_sitios.setdefault("sitios", {})[sid] = test_s["sitios"][sid]
        if repositorio and slug:
            repositorio.actualizar_o_crear_sitio(slug, sid, test_s["sitios"][sid], proteger_existente=True)
        stats["auto_registradas"] += 1
    elif stats["propuestas"] < MAX_PROPUESTAS_POR_LOTE:
        prop = {"id": sid, "tipo": "sitio", "nombre_mostrar": nombre, "alias": claves or [nombre]}
        if _encolar_propuesta(prop, repositorio, slug, {}, db_sitios, rechazados):
            stats["propuestas"] += 1


def procesar_deltas_entidades(
    deltas: List[Dict[str, Any]], texto_limpio: str, db_personajes: Dict[str, Any], db_sitios: Dict[str, Any],
    *, slug: Optional[str] = None, repositorio: Optional[Any] = None, novel_dir: Optional[Path] = None,
    rechazados: Optional[Iterable[str]] = None, slugs_evaluados: Optional[Set[str]] = None,
    nombre_capitulo: Optional[str] = None,
) -> Tuple[Dict[str, str], Dict[str, int]]:
    """Valida, deduplica y persiste deltas de personajes y sitios retornando mapa de remapeo y telemetría."""
    cap_num = extraer_capitulo_delta(nombre_capitulo)
    stats: Dict[str, Any] = {
        "auto_registradas": 0, "alias_fusionados": 0, "propuestas": 0, "descartadas": 0,
        "slugs_remapeados": 0, "malformadas": 0, "rescatadas_inline": 0, "rescatadas_cold_start": 0,
        "cambios_visuales": 0, "cambios_visuales_rechazados_efimero": 0,
        "cambios_visuales_duplicados": 0, "cambios_visuales_truncados": 0,
        "cambios_visuales_ids": [],
    }
    mapa_remap: Dict[str, str] = {}
    if not deltas:
        return mapa_remap, stats
    lista_rech = list(rechazados) if rechazados is not None else leer_entidades_rechazadas(novel_dir)
    rech_norm = {normalizar_slug_entidad(r) for r in lista_rech if normalizar_slug_entidad(r)}
    falsos = get_falsos_amigos()
    emojis_usados = {p.get("emoji") for p in db_personajes.values() if isinstance(p, dict) and p.get("emoji")}
    colores_usados = {p.get("color_texto") for p in db_personajes.values() if isinstance(p, dict) and p.get("color_texto")}

    for item in deltas:
        if not isinstance(item, dict):
            stats["descartadas"] += 1
            continue
        tipo = str(item.get("tipo") or "personaje").strip().lower()
        raw_id = str(item.get("id") or item.get("nombre_mostrar") or item.get("nombre") or "").strip()
        ent_id = normalizar_slug_entidad(raw_id)
        if not ent_id or ent_id in _ROLES_H_ESPECIALES:
            stats["descartadas"] += 1
            continue
        if tipo == "sitio":
            _procesar_delta_sitio(item, ent_id, db_sitios, slug, repositorio, lista_rech, stats, rech_norm, falsos, texto_limpio=texto_limpio, cap_num=cap_num)
            continue

        nombre = str(item.get("nombre_mostrar") or item.get("nombre") or raw_id).strip()
        if slugs_evaluados is not None:
            slugs_evaluados.add(ent_id)
            nom_slug = normalizar_slug_entidad(nombre)
            if nom_slug:
                slugs_evaluados.add(nom_slug)
        aliases = limpiar_lista_cadenas(item.get("alias"))
        accion = str(item.get("accion") or "").strip().lower()
        gen_raw = str(item.get("genero") or "").strip().upper()
        genero_in = gen_raw if gen_raw in ("M", "F", "O") else None
        if ent_id in rech_norm or normalizar_slug_entidad(nombre) in rech_norm:
            stats["descartadas"] += 1
            continue
        canon_pid = buscar_personaje_canonico(ent_id, nombre, aliases, db_personajes, genero=genero_in)
        if canon_pid:
            pdata = db_personajes.setdefault(canon_pid, {})
            exist_low = {str(a).strip().lower() for a in (pdata.get("alias") or []) if str(a).strip()}
            exist_norm = {normalizar_slug_entidad(a) for a in (pdata.get("alias") or []) if normalizar_slug_entidad(a)}
            brutos = [nombre, *aliases] if normalizar_slug_entidad(nombre) != normalizar_slug_entidad(canon_pid) else aliases
            alias_validos: List[str] = []
            for raw_a in brutos:
                cand_a = str(raw_a or "").strip()
                cand_low, cand_norm = cand_a.lower(), normalizar_slug_entidad(cand_a)
                if not cand_a or cand_low in falsos or es_alias_polucionado(cand_a, falsos) or cand_low in exist_low or (cand_norm and cand_norm in exist_norm):
                    continue
                exist_low.add(cand_low)
                if cand_norm:
                    exist_norm.add(cand_norm)
                alias_validos.append(cand_a)
            if alias_validos:
                pdata["alias"] = [*list(pdata.get("alias") or []), *alias_validos]
                if repositorio and slug:
                    repositorio.actualizar_o_crear_personaje(slug, canon_pid, {**pdata, "alias": pdata["alias"]}, proteger_existente=True)
                stats["alias_fusionados"] += 1
            vis_tel_p: Dict[str, int] = {}
            if fusionar_visual_personaje(pdata, _delta_visual(item, "apariencia_visual", "rasgos_evolutivos", ("rasgo", "detalle"), cap_num), cap_num, telemetria=vis_tel_p):
                if repositorio and slug:
                    repositorio.actualizar_o_crear_personaje(slug, canon_pid, dict(pdata), proteger_existente=True)
                stats["cambios_visuales"] += 1
                _acumular_vis_tel(stats, vis_tel_p, canon_pid)
            else:
                _acumular_vis_tel(stats, vis_tel_p)
            if ent_id != canon_pid:
                mapa_remap[ent_id] = canon_pid
            continue
        if accion in ("alias", "rasgo_visual", "atuendo_habitual"):
            stats["descartadas"] += 1
            continue
        if nombre and nombre not in aliases:
            aliases = [nombre, *aliases]
        genero = str(item.get("genero") or "O").strip().upper()
        genero = genero if genero in ("M", "F", "O") else "O"
        rol = str(item.get("rol") or item.get("personalidad") or "Personaje detectado en contexto narrativo").strip()
        cand_p = {"nombre_mostrar": nombre, "alias": aliases, "genero": genero, "personalidad": rol}
        vis_p: Dict[str, Any] = {}
        vis_tel_np: Dict[str, int] = {}
        if fusionar_visual_personaje(vis_p, _delta_visual(item, "apariencia_visual", "rasgos_evolutivos", ("rasgo", "detalle"), cap_num), cap_num, telemetria=vis_tel_np):
            _acumular_vis_tel(stats, vis_tel_np, ent_id)
        else:
            _acumular_vis_tel(stats, vis_tel_np)
        purged, _ = purgar_entidades_polucionadas({ent_id: cand_p})
        if ent_id not in purged or not es_nombre_valido(nombre, texto_completo=texto_limpio):
            stats["descartadas"] += 1
            continue
        citado_inline = bool(re.search(rf'⟦[HP]:{re.escape(ent_id)}[⟧|]', texto_limpio, re.IGNORECASE))
        alta_confianza = accion != "propuesta" and stats["auto_registradas"] < MAX_AUTO_REGISTRO_POR_LOTE and (citado_inline or len(nombre) >= 3)
        if alta_confianza:
            estilo = asignar_arquetipo_unico(nombre, rol, emojis_usados, colores_usados)
            emojis_usados.add(estilo["emoji"])
            colores_usados.add(estilo["texto"])
            datos_p = {
                "nombre_mostrar": nombre, "alias": aliases, "genero": genero, "es_protagonista_1ra_persona": False,
                "emoji": item.get("emoji") or estilo["emoji"], "css_alias": generar_css_alias(ent_id),
                "color_texto": estilo["texto"], "color_fondo": estilo["fondo"], "color_borde": estilo["borde"],
                "fuente_especial": "Cinzel", "personalidad": rol, **vis_p,
            }
            db_personajes[ent_id] = datos_p
            if repositorio and slug:
                repositorio.actualizar_o_crear_personaje(slug, ent_id, datos_p, proteger_existente=True)
            stats["auto_registradas"] += 1
        elif stats["propuestas"] < MAX_PROPUESTAS_POR_LOTE:
            estilo = asignar_arquetipo_unico(nombre, rol, emojis_usados, colores_usados)
            prop = {
                "id": ent_id, "tipo": "personaje", "nombre_mostrar": nombre, "alias": aliases, "genero": genero,
                "emoji": item.get("emoji") or estilo["emoji"], "color_texto": estilo["texto"],
                "color_fondo": estilo["fondo"], "color_borde": estilo["borde"], "fuente_especial": "Cinzel", "personalidad": rol, **vis_p,
            }
            if _encolar_propuesta(prop, repositorio, slug, db_personajes, db_sitios, lista_rech):
                stats["propuestas"] += 1
    return mapa_remap, stats


def aplicar_deltas_entidades_lote(
    texto: str, db_personajes: Dict[str, Any], db_sitios: Dict[str, Any],
    *, slug: Optional[str] = None, repositorio: Optional[Any] = None, biblioteca_path: Optional[Path] = None,
    nombre_capitulo: Optional[str] = None,
) -> Tuple[str, Dict[str, int]]:
    """Extrae deltas, deduplica/persiste, aplica rescate cold-start y remapea/degrada slugs en un lote."""
    limpio, deltas, malformadas = extraer_y_limpiar_deltas_entidades(texto)
    novel_dir = (Path(biblioteca_path) / slug) if (biblioteca_path and slug) else None
    slugs_evaluados: Set[str] = set()
    mapa_remap, stats = procesar_deltas_entidades(
        deltas, limpio, db_personajes, db_sitios, slug=slug, repositorio=repositorio,
        novel_dir=novel_dir, slugs_evaluados=slugs_evaluados, nombre_capitulo=nombre_capitulo,
    )
    stats["rescatadas_inline"] = rescatar_entidades_desde_tags_inline(
        limpio, mapa_remap, db_personajes, slugs_evaluados=slugs_evaluados,
        slug=slug, repositorio=repositorio, novel_dir=novel_dir,
    )
    stats["rescatadas_cold_start"] = (
        rescatar_cold_start_offline(limpio, db_personajes, slug=slug, repositorio=repositorio, novel_dir=novel_dir)
        if not db_personajes else 0
    )
    out, remaps = remapear_slugs_entidades_en_texto(limpio, mapa_remap, db_personajes)
    stats["malformadas"] = malformadas
    stats["slugs_remapeados"] = remaps
    return out, stats


__all__ = [
    "MAX_AUTO_REGISTRO_POR_LOTE",
    "MAX_PROPUESTAS_POR_LOTE",
    "aplicar_deltas_entidades_lote",
    "es_propuesta_entidad_duplicada_o_rechazada",
    "extraer_y_limpiar_deltas_entidades",
    "leer_entidades_rechazadas",
    "normalizar_slug_entidad",
    "procesar_deltas_entidades",
    "registrar_entidad_rechazada",
    "remapear_slugs_entidades_en_texto",
    "remover_entidad_rechazada",
]
