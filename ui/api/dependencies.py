"""
ui/api/dependencies.py - Dependencias y helpers compartidos para routers FastAPI (<= 350 LOC).
"""

import logging
from pathlib import Path
from typing import Any, Dict, Tuple

from fastapi import HTTPException

from core.repositorio_novela import RepositorioNovela
from core.seguridad_rutas import RutaInseguraError, resolver_directorio_novela, sanitizar_slug
from main import StudioEngine

logger = logging.getLogger("NovelaViva.APIDependencies")


def get_engine() -> StudioEngine:
    """Retorna la instancia lazy singleton de StudioEngine desde app_state."""
    from ui.server import app_state
    return app_state.engine


def get_repositorio() -> RepositorioNovela:
    """Retorna el RepositorioNovela activo asociado al motor."""
    return get_engine().repositorio


def validar_novela_dir(engine: StudioEngine, slug: str) -> Tuple[Path, str]:
    """Sanitiza slug y verifica existencia del directorio de novela o lanza HTTP 400/404."""
    try:
        clean_slug = sanitizar_slug(slug)
        return resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True), clean_slug
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf


def cargar_metadata_segura(engine: StudioEngine, slug: str) -> Dict[str, Any]:
    """Carga metadata tolerante a errores para renderizado de portadas/resúmenes."""
    try:
        meta, _, _ = engine.cargar_datos_novela(slug)
        return meta
    except Exception as err:
        logger.warning(f"Error cargando metadata de '{slug}': {err}")
        return {}
