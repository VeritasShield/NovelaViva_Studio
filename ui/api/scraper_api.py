"""
ui/api/scraper_api.py - FastAPI Router para el Scraper Web Autónomo (<= 350 LOC).
Mantiene registro LRU acotado de tareas y referencias fuertes a asyncio.Task activas.
"""

import asyncio
from collections import OrderedDict
import logging
from typing import Any, Dict, List, Optional, Set
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from core.novela_ciclo_vida import registrar_operacion_activa
from core.seguridad_rutas import RutaInseguraError, sanitizar_slug
from scripts.scraper import NovelScraper
from scripts.scraping.url_guard import URLInseguraError, interpolar_url_capitulo, validar_url_externa
from ui.api.telemetry import telemetry_manager

logger = logging.getLogger("NovelaViva.ScraperAPI")

router = APIRouter(prefix="/api/scraper", tags=["scraper"])

MAX_TAREAS_SCRAPER: int = 50
_TAREAS_SCRAPER: OrderedDict[str, Dict[str, Any]] = OrderedDict()
_TAREAS_CANCELADAS: Set[str] = set()
_TAREAS_ACTIVAS: Set[asyncio.Task[Any]] = set()


class ScrapeJobRequest(BaseModel):
    novela_slug: str = Field(..., description="Slug de la novela destino")
    url: str = Field(..., description="URL de origen o plantilla con '{}'")
    mode: str = Field("single", description="Modo: 'single', 'range' o 'crawl'")
    chapter_number: Optional[int] = Field(None, ge=1, le=50000, description="Número de capítulo para modo 'single'")
    start_chapter: Optional[int] = Field(1, ge=1, le=50000, description="Capítulo inicial para 'range' o 'crawl'")
    end_chapter: Optional[int] = Field(10, ge=1, le=50000, description="Capítulo final para modo 'range'")
    max_chapters: Optional[int] = Field(10, ge=1, le=200, description="Límite de capítulos para modo 'crawl'")
    delay: float = Field(1.0, ge=0.0, le=30.0, description="Pausa entre peticiones (segundos)")
    timeout: float = Field(20.0, ge=3.0, le=60.0, description="Timeout HTTP por petición")
    overwrite: bool = Field(False, description="Sobrescribir capítulos existentes en disco")
    selector: Optional[str] = Field(None, description="Selector CSS personalizado para el texto")


class ScrapeJobResponse(BaseModel):
    status: str
    job_id: str
    mensaje: str


def _registrar_tarea_lru(job_id: str, entry: Dict[str, Any]) -> None:
    """Inserta una tarea manteniendo un máximo estricto de `MAX_TAREAS_SCRAPER` entradas."""
    _TAREAS_SCRAPER[job_id] = entry
    _TAREAS_SCRAPER.move_to_end(job_id)
    while len(_TAREAS_SCRAPER) > MAX_TAREAS_SCRAPER:
        old_id, _ = _TAREAS_SCRAPER.popitem(last=False)
        _TAREAS_CANCELADAS.discard(old_id)


def _limpiar_task_completada(task: asyncio.Task[Any]) -> None:
    _TAREAS_ACTIVAS.discard(task)
    if not task.cancelled():
        exc = task.exception()
        if exc is not None:
            logger.error(f"Excepción no capturada en task de scraping: {exc}", exc_info=exc)


