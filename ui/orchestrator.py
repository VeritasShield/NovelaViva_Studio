"""
Sequential Telemetry Pipeline Orchestrator.
Emits intermediate stage telemetry over WebSockets and reads per-compilation immutable results.
"""

import asyncio
from concurrent.futures import Future
import logging
from pathlib import Path
import threading
from typing import Any, Dict, Optional, Set, Tuple

from core.compilacion_resultado import ResultadoCompilacion
from core.ia_circuit_breaker import GeminiTraduccionError
from core.novela_ciclo_vida import registrar_operacion_activa
from core.web_bridge import WebBridgeIncompletoError
from main import StudioEngine
from ui.api.telemetry import TelemetryManager

logger = logging.getLogger("NovelaViva.Orchestrator")


async def ejecutar_pipeline_con_telemetria(
    job_id: str,
    novela_slug: str,
    capitulo_id: str,
    engine: StudioEngine,
    ws_manager: TelemetryManager,
    texto_crudo: Optional[str] = None,
    exportar_pdf: bool = False,
    opciones_ui: Optional[Dict[str, Any]] = None,
    traduccion_externa: Optional[Dict[str, Any]] = None,
) -> Tuple[Path, Optional[Path], str, Dict[str, Any]]:
    """Ejecuta el pipeline editorial aislando diagnósticos y drenando futuros de telemetría."""
    def _obtener_info_circuit_breaker() -> Dict[str, Any]:
        cb = getattr(engine.gestor_ia, "circuit_breaker", None)
        if cb is None:
            return {"estado": "CLOSED", "fallos": 0}
        if hasattr(cb, "snapshot"):
            snap = cb.snapshot()
            return {"estado": snap["estado"], "fallos": snap["fallos"]}
        estado = getattr(cb, "state", "CLOSED")
        estado_str = getattr(estado, "value", str(estado))
        return {"estado": estado_str, "fallos": getattr(cb, "failure_count", 0)}

    def _obtener_info_traduccion() -> Dict[str, Any]:
        if traduccion_externa is not None:
            return {"proveedor": "web_bridge", "es_fallback": False}
        gestor = getattr(engine, "gestor_ia", None)
        if gestor is None:
            return {"proveedor": "free_httpx", "es_fallback": True}
        prov = getattr(gestor, "proveedor_activo_traduccion", "free_httpx")
        return {"proveedor": prov, "es_fallback": prov != "gemini"}

    async def emitir(
        etapa: str,
        progreso: int,
        msg: str,
        calidad_ia: Optional[str] = None,
        diagnostico_motor: Optional[Dict[str, Any]] = None,
    ) -> None:
        info_trad = _obtener_info_traduccion()
        info_cb = _obtener_info_circuit_breaker()
        payload = {
            "job_id": job_id,
            "etapa": etapa,
            "progreso_porcentaje": progreso,
            "mensaje": msg,
            "circuit_breaker": info_cb,
            "cb_state": info_cb["estado"],
            "proveedor_traduccion": info_trad["proveedor"],
            "fallback_activo": info_trad["es_fallback"],
            "calidad_ia": calidad_ia,
            "diagnostico_motor": diagnostico_motor,
        }
        await ws_manager.broadcast(job_id, payload)
        await asyncio.sleep(0.02)

    loop = asyncio.get_running_loop()
    futuros_lock = threading.Lock()
    futuros_pendientes: Set[Future[Any]] = set()

    def _registrar_fin_futuro(fut: Future[Any]) -> None:
        with futuros_lock:
            futuros_pendientes.discard(fut)
        if fut.cancelled():
            return
        exc = fut.exception()
        if exc is not None:
            logger.warning(f"Error emitiendo evento WebSocket de telemetría ({job_id}): {exc}")

    def callback_progreso_sync(etapa: str, progreso: int, msg: str) -> None:
        fut = asyncio.run_coroutine_threadsafe(emitir(etapa, progreso, msg), loop)
        with futuros_lock:
            futuros_pendientes.add(fut)
        fut.add_done_callback(_registrar_fin_futuro)

    async def _drenar_telemetria() -> None:
        with futuros_lock:
            pendientes = [f for f in futuros_pendientes if not f.done()]
        if pendientes:
            await asyncio.gather(*(asyncio.wrap_future(f) for f in pendientes), return_exceptions=True)

    try:
        with registrar_operacion_activa(novela_slug):
            await emitir("TRADUCCION", 5, "Iniciando compilación y preparando entorno...")
            forzar = bool(opciones_ui and opciones_ui.get("forzar_re_traduccion"))

            resultado = await asyncio.to_thread(
                engine.compilar_capitulo,
                slug=novela_slug,
                nombre_capitulo=capitulo_id,
                texto_crudo=texto_crudo,
                exportar_pdf=exportar_pdf,
                callback_progreso=callback_progreso_sync,
                opciones_ui=opciones_ui,
                forzar_re_traduccion=forzar,
                traduccion_externa=traduccion_externa,
            )
        await _drenar_telemetria()

        info_trad = _obtener_info_traduccion()
        resumen_aud: Optional[Dict[str, Any]] = None
        if isinstance(resultado, ResultadoCompilacion):
            ruta_html, ruta_pdf, md_block = resultado.ruta_html, resultado.ruta_pdf, resultado.markdown_block
            reporte_calidad = dict(resultado.reporte_traduccion or {})
            diag_motor = dict(resultado.diagnostico_motor or {})
            if resultado.resumen_auditoria:
                resumen_aud = dict(resultado.resumen_auditoria)
        else:
            ruta_html, ruta_pdf, md_block = resultado
            reporte_calidad = dict(getattr(engine.gestor_ia, "ultimo_reporte_traduccion", None) or {})
            diag_motor = dict(getattr(engine, "ultimo_diagnostico_motor", None) or {})

        if not reporte_calidad:
            reporte_calidad = {
                "proveedor_usado": info_trad["proveedor"],
                "es_fallback": info_trad["es_fallback"],
                "calidad_ia": "100% Procesado",
                "porcentaje_procesado": 100,
                "lotes_totales": 1,
                "lotes_completados": 1,
                "advertencias": [],
            }
        reporte_calidad["diagnostico_motor"] = diag_motor
        if resumen_aud:
            reporte_calidad["audit_trace_id"] = resumen_aud.get("trace_id")
            reporte_calidad["audit_summary"] = resumen_aud

        msg_completado = f"[5/5] Compilación exitosa ({reporte_calidad.get('calidad_ia', '100% Procesado')})."
        await emitir(
            "COMPLETADO",
            100,
            msg_completado,
            calidad_ia=reporte_calidad.get("calidad_ia"),
            diagnostico_motor=diag_motor,
        )
        return ruta_html, ruta_pdf, md_block, reporte_calidad
    except Exception as err:
        await _drenar_telemetria()
        if isinstance(err, WebBridgeIncompletoError):
            raise
        logger.error(f"Error en ejecución de pipeline ({job_id}): {err}", exc_info=True)
        info_trad = _obtener_info_traduccion()
        detalle = getattr(err, "detalle_api", None)
        if isinstance(err, GeminiTraduccionError):
            msg_error = f"Error en traducción con Gemini: {str(err)}"
            if detalle and str(detalle).strip() not in msg_error:
                msg_error += f" | Detalle API: {detalle}"
        else:
            msg_error = f"Fallo en la compilación: {str(err)}"

        await ws_manager.broadcast(job_id, {
            "job_id": job_id,
            "etapa": "ERROR",
            "progreso_porcentaje": 0,
            "mensaje": msg_error,
            "circuit_breaker": _obtener_info_circuit_breaker(),
            "proveedor_traduccion": info_trad["proveedor"],
            "fallback_activo": info_trad["es_fallback"],
        })
        raise
