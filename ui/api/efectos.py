"""
NovelaViva Studio - API de Gestión de Efectos Visuales Zero-Reflow (Estudio FX).
Soporta aislamiento por novela (`novela_slug`), modos `etiqueta`/`automatico`, promoción a global y gestión legado.
"""

import logging
from typing import Any, Dict, Optional
from fastapi import APIRouter, Body, Depends, HTTPException, Response

from core.fx_deduplicador import registrar_fx_rechazado, remover_fx_rechazado
from core.fx_repositorio_novela import (
    actualizar_modo_fx_novela,
    eliminar_regla_fx_novela,
    extraer_propuesta_fx_novela,
    guardar_regla_fx_novela,
    obtener_regla_fx_novela,
    registrar_rechazado_fx_novela,
)
from core.repositorio_global import eliminar_regla_fx_usuario, guardar_regla_fx_usuario
from core.sanitizador_html_css import validar_identificador_css
from main import StudioEngine
from ui.api.efectos_catalogo_data import CAPAS_MOTOR, ESTILOS_DINAMICOS_ATOMICOS
from ui.api.efectos_service import (
    actualizar_modo_regla_usuario,
    buscar_regla_usuario_por_id,
    construir_catalogo_scoped,
    construir_css_custom_scoped,
    descartar_propuesta_global,
    es_regla_base,
    extraer_propuesta_global,
    normalizar_propuesta_a_regla,
    obtener_rutas_db,
    resolver_novel_dir_api,
    sincronizar_lexico_global,
)
from ui.schemas.efectos_schema import (
    AlcanceMutacion,
    AprobarPropuestaRequest,
    AsignarLegadoNovelaRequest,
    CambiarModoEfectoRequest,
    CatalogoFXResponse,
    PropuestaAprobarResponse,
    ReglaEfectoRequest,
)

logger = logging.getLogger("NovelaViva.EfectosAPI")
router = APIRouter(prefix="/api/efectos", tags=["efectos"])


def get_engine() -> StudioEngine:
    from ui.server import app_state
    return app_state.engine


def _validar_id_efecto_param(id_efecto: str) -> str:
    limpio = validar_identificador_css(id_efecto, "")
    if not limpio:
        raise HTTPException(status_code=400, detail=f"Identificador de efecto inválido: '{id_efecto}'")
    return limpio


@router.get("/catalogo", response_model=CatalogoFXResponse)
def obtener_catalogo_fx(
    novela_slug: Optional[str] = None,
    engine: StudioEngine = Depends(get_engine),
) -> CatalogoFXResponse:
    """Retorna el catálogo visual completo, reglas etiquetadas por alcance y propuestas scoped."""
    reglas, propuestas, clean_slug, conteos = construir_catalogo_scoped(engine, novela_slug=novela_slug)
    return CatalogoFXResponse(
        estilos_dinamicos_atomicos=ESTILOS_DINAMICOS_ATOMICOS,
        capas_motor=CAPAS_MOTOR,
        reglas_combinadas=reglas,
        propuestas_pendientes=propuestas,
        conteo_pendientes=len(propuestas),
        novela_slug=clean_slug,
        conteos_alcance=conteos,
    )


