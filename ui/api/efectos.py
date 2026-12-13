"""
NovelaViva Studio - API de Gestión de Efectos Visuales Zero-Reflow (Estudio FX).
Usa rutas globales explícitas, actualizaciones RMW atómicas y recarga thread-safe de RepositorioGlobal.
"""

import logging
from pathlib import Path
from typing import Any, Dict, List
from fastapi import APIRouter, HTTPException, Depends, Response
from pydantic import BaseModel, Field, field_validator

from core.fx_deduplicador import registrar_fx_rechazado, remover_fx_rechazado
from core.fx_estilos_dinamicos import generar_css_efectos_personalizados
from core.repositorio_global import repositorio_global
from core.repositorio_io import leer_json_con_lock, leer_y_actualizar_json_atomico
from core.sanitizador_html_css import validar_identificador_css
from main import StudioEngine
from ui.api.efectos_catalogo_data import CAPAS_MOTOR, ESTILOS_DINAMICOS_ATOMICOS

logger = logging.getLogger("NovelaViva.EfectosAPI")
router = APIRouter(prefix="/api/efectos", tags=["efectos"])


def get_engine() -> StudioEngine:
    from ui.server import app_state
    return app_state.engine


class ReglaEfectoRequest(BaseModel):
    id_efecto: str = Field(..., description="Identificador único del efecto")
    clases_aplicar: List[str] = Field(..., description="Lista de clases CSS a aplicar")
    contexto_previo_requerido: List[str] = Field(default_factory=list, description="Palabras de contexto previo necesarias")
    frases_o_palabras_dialogo: List[str] = Field(default_factory=list, description="Disparadores en diálogo o prosa")
    sumar_grito_si_exclamacion: bool = Field(default=False, description="Añade escala-grito si hay signos de exclamación")

    @field_validator("id_efecto")
    @classmethod
    def _validar_id(cls, val: str) -> str:
        limpio = validar_identificador_css(val, "")
        if not limpio:
            raise ValueError(f"Identificador de efecto CSS inválido: '{val}'")
        return limpio

    @field_validator("clases_aplicar")
    @classmethod
    def _validar_clases(cls, val: List[str]) -> List[str]:
        limpias = [validar_identificador_css(c, "") for c in val]
        if not limpias or any(not c for c in limpias):
            raise ValueError("Todas las clases CSS en clases_aplicar deben ser identificadores válidos.")
        return limpias


class PropuestaAprobarResponse(BaseModel):
    status: str
    mensaje: str
    id_efecto: str


class CatalogoFXResponse(BaseModel):
    estilos_dinamicos_atomicos: List[Dict[str, Any]]
    capas_motor: Dict[str, Any]
    reglas_combinadas: List[Dict[str, Any]]
    propuestas_pendientes: List[Dict[str, Any]]
    conteo_pendientes: int


def _obtener_rutas_db(engine: StudioEngine) -> tuple[Path, Path, Path]:
    global_db = getattr(engine, "global_db_path", None)
    if global_db is None:
        base_dir = engine.biblioteca_path.parent if engine.biblioteca_path else Path(".")
        global_db = base_dir / "global_db"
    global_db = Path(global_db)
    return global_db, global_db / "lexico_efectos.json", global_db / "lexico_efectos_propuestas.json"


def _sincronizar_lexico_global(engine: StudioEngine, global_db: Path, lexico_data: Dict[str, Any]) -> None:
    if (global_db / "verbos_dialogo.json").exists() and (global_db / "banco_vinetas_svg.json").exists():
        repositorio_global.inicializar(global_db, force_reload=True)
        engine.lexico_efectos = repositorio_global.get_lexico_efectos()
    else:
        engine.lexico_efectos = lexico_data


def _leer_reglas_y_propuestas(engine: StudioEngine) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    _, lexico_path, propuestas_path = _obtener_rutas_db(engine)
    reglas_activas: List[Dict[str, Any]] = []
    if lexico_path.exists():
        try:
            datos = leer_json_con_lock(lexico_path, lexico_path.with_name(f"{lexico_path.name}.lock"), default={})
            reglas_activas = datos.get("reglas_combinadas", []) if isinstance(datos, dict) else []
        except Exception as err:
            logger.warning(f"Error al leer lexico_efectos.json: {err}")

    propuestas: List[Dict[str, Any]] = []
    if propuestas_path.exists():
        try:
            leidas = leer_json_con_lock(propuestas_path, propuestas_path.with_name(f"{propuestas_path.name}.lock"), default=[])
            propuestas = leidas if isinstance(leidas, list) else []
        except Exception as err:
            logger.warning(f"Error al leer lexico_efectos_propuestas.json: {err}")
    return reglas_activas, propuestas


