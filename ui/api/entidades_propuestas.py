"""
NovelaViva Studio - API de Gestión de Propuestas de Entidades (Personajes y Sitios).
Permite listar, aprobar y descartar propuestas generadas por IA durante el descubrimiento
o la traducción literaria (⟦PROPUESTA_ENTIDAD:...⟧).
"""

import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field

from core.gestor_ia import NuevaEntidad
from core.ia_entidades_emoji import validar_emoji_entidad
from core.ia_entidades_unificadas import registrar_entidad_rechazada, remover_entidad_rechazada
from core.ia_terminologia_glosario import normalizar_rango, normalizar_termino
from core.repositorio_novela import RepositorioNovela
from core.seguridad_rutas import (
    RutaInseguraError,
    resolver_directorio_novela,
    sanitizar_identificador_entidad,
    sanitizar_slug,
)
from main import StudioEngine

logger = logging.getLogger("NovelaViva.EntidadesPropuestasAPI")

router = APIRouter(prefix="/api/entidades/propuestas", tags=["entidades_propuestas"])


def get_engine() -> StudioEngine:
    from ui.server import app_state
    return app_state.engine


def get_repositorio(engine: StudioEngine = Depends(get_engine)) -> RepositorioNovela:
    if hasattr(engine, "repositorio") and engine.repositorio:
        return engine.repositorio
    return RepositorioNovela(engine.biblioteca_path)


class PropuestaEntidadItem(BaseModel):
    id: str
    tipo: str = "personaje"
    nombre_mostrar: str
    alias: List[str] = Field(default_factory=list)
    genero: str = "O"
    emoji: str = "👤"
    color_texto: str = "#93c5fd"
    color_fondo: str = "rgba(30, 58, 138, 0.45)"
    color_borde: str = "rgba(96, 165, 250, 0.4)"
    fuente_especial: str = "Cinzel"
    personalidad: str = ""


class ListaPropuestasResponse(BaseModel):
    novela_slug: str
    propuestas: List[Dict[str, Any]]
    conteo_pendientes: int


class AprobarPropuestaResponse(BaseModel):
    status: str
    mensaje: str
    id_entidad: str
    tipo: str


def _validar_novela_y_entidad(engine: StudioEngine, slug: str, entity_id: Optional[str] = None) -> tuple[str, str]:
    try:
        clean_slug = sanitizar_slug(slug)
        resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
        clean_id = sanitizar_identificador_entidad(entity_id) if entity_id is not None else ""
        return clean_slug, clean_id
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf


