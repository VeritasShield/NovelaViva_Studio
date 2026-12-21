"""API route for triggering full editorial compilation with live telemetry."""

import json
import time
from fastapi import APIRouter, HTTPException, Depends

from core.novela_ciclo_vida import registrar_operacion_activa
from core.repositorio_io import escribir_texto_atomico
from core.seguridad_rutas import (
    RutaInseguraError,
    resolver_directorio_novela,
    resolver_ruta_segura,
    sanitizar_nombre_capitulo,
    sanitizar_slug,
)
from main import StudioEngine
from ui.api.telemetry import telemetry_manager
from ui.orchestrator import ejecutar_pipeline_con_telemetria
from ui.schemas.compilacion_schema import CompilarCapituloRequest, CompilacionResponse

router = APIRouter(prefix="/api/compilar", tags=["compilacion"])


def get_engine() -> StudioEngine:
    from ui.server import app_state
    return app_state.engine


def _snapshot_manifest_si_tiene_slots(novel_dir, clean_cap: str):
    manifest_path = resolver_ruta_segura(novel_dir / "capitulos_html" / "ilustraciones", clean_cap, "manifest.json")
    if not manifest_path.is_file():
        return manifest_path, None
    try:
        raw = manifest_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        slots = data.get("slots") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        return (manifest_path, raw) if slots else (manifest_path, None)
    except (OSError, ValueError):
        return manifest_path, None


def _restaurar_manifest_si_vacio(manifest_path, snapshot_raw: str) -> None:
    debe_restaurar = not manifest_path.is_file()
    if not debe_restaurar:
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            slots = data.get("slots") if isinstance(data, dict) else (data if isinstance(data, list) else [])
            debe_restaurar = not bool(slots)
        except (OSError, ValueError):
            debe_restaurar = True
    if debe_restaurar:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        escribir_texto_atomico(manifest_path, snapshot_raw, lock_path=manifest_path.with_suffix(".json.lock"))


@router.post("", response_model=CompilacionResponse)
@router.post("/", response_model=CompilacionResponse)
async def compilar_capitulo_endpoint(
    datos: CompilarCapituloRequest, engine: StudioEngine = Depends(get_engine)
) -> CompilacionResponse:
    """
    Inicia la compilación del capítulo emitiendo las 5 etapas por WebSocket
    y devuelve las URLs directas para visualización en el iframe y descarga de PDF.
    """
    try:
        clean_slug = sanitizar_slug(datos.novela_slug)
        novel_dir = resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
        clean_cap = sanitizar_nombre_capitulo(datos.nombre_capitulo)
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf

    job_id = f"job_{clean_slug}_{clean_cap}_{int(time.time() * 1000)}"

    try:
        with registrar_operacion_activa(clean_slug):
            manifest_snap = _snapshot_manifest_si_tiene_slots(novel_dir, clean_cap) if datos.preservar_manifest_si_vacio else (None, None)
            opciones = dict(datos.opciones_ui or {})
            if datos.forzar_re_traduccion:
                opciones["forzar_re_traduccion"] = True
            if datos.generar_auditoria is not None:
                opciones["generar_auditoria"] = datos.generar_auditoria

            html_salida, pdf_salida, _, reporte = await ejecutar_pipeline_con_telemetria(
                job_id=job_id,
                novela_slug=clean_slug,
                capitulo_id=clean_cap,
                engine=engine,
                ws_manager=telemetry_manager,
                texto_crudo=datos.texto_crudo,
                exportar_pdf=datos.exportar_pdf,
                opciones_ui=opciones
            )
            if manifest_snap[1] is not None:
                _restaurar_manifest_si_vacio(manifest_snap[0], manifest_snap[1])

        html_url = f"/api/capitulos/{clean_slug}/html/{clean_cap}"
        pdf_url = f"/api/capitulos/{clean_slug}/pdf/{clean_cap}" if pdf_salida else None

        return CompilacionResponse(
            job_id=job_id,
            novela_slug=clean_slug,
            nombre_capitulo=clean_cap,
            html_url=html_url,
            pdf_url=pdf_url,
            mensaje="Capítulo compilado con éxito.",
            calidad_ia=reporte.get("calidad_ia", "100% Procesado"),
            proveedor_traduccion=reporte.get("proveedor_usado", "gemini"),
            es_fallback=reporte.get("es_fallback", False),
            porcentaje_procesado=reporte.get("porcentaje_procesado", 100),
            lotes_totales=reporte.get("lotes_totales", 1),
            lotes_completados=reporte.get("lotes_completados", 1),
            advertencias=reporte.get("advertencias", []),
            diagnostico_motor=reporte.get("diagnostico_motor"),
            audit_trace_id=reporte.get("audit_trace_id"),
            audit_summary=reporte.get("audit_summary"),
        )
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Error al compilar capítulo: {str(err)}")
