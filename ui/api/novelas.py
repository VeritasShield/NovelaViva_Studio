"""
ui/api/novelas.py - Router FastAPI CRUD núcleo de novelas (<= 350 LOC).
"""

import logging
import os
import shutil
import stat
import sys
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from core.sanitizador_html_css import validar_tema_caja_especial, validar_tema_novela
from main import StudioEngine
from ui.api.dependencies import get_engine, validar_novela_dir
from ui.api.novelas_metricas import calcular_resumen_disco, router as metricas_router
from ui.api.novelas_portadas import _generar_portada_svg_default, router as portadas_router
from ui.schemas.novelas_schema import NovelaCrearRequest, NovelaDetalle, NovelaResumen, TemaUpdateRequest

logger = logging.getLogger("NovelaViva.NovelasAPI")
router = APIRouter(prefix="/api/novelas", tags=["novelas"])

__all__ = ["router", "get_engine", "_generar_portada_svg_default"]


@router.get("", response_model=List[NovelaResumen])
@router.get("/", response_model=List[NovelaResumen])
def listar_novelas(engine: StudioEngine = Depends(get_engine)) -> List[NovelaResumen]:
    """Lista todas las novelas disponibles en la biblioteca con métricas ricas para el Studio Dashboard."""
    slugs = engine.listar_novelas()
    resumenes: List[NovelaResumen] = []

    for slug in slugs:
        novel_dir = engine.biblioteca_path / slug
        try:
            meta, personajes, _ = engine.cargar_datos_novela(slug)
            res = calcular_resumen_disco(novel_dir)
            total_caps = max(res["crudos_count"], res["compilados_count"])
            personajes_resumen = [
                {
                    "id": pid,
                    "nombre": pdata.get("nombre_mostrar", pid.capitalize()),
                    "emoji": pdata.get("emoji", "👤"),
                    "color": pdata.get("color_texto", "#e2e8f0"),
                }
                for pid, pdata in list(personajes.items())[:5]
            ]
            resumenes.append(NovelaResumen(
                id=slug,
                titulo=meta.get("titulo", slug),
                autor=meta.get("autor", "Autor Desconocido"),
                genero=meta.get("genero", "Fantasía"),
                estilo_visual=meta.get("estilo_visual", "holografico_oscuro"),
                tema_cajas=validar_tema_caja_especial(meta.get("tema_cajas"), defecto="default"),
                capitulos_count=total_caps,
                capitulos_crudos_count=res["crudos_count"],
                capitulos_compilados_count=res["compilados_count"],
                personajes_count=len(personajes),
                personajes_resumen=personajes_resumen,
                portada_url=f"/api/novelas/{slug}/portada",
                cache_metrics={"fragmentos": res["cache_count"], "tamano_kb": res["cache_size_kb"]},
            ))
        except Exception as err:
            logger.warning(f"Omitiendo novela '{novel_dir.name}' en listado: {err}")
            continue
    return resumenes