async def _ejecutar_tarea_scraping(job_id: str, req: ScrapeJobRequest) -> None:
    """Ejecutor asíncrono en segundo plano que despacha peticiones y emite telemetría."""
    from ui.server import app_state
    bib_dir = getattr(app_state.engine, "biblioteca_path", None)
    scraper = NovelScraper(timeout=req.timeout, default_delay=req.delay, biblioteca_dir=bib_dir)
    capitulos_guardados: List[str] = []

    async def emitir_progreso(
        tipo: str,
        progreso: int,
        msg: str,
        cap_actual: Optional[int] = None,
        total_caps: Optional[int] = None,
        cap_guardado: Optional[str] = None,
        error_msg: Optional[str] = None
    ) -> None:
        payload = {
            "job_id": job_id,
            "tipo": tipo,
            "etapa": "SCRAPING",
            "progreso_porcentaje": progreso,
            "capitulo_actual": cap_actual,
            "total_capitulos": total_caps,
            "mensaje": msg,
            "capitulo_guardado": cap_guardado,
            "error": error_msg
        }
        if job_id in _TAREAS_SCRAPER:
            _TAREAS_SCRAPER[job_id]["ultimo_estado"] = payload
        await telemetry_manager.broadcast(job_id, payload)
        await asyncio.sleep(0.01)

    try:
        with registrar_operacion_activa(req.novela_slug):
            await emitir_progreso("SCRAPER_PROGRESO", 5, f"Iniciando scraper en modo '{req.mode}'...")

            if req.mode == "range":
                start = req.start_chapter or 1
                end = req.end_chapter or start
                total = max(1, end - start + 1)

                for idx_n, n in enumerate(range(start, end + 1)):
                    if job_id in _TAREAS_CANCELADAS:
                        await emitir_progreso("SCRAPER_CANCELADO", int((idx_n / total) * 100), "Tarea cancelada por el usuario.")
                        return

                    url_cap = interpolar_url_capitulo(req.url, n, resolver_dns=False)
                    pct = int(5 + (idx_n / total) * 90)
                    await emitir_progreso("SCRAPER_PROGRESO", pct, f"Descargando capítulo {n}...", cap_actual=n, total_caps=end)

                    try:
                        path, _ = await asyncio.to_thread(
                            scraper.scrape_url,
                            url=url_cap,
                            novel_slug=req.novela_slug,
                            chapter_number=n,
                            custom_selector=req.selector,
                            overwrite=req.overwrite
                        )
                        capitulos_guardados.append(path.name)
                        pct_ok = int(5 + ((idx_n + 1) / total) * 90)
                        await emitir_progreso("SCRAPER_CAPITULO_LISTO", pct_ok, f"Guardado: {path.name}", cap_actual=n, total_caps=end, cap_guardado=path.name)
                    except Exception as err:
                        logger.warning(f"Error descargando {url_cap}: {err}")
                        await emitir_progreso("SCRAPER_PROGRESO", pct, f"Error en capítulo {n}: {err}", cap_actual=n, total_caps=end, error_msg=str(err))

                    if req.delay > 0:
                        await asyncio.sleep(req.delay)

            elif req.mode == "crawl":
                max_c = req.max_chapters or 10
                curr_url = req.url
                curr_num = req.start_chapter

                for idx_c in range(1, max_c + 1):
                    if job_id in _TAREAS_CANCELADAS:
                        await emitir_progreso("SCRAPER_CANCELADO", int((idx_c / max_c) * 100), "Crawl cancelado por el usuario.")
                        return

                    if not curr_url:
                        break

                    pct = int(5 + ((idx_c - 1) / max_c) * 90)
                    await emitir_progreso("SCRAPER_PROGRESO", pct, f"Rastreando [{idx_c}/{max_c}]: {curr_url}...", cap_actual=idx_c, total_caps=max_c)

                    try:
                        path, chapter = await asyncio.to_thread(
                            scraper.scrape_url,
                            url=curr_url,
                            novel_slug=req.novela_slug,
                            chapter_number=curr_num,
                            custom_selector=req.selector,
                            overwrite=req.overwrite
                        )
                        capitulos_guardados.append(path.name)
                        pct_ok = int(5 + (idx_c / max_c) * 90)
                        await emitir_progreso("SCRAPER_CAPITULO_LISTO", pct_ok, f"Guardado: {path.name} ({chapter.title[:30]})", cap_actual=idx_c, total_caps=max_c, cap_guardado=path.name)
                        curr_url = chapter.next_url
                        if curr_num is not None:
                            curr_num += 1
                    except Exception as err:
                        logger.error(f"Error en crawl en {curr_url}: {err}")
                        await emitir_progreso("SCRAPER_PROGRESO", pct, f"Fallo en {curr_url}: {err}", cap_actual=idx_c, total_caps=max_c, error_msg=str(err))
                        break

                    if req.delay > 0:
                        await asyncio.sleep(req.delay)

            else:
                await emitir_progreso("SCRAPER_PROGRESO", 30, f"Descargando capítulo único desde {req.url}...")
                path, chapter = await asyncio.to_thread(
                    scraper.scrape_url,
                    url=req.url,
                    novel_slug=req.novela_slug,
                    chapter_number=req.chapter_number,
                    custom_selector=req.selector,
                    overwrite=req.overwrite
                )
                capitulos_guardados.append(path.name)
                await emitir_progreso("SCRAPER_CAPITULO_LISTO", 90, f"Guardado: {path.name}", cap_guardado=path.name)

            if job_id in _TAREAS_SCRAPER:
                _TAREAS_SCRAPER[job_id]["status"] = "COMPLETADO"
                _TAREAS_SCRAPER[job_id]["capitulos"] = capitulos_guardados
            await telemetry_manager.broadcast(job_id, {
                "job_id": job_id,
                "tipo": "SCRAPER_COMPLETADO",
                "etapa": "COMPLETADO",
                "progreso_porcentaje": 100,
                "capitulos_guardados": capitulos_guardados,
                "mensaje": f"Scraping finalizado. {len(capitulos_guardados)} capítulos guardados en 'capitulos_crudos/'."
            })

    except Exception as exc:
        logger.error(f"Fallo general en tarea de scraper ({job_id}): {exc}", exc_info=True)
        if job_id in _TAREAS_SCRAPER:
            _TAREAS_SCRAPER[job_id]["status"] = "ERROR"
            _TAREAS_SCRAPER[job_id]["error"] = str(exc)
        await telemetry_manager.broadcast(job_id, {
            "job_id": job_id,
            "tipo": "SCRAPER_ERROR",
            "etapa": "ERROR",
            "progreso_porcentaje": 0,
            "mensaje": f"Error en scraping: {str(exc)}"
        })
    finally:
        scraper.close()
        _TAREAS_CANCELADAS.discard(job_id)


