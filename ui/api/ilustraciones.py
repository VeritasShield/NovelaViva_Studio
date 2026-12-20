"""
ui/api/ilustraciones.py - Endpoints FastAPI para ilustraciones editoriales locales (.webp) (<= 350 LOC).
"""

import asyncio
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from core.compilador_config import (
    resolver_aspect_ratio_ilustraciones,
    resolver_modelo_imagen_api,
)
from core.ia_gemini_config import extraer_claves_api
from core.ia_generador_imagenes import (
    CATALOGO_MODELOS_IMAGEN,
    ErrorGeneracionImagenAPI,
    generar_y_guardar_ilustracion_api,
)
from core.ia_imagenes_diagnostico import (
    consultar_modelos_imagen_disponibles,
    estado_circuit_breakers_imagenes,
    obtener_cb_modelo_imagen,
)
from core.ilustraciones_continuidad import listar_slots_con_continuidad
from core.ilustraciones_editorial import (
    MAX_BYTES_ILUSTRACION,
    actualizar_escala_slot,
    eliminar_ilustracion_webp,
    guardar_ilustracion_webp,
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
from ui.schemas.ilustraciones_schema import (
    ActualizarEscalaSlotRequest,
    GenerarFaltantesRequest,
    GenerarIlustracionRequest,
    adquirir_slot_generacion as _adquirir_slot_generacion,
    refrescar_style_escalas_html as _refrescar_style_escalas_html,
    serializar_diagnostico_api_imagenes,
    serializar_resultado_webp as _serializar_resultado_webp,
)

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


def _resolver_claves_o_400(cfg: Dict[str, Any]) -> List[str]:
    claves = extraer_claves_api(ia_config=cfg.get("ia"), config=cfg)
    if not claves:
        raise HTTPException(
            status_code=400,
            detail=(
                "No hay ninguna Gemini API Key configurada para generación de imágenes. "
                "Puedes continuar usando 'Copiar Prompt Nano Banana' y arrastrar/soltar el .webp manualmente."
            ),
        )
    return claves


def _listar_slots_enriquecidos(engine: StudioEngine, novel_dir: Path, clean_slug: str, clean_cap: str) -> List[Dict[str, Any]]:
    _, db_p, db_s = engine.cargar_datos_novela(clean_slug)
    return listar_slots_con_continuidad(novel_dir, clean_cap, slug=clean_slug, db_personajes=db_p, db_sitios=db_s)

def _validar_cap_y_slot(cap: str, slot_id: Optional[str] = None) -> tuple[str, Optional[str]]:
    """Valida nombre de capítulo y slot_id devolviendo HTTP 400 ante rutas inseguras."""
    try:
        clean_cap = sanitizar_nombre_capitulo(cap)
        clean_slot = validar_slot_id(slot_id) if slot_id is not None else None
        return clean_cap, clean_slot
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.get("/ilustraciones/diagnostico-api")
async def diagnosticar_api_imagenes(
    forzar_refresh: bool = False,
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Probe $0 COP de claves y modelos de imagen visibles sin exponer credenciales."""
    cfg = getattr(engine, "config", None) or {}
    claves = extraer_claves_api(ia_config=cfg.get("ia"), config=cfg)
    modelo = resolver_modelo_imagen_api(config=cfg)
    ratio = resolver_aspect_ratio_ilustraciones(config=cfg)
    probe = await consultar_modelos_imagen_disponibles(claves, forzar_refresh=forzar_refresh)
    return serializar_diagnostico_api_imagenes(
        num_claves=len(claves),
        modelo_activo=modelo,
        aspect_ratio=ratio,
        cb_modelo=obtener_cb_modelo_imagen(modelo).snapshot(),
        estado_cbs=estado_circuit_breakers_imagenes(),
        probe_info=probe,
        catalogo_modelos=CATALOGO_MODELOS_IMAGEN,
    )


@router.get("/{slug}/ilustraciones/{cap}")
def listar_ilustraciones_capitulo(
    slug: str, cap: str, engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Lista las ranuras del manifiesto enriquecidas dinámicamente con existencia real en disco."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    clean_cap, _ = _validar_cap_y_slot(cap)
    slots = _listar_slots_enriquecidos(engine, novel_dir, clean_slug, clean_cap)
    return {"status": "ok", "slug": clean_slug, "capitulo": clean_cap, "slots": slots}


@router.patch("/{slug}/ilustraciones/{cap}/{slot_id}")
def actualizar_escala_ilustracion_slot(
    slug: str,
    cap: str,
    slot_id: str,
    body: ActualizarEscalaSlotRequest = Body(...),
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Persiste la escala porcentual 3NF (40..100 o null) de una ranura y refresca el HTML compilado."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    clean_cap, clean_slot = _validar_cap_y_slot(cap, slot_id)
    assert clean_slot is not None
    try:
        res = actualizar_escala_slot(novel_dir, clean_cap, clean_slot, body.escala_pct)
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf
    except (ValueError, RutaInseguraError) as err_val:
        raise HTTPException(status_code=400, detail=str(err_val)) from err_val
    _refrescar_style_escalas_html(novel_dir, clean_cap, res["slots"])
    return {
        "status": "success",
        "slug": clean_slug,
        "capitulo": clean_cap,
        "slot_id": clean_slot,
        "escala_pct": res["escala_pct"],
    }


@router.post("/{slug}/ilustraciones/{cap}/generar-faltantes")
async def generar_ilustraciones_faltantes(
    slug: str,
    cap: str,
    body: Optional[GenerarFaltantesRequest] = Body(default=None),
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Genera bajo demanda secuencialmente solo las ranuras pendientes (existe_webp == False)."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    clean_cap, _ = _validar_cap_y_slot(cap)
    slots = _listar_slots_enriquecidos(engine, novel_dir, clean_slug, clean_cap)
    pendientes = [s for s in slots if not s.get("existe_webp")]
    if not pendientes:
        return {
            "status": "ok", "slug": clean_slug, "capitulo": clean_cap,
            "generadas": [], "pendientes_restantes": 0, "error": None, "error_status": None,
        }

    cfg = getattr(engine, "config", None) or {}
    claves = _resolver_claves_o_400(cfg)
    req = body or GenerarFaltantesRequest()
    modelo = req.modelo_imagen_api or resolver_modelo_imagen_api(config=cfg)
    ratio = req.aspect_ratio or resolver_aspect_ratio_ilustraciones(config=cfg)

    generadas: List[Dict[str, Any]] = []
    error_msg: Optional[str] = None
    error_status: Optional[int] = None

    for slot in pendientes:
        slot_id = slot["id"]
        prompt = str(slot.get("prompt_nano_banana") or "").strip()
        if not prompt:
            continue
        try:
            with _adquirir_slot_generacion(clean_slug, clean_cap, slot_id):
                res = await generar_y_guardar_ilustracion_api(
                    novel_dir, clean_cap, slot_id, prompt,
                    claves=claves, modelo=modelo, aspect_ratio=ratio,
                )
            generadas.append(_serializar_resultado_webp(clean_slug, clean_cap, slot_id, res))
        except HTTPException as err_http:
            error_msg, error_status = str(err_http.detail), err_http.status_code
            if err_http.status_code != 409:
                break
        except ErrorGeneracionImagenAPI as err_api:
            error_msg, error_status = err_api.mensaje_usuario, err_api.status_code
            if err_api.abortar_lote:
                break

    if not generadas and error_msg is not None:
        raise HTTPException(status_code=error_status or 502, detail=error_msg)

    restantes = max(0, len(pendientes) - len(generadas))
    return {
        "status": "partial" if error_msg else "ok",
        "slug": clean_slug, "capitulo": clean_cap,
        "generadas": generadas, "pendientes_restantes": restantes,
        "error": error_msg, "error_status": error_status,
    }


@router.post("/{slug}/ilustraciones/{cap}/{slot_id}/generar")
async def generar_ilustracion_slot(
    slug: str,
    cap: str,
    slot_id: str,
    body: Optional[GenerarIlustracionRequest] = Body(default=None),
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Genera bajo demanda la ilustración .webp de una ranura mediante API Gemini/Imagen."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    clean_cap, clean_slot = _validar_cap_y_slot(cap, slot_id)
    assert clean_slot is not None

    req = body or GenerarIlustracionRequest()
    slots = _listar_slots_enriquecidos(engine, novel_dir, clean_slug, clean_cap)
    slot_info = next((s for s in slots if s.get("id") == clean_slot), None)
    prompt = str(req.prompt_override or (slot_info or {}).get("prompt_nano_banana") or "").strip()
    if not prompt:
        if slot_info is None:
            raise HTTPException(status_code=404, detail=f"Ranura '{clean_slot}' no encontrada en manifest.json.")
        raise HTTPException(status_code=400, detail="La ranura no tiene un prompt válido para generar la imagen.")

    cfg = getattr(engine, "config", None) or {}
    claves = _resolver_claves_o_400(cfg)
    modelo = req.modelo_imagen_api or resolver_modelo_imagen_api(config=cfg)
    ratio = req.aspect_ratio or resolver_aspect_ratio_ilustraciones(config=cfg)

    with _adquirir_slot_generacion(clean_slug, clean_cap, clean_slot):
        try:
            res = await generar_y_guardar_ilustracion_api(
                novel_dir, clean_cap, clean_slot, prompt,
                claves=claves, modelo=modelo, aspect_ratio=ratio,
            )
        except ErrorGeneracionImagenAPI as err_api:
            raise HTTPException(status_code=err_api.status_code, detail=err_api.mensaje_usuario) from err_api
        except ValueError as err_val:
            raise HTTPException(status_code=400, detail=str(err_val)) from err_val

    return _serializar_resultado_webp(clean_slug, clean_cap, clean_slot, res, con_status=True)


@router.post("/{slug}/ilustraciones/{cap}/{slot_id}")
async def subir_ilustracion_capitulo(
    slug: str, cap: str, slot_id: str,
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
            raise HTTPException(status_code=413, detail=f"La imagen supera el límite máximo de {MAX_BYTES_ILUSTRACION // (1024 * 1024)} MB.")
        partes.append(chunk)

    contenido = b"".join(partes)
    try:
        res = await asyncio.to_thread(guardar_ilustracion_webp, novel_dir, clean_cap, clean_slot, contenido)
    except (ValueError, RutaInseguraError) as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except Exception as err:
        logger.error("Error inesperado al guardar ilustración %s/%s/%s: %s", clean_slug, clean_cap, clean_slot, err)
        raise HTTPException(status_code=500, detail="No se pudo procesar la ilustración.") from err

    return _serializar_resultado_webp(clean_slug, clean_cap, clean_slot, res, con_status=True)


@router.delete("/{slug}/ilustraciones/{cap}/{slot_id}")
def borrar_ilustracion_capitulo(
    slug: str, cap: str, slot_id: str, engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Elimina el archivo .webp de una ranura del capítulo si existe en disco."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    clean_cap, clean_slot = _validar_cap_y_slot(cap, slot_id)
    assert clean_slot is not None
    eliminado = eliminar_ilustracion_webp(novel_dir, clean_cap, clean_slot)
    return {"status": "success", "slug": clean_slug, "capitulo": clean_cap, "slot_id": clean_slot, "eliminado": eliminado}


@router.get("/{slug}/html/ilustraciones/{cap}/{archivo}")
def servir_ilustracion_webp(
    slug: str, cap: str, archivo: str, engine: StudioEngine = Depends(get_engine),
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

    return FileResponse(ruta_webp, media_type="image/webp", headers={"Cache-Control": "no-store"})