@router.get("/catalogo", response_model=CatalogoFXResponse)
def obtener_catalogo_fx(engine: StudioEngine = Depends(get_engine)) -> CatalogoFXResponse:
    """Retorna el catálogo visual completo, reglas activas y propuestas pendientes de IA."""
    reglas_activas, propuestas = _leer_reglas_y_propuestas(engine)

    return CatalogoFXResponse(
        estilos_dinamicos_atomicos=ESTILOS_DINAMICOS_ATOMICOS,
        capas_motor=CAPAS_MOTOR,
        reglas_combinadas=reglas_activas,
        propuestas_pendientes=propuestas,
        conteo_pendientes=len(propuestas)
    )


@router.get("/custom.css")
def obtener_css_efectos_personalizados(engine: StudioEngine = Depends(get_engine)) -> Response:
    """Sirve CSS dinámico SSOT para efectos personalizados y propuestas pendientes de Estudio FX."""
    reglas_activas, propuestas = _leer_reglas_y_propuestas(engine)
    css_txt = generar_css_efectos_personalizados(reglas_activas, propuestas)
    return Response(
        content=css_txt,
        media_type="text/css; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


def _validar_id_efecto_param(id_efecto: str) -> str:
    limpio = validar_identificador_css(id_efecto, "")
    if not limpio:
        raise HTTPException(status_code=400, detail=f"Identificador de efecto inválido: '{id_efecto}'")
    return limpio


@router.post("/propuestas/{id_efecto}/aprobar", response_model=PropuestaAprobarResponse)
def aprobar_propuesta_fx(
    id_efecto: str,
    engine: StudioEngine = Depends(get_engine)
) -> PropuestaAprobarResponse:
    """Aprueba una propuesta de FX de forma atómica e integra su regla en RepositorioGlobal."""
    id_efecto = _validar_id_efecto_param(id_efecto)
    global_db, lexico_path, propuestas_path = _obtener_rutas_db(engine)
    if not propuestas_path.exists():
        raise HTTPException(status_code=404, detail="No existen propuestas pendientes.")

    def _extraer_prop(raw: Any) -> tuple[List[Dict[str, Any]], bool, Any]:
        lista = list(raw) if isinstance(raw, list) else []
        sel = next((p for p in lista if p.get("id_efecto") == id_efecto), None)
        if not sel:
            return lista, False, None
        return [p for p in lista if p.get("id_efecto") != id_efecto], True, dict(sel)

    propuesta_sel = leer_y_actualizar_json_atomico(
        propuestas_path, propuestas_path.with_name(f"{propuestas_path.name}.lock"), _extraer_prop, default_factory=list
    )
    if not propuesta_sel:
        raise HTTPException(status_code=404, detail=f"Propuesta '{id_efecto}' no encontrada.")

    ctx_req = propuesta_sel.get("contexto_previo_requerido") or (
        [propuesta_sel["contexto_requerido"]] if isinstance(propuesta_sel.get("contexto_requerido"), str)
        else propuesta_sel.get("contexto_requerido", [])
    )
    gatillos = propuesta_sel.get("frases_o_palabras_dialogo") or propuesta_sel.get("palabras_gatillo", [])
    nueva_regla = {
        "id_efecto": propuesta_sel["id_efecto"],
        "clases_aplicar": propuesta_sel.get("clases_aplicar", [f"fx-{id_efecto}"]),
        "contexto_previo_requerido": ctx_req,
        "frases_o_palabras_dialogo": gatillos,
        "sumar_grito_si_exclamacion": propuesta_sel.get("sumar_grito_si_exclamacion", False)
    }

    def _insertar_regla(raw: Any) -> tuple[Dict[str, Any], bool, Dict[str, Any]]:
        lex = dict(raw) if isinstance(raw, dict) else {}
        reglas = [r for r in lex.get("reglas_combinadas", []) if r.get("id_efecto") != id_efecto]
        reglas.append(nueva_regla)
        lex["reglas_combinadas"] = reglas
        return lex, True, lex

    lexico_data = leer_y_actualizar_json_atomico(
        lexico_path, lexico_path.with_name(f"{lexico_path.name}.lock"), _insertar_regla, default_factory=dict
    )
    _sincronizar_lexico_global(engine, global_db, lexico_data)
    logger.info(f"[Estudio FX] Efecto '{id_efecto}' aprobado e integrado al léxico activo.")

    return PropuestaAprobarResponse(
        status="ok",
        mensaje=f"Efecto '{id_efecto}' aprobado y añadido al léxico activo.",
        id_efecto=id_efecto
    )


@router.delete("/propuestas/{id_efecto}")
def descartar_propuesta_fx(
    id_efecto: str,
    engine: StudioEngine = Depends(get_engine)
) -> Dict[str, Any]:
    """Descarta y elimina atómicamente una propuesta de FX dinámico."""
    id_efecto = _validar_id_efecto_param(id_efecto)
    global_db, _, propuestas_path = _obtener_rutas_db(engine)
    if not propuestas_path.exists():
        raise HTTPException(status_code=404, detail="No existen propuestas.")

    def _descartar(raw: Any) -> tuple[List[Dict[str, Any]], bool, bool]:
        lista = list(raw) if isinstance(raw, list) else []
        filtradas = [p for p in lista if p.get("id_efecto") != id_efecto]
        if len(filtradas) == len(lista):
            return lista, False, False
        return filtradas, True, True

    if not leer_y_actualizar_json_atomico(
        propuestas_path, propuestas_path.with_name(f"{propuestas_path.name}.lock"), _descartar, default_factory=list
    ):
        raise HTTPException(status_code=404, detail=f"Propuesta '{id_efecto}' no encontrada.")

    registrar_fx_rechazado(global_db, id_efecto)
    logger.info(f"[Estudio FX] Propuesta '{id_efecto}' descartada.")
    return {"status": "ok", "mensaje": f"Propuesta '{id_efecto}' descartada con éxito."}


@router.post("/regla")
def guardar_regla_manual(
    regla: ReglaEfectoRequest,
    engine: StudioEngine = Depends(get_engine)
) -> Dict[str, Any]:
    """Crea o edita atómicamente una regla de disparo en el léxico activo."""
    global_db, lexico_path, _ = _obtener_rutas_db(engine)
    regla_dict = regla.model_dump()

    def _mutar_regla(raw: Any) -> tuple[Dict[str, Any], bool, Dict[str, Any]]:
        lex = dict(raw) if isinstance(raw, dict) else {}
        reglas = [r for r in lex.get("reglas_combinadas", []) if r.get("id_efecto") != regla.id_efecto]
        reglas.append(regla_dict)
        lex["reglas_combinadas"] = reglas
        return lex, True, lex

    lexico_data = leer_y_actualizar_json_atomico(
        lexico_path, lexico_path.with_name(f"{lexico_path.name}.lock"), _mutar_regla, default_factory=dict
    )
    remover_fx_rechazado(global_db, regla.id_efecto)
    _sincronizar_lexico_global(engine, global_db, lexico_data)
    logger.info(f"[Estudio FX] Regla '{regla.id_efecto}' guardada manualmente en el léxico.")
    return {"status": "ok", "mensaje": f"Regla '{regla.id_efecto}' guardada con éxito.", "regla": regla_dict}


@router.delete("/regla/{id_efecto}")
def eliminar_regla_manual(
    id_efecto: str,
    engine: StudioEngine = Depends(get_engine)
) -> Dict[str, Any]:
    """Elimina atómicamente una regla activa del léxico de efectos."""
    id_efecto = _validar_id_efecto_param(id_efecto)
    global_db, lexico_path, _ = _obtener_rutas_db(engine)
    if not lexico_path.exists():
        raise HTTPException(status_code=404, detail="Archivo de léxico no encontrado.")

    def _eliminar(raw: Any) -> tuple[Dict[str, Any], bool, Any]:
        lex = dict(raw) if isinstance(raw, dict) else {}
        reglas = lex.get("reglas_combinadas", [])
        if not any(r.get("id_efecto") == id_efecto for r in reglas):
            return lex, False, None
        lex["reglas_combinadas"] = [r for r in reglas if r.get("id_efecto") != id_efecto]
        return lex, True, lex

    lexico_data = leer_y_actualizar_json_atomico(
        lexico_path, lexico_path.with_name(f"{lexico_path.name}.lock"), _eliminar, default_factory=dict
    )
    if lexico_data is None:
        raise HTTPException(status_code=404, detail=f"Regla '{id_efecto}' no encontrada.")

    _sincronizar_lexico_global(engine, global_db, lexico_data)
    logger.info(f"[Estudio FX] Regla '{id_efecto}' eliminada del léxico.")
    return {"status": "ok", "mensaje": f"Regla '{id_efecto}' eliminada con éxito."}