@router.get("/custom.css")
def obtener_css_efectos_personalizados(
    novela_slug: Optional[str] = None,
    engine: StudioEngine = Depends(get_engine),
) -> Response:
    """Sirve CSS dinámico SSOT aislado por novela con encabezados sin caché."""
    css_txt = construir_css_custom_scoped(engine, novela_slug=novela_slug)
    return Response(
        content=css_txt,
        media_type="text/css; charset=utf-8",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@router.post("/propuestas/{id_efecto}/aprobar", response_model=PropuestaAprobarResponse)
def aprobar_propuesta_fx(
    id_efecto: str,
    novela_slug: Optional[str] = None,
    datos: Optional[AprobarPropuestaRequest] = Body(default=None),
    engine: StudioEngine = Depends(get_engine),
) -> PropuestaAprobarResponse:
    """Aprueba una propuesta FX (defecto: alcance novela si hay slug, modo_aplicacion etiqueta)."""
    id_efecto = _validar_id_efecto_param(id_efecto)
    global_db, _, propuestas_path = obtener_rutas_db(engine)
    clean_slug, novel_dir = resolver_novel_dir_api(engine, novela_slug)
    datos_obj = datos if isinstance(datos, AprobarPropuestaRequest) else None
    modo = datos_obj.modo_aplicacion if datos_obj else "etiqueta"

    if novel_dir is not None:
        propuesta_sel = extraer_propuesta_fx_novela(novel_dir, id_efecto)
        if not propuesta_sel:
            raise HTTPException(status_code=404, detail=f"Propuesta '{id_efecto}' no encontrada en '{clean_slug}'.")
        es_global = bool(datos_obj and datos_obj.alcance == "global")
        nueva_regla = normalizar_propuesta_a_regla(
            propuesta_sel, id_efecto, alcance="global" if es_global else "novela", modo_aplicacion=modo
        )
        if es_global:
            lexico_data = guardar_regla_fx_usuario(global_db, nueva_regla)
            sincronizar_lexico_global(engine, global_db, lexico_data)
            alcance_final = "global"
        else:
            guardar_regla_fx_novela(novel_dir, nueva_regla)
            alcance_final = "novela"
        return PropuestaAprobarResponse(
            status="ok",
            mensaje=f"Efecto '{id_efecto}' aprobado ({alcance_final}, modo {modo}).",
            id_efecto=id_efecto,
            alcance=alcance_final,
            modo_aplicacion=modo,
        )

    propuesta_sel = extraer_propuesta_global(propuestas_path, id_efecto)
    if not propuesta_sel:
        raise HTTPException(status_code=404, detail=f"Propuesta '{id_efecto}' no encontrada.")

    alc_global = "global" if (datos_obj and datos_obj.alcance == "global") else "legado"
    modo_global = datos_obj.modo_aplicacion if (datos_obj and "modo_aplicacion" in datos_obj.model_fields_set) else "automatico"
    nueva_regla = normalizar_propuesta_a_regla(propuesta_sel, id_efecto, alcance=alc_global, modo_aplicacion=modo_global)
    if alc_global != "global":
        nueva_regla.pop("alcance", None)
    lexico_data = guardar_regla_fx_usuario(global_db, nueva_regla)
    sincronizar_lexico_global(engine, global_db, lexico_data)
    logger.info("[Estudio FX] Efecto '%s' aprobado e integrado al léxico de usuario activo.", id_efecto)
    return PropuestaAprobarResponse(
        status="ok",
        mensaje=f"Efecto '{id_efecto}' aprobado y añadido al léxico activo.",
        id_efecto=id_efecto,
        alcance=alc_global,
        modo_aplicacion=modo_global,
    )


@router.delete("/propuestas/{id_efecto}")
def descartar_propuesta_fx(
    id_efecto: str,
    novela_slug: Optional[str] = None,
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Descarta atómicamente una propuesta FX y registra su tombstone en el alcance correspondiente."""
    id_efecto = _validar_id_efecto_param(id_efecto)
    global_db, _, propuestas_path = obtener_rutas_db(engine)
    clean_slug, novel_dir = resolver_novel_dir_api(engine, novela_slug)

    if novel_dir is not None:
        if not extraer_propuesta_fx_novela(novel_dir, id_efecto):
            raise HTTPException(status_code=404, detail=f"Propuesta '{id_efecto}' no encontrada en '{clean_slug}'.")
        registrar_rechazado_fx_novela(novel_dir, id_efecto)
        return {"status": "ok", "mensaje": f"Propuesta '{id_efecto}' descartada de '{clean_slug}'."}

    if not descartar_propuesta_global(propuestas_path, id_efecto):
        raise HTTPException(status_code=404, detail=f"Propuesta '{id_efecto}' no encontrada.")

    registrar_fx_rechazado(global_db, id_efecto)
    return {"status": "ok", "mensaje": f"Propuesta '{id_efecto}' descartada con éxito."}


@router.post("/regla")
def guardar_regla_manual(
    regla: ReglaEfectoRequest,
    novela_slug: Optional[str] = None,
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Crea o edita una regla FX en la novela activa o en el sidecar global según alcance."""
    global_db, _, _ = obtener_rutas_db(engine)
    clean_slug, novel_dir = resolver_novel_dir_api(engine, novela_slug or regla.novela_slug)
    regla_dict = regla.model_dump(exclude={"novela_slug"}, exclude_none=True)

    if novel_dir is not None and regla.alcance != "global":
        regla_dict["alcance"] = "novela"
        guardar_regla_fx_novela(novel_dir, regla_dict)
        return {"status": "ok", "mensaje": f"Regla '{regla.id_efecto}' guardada en '{clean_slug}'.", "regla": regla_dict}

    if regla.alcance == "global":
        regla_dict["alcance"] = "global"
    lexico_data = guardar_regla_fx_usuario(global_db, regla_dict)
    remover_fx_rechazado(global_db, regla.id_efecto)
    sincronizar_lexico_global(engine, global_db, lexico_data)
    return {"status": "ok", "mensaje": f"Regla '{regla.id_efecto}' guardada con éxito.", "regla": regla_dict}


@router.patch("/regla/{id_efecto}/modo")
def cambiar_modo_regla_fx(
    id_efecto: str,
    datos: CambiarModoEfectoRequest,
    novela_slug: Optional[str] = None,
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Alterna `modo_aplicacion` entre `etiqueta` y `automatico` en reglas de novela, global o legado."""
    id_efecto = _validar_id_efecto_param(id_efecto)
    global_db, lexico_path, _ = obtener_rutas_db(engine)
    _, novel_dir = resolver_novel_dir_api(engine, novela_slug)

    if novel_dir is not None and datos.alcance in (None, "novela"):
        actualizada = actualizar_modo_fx_novela(novel_dir, id_efecto, datos.modo_aplicacion)
        if actualizada is not None:
            return {"status": "ok", "mensaje": f"Modo de '{id_efecto}' actualizado a '{datos.modo_aplicacion}'.", "regla": actualizada}
        if datos.alcance == "novela":
            raise HTTPException(status_code=404, detail=f"Regla de novela '{id_efecto}' no encontrada.")

    res_usr = actualizar_modo_regla_usuario(global_db, id_efecto, datos.modo_aplicacion)
    if res_usr is None:
        if es_regla_base(lexico_path, id_efecto):
            raise HTTPException(status_code=400, detail=f"La regla base '{id_efecto}' no puede modificarse.")
        raise HTTPException(status_code=404, detail=f"Regla '{id_efecto}' no encontrada.")
    regla_upd, lexico_data = res_usr
    sincronizar_lexico_global(engine, global_db, lexico_data)
    return {"status": "ok", "mensaje": f"Modo de '{id_efecto}' actualizado a '{datos.modo_aplicacion}'.", "regla": regla_upd}


@router.post("/regla/{id_efecto}/promover")
def promover_regla_a_global(
    id_efecto: str,
    novela_slug: Optional[str] = None,
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Promueve una regla de novela o legado a `alcance: "global"` sin duplicados."""
    id_efecto = _validar_id_efecto_param(id_efecto)
    global_db, lexico_path, _ = obtener_rutas_db(engine)
    _, novel_dir = resolver_novel_dir_api(engine, novela_slug)

    if novel_dir is not None:
        regla_nov = obtener_regla_fx_novela(novel_dir, id_efecto)
        if regla_nov is not None:
            regla_nov["alcance"] = "global"
            regla_nov.setdefault("modo_aplicacion", "etiqueta")
            lexico_data = guardar_regla_fx_usuario(global_db, regla_nov)
            eliminar_regla_fx_novela(novel_dir, id_efecto)
            sincronizar_lexico_global(engine, global_db, lexico_data)
            return {"status": "ok", "mensaje": f"Regla '{id_efecto}' promovida a Global.", "regla": regla_nov}

    regla_usr = buscar_regla_usuario_por_id(global_db, id_efecto)
    if regla_usr is not None:
        regla_usr["alcance"] = "global"
        lexico_data = guardar_regla_fx_usuario(global_db, regla_usr)
        sincronizar_lexico_global(engine, global_db, lexico_data)
        return {"status": "ok", "mensaje": f"Regla '{id_efecto}' promovida a Global.", "regla": regla_usr}

    if es_regla_base(lexico_path, id_efecto):
        raise HTTPException(status_code=400, detail=f"La regla base '{id_efecto}' ya es universal.")
    raise HTTPException(status_code=404, detail=f"Regla '{id_efecto}' no encontrada.")


@router.post("/regla/{id_efecto}/asignar-novela")
def asignar_regla_legado_a_novela(
    id_efecto: str,
    datos: AsignarLegadoNovelaRequest,
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Mueve una regla legado/global desde el sidecar de usuario hacia `fx_novela.json` de la novela."""
    id_efecto = _validar_id_efecto_param(id_efecto)
    global_db, _, _ = obtener_rutas_db(engine)
    clean_slug, novel_dir = resolver_novel_dir_api(engine, datos.novela_slug)
    if novel_dir is None:
        raise HTTPException(status_code=400, detail="Debe especificar una novela válida.")

    regla_usr = buscar_regla_usuario_por_id(global_db, id_efecto)
    if regla_usr is None:
        raise HTTPException(status_code=404, detail=f"Regla de usuario '{id_efecto}' no encontrada.")

    regla_usr["alcance"] = "novela"
    regla_usr.setdefault("modo_aplicacion", "etiqueta")
    guardar_regla_fx_novela(novel_dir, regla_usr)
    lexico_data = eliminar_regla_fx_usuario(global_db, str(regla_usr.get("id_efecto") or id_efecto))
    if lexico_data is not None:
        sincronizar_lexico_global(engine, global_db, lexico_data)
    return {"status": "ok", "mensaje": f"Regla '{id_efecto}' asignada a '{clean_slug}'.", "regla": regla_usr}


@router.delete("/regla/{id_efecto}")
def eliminar_regla_manual(
    id_efecto: str,
    novela_slug: Optional[str] = None,
    alcance: Optional[AlcanceMutacion] = None,
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Elimina atómicamente una regla de novela, global o legado sin mutar `lexico_efectos.json` base."""
    id_efecto = _validar_id_efecto_param(id_efecto)
    global_db, lexico_path, _ = obtener_rutas_db(engine)
    clean_slug, novel_dir = resolver_novel_dir_api(engine, novela_slug)

    if novel_dir is not None and alcance in (None, "novela"):
        if eliminar_regla_fx_novela(novel_dir, id_efecto):
            return {"status": "ok", "mensaje": f"Regla '{id_efecto}' eliminada de '{clean_slug}'."}
        if alcance == "novela":
            raise HTTPException(status_code=404, detail=f"Regla de novela '{id_efecto}' no encontrada.")

    lexico_data = eliminar_regla_fx_usuario(global_db, id_efecto)
    if lexico_data is None:
        regla_usr = buscar_regla_usuario_por_id(global_db, id_efecto)
        if regla_usr is not None:
            lexico_data = eliminar_regla_fx_usuario(global_db, str(regla_usr.get("id_efecto") or id_efecto))
    if lexico_data is None:
        if es_regla_base(lexico_path, id_efecto):
            raise HTTPException(
                status_code=400,
                detail=f"La regla base '{id_efecto}' es integrada del sistema y no puede eliminarse.",
            )
        raise HTTPException(status_code=404, detail=f"Regla '{id_efecto}' no encontrada.")

    sincronizar_lexico_global(engine, global_db, lexico_data)
    return {"status": "ok", "mensaje": f"Regla '{id_efecto}' eliminada con éxito."}
