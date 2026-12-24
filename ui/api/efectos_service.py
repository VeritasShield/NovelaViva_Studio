"""
ui/api/efectos_service.py - Lógica de alcance por novela, migración legado y CSS aislado para Estudio FX (<= 250 LOC).
"""

import copy
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core.fx_deduplicador import normalizar_slug_fx
from core.fx_estilos_dinamicos import generar_css_efectos_personalizados
from core.fx_repositorio_novela import (
    leer_fx_novela,
    leer_propuestas_fx_novela,
    resolver_lexico_efectos_novela,
)
from core.repositorio_global import (
    ARCHIVO_LEXICO_USUARIO,
    cargar_lexico_efectos_combinado,
    debe_cargar_sidecar_usuario,
    repositorio_global,
)
from core.repositorio_io import leer_json_con_lock, leer_y_actualizar_json_atomico
from core.seguridad_rutas import RutaInseguraError, resolver_directorio_novela, sanitizar_slug

logger = logging.getLogger("NovelaViva.EfectosService")


def obtener_rutas_db(engine: Any) -> Tuple[Path, Path, Path]:
    global_db = getattr(engine, "global_db_path", None)
    if global_db is None:
        base_dir = engine.biblioteca_path.parent if getattr(engine, "biblioteca_path", None) else Path(".")
        global_db = base_dir / "global_db"
    global_db = Path(global_db)
    return global_db, global_db / "lexico_efectos.json", global_db / "lexico_efectos_propuestas.json"


def resolver_novel_dir_api(engine: Any, novela_slug: Optional[str]) -> Tuple[Optional[str], Optional[Path]]:
    """Valida y resuelve el directorio de novela cuando `novela_slug` está presente."""
    if not novela_slug or not str(novela_slug).strip():
        return None, None
    try:
        clean_slug = sanitizar_slug(str(novela_slug).strip())
        novel_dir = resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
        return clean_slug, novel_dir
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf


def sincronizar_lexico_global(engine: Any, global_db: Path, lexico_data: Dict[str, Any]) -> None:
    if (global_db / "verbos_dialogo.json").exists() and (global_db / "banco_vinetas_svg.json").exists():
        repositorio_global.inicializar(global_db, force_reload=True)
        engine.lexico_efectos = repositorio_global.get_lexico_efectos()
    else:
        repositorio_global.actualizar_lexico_en_memoria(global_db, lexico_data)
        engine.lexico_efectos = lexico_data


def _leer_lista_reglas_json(ruta: Path, es_dict: bool = True) -> List[Dict[str, Any]]:
    if not ruta.exists():
        return []
    try:
        raw = leer_json_con_lock(ruta, ruta.with_name(f"{ruta.name}.lock"), default={} if es_dict else [])
        if es_dict:
            reglas = raw.get("reglas_combinadas", []) if isinstance(raw, dict) else []
            return [r for r in reglas if isinstance(r, dict)]
        return [r for r in raw if isinstance(r, dict)] if isinstance(raw, list) else []
    except Exception as err:
        logger.warning("Error al leer %s: %s", ruta.name, err)
        return []


def _etiquetar_regla(regla: Dict[str, Any], alcance: str, modo_defecto: str) -> Dict[str, Any]:
    copia = copy.deepcopy(regla)
    copia["alcance"] = alcance
    modo = str(copia.get("modo_aplicacion") or modo_defecto).strip().lower()
    copia["modo_aplicacion"] = modo if modo in ("etiqueta", "automatico") else modo_defecto
    return copia


