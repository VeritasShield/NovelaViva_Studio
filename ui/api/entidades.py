"""
API routes for entity review, persistence, alias linking, and universal database management.
Guarantees thread-safe and cross-process atomic file persistence using RepositorioNovela.
"""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Depends

from core.gestor_ia import NuevaEntidad
from core.ia_entidades_visual import (
    MAX_CHARS_ATUENDO_HABITUAL,
    limpiar_descripcion_visual,
    normalizar_lista_eventos_visuales,
)
from core.repositorio_novela import RepositorioNovela
from core.sanitizador_html_css import validar_tema_caja_especial
from core.seguridad_rutas import (
    RutaInseguraError,
    resolver_directorio_novela,
    sanitizar_identificador_entidad,
    sanitizar_slug,
)
from main import StudioEngine
from ui.schemas.entidades_schema import (
    NuevaEntidadPersistirRequest,
    VincularAliasRequest,
    ActualizarPersonajeRequest,
    ActualizarSitioRequest,
    ActualizarCajaRequest
)

router = APIRouter(prefix="/api/entidades", tags=["entidades"])


def get_engine() -> StudioEngine:
    from ui.server import app_state
    return app_state.engine


def get_repositorio(engine: StudioEngine = Depends(get_engine)) -> RepositorioNovela:
    if hasattr(engine, "repositorio") and engine.repositorio:
        return engine.repositorio
    return RepositorioNovela(engine.biblioteca_path)


def _validar_novela_y_id(engine: StudioEngine, slug: str, entity_id: Optional[str] = None) -> tuple[str, str]:
    try:
        clean_slug = sanitizar_slug(slug)
        resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
        clean_id = sanitizar_identificador_entidad(entity_id) if entity_id is not None else ""
        return clean_slug, clean_id
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf


def _resolver_visual(datos: Any, prev: Any, base: str, lista: str, campo_texto: str) -> Dict[str, Any]:
    """Campos visuales para PUT: `None` conserva lo guardado en disco; valor explícito lo actualiza/limpia."""
    previo = prev if isinstance(prev, dict) else {}
    salida: Dict[str, Any] = {}
    val_base, val_lista = getattr(datos, base, None), getattr(datos, lista, None)
    base_final = previo.get(base) if val_base is None else limpiar_descripcion_visual(val_base)
    if base_final:
        salida[base] = base_final
    lista_final = (
        previo.get(lista) if val_lista is None
        else normalizar_lista_eventos_visuales([i.model_dump() for i in val_lista], campo_texto)
    )
    if lista_final:
        salida[lista] = lista_final
    return salida


