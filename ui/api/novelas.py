"""
ui/api/novelas.py - Router FastAPI CRUD núcleo de novelas (<= 350 LOC).
"""

import logging
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from core.novela_ciclo_vida import (
    ConfirmacionSlugInvalidaError,
    NovelaBloqueadaError,
    OperacionNovelaActivaError,
    actualizar_metadata_novela,
    contar_artefactos_novela,
    eliminar_novela_segura,
    obtener_lock_novela,
    reiniciar_novela_zero_state,
)
from core.sanitizador_html_css import validar_tema_caja_especial, validar_tema_novela
from core.seguridad_rutas import RutaInseguraError
from main import StudioEngine
from ui.api.dependencies import get_engine, validar_novela_dir
from ui.api.novelas_metricas import calcular_resumen_disco, router as metricas_router
from ui.api.novelas_portadas import _generar_portada_svg_default, router as portadas_router
from ui.schemas.novelas_schema import (
    NovelaActualizarRequest,
    NovelaCrearRequest,
    NovelaDetalle,
    NovelaReiniciarRequest,
    NovelaReiniciarResponse,
    NovelaResumen,
    TemaUpdateRequest,
)

logger = logging.getLogger("NovelaViva.NovelasAPI")
router = APIRouter(prefix="/api/novelas", tags=["novelas"])

__all__ = ["router", "get_engine", "_generar_portada_svg_default"]


def _construir_resumen_novela(slug: str, novel_dir: Any, meta: Dict[str, Any], personajes: Dict[str, Any]) -> NovelaResumen:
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
    return NovelaResumen(
        id=slug,
        titulo=meta.get("titulo", slug),
        autor=meta.get("autor", "Autor Desconocido"),
        genero=meta.get("genero", "Fantasía"),
        sinopsis=str(meta.get("sinopsis") or ""),
        estilo_visual=meta.get("estilo_visual", "holografico_oscuro"),
        tema_cajas=validar_tema_caja_especial(meta.get("tema_cajas"), defecto="default"),
        capitulos_count=total_caps,
        capitulos_crudos_count=res["crudos_count"],
        capitulos_compilados_count=res["compilados_count"],
        personajes_count=len(personajes),
        personajes_resumen=personajes_resumen,
        portada_url=f"/api/novelas/{slug}/portada",
        cache_metrics={"fragmentos": res["cache_count"], "tamano_kb": res["cache_size_kb"]},
    )


@router.get("", response_model=List[NovelaResumen])
@router.get("/", response_model=List[NovelaResumen])
def listar_novelas(engine: StudioEngine = Depends(get_engine)) -> List[NovelaResumen]:
    """Lista todas las novelas disponibles en la biblioteca con métricas ricas para el Studio Dashboard."""
    resumenes: List[NovelaResumen] = []
    for slug in engine.listar_novelas():
        novel_dir = engine.biblioteca_path / slug
        try:
            meta, personajes, _ = engine.cargar_datos_novela(slug)
            resumenes.append(_construir_resumen_novela(slug, novel_dir, meta, personajes))
        except Exception as err:
            logger.warning(f"Omitiendo novela '{novel_dir.name}' en listado: {err}")
    return resumenes


@router.post("", response_model=NovelaResumen)
@router.post("/", response_model=NovelaResumen)
def crear_novela(datos: NovelaCrearRequest, engine: StudioEngine = Depends(get_engine)) -> NovelaResumen:
    """Crea una nueva novela con su árbol de carpetas y bases de datos inicializadas."""
    try:
        slug = engine.crear_novela(
            titulo=datos.titulo, genero=datos.genero, autor=datos.autor,
            estilo=datos.estilo, tema_cajas=datos.tema_cajas, sinopsis=datos.sinopsis,
        )
        if not slug:
            slug = engine.crear_novela(
                titulo=f"novela_{int(time.time())}", genero=datos.genero, autor=datos.autor,
                estilo=datos.estilo, tema_cajas=datos.tema_cajas, sinopsis=datos.sinopsis,
            )
        meta, personajes, _ = engine.cargar_datos_novela(slug)
        return _construir_resumen_novela(slug, engine.biblioteca_path / slug, meta, personajes)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error creando la novela: {str(exc)}")