@router.get("/{novela_slug}", response_model=ListaPropuestasResponse)
def listar_propuestas_entidades(
    novela_slug: str,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> ListaPropuestasResponse:
    """Retorna la lista de entidades propuestas pendientes de aprobación para una novela."""
    clean_slug, _ = _validar_novela_y_entidad(engine, novela_slug)
    propuestas = repo.leer_propuestas_entidades(clean_slug)
    return ListaPropuestasResponse(
        novela_slug=clean_slug,
        propuestas=propuestas,
        conteo_pendientes=len(propuestas)
    )


@router.post("/{novela_slug}/{entity_id}/aprobar", response_model=AprobarPropuestaResponse)
def aprobar_propuesta_entidad(
    novela_slug: str,
    entity_id: str,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> AprobarPropuestaResponse:
    """
    Aprueba una propuesta de entidad pendiente, integrándola a db_personajes.json
    o db_sitios_y_sistemas.json según corresponda, y retirándola de la cola de propuestas.
    """
    clean_slug, ent_id_clean = _validar_novela_y_entidad(engine, novela_slug, entity_id)

    def _extraer_propuesta(lista: List[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], bool, Optional[Dict[str, Any]]]:
        prop = next((p for p in lista if p.get("id") == ent_id_clean), None)
        if not prop:
            return lista, False, None
        return [p for p in lista if p.get("id") != ent_id_clean], True, dict(prop)

    propuesta = repo.actualizar_propuestas_entidades(clean_slug, _extraer_propuesta)
    if not propuesta:
        raise HTTPException(
            status_code=404,
            detail=f"La propuesta de entidad '{entity_id}' no existe en la novela '{clean_slug}'."
        )

    tipo = propuesta.get("tipo", "personaje").lower()

    if tipo == "sitio":
        nombre_sitio = propuesta.get("nombre_mostrar", ent_id_clean.replace("_", " ").title())
        alias_raw = propuesta.get("alias")
        nombres_clave = [str(a).strip() for a in alias_raw if str(a).strip()] if isinstance(alias_raw, list) and alias_raw else [nombre_sitio]
        datos_sitio = {
            "nombres_clave": nombres_clave,
            "subtitulo_escena": propuesta.get("subtitulo_escena") or nombre_sitio,
            "titulo_ornamental": propuesta.get("titulo_ornamental") or nombre_sitio,
            "cita_impacto": propuesta.get("cita_impacto") or propuesta.get("personalidad") or None,
            "svg_predeterminado": propuesta.get("svg_predeterminado") or "bosque_oscuro",
            "color_atmosfera": propuesta.get("color_atmosfera") or "#1e1b4b",
            "clase_extra": propuesta.get("clase_extra") or ""
        }
        repo.actualizar_o_crear_sitio(clean_slug, ent_id_clean, datos_sitio)
        logger.info(f"[Entity Approval] Sitio '{ent_id_clean}' aprobado y guardado en {clean_slug}")
    elif tipo == "rango":
        norm_r = normalizar_rango(propuesta, ent_id_clean)
        if not norm_r:
            raise HTTPException(status_code=400, detail=f"Propuesta de rango '{ent_id_clean}' inválida.")
        repo.actualizar_o_crear_rango(clean_slug, ent_id_clean, norm_r, proteger_existente=True)
        logger.info(f"[Entity Approval] Rango '{ent_id_clean}' aprobado y guardado en {clean_slug}")
    elif tipo == "termino":
        norm_t = normalizar_termino(propuesta, ent_id_clean)
        if not norm_t:
            raise HTTPException(status_code=400, detail=f"Propuesta de término '{ent_id_clean}' inválida.")
        repo.actualizar_o_crear_termino(clean_slug, ent_id_clean, norm_t, proteger_existente=True)
        logger.info(f"[Entity Approval] Término '{ent_id_clean}' aprobado y guardado en {clean_slug}")
    else:
        nueva = NuevaEntidad(
            id=ent_id_clean,
            tipo="personaje",
            nombre_mostrar=propuesta.get("nombre_mostrar", ent_id_clean),
            alias=propuesta.get("alias", []),
            genero=propuesta.get("genero", "O"),
            emoji=validar_emoji_entidad(propuesta.get("emoji"), fallback="👤"),
            color_texto=propuesta.get("color_texto", "#93c5fd"),
            color_fondo=propuesta.get("color_fondo", "rgba(30, 58, 138, 0.45)"),
            color_borde=propuesta.get("color_borde", "rgba(96, 165, 250, 0.4)"),
            fuente_especial=propuesta.get("fuente_especial", "Cinzel"),
            personalidad=propuesta.get("personalidad", "")
        )
        engine.gestor_ia.persistir_personaje(clean_slug, nueva)
        logger.info(f"[Entity Approval] Personaje '{ent_id_clean}' aprobado y persistido en {clean_slug}")

    remover_entidad_rechazada(engine.biblioteca_path / clean_slug, ent_id_clean)

    return AprobarPropuestaResponse(
        status="ok",
        mensaje=f"Entidad '{propuesta.get('nombre_mostrar')}' aprobada e integrada con éxito.",
        id_entidad=ent_id_clean,
        tipo=tipo
    )


@router.delete("/{novela_slug}/{entity_id}")
def descartar_propuesta_entidad(
    novela_slug: str,
    entity_id: str,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> Dict[str, Any]:
    """Descarta una propuesta de entidad pendiente eliminándola atómicamente de la cola."""
    clean_slug, ent_id_clean = _validar_novela_y_entidad(engine, novela_slug, entity_id)

    def _remover(lista: List[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], bool, bool]:
        filtradas = [p for p in lista if p.get("id") != ent_id_clean]
        if len(filtradas) == len(lista):
            return lista, False, False
        return filtradas, True, True

    eliminado = repo.actualizar_propuestas_entidades(clean_slug, _remover)
    if not eliminado:
        raise HTTPException(
            status_code=404,
            detail=f"Propuesta '{entity_id}' no encontrada en la novela '{clean_slug}'."
        )

    registrar_entidad_rechazada(engine.biblioteca_path / clean_slug, ent_id_clean)
    logger.info(f"[Entity Discard] Propuesta '{ent_id_clean}' descartada en {clean_slug}")
    return {"status": "ok", "mensaje": f"Propuesta '{ent_id_clean}' descartada."}


@router.post("/{novela_slug}/purgar")
def purgar_propuestas_entidades(
    novela_slug: str,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> Dict[str, Any]:
    """Purga todas las propuestas de entidades pendientes para la novela indicada."""
    clean_slug, _ = _validar_novela_y_entidad(engine, novela_slug)
    repo.guardar_propuestas_entidades(clean_slug, [])
    logger.info(f"[Entity Purge] Todas las propuestas de {clean_slug} han sido purgadas.")
    return {"status": "ok", "mensaje": f"Propuestas de '{clean_slug}' purgadas."}

