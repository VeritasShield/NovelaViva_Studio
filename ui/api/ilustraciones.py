"""
ui/api/ilustraciones.py - Endpoints FastAPI para ilustraciones editoriales locales (.webp) (<= 350 LOC).
"""

import asyncio
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from core.ilustraciones_editorial import (
    MAX_BYTES_ILUSTRACION,
    eliminar_ilustracion_webp,
    guardar_ilustracion_webp,
    listar_slots_ilustraciones,
    obtener_ruta_webp,
    validar_slot_id,
)
from core.seguridad_rutas import (
    RutaInseguraError,
    sanitizar_nombre_archivo,
    sanitizar_nombre_capitulo,
)
from main import StudioEngine
from ui.api.dependencies import get_engine, validar_novela_dir

logger = logging.getLogger("NovelaViva.IlustracionesAPI")
router = APIRouter(prefix="/api/capitulos", tags=["ilustraciones"])

_MIME_PERMITIDOS = frozenset({
    "image/webp",
    "image/png",
    "image/jpeg",
    "image/jpg",
    "application/octet-stream",
    "",
})


def _validar_cap_y_slot(cap: str, slot_id: Optional[str] = None) -> tuple[str, Optional[str]]:
    """Valida nombre de capítulo y slot_id devolviendo HTTP 400 ante rutas inseguras."""
    try:
        clean_cap = sanitizar_nombre_capitulo(cap)
        clean_slot = validar_slot_id(slot_id) if slot_id is not None else None
        return clean_cap, clean_slot
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.get("/{slug}/ilustraciones/{cap}")
def listar_ilustraciones_capitulo(
    slug: str,
    cap: str,
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Lista las ranuras del manifiesto enriquecidas dinámicamente con existencia real en disco."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    clean_cap, _ = _validar_cap_y_slot(cap)
    slots = listar_slots_ilustraciones(novel_dir, clean_cap, slug=clean_slug)
    return {
        "status": "ok",
        "slug": clean_slug,
        "capitulo": clean_cap,
        "slots": slots,
    }


@router.post("/{slug}/ilustraciones/{cap}/{slot_id}")
async def subir_ilustracion_capitulo(
    slug: str,
    cap: str,
    slot_id: str,
    archivo: Optional[UploadFile] = File(default=None),
    file: Optional[UploadFile] = File(default=None),
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Valida, convierte a .webp y guarda atómicamente una ilustración local para una ranura."""
    upload = archivo or file
    if upload is None:
        raise HTTPException(status_code=422, detail="Se requiere el archivo de imagen ('archivo').")

    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    clean_cap, clean_slot = _validar_cap_y_slot(cap, slot_id)
    assert clean_slot is not None

    mime = str(getattr(upload, "content_type", "") or "").split(";")[0].strip().lower()
    if mime not in _MIME_PERMITIDOS:
        raise HTTPException(status_code=400, detail=f"Tipo MIME no soportado para ilustración: '{mime}'.")

    partes: List[bytes] = []
    total_leido = 0
    while True:
        chunk = await upload.read(65536)
        if not chunk:
            break
        total_leido += len(chunk)
        if total_leido > MAX_BYTES_ILUSTRACION:
            raise HTTPException(
                status_code=413,
                detail=f"La imagen supera el límite máximo de {MAX_BYTES_ILUSTRACION // (1024 * 1024)} MB.",
            )
        partes.append(chunk)

    contenido = b"".join(partes)
    try:
        res = await asyncio.to_thread(
            guardar_ilustracion_webp,
            novel_dir,
            clean_cap,
            clean_slot,
            contenido,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except Exception as err:
        logger.error("Error inesperado al guardar ilustración %s/%s/%s: %s", clean_slug, clean_cap, clean_slot, err)
        raise HTTPException(status_code=500, detail="No se pudo procesar la ilustración.") from err

    return {
        "status": "success",
        "slug": clean_slug,
        "capitulo": clean_cap,
        "slot_id": clean_slot,
        "ruta_relativa": res["ruta_relativa"],
        "url_imagen": f"/api/capitulos/{clean_slug}/html/ilustraciones/{clean_cap}/{clean_slot}.webp",
        "ancho": res["ancho"],
        "alto": res["alto"],
        "tamano_bytes": res["tamano_bytes"],
    }


@router.delete("/{slug}/ilustraciones/{cap}/{slot_id}")
def borrar_ilustracion_capitulo(
    slug: str,
    cap: str,
    slot_id: str,
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Elimina el archivo .webp de una ranura del capítulo si existe en disco."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    clean_cap, clean_slot = _validar_cap_y_slot(cap, slot_id)
    assert clean_slot is not None
    eliminado = eliminar_ilustracion_webp(novel_dir, clean_cap, clean_slot)
    return {
        "status": "success",
        "slug": clean_slug,
        "capitulo": clean_cap,
        "slot_id": clean_slot,
        "eliminado": eliminado,
    }


@router.get("/{slug}/html/ilustraciones/{cap}/{archivo}")
def servir_ilustracion_webp(
    slug: str,
    cap: str,
    archivo: str,
    engine: StudioEngine = Depends(get_engine),
) -> FileResponse:
    """Sirve el .webp compilado relativo al capítulo para el Live Reader (img-src 'self')."""
    novel_dir, _ = validar_novela_dir(engine, slug)
    clean_cap, _ = _validar_cap_y_slot(cap)
    try:
        clean_archivo = sanitizar_nombre_archivo(archivo, extensiones_permitidas=frozenset({".webp"}))
        clean_slot = validar_slot_id(Path(clean_archivo).stem)
        ruta_webp = obtener_ruta_webp(novel_dir, clean_cap, clean_slot)
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    if not ruta_webp.is_file():
        raise HTTPException(status_code=404, detail="Ilustración .webp no encontrada.")

    return FileResponse(
        ruta_webp,
        media_type="image/webp",
        headers={"Cache-Control": "no-store"},
    )