@router.post("", response_model=NovelaResumen)
@router.post("/", response_model=NovelaResumen)
def crear_novela(datos: NovelaCrearRequest, engine: StudioEngine = Depends(get_engine)) -> NovelaResumen:
    """Crea una nueva novela con su árbol de carpetas y bases de datos inicializadas."""
    try:
        slug = engine.crear_novela(
            titulo=datos.titulo, genero=datos.genero, autor=datos.autor, estilo=datos.estilo, tema_cajas=datos.tema_cajas
        )
        if not slug:
            slug = engine.crear_novela(
                titulo=f"novela_{int(time.time())}",
                genero=datos.genero, autor=datos.autor, estilo=datos.estilo, tema_cajas=datos.tema_cajas,
            )
        meta, personajes, _ = engine.cargar_datos_novela(slug)
        return NovelaResumen(
            id=slug,
            titulo=meta.get("titulo", datos.titulo),
            autor=meta.get("autor", datos.autor),
            genero=meta.get("genero", datos.genero),
            estilo_visual=meta.get("estilo_visual", datos.estilo),
            tema_cajas=validar_tema_caja_especial(meta.get("tema_cajas", datos.tema_cajas), defecto="default"),
            capitulos_count=0,
            capitulos_crudos_count=0,
            capitulos_compilados_count=0,
            personajes_count=len(personajes),
            personajes_resumen=[],
            portada_url=f"/api/novelas/{slug}/portada",
            cache_metrics={"fragmentos": 0, "tamano_kb": 0},
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error creando la novela: {str(exc)}")


# Registrar sub-routers estáticos (/metricas, /{slug}/portada*) antes de /{slug}
router.include_router(metricas_router)
router.include_router(portadas_router)


@router.delete("/{slug}")
def eliminar_novela_endpoint(slug: str, engine: StudioEngine = Depends(get_engine)) -> Dict[str, Any]:
    """Elimina permanentemente una novela y todos sus recursos en disco de forma segura."""
    novel_dir, slug_limpio = validar_novela_dir(engine, slug)

    def _on_rm_exc(func: Any, path: str, exc: Any) -> None:
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except Exception as rm_err:
            logger.warning("No se pudo forzar borrado de '%s': %s", path, rm_err)

    eliminado_ok = False
    rm_kwargs: Dict[str, Any] = {"onexc": _on_rm_exc} if sys.version_info >= (3, 12) else {"onerror": _on_rm_exc}
    for _ in range(5):
        try:
            shutil.rmtree(novel_dir, **rm_kwargs)
            eliminado_ok = True
            break
        except Exception as err:
            logger.debug("Reintentando borrado de '%s': %s", novel_dir, err)
            time.sleep(0.08)

    if not eliminado_ok and novel_dir.exists():
        shutil.rmtree(novel_dir, ignore_errors=True)
    return {"eliminado": True, "slug": slug_limpio, "mensaje": f"Novela '{slug_limpio}' eliminada correctamente."}


@router.post("/{slug}/tema")
def cambiar_tema_novela(
    slug: str,
    tema: Optional[str] = Query(None, description="Tema visual por query string"),
    tema_cajas: Optional[str] = Query(None, description="Tema de cajas especiales por query string"),
    payload: Optional[TemaUpdateRequest] = Body(None),
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Actualiza atómicamente el estilo visual o tema de .special-box aceptando JSON body o query."""
    _, clean_slug = validar_novela_dir(engine, slug)
    tema_candidato = payload.tema if (payload and payload.tema is not None) else tema
    tema_cajas_candidato = payload.tema_cajas if (payload and payload.tema_cajas is not None) else tema_cajas
    if tema_candidato is None and tema_cajas_candidato is None:
        raise HTTPException(status_code=400, detail="Debe especificar 'tema' o 'tema_cajas'.")

    try:
        tema_limpio = validar_tema_novela(tema_candidato, estricto=True) if tema_candidato is not None else None
        tema_cajas_limpio = (
            validar_tema_caja_especial(tema_cajas_candidato, estricto=True)
            if tema_cajas_candidato is not None
            else None
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    def _mutar_tema(raw: Any) -> tuple[Dict[str, Any], bool, tuple[str, str]]:
        m = dict(raw) if isinstance(raw, dict) else {}
        if tema_limpio is not None:
            m["estilo_visual"] = tema_limpio
        if tema_cajas_limpio is not None:
            m["tema_cajas"] = tema_cajas_limpio
        est = validar_tema_novela(m.get("estilo_visual"), defecto="holografico_oscuro")
        cajas = validar_tema_caja_especial(m.get("tema_cajas"), defecto="default")
        return m, True, (est, cajas)

    estilo_final, tema_cajas_final = engine.repositorio.actualizar_metadata(clean_slug, _mutar_tema)
    return {
        "status": "success",
        "slug": clean_slug,
        "estilo_visual": estilo_final,
        "tema_cajas": tema_cajas_final,
    }


@router.get("/{slug}", response_model=NovelaDetalle)
def obtener_detalle_novela(slug: str, engine: StudioEngine = Depends(get_engine)) -> NovelaDetalle:
    """Obtiene los metadatos completos, lista de capítulos crudos y compilados, y personajes."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    meta, personajes, sitios = engine.cargar_datos_novela(clean_slug)
    crudos = sorted([f.stem for f in (novel_dir / "capitulos_crudos").glob("*.txt") if f.is_file()])
    compilados = sorted([f.stem for f in (novel_dir / "capitulos_html").glob("*.html") if f.is_file()])
    return NovelaDetalle(
        metadata=meta, personajes=personajes, sitios=sitios, capitulos_crudos=crudos, capitulos_compilados=compilados
    )