def construir_catalogo_scoped(
    engine: Any, novela_slug: Optional[str] = None
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Optional[str], Dict[str, int]]:
    """Retorna reglas etiquetadas por alcance (`novela`/`global`/`legado`/`base`) y propuestas scoped."""
    global_db, lexico_path, propuestas_path = obtener_rutas_db(engine)
    clean_slug, novel_dir = resolver_novel_dir_api(engine, novela_slug)

    reglas_base = _leer_lista_reglas_json(lexico_path, es_dict=True)
    reglas_usr = (
        _leer_lista_reglas_json(global_db / ARCHIVO_LEXICO_USUARIO, es_dict=True)
        if debe_cargar_sidecar_usuario(global_db)
        else []
    )
    reglas_novela = leer_fx_novela(novel_dir) if novel_dir is not None else []
    propuestas = (
        [_etiquetar_regla(p, "novela", "etiqueta") for p in leer_propuestas_fx_novela(novel_dir)]
        if novel_dir is not None
        else [_etiquetar_regla(p, "global", "etiqueta") for p in _leer_lista_reglas_json(propuestas_path, es_dict=False)]
    )

    resultado: List[Dict[str, Any]] = []
    vistos: set[str] = set()
    conteos = {"novela": 0, "global": 0, "legado": 0, "base": 0}

    def _agregar(regla: Dict[str, Any], alcance: str, modo_defecto: str) -> None:
        slug_r = normalizar_slug_fx(regla.get("id_efecto"))
        if slug_r and slug_r in vistos:
            return
        if slug_r:
            vistos.add(slug_r)
        etiquetada = _etiquetar_regla(regla, alcance, modo_defecto)
        resultado.append(etiquetada)
        conteos[alcance] += 1

    for r in reglas_novela:
        _agregar(r, "novela", "etiqueta")
    for r in reglas_usr:
        alc_usr = "global" if str(r.get("alcance") or "").strip().lower() == "global" else "legado"
        _agregar(r, alc_usr, "automatico")
    for r in reglas_base:
        _agregar(r, "base", "automatico")

    return resultado, propuestas, clean_slug, conteos


def construir_css_custom_scoped(engine: Any, novela_slug: Optional[str] = None) -> str:
    """Genera CSS custom estrictamente aislado para la novela indicada (o global si se omite)."""
    global_db, _, propuestas_path = obtener_rutas_db(engine)
    _, novel_dir = resolver_novel_dir_api(engine, novela_slug)

    if novel_dir is not None:
        try:
            lex_global = cargar_lexico_efectos_combinado(global_db)
        except Exception as err:
            logger.warning("Error al leer léxico combinado para CSS (%s): %s", novela_slug, err)
            lex_global = {}
        lex_scoped = resolver_lexico_efectos_novela(lex_global, ruta_novela=novel_dir)
        reglas = lex_scoped.get("reglas_combinadas", []) if isinstance(lex_scoped, dict) else []
        propuestas = leer_propuestas_fx_novela(novel_dir)
        return generar_css_efectos_personalizados(reglas, propuestas)

    try:
        lex = cargar_lexico_efectos_combinado(global_db)
        reglas_g = lex.get("reglas_combinadas", []) if isinstance(lex, dict) else []
    except Exception as err:
        logger.warning("Error al leer léxico combinado global para CSS: %s", err)
        reglas_g = []
    propuestas_g = _leer_lista_reglas_json(propuestas_path, es_dict=False)
    return generar_css_efectos_personalizados(reglas_g, propuestas_g)


def normalizar_propuesta_a_regla(
    propuesta: Dict[str, Any], id_efecto: str, *, alcance: str, modo_aplicacion: str
) -> Dict[str, Any]:
    """Convierte una propuesta pendiente en regla persistible con defaults seguros."""
    ctx_req = propuesta.get("contexto_previo_requerido") or (
        [propuesta["contexto_requerido"]] if isinstance(propuesta.get("contexto_requerido"), str)
        else propuesta.get("contexto_requerido", [])
    )
    gatillos = propuesta.get("frases_o_palabras_dialogo") or propuesta.get("palabras_gatillo", [])
    return {
        "id_efecto": propuesta.get("id_efecto") or id_efecto,
        "clases_aplicar": propuesta.get("clases_aplicar", [f"fx-{id_efecto}"]),
        "contexto_previo_requerido": list(ctx_req) if isinstance(ctx_req, list) else [],
        "frases_o_palabras_dialogo": list(gatillos) if isinstance(gatillos, list) else [],
        "sumar_grito_si_exclamacion": bool(propuesta.get("sumar_grito_si_exclamacion", False)),
        "modo_aplicacion": modo_aplicacion,
        "alcance": alcance,
    }


