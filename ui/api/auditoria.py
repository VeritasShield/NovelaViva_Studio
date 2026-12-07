"""
ui/api/auditoria.py - Router FastAPI de solo lectura para Audit Traces de capítulos (<= 140 LOC).
"""

import json
import logging
from pathlib import Path
import re
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from filelock import FileLock, Timeout

from core.auditoria_redaccion import redactar_secretos, redactar_texto
from core.seguridad_rutas import RutaInseguraError, resolver_ruta_segura, sanitizar_nombre_capitulo, validar_hash_hex
from main import StudioEngine
from ui.api.dependencies import get_engine, validar_novela_dir

logger = logging.getLogger("NovelaViva.AuditoriaAPI")
router = APIRouter(prefix="/api/auditoria", tags=["auditoria"])

_RE_TRACE_ID = re.compile(r"^[0-9a-fA-F]{8,32}$")
_RE_TRACE_FILENAME = re.compile(r"^\d{8}_\d{6}_[0-9a-fA-F]{8}(?:_\d+)?\.json$")


def _resolver_cap_auditoria(engine: StudioEngine, slug: str, capitulo: str) -> tuple[str, str, Path]:
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    try:
        clean_cap = sanitizar_nombre_capitulo(capitulo)
        cap_dir = resolver_ruta_segura(novel_dir, ".auditoria", clean_cap)
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return clean_slug, clean_cap, cap_dir


def _listar_trazas_ficheros(cap_dir: Path) -> List[tuple[Path, Dict[str, Any]]]:
    archivos = [f for f in cap_dir.iterdir() if f.is_file() and _RE_TRACE_FILENAME.match(f.name)]
    encontrados: List[tuple[Path, Dict[str, Any]]] = []
    for jf in archivos:
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("trace_id"):
                encontrados.append((jf, data))
        except (OSError, json.JSONDecodeError) as err:
            logger.warning(f"Omitiendo archivo de auditoría ilegible '{jf.name}': {err}")
    encontrados.sort(key=lambda item: (str(item[1].get("timestamp_utc", "")), item[0].stat().st_mtime_ns if item[0].exists() else 0), reverse=True)
    return encontrados


@router.get("/{slug}/{capitulo}")
def listar_auditorias_capitulo(slug: str, capitulo: str, engine: StudioEngine = Depends(get_engine)) -> Dict[str, Any]:
    """Lista las trazas de auditoría disponibles para un capítulo ordenadas de más reciente a antigua."""
    clean_slug, clean_cap, cap_dir = _resolver_cap_auditoria(engine, slug, capitulo)
    if not cap_dir.exists() or not cap_dir.is_dir():
        return {"novela_slug": clean_slug, "nombre_capitulo": clean_cap, "trazas": []}

    lock_path = resolver_ruta_segura(cap_dir, ".auditoria.lock")
    try:
        with FileLock(str(lock_path), timeout=5.0):
            pares = _listar_trazas_ficheros(cap_dir)
    except Timeout as err:
        raise HTTPException(status_code=503, detail=f"Auditoría ocupada: {err}") from err

    resumenes = [
        redactar_secretos({
            "trace_id": data.get("trace_id"),
            "timestamp_utc": data.get("timestamp_utc"),
            "idioma_detectado": data.get("idioma_detectado"),
            "modo_validacion": data.get("modo_validacion"),
            "duracion_total_ms": data.get("duracion_total_ms"),
            "archivo_json": jf.name,
            "archivo_md": jf.with_suffix(".md").name,
            "metricas_calidad": data.get("metricas_calidad", {}),
        })
        for jf, data in pares
    ]
    return {"novela_slug": clean_slug, "nombre_capitulo": clean_cap, "trazas": resumenes}


@router.get("/{slug}/{capitulo}/{trace_id}", response_model=None)
def obtener_auditoria_capitulo(
    slug: str,
    capitulo: str,
    trace_id: str,
    formato: str = Query("json"),
    engine: StudioEngine = Depends(get_engine),
) -> Any:
    """Retorna la traza completa redactada en JSON o Markdown para el trace_id solicitado."""
    clean_slug, clean_cap, cap_dir = _resolver_cap_auditoria(engine, slug, capitulo)
    try:
        clean_trace = validar_hash_hex(trace_id)
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    if not _RE_TRACE_ID.match(clean_trace):
        raise HTTPException(status_code=400, detail="Identificador trace_id inválido.")

    fmt = formato.strip().lower()
    if fmt not in ("json", "md"):
        raise HTTPException(status_code=400, detail="El parámetro 'formato' debe ser 'json' o 'md'.")

    if not cap_dir.exists() or not cap_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"No existen trazas para {clean_slug}/{clean_cap}.")

    lock_path = resolver_ruta_segura(cap_dir, ".auditoria.lock")
    try:
        with FileLock(str(lock_path), timeout=5.0):
            pares = _listar_trazas_ficheros(cap_dir)
            match_jf = next(((jf, data) for jf, data in pares if str(data.get("trace_id", "")).lower() == clean_trace.lower()), None)
            if match_jf is None:
                raise HTTPException(status_code=404, detail=f"Traza '{clean_trace}' no encontrada.")
            jf, data = match_jf
            md_text = ""
            if fmt == "md":
                md_path = jf.with_suffix(".md")
                if md_path.exists():
                    md_text = md_path.read_text(encoding="utf-8")
    except Timeout as err:
        raise HTTPException(status_code=503, detail=f"Auditoría ocupada: {err}") from err

    if fmt == "md":
        if not md_text:
            raise HTTPException(status_code=404, detail=f"Archivo Markdown de traza '{clean_trace}' no encontrado.")
        return PlainTextResponse(content=redactar_texto(md_text), media_type="text/markdown; charset=utf-8")
    return redactar_secretos(data)
