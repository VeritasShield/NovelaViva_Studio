"""
ui/api/novelas_metricas.py - Sub-router de métricas globales y helpers de conteo en disco (<= 350 LOC).
"""

import logging
from pathlib import Path
import re
from typing import Any, Dict, List

from fastapi import APIRouter, Depends

from main import StudioEngine
from ui.api.dependencies import get_engine

logger = logging.getLogger("NovelaViva.NovelasMetricasAPI")
router = APIRouter(tags=["novelas"])


def calcular_resumen_disco(novel_dir: Path) -> Dict[str, Any]:
    """Calcula de forma centralizada conteos de capítulos y caché de traducción para una novela."""
    crudos_stems = [p.stem for p in (novel_dir / "capitulos_crudos").glob("*.txt") if p.is_file()]
    compilados_stems = [p.stem for p in (novel_dir / "capitulos_html").glob("*.html") if p.is_file()]
    todos_caps = sorted(set(crudos_stems) | set(compilados_stems))

    cache_dir = novel_dir / ".cache_traduccion"
    cache_count = cache_size_kb = 0
    if cache_dir.exists():
        cache_files = list(cache_dir.glob("*.json"))
        cache_count = len(cache_files)
        cache_size_kb = sum(f.stat().st_size for f in cache_files) // 1024

    return {
        "crudos_count": len(crudos_stems),
        "compilados_count": len(compilados_stems),
        "todos_caps": todos_caps,
        "cache_count": cache_count,
        "cache_size_kb": cache_size_kb,
    }


def _sugerir_siguiente_cap(capitulos: List[str]) -> str:
    """Calcula automáticamente el identificador sugerido para el siguiente capítulo."""
    if not capitulos:
        return "capitulo_1"
    max_num = 0
    prefijo = "capitulo_"
    for c in capitulos:
        m = re.search(r'^(.*?)(\d+)$', c)
        if m:
            num = int(m.group(2))
            if num > max_num:
                max_num = num
                prefijo = m.group(1) or "capitulo_"
    return f"{prefijo}{max_num + 1}" if max_num > 0 else f"capitulo_{len(capitulos) + 1}"


@router.get("/metricas")
def obtener_metricas_estudio(engine: StudioEngine = Depends(get_engine)) -> Dict[str, Any]:
    """Retorna las métricas cuantitativas globales de la biblioteca del estudio."""
    slugs = engine.listar_novelas()
    total_capitulos_todos = total_capitulos_compilados = total_personajes = 0
    cache_fragmentos_totales = cache_tamano_kb_total = 0
    sugerencias: Dict[str, str] = {}

    for s in slugs:
        try:
            _, personajes, _ = engine.cargar_datos_novela(s)
            res = calcular_resumen_disco(engine.biblioteca_path / s)
            total_capitulos_todos += len(res["todos_caps"])
            total_capitulos_compilados += res["compilados_count"]
            total_personajes += len(personajes)
            sugerencias[s] = _sugerir_siguiente_cap(res["todos_caps"])
            cache_fragmentos_totales += res["cache_count"]
            cache_tamano_kb_total += res["cache_size_kb"]
        except Exception as err:
            logger.warning(f"Error calculando métricas de '{s}': {err}")
            continue

    bytes_totales = 0
    if engine.biblioteca_path.exists():
        for archivo in engine.biblioteca_path.rglob("*"):
            if archivo.is_file():
                bytes_totales += archivo.stat().st_size

    return {
        "total_novelas": len(slugs),
        "total_capitulos": total_capitulos_todos,
        "total_capitulos_compilados": total_capitulos_compilados,
        "total_personajes": total_personajes,
        "total_personajes_registrados": total_personajes,
        "cache_fragmentos": cache_fragmentos_totales,
        "cache_tamano_kb": cache_tamano_kb_total,
        "almacenamiento_mb": round(bytes_totales / (1024 * 1024), 2),
        "siguiente_capitulo_sugerido_por_novela": sugerencias,
    }