# Registrar sub-routers estáticos (/metricas, /{slug}/portada*) antes de /{slug}
router.include_router(metricas_router)
router.include_router(portadas_router)


@router.patch("/{slug}", response_model=NovelaResumen)
def actualizar_novela_endpoint(
    slug: str,
    datos: NovelaActualizarRequest,
    engine: StudioEngine = Depends(get_engine),
) -> NovelaResumen:
    """Actualiza metadatos editables de forma atómica manteniendo `slug`/`id` inmutables."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    try:
        meta = actualizar_metadata_novela(engine, clean_slug, datos.model_dump(exclude_none=True))
    except (ValueError, RutaInseguraError) as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf
    _, personajes, _ = engine.cargar_datos_novela(clean_slug)
    return _construir_resumen_novela(clean_slug, novel_dir, meta, personajes)


@router.post("/{slug}/reiniciar", response_model=NovelaReiniciarResponse)
def reiniciar_novela_endpoint(
    slug: str,
    datos: NovelaReiniciarRequest,
    engine: StudioEngine = Depends(get_engine),
) -> NovelaReiniciarResponse:
    """Ejecuta Reinicio Editorial o Total a Zero-State {} exigiendo confirmación exacta de `slug`."""
    _, clean_slug = validar_novela_dir(engine, slug)
    try:
        resultado = reiniciar_novela_zero_state(engine, clean_slug, datos.modo, datos.confirmacion_slug)
        return NovelaReiniciarResponse(**resultado)
    except (ConfirmacionSlugInvalidaError, ValueError, RutaInseguraError) as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf
    except (OperacionNovelaActivaError, NovelaBloqueadaError) as err_conf:
        raise HTTPException(status_code=409, detail=str(err_conf)) from err_conf


@router.delete("/{slug}")
def eliminar_novela_endpoint(slug: str, engine: StudioEngine = Depends(get_engine)) -> Dict[str, Any]:
    """Elimina permanentemente una novela protegiendo concurrencia, symlinks y caché LRU."""
    _, slug_limpio = validar_novela_dir(engine, slug)
    try:
        return eliminar_novela_segura(engine, slug_limpio)
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf
    except (OperacionNovelaActivaError, NovelaBloqueadaError) as err_conf:
        raise HTTPException(status_code=409, detail=str(err_conf)) from err_conf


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

    with obtener_lock_novela(clean_slug):
        estilo_final, tema_cajas_final = engine.repositorio.actualizar_metadata(clean_slug, _mutar_tema)
    return {
        "status": "success",
        "slug": clean_slug,
        "estilo_visual": estilo_final,
        "tema_cajas": tema_cajas_final,
    }


@router.get("/{slug}", response_model=NovelaDetalle)
def obtener_detalle_novela(slug: str, engine: StudioEngine = Depends(get_engine)) -> NovelaDetalle:
    """Obtiene los metadatos completos, listas de capítulos, personajes y conteos pre-reinicio."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    meta, personajes, sitios = engine.cargar_datos_novela(clean_slug)
    crudos = sorted([f.stem for f in (novel_dir / "capitulos_crudos").glob("*.txt") if f.is_file()])
    compilados = sorted([f.stem for f in (novel_dir / "capitulos_html").glob("*.html") if f.is_file()])
    conteos = contar_artefactos_novela(novel_dir, personajes, sitios)
    return NovelaDetalle(
        metadata=meta, personajes=personajes, sitios=sitios,
        capitulos_crudos=crudos, capitulos_compilados=compilados,
        conteos_artefactos=conteos,
    )