def buscar_regla_usuario_por_id(global_db: Path, id_efecto: str) -> Optional[Dict[str, Any]]:
    id_norm = normalizar_slug_fx(id_efecto)
    if not id_norm:
        return None
    for regla in _leer_lista_reglas_json(Path(global_db) / ARCHIVO_LEXICO_USUARIO, es_dict=True):
        if normalizar_slug_fx(regla.get("id_efecto")) == id_norm:
            return copy.deepcopy(regla)
    return None


def actualizar_modo_regla_usuario(
    global_db: Path, id_efecto: str, modo_aplicacion: str
) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """Actualiza atómicamente `modo_aplicacion` en `lexico_efectos_usuario.json`."""
    ruta_usr = Path(global_db) / ARCHIVO_LEXICO_USUARIO
    id_norm = normalizar_slug_fx(id_efecto)
    if not ruta_usr.exists() or not id_norm:
        return None

    def _mutar(raw: Any) -> Tuple[Dict[str, Any], bool, Optional[Dict[str, Any]]]:
        lex = dict(raw) if isinstance(raw, dict) else {}
        reglas = [r for r in lex.get("reglas_combinadas", []) if isinstance(r, dict)]
        sel: Optional[Dict[str, Any]] = None
        for r in reglas:
            if normalizar_slug_fx(r.get("id_efecto")) == id_norm:
                r["modo_aplicacion"] = modo_aplicacion
                sel = copy.deepcopy(r)
                break
        if sel is None:
            return lex, False, None
        lex["reglas_combinadas"] = reglas
        return lex, True, sel

    sel = leer_y_actualizar_json_atomico(ruta_usr, ruta_usr.with_name(f"{ruta_usr.name}.lock"), _mutar, default_factory=dict)
    if sel is None:
        return None
    return sel, cargar_lexico_efectos_combinado(global_db, usuario_path=ruta_usr, incluir_usuario=True)


def es_regla_base(lexico_path: Path, id_efecto: str) -> bool:
    id_norm = normalizar_slug_fx(id_efecto)
    return any(normalizar_slug_fx(r.get("id_efecto")) == id_norm for r in _leer_lista_reglas_json(lexico_path, es_dict=True))


def extraer_propuesta_global(propuestas_path: Path, id_efecto: str) -> Optional[Dict[str, Any]]:
    """Extrae atómicamente una propuesta FX desde el archivo global de propuestas."""
    if not propuestas_path.exists():
        raise HTTPException(status_code=404, detail="No existen propuestas pendientes.")

    def _extraer(raw: Any) -> Tuple[List[Dict[str, Any]], bool, Optional[Dict[str, Any]]]:
        lista = list(raw) if isinstance(raw, list) else []
        sel = next((p for p in lista if p.get("id_efecto") == id_efecto), None)
        if not sel:
            return lista, False, None
        return [p for p in lista if p.get("id_efecto") != id_efecto], True, dict(sel)

    return leer_y_actualizar_json_atomico(
        propuestas_path, propuestas_path.with_name(f"{propuestas_path.name}.lock"), _extraer, default_factory=list
    )


def descartar_propuesta_global(propuestas_path: Path, id_efecto: str) -> bool:
    """Elimina atómicamente una propuesta FX desde el archivo global de propuestas."""
    if not propuestas_path.exists():
        raise HTTPException(status_code=404, detail="No existen propuestas.")

    def _descartar(raw: Any) -> Tuple[List[Dict[str, Any]], bool, bool]:
        lista = list(raw) if isinstance(raw, list) else []
        filtradas = [p for p in lista if p.get("id_efecto") != id_efecto]
        return (lista, False, False) if len(filtradas) == len(lista) else (filtradas, True, True)

    return bool(leer_y_actualizar_json_atomico(
        propuestas_path, propuestas_path.with_name(f"{propuestas_path.name}.lock"), _descartar, default_factory=list
    ))
