"""API routes for Manual Web Bridge Mode ($0 COP, 0 Gemini API calls)."""

import time
from fastapi import APIRouter, Depends, HTTPException

from core.novela_ciclo_vida import registrar_operacion_activa
from core.seguridad_rutas import (
    RutaInseguraError,
    resolver_directorio_novela,
    sanitizar_nombre_capitulo,
    sanitizar_slug,
)
from core.web_bridge import WebBridgeIncompletoError, preparar_prompt_web_bridge
from main import StudioEngine
from ui.api.telemetry import telemetry_manager
from ui.orchestrator import ejecutar_pipeline_con_telemetria
from ui.schemas.compilacion_schema import CompilacionResponse
from ui.schemas.web_bridge_schema import (
    WebBridgeCompilarRequest,
    WebBridgePromptRequest,
    WebBridgePromptResponse,
)

router = APIRouter(prefix="/api/web-bridge", tags=["web-bridge"])


def get_engine() -> StudioEngine:
    from ui.server import app_state
    return app_state.engine


@router.post("/prompt", response_model=WebBridgePromptResponse)
async def generar_prompt_web_bridge(
    datos: WebBridgePromptRequest, engine: StudioEngine = Depends(get_engine)
) -> WebBridgePromptResponse:
    """Exporta el paquete completo Schema v2.5 listo para copiar en un chat externo."""
    try:
        paquete = preparar_prompt_web_bridge(
            engine=engine,
            slug=datos.novela_slug,
            nombre_capitulo=datos.nombre_capitulo,
            texto_crudo=datos.texto_crudo,
            max_vinetas_svg=datos.max_vinetas_svg,
            max_ilustraciones=datos.max_ilustraciones,
        )
        return WebBridgePromptResponse(**paquete)
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Error al ensamblar prompt web: {str(err)}") from err


@router.post("/compilar", response_model=CompilacionResponse)
async def compilar_con_puente_web(
    datos: WebBridgeCompilarRequest, engine: StudioEngine = Depends(get_engine)
) -> CompilacionResponse:
    """Ingesta la respuesta externa pegada y compila el capítulo con 0 llamadas API."""
    try:
        clean_slug = sanitizar_slug(datos.novela_slug)
        resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
        clean_cap = sanitizar_nombre_capitulo(datos.nombre_capitulo)
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf

    job_id = f"job_wb_{clean_slug}_{clean_cap}_{int(time.time() * 1000)}"
    try:
        with registrar_operacion_activa(clean_slug):
            opciones = dict(datos.opciones_ui or {})
            if datos.generar_auditoria is not None:
                opciones["generar_auditoria"] = datos.generar_auditoria

            _, pdf_salida, _, reporte = await ejecutar_pipeline_con_telemetria(
                job_id=job_id,
                novela_slug=clean_slug,
                capitulo_id=clean_cap,
                engine=engine,
                ws_manager=telemetry_manager,
                texto_crudo=datos.texto_crudo,
                exportar_pdf=datos.exportar_pdf,
                opciones_ui=opciones,
                traduccion_externa={
                    "texto_respuesta": datos.texto_respuesta,
                    "max_vinetas_svg": datos.max_vinetas_svg,
                    "forzar_incompleto": datos.forzar_incompleto,
                },
            )
        return CompilacionResponse(
            job_id=job_id,
            novela_slug=clean_slug,
            nombre_capitulo=clean_cap,
            html_url=f"/api/capitulos/{clean_slug}/html/{clean_cap}",
            pdf_url=f"/api/capitulos/{clean_slug}/pdf/{clean_cap}" if pdf_salida else None,
            mensaje="Capítulo compilado vía Puente Web Manual ($0 COP).",
            calidad_ia=reporte.get("calidad_ia", "100% Puente Web ($0 COP)"),
            proveedor_traduccion=reporte.get("proveedor_usado", "web_bridge"),
            es_fallback=bool(reporte.get("es_fallback", False)),
            porcentaje_procesado=reporte.get("porcentaje_procesado", 100),
            lotes_totales=reporte.get("lotes_totales", 1),
            lotes_completados=reporte.get("lotes_completados", 1),
            advertencias=reporte.get("advertencias", []),
            diagnostico_motor=reporte.get("diagnostico_motor"),
            audit_trace_id=reporte.get("audit_trace_id"),
            audit_summary=reporte.get("audit_summary"),
        )
    except WebBridgeIncompletoError as inc_err:
        raise HTTPException(
            status_code=422,
            detail={"codigo": "respuesta_incompleta", "razon": inc_err.razon, "mensaje": inc_err.mensaje},
        ) from inc_err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Error al compilar vía Puente Web: {str(err)}") from err