@router.get("/{novela_slug}")
def obtener_entidades_novela(
    novela_slug: str,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> Dict[str, Any]:
    """Obtiene todas las entidades registradas (personajes, sitios y cajas especiales) de una novela."""
    clean_slug, _ = _validar_novela_y_id(engine, novela_slug)
    db_personajes = repo.leer_personajes(clean_slug)
    db_sitios = repo.leer_sitios_y_sistemas(clean_slug)
    meta = repo.leer_metadata(clean_slug)
    tema_cajas = validar_tema_caja_especial(meta.get("tema_cajas") if isinstance(meta, dict) else None, defecto="default")
    return {
        "novela_slug": clean_slug,
        "personajes": db_personajes,
        "sitios": db_sitios.get("sitios", {}),
        "cajas_especiales": db_sitios.get("cajas_especiales", {}),
        "rangos": db_sitios.get("rangos", {}),
        "glosario_terminos": db_sitios.get("glosario_terminos", {}),
        "tema_cajas": tema_cajas,
    }


@router.post("/persistir")
def persistir_nueva_entidad(
    datos: NuevaEntidadPersistirRequest, engine: StudioEngine = Depends(get_engine)
) -> Dict[str, Any]:
    """Persiste una entidad nueva aprobada por el usuario en db_personajes.json."""
    clean_slug, clean_id = _validar_novela_y_id(engine, datos.novela_slug, datos.id)

    entidad = NuevaEntidad(
        id=clean_id,
        tipo=datos.tipo,
        nombre_mostrar=datos.nombre_mostrar,
        alias=datos.alias,
        genero=datos.genero,
        emoji=datos.emoji,
        color_texto=datos.color_texto,
        color_fondo=datos.color_fondo,
        color_borde=datos.color_borde,
        fuente_especial=datos.fuente_especial,
        personalidad=datos.personalidad
    )

    if datos.tipo == "sitio":
        engine.gestor_ia.persistir_sitio(clean_slug, entidad)
    else:
        engine.gestor_ia.persistir_personaje(clean_slug, entidad)
    return {
        "status": "success",
        "mensaje": f"Entidad '{datos.nombre_mostrar}' guardada para siempre en {clean_slug}",
        "entidad_id": clean_id
    }


@router.put("/{novela_slug}/personajes/{personaje_id}")
def actualizar_personaje(
    novela_slug: str,
    personaje_id: str,
    datos: ActualizarPersonajeRequest,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> Dict[str, Any]:
    """Crea o actualiza un personaje en db_personajes.json protegiendo la integridad con RepositorioNovela."""
    clean_slug, clean_pid = _validar_novela_y_id(engine, novela_slug, personaje_id)
    css_alias = datos.css_alias or engine.gestor_ia._generar_css_alias(clean_pid)

    alias_limpios = [a.strip() for a in datos.alias if a.strip()]
    if datos.nombre_mostrar not in alias_limpios:
        alias_limpios.insert(0, datos.nombre_mostrar)

    datos_personaje = {
        "nombre_mostrar": datos.nombre_mostrar,
        "alias": alias_limpios,
        "genero": datos.genero,
        "es_protagonista_1ra_persona": datos.es_protagonista_1ra_persona,
        "emoji": datos.emoji,
        "css_alias": css_alias,
        "color_texto": datos.color_texto,
        "color_fondo": datos.color_fondo,
        "color_borde": datos.color_borde,
        "fuente_especial": datos.fuente_especial,
        "personalidad": datos.personalidad
    }
    prev_p = repo.leer_personajes(clean_slug).get(clean_pid)
    datos_personaje.update(_resolver_visual(
        datos, prev_p, "apariencia_visual", "rasgos_evolutivos", "rasgo",
    ))
    prev_at = prev_p.get("atuendo_habitual") if isinstance(prev_p, dict) else None
    at_final = prev_at if datos.atuendo_habitual is None else limpiar_descripcion_visual(datos.atuendo_habitual, MAX_CHARS_ATUENDO_HABITUAL)
    if at_final:
        datos_personaje["atuendo_habitual"] = at_final

    repo.actualizar_o_crear_personaje(clean_slug, clean_pid, datos_personaje, proteger_existente=False)

    return {
        "status": "success",
        "mensaje": f"Personaje '{datos.nombre_mostrar}' guardado con éxito.",
        "personaje_id": clean_pid,
        "personaje": datos_personaje
    }


@router.delete("/{novela_slug}/personajes/{personaje_id}")
def eliminar_personaje(
    novela_slug: str,
    personaje_id: str,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> Dict[str, Any]:
    """Elimina un personaje de db_personajes.json."""
    clean_slug, clean_pid = _validar_novela_y_id(engine, novela_slug, personaje_id)
    eliminado = repo.eliminar_personaje(clean_slug, clean_pid)
    if not eliminado:
        raise HTTPException(status_code=404, detail=f"El personaje '{clean_pid}' no existe.")

    return {
        "status": "success",
        "mensaje": f"Personaje '{clean_pid}' eliminado exitosamente.",
        "personaje_id": clean_pid
    }


@router.put("/{novela_slug}/sitios/{sitio_id}")
def actualizar_sitio(
    novela_slug: str,
    sitio_id: str,
    datos: ActualizarSitioRequest,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> Dict[str, Any]:
    """Crea o actualiza un sitio o escenario en db_sitios_y_sistemas.json."""
    clean_slug, clean_sid = _validar_novela_y_id(engine, novela_slug, sitio_id)
    datos_sitio = {
        "nombres_clave": [n.strip() for n in datos.nombres_clave if n.strip()],
        "subtitulo_escena": datos.subtitulo_escena,
        "titulo_ornamental": datos.titulo_ornamental,
        "cita_impacto": datos.cita_impacto,
        "svg_predeterminado": datos.svg_predeterminado,
        "color_atmosfera": datos.color_atmosfera,
        "clase_extra": datos.clase_extra
    }
    datos_sitio.update(_resolver_visual(
        datos, (repo.leer_sitios_y_sistemas(clean_slug).get("sitios") or {}).get(clean_sid),
        "descripcion_visual", "cambios_visuales", "detalle",
    ))

    repo.actualizar_o_crear_sitio(clean_slug, clean_sid, datos_sitio)

    return {
        "status": "success",
        "mensaje": f"Sitio '{clean_sid}' actualizado con éxito.",
        "sitio_id": clean_sid,
        "sitio": datos_sitio
    }


@router.delete("/{novela_slug}/sitios/{sitio_id}")
def eliminar_sitio(
    novela_slug: str,
    sitio_id: str,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> Dict[str, Any]:
    """Elimina un sitio de db_sitios_y_sistemas.json."""
    clean_slug, clean_sid = _validar_novela_y_id(engine, novela_slug, sitio_id)
    eliminado = repo.eliminar_sitio(clean_slug, clean_sid)
    if not eliminado:
        raise HTTPException(status_code=404, detail=f"El sitio '{clean_sid}' no existe.")

    return {
        "status": "success",
        "mensaje": f"Sitio '{clean_sid}' eliminado con éxito.",
        "sitio_id": clean_sid
    }


@router.put("/{novela_slug}/cajas/{caja_id}")
def actualizar_caja_especial(
    novela_slug: str,
    caja_id: str,
    datos: ActualizarCajaRequest,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> Dict[str, Any]:
    """Crea o actualiza una caja especial en db_sitios_y_sistemas.json."""
    clean_slug, clean_cid = _validar_novela_y_id(engine, novela_slug, caja_id)
    datos_caja = {
        "palabras_gatillo": [p.strip() for p in datos.palabras_gatillo if p.strip()],
        "clase_css": datos.clase_css,
        "icono": datos.icono,
        "titulo_caja": datos.titulo_caja,
        "fuente": datos.fuente
    }

    repo.actualizar_o_crear_caja(clean_slug, clean_cid, datos_caja)

    return {
        "status": "success",
        "mensaje": f"Caja especial '{clean_cid}' actualizada con éxito.",
        "caja_id": clean_cid,
        "caja": datos_caja
    }


@router.delete("/{novela_slug}/cajas/{caja_id}")
def eliminar_caja_especial(
    novela_slug: str,
    caja_id: str,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> Dict[str, Any]:
    """Elimina una caja especial de db_sitios_y_sistemas.json."""
    clean_slug, clean_cid = _validar_novela_y_id(engine, novela_slug, caja_id)
    eliminado = repo.eliminar_caja(clean_slug, clean_cid)
    if not eliminado:
        raise HTTPException(status_code=404, detail=f"La caja '{clean_cid}' no existe.")

    return {
        "status": "success",
        "mensaje": f"Caja especial '{clean_cid}' eliminada con éxito.",
        "caja_id": clean_cid
    }


@router.patch("/{novela_slug}/vincular")
def vincular_alias_a_personaje(
    novela_slug: str,
    datos: VincularAliasRequest,
    engine: StudioEngine = Depends(get_engine),
    repo: RepositorioNovela = Depends(get_repositorio)
) -> Dict[str, Any]:
    """
    Vincula un nombre o apodo descubierto como un alias adicional de un personaje existente.
    Garantiza thread-safety y concurrencia segura con RepositorioNovela.
    """
    clean_slug, clean_pid = _validar_novela_y_id(engine, novela_slug, datos.personaje_id)

    nuevo_alias_limpio = datos.nuevo_alias.strip()
    if not nuevo_alias_limpio:
        raise HTTPException(status_code=400, detail="El alias a vincular no puede estar vacío.")

    alias_actuales = repo.vincular_alias_personaje(clean_slug, clean_pid, nuevo_alias_limpio)
    if alias_actuales is None:
        raise HTTPException(
            status_code=404,
            detail=f"El personaje '{clean_pid}' no existe en la base de datos de {clean_slug}."
        )

    return {
        "status": "success",
        "mensaje": f"Alias '{nuevo_alias_limpio}' vinculado exitosamente a {clean_pid}.",
        "personaje_id": clean_pid,
        "alias": alias_actuales
    }
