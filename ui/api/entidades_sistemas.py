"""
ui/api/entidades_sistemas.py - API REST CRUD para rangos de poder (tier 1..5) y glosario EN->ES (<= 180 LOC).
Persiste bajo FileLock en db_sitios_y_sistemas.json vía RepositorioNovela.
"""

from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException

from core.ia_terminologia_glosario import normalizar_rango, normalizar_termino
from core.repositorio_novela import RepositorioNovela
from core.seguridad_rutas import (
    RutaInseguraError,
    resolver_directorio_novela,
    sanitizar_identificador_entidad,
    sanitizar_slug,
)
from main import StudioEngine
from ui.schemas.entidades_schema import ActualizarRangoRequest, ActualizarTerminoRequest

router = APIRouter(prefix="/api/entidades", tags=["entidades_sistemas"])


def get_engine() -> StudioEngine:
    from ui.server import app_state
    return app_state.engine


def get_repositorio(engine: StudioEngine = Depends(get_engine)) -> RepositorioNovela:
    if hasattr(engine, "repositorio") and engine.repositorio:
        return engine.repositorio
    return RepositorioNovela(engine.biblioteca_path)


def _validar_novela_y_id(engine: StudioEngine, slug: str, item_id: str) -> tuple[str, str]:
    try:
        clean_slug = sanitizar_slug(slug)
        resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
        clean_id = sanitizar_identificador_entidad(item_id)
        return clean_slug, clean_id
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf


@router.put("/{novela_slug}/rangos/{rango_id}")
def actualizar_rango(
    novela_slug: str,
    rango_id: str,
    datos: ActualizarRangoRequest,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio),
) -> Dict[str, Any]:
    """Crea o actualiza un rango de poder (tier 1..5) en db_sitios_y_sistemas.json."""
    clean_slug, clean_rid = _validar_novela_y_id(engine, novela_slug, rango_id)
    norm = normalizar_rango(datos.model_dump(), clean_rid)
    if not norm:
        raise HTTPException(status_code=400, detail="Rango inválido o bloqueado por filtro anti-polución.")
    repo.actualizar_o_crear_rango(clean_slug, clean_rid, norm, proteger_existente=False)
    return {
        "status": "success",
        "mensaje": f"Rango '{norm['nombre_mostrar']}' guardado con éxito.",
        "rango_id": clean_rid,
        "rango": norm,
    }


@router.delete("/{novela_slug}/rangos/{rango_id}")
def eliminar_rango(
    novela_slug: str,
    rango_id: str,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio),
) -> Dict[str, Any]:
    """Elimina un rango de poder de db_sitios_y_sistemas.json."""
    clean_slug, clean_rid = _validar_novela_y_id(engine, novela_slug, rango_id)
    if not repo.eliminar_rango(clean_slug, clean_rid):
        raise HTTPException(status_code=404, detail=f"El rango '{clean_rid}' no existe.")
    return {
        "status": "success",
        "mensaje": f"Rango '{clean_rid}' eliminado con éxito.",
        "rango_id": clean_rid,
    }


@router.put("/{novela_slug}/terminos/{termino_id}")
def actualizar_termino(
    novela_slug: str,
    termino_id: str,
    datos: ActualizarTerminoRequest,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio),
) -> Dict[str, Any]:
    """Crea o actualiza un término EN->ES ligero (sin estilo visual) en db_sitios_y_sistemas.json."""
    clean_slug, clean_tid = _validar_novela_y_id(engine, novela_slug, termino_id)
    norm = normalizar_termino(datos.model_dump(), clean_tid)
    if not norm:
        raise HTTPException(status_code=400, detail="Término inválido o bloqueado por filtro anti-polución.")
    repo.actualizar_o_crear_termino(clean_slug, clean_tid, norm, proteger_existente=False)
    return {
        "status": "success",
        "mensaje": f"Término '{norm['termino_es']}' guardado con éxito.",
        "termino_id": clean_tid,
        "termino": norm,
    }


@router.delete("/{novela_slug}/terminos/{termino_id}")
def eliminar_termino(
    novela_slug: str,
    termino_id: str,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio),
) -> Dict[str, Any]:
    """Elimina un término del glosario ligero en db_sitios_y_sistemas.json."""
    clean_slug, clean_tid = _validar_novela_y_id(engine, novela_slug, termino_id)
    if not repo.eliminar_termino(clean_slug, clean_tid):
        raise HTTPException(status_code=404, detail=f"El término '{clean_tid}' no existe.")
    return {
        "status": "success",
        "mensaje": f"Término '{clean_tid}' eliminado con éxito.",
        "termino_id": clean_tid,
    }