@router.post("/start", response_model=ScrapeJobResponse)
async def iniciar_scraping(req: ScrapeJobRequest) -> ScrapeJobResponse:
    """Inicia una tarea de scraping asíncrona validando slug, rango y seguridad SSRF de la URL."""
    if not req.novela_slug.strip() or not req.url.strip():
        raise HTTPException(status_code=400, detail="Debe especificar 'novela_slug' y 'url'")

    try:
        req.novela_slug = sanitizar_slug(req.novela_slug)
        if req.mode == "range":
            start = req.start_chapter or 1
            end = req.end_chapter or start
            if end < start or (end - start) > 200:
                raise HTTPException(status_code=400, detail="El rango de capítulos debe ser válido y no exceder 200 capítulos por lote.")
            interpolar_url_capitulo(req.url, start, resolver_dns=False)
        else:
            validar_url_externa(req.url, resolver_dns=False)
    except (RutaInseguraError, URLInseguraError) as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    job_id = f"scraper_{uuid.uuid4().hex[:8]}"
    _registrar_tarea_lru(job_id, {
        "job_id": job_id,
        "req": req.model_dump() if hasattr(req, "model_dump") else req.dict(),
        "status": "INICIANDO",
        "capitulos": []
    })

    tarea = asyncio.create_task(_ejecutar_tarea_scraping(job_id, req))
    _TAREAS_ACTIVAS.add(tarea)
    tarea.add_done_callback(_limpiar_task_completada)

    return ScrapeJobResponse(
        status="started",
        job_id=job_id,
        mensaje="Tarea de scraping iniciada exitosamente."
    )


@router.get("/status/{job_id}")
async def obtener_estado_scraper(job_id: str) -> Dict[str, Any]:
    """Retorna el estado actual de una tarea de scraping."""
    if job_id not in _TAREAS_SCRAPER:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    return _TAREAS_SCRAPER[job_id]


@router.post("/stop/{job_id}")
async def cancelar_scraping(job_id: str) -> Dict[str, Any]:
    """Solicita la cancelación de una tarea en ejecución."""
    if job_id not in _TAREAS_SCRAPER:
        raise HTTPException(status_code=404, detail="Tarea no encontrada")
    _TAREAS_CANCELADAS.add(job_id)
    return {"status": "cancelled", "job_id": job_id, "mensaje": "Cancelación solicitada."}
