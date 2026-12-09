"""
NovelaViva Studio - API de Configuración de IA y Estado del Motor.
Proporciona endpoints seguros para consultar y actualizar la configuración de IA
(Gemini API Key, modelo y proveedor) con hot-reload en caliente y sin exponer claves en logs.
"""

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

from fastapi import APIRouter, HTTPException, Depends

from core.ia_gemini_config import (
    CATALOGO_MODELOS_GEMINI,
    MAX_VINETAS_DEFECTO,
    MODELO_GEMINI_DEFECTO,
    MODOS_DESCUBRIMIENTO_VALIDOS,
    asegurar_prompts_defecto_config,
    construir_config_defecto,
    es_modelo_gemini_valido,
    extraer_claves_api,
    resolver_modo_descubrimiento_entidades,
)
from core.repositorio_io import leer_y_actualizar_json_atomico
from main import StudioEngine
from ui.schemas.configuracion_schema import (
    CompiladorConfigRequest,
    CompiladorConfigResponse,
    IAConfigRequest,
    IAConfigResponse,
)


logger = logging.getLogger("NovelaViva.ConfigAPI")

router = APIRouter(prefix="/api/config", tags=["configuracion"])


def get_engine() -> StudioEngine:
    from ui.server import app_state
    return app_state.engine


def _enmascarar_clave(clave: Optional[Union[str, Sequence[str]]]) -> Optional[str]:
    """Enmascara una clave o pool de claves de API para visualización segura en la interfaz."""
    if not clave:
        return None
    tokens = extraer_claves_api(api_key_raw=clave)
    if not tokens:
        return None
    primera = tokens[0]
    mascara_primera = f"{primera[:6]}...{primera[-4:]}" if len(primera) >= 10 else "******"
    if len(tokens) > 1:
        return f"{mascara_primera} (+{len(tokens) - 1} más)"
    return mascara_primera


@router.get("/ia", response_model=IAConfigResponse)
def obtener_configuracion_ia(engine: StudioEngine = Depends(get_engine)) -> IAConfigResponse:
    """
    Retorna el estado dinámico y la configuración activa del motor de IA
    sin revelar credenciales en texto plano.
    """
    config = engine.config
    ia_cfg = config.get("ia", {})
    gemini_cfg = ia_cfg.get("gemini", {}) if isinstance(ia_cfg.get("gemini"), dict) else {}
    provider = ia_cfg.get("provider", "offline")
    model = gemini_cfg.get("model", MODELO_GEMINI_DEFECTO)
    raw_fallbacks = gemini_cfg.get("fallback_models") or []
    fallback_models = [m.strip() for m in raw_fallbacks if isinstance(m, str) and m.strip()]

    claves_activas = extraer_claves_api(ia_config=ia_cfg, config=config)

    cb = getattr(engine.gestor_ia, "circuit_breaker", None)
    cb_state = cb.state.value if cb else "CLOSED"
    cb_failures = getattr(cb, "failure_count", 0) if cb else 0
    ultimo_error = (getattr(cb, "ultimo_error", None) or getattr(engine.gestor_ia, "ultimo_error_gemini", None)) if cb else None

    esta_activa = (provider == "gemini" and bool(claves_activas) and (cb is None or cb.can_execute()))
    status_text = "Activa" if esta_activa else "Offline"
    estado_traduccion = "Activa (Gemini)" if esta_activa else "Offline"
    proveedor_activo = getattr(engine.gestor_ia, "proveedor_activo_traduccion", "free_httpx")

    modo_desc = resolver_modo_descubrimiento_entidades(config=config, ia_config=ia_cfg)
    descubrimiento_offline = (modo_desc == "offline")

    return IAConfigResponse(
        provider=provider,
        model=model,
        fallback_models=fallback_models,
        available_models=list(CATALOGO_MODELOS_GEMINI),
        api_key_configured=bool(claves_activas),
        has_api_key=bool(claves_activas),
        api_key_masked=_enmascarar_clave(claves_activas),
        active=esta_activa,
        circuit_breaker_state=cb_state,
        cb_state=cb_state,
        cb_failures=cb_failures,
        ultimo_error=ultimo_error,
        status_text=status_text,
        estado_traduccion=estado_traduccion,
        proveedor_activo_traduccion=proveedor_activo,
        fallback_disponible=True,
        modo_descubrimiento_entidades=modo_desc,
        descubrimiento_entidades_solo_offline=descubrimiento_offline
    )


@router.post("/ia/reset-cb", response_model=IAConfigResponse)
def reiniciar_circuit_breaker(engine: StudioEngine = Depends(get_engine)) -> IAConfigResponse:
    """
    Reinicia manualmente el CircuitBreaker a CLOSED, limpia errores y contadores de fallos,
    y devuelve el estado actualizado de la configuración de IA.
    """
    cb = getattr(engine.gestor_ia, "circuit_breaker", None)
    if cb is not None:
        cb.reset()
    if hasattr(engine.gestor_ia, "ultimo_error_gemini"):
        engine.gestor_ia.ultimo_error_gemini = None
    logger.info("CircuitBreaker reiniciado manualmente vía endpoint /api/config/ia/reset-cb.")
    return obtener_configuracion_ia(engine)


@router.put("/ia", response_model=IAConfigResponse)
def actualizar_configuracion_ia(
    datos: IAConfigRequest, engine: StudioEngine = Depends(get_engine)
) -> IAConfigResponse:
    """
    Actualiza la configuración de IA de forma atómica en config.json
    y aplicando hot-reload thread-safe en memoria.
    """
    try:
        provider_normalizado = datos.provider.lower().strip()
        if provider_normalizado not in ("gemini", "offline"):
            raise HTTPException(status_code=400, detail="Proveedor no válido. Use 'gemini' u 'offline'.")

        modelo_solicitado = datos.model.strip() if isinstance(datos.model, str) and datos.model.strip() else None
        if provider_normalizado == "gemini" and modelo_solicitado and not es_modelo_gemini_valido(modelo_solicitado):
            raise HTTPException(status_code=400, detail=f"Modelo Gemini no soportado: '{modelo_solicitado}'.")

        fallbacks_validados: Optional[List[str]] = None
        if datos.fallback_models is not None:
            limpios = [m.strip() for m in datos.fallback_models if isinstance(m, str) and m.strip()]
            invalidos = [m for m in limpios if not es_modelo_gemini_valido(m)]
            if invalidos:
                raise HTTPException(status_code=400, detail=f"Modelos fallback no soportados: {', '.join(invalidos)}.")
            prim_cmp = modelo_solicitado or engine.config.get("ia", {}).get("gemini", {}).get("model", MODELO_GEMINI_DEFECTO)
            fallbacks_validados = [m for m in dict.fromkeys(limpios) if m != prim_cmp]

        modo_req = (
            datos.modo_descubrimiento_entidades.strip().lower()
            if isinstance(datos.modo_descubrimiento_entidades, str) and datos.modo_descubrimiento_entidades.strip()
            else None
        )
        if modo_req is not None and modo_req not in MODOS_DESCUBRIMIENTO_VALIDOS:
            raise HTTPException(status_code=400, detail=f"Modo de descubrimiento no válido: '{modo_req}'.")

        config_path = engine.config_path
        lock_path = config_path.with_name(f"{config_path.name}.lock")
        api_key_limpia = datos.api_key.strip() if datos.api_key else None

        def _mutar_cfg(raw: Any) -> tuple[Dict[str, Any], bool, Dict[str, Any]]:
            cfg = dict(raw) if isinstance(raw, dict) else dict(engine.config)
            ia = cfg.setdefault("ia", {})
            prev_provider = str(ia.get("provider") or "offline").strip().lower()
            ia["provider"] = provider_normalizado
            gem = ia.setdefault("gemini", {"api_key_env": "GEMINI_API_KEY", "model": MODELO_GEMINI_DEFECTO})
            if modelo_solicitado:
                gem["model"] = modelo_solicitado
            if fallbacks_validados is not None:
                gem["fallback_models"] = list(fallbacks_validados)
            if api_key_limpia:
                os.environ["GEMINI_API_KEY"] = api_key_limpia
                gem.pop("api_keys", None)
                gem["api_key"] = api_key_limpia
            if modo_req is not None:
                ia["modo_descubrimiento_entidades"] = modo_req
                ia["descubrimiento_entidades_solo_offline"] = (modo_req == "offline")
            elif datos.descubrimiento_entidades_solo_offline is not None:
                ia["descubrimiento_entidades_solo_offline"] = datos.descubrimiento_entidades_solo_offline
                ia["modo_descubrimiento_entidades"] = "offline" if datos.descubrimiento_entidades_solo_offline else "dos_llamadas"
            elif prev_provider == "offline" and provider_normalizado == "gemini":
                ia["modo_descubrimiento_entidades"] = "unificado"
                ia["descubrimiento_entidades_solo_offline"] = False
            asegurar_prompts_defecto_config(cfg)
            return cfg, True, cfg

        config_data = leer_y_actualizar_json_atomico(config_path, lock_path, _mutar_cfg, default_factory=construir_config_defecto)

        engine.recargar_configuracion(config_data)
        cb = getattr(engine.gestor_ia, "circuit_breaker", None)
        if cb is not None and hasattr(cb, "reset"):
            cb.reset()

        modelo_activo = config_data["ia"]["gemini"].get("model", MODELO_GEMINI_DEFECTO)
        fallbacks_activos = [
            m.strip() for m in (config_data["ia"]["gemini"].get("fallback_models") or [])
            if isinstance(m, str) and m.strip()
        ]
        logger.info(
            f"Configuración de IA actualizada exitosamente. Proveedor: '{provider_normalizado}', Modelo: '{modelo_activo}'."
        )

        claves_finales = extraer_claves_api(ia_config=config_data.get("ia"), config=config_data)
        cb_state = cb.state.value if cb else "CLOSED"
        esta_activa = (provider_normalizado == "gemini" and bool(claves_finales) and (cb is None or cb.can_execute()))
        status_text = "Activa" if esta_activa else "Offline"
        estado_traduccion = "Activa (Gemini)" if esta_activa else "Offline"
        proveedor_activo = getattr(engine.gestor_ia, "proveedor_activo_traduccion", "free_httpx")
        modo_final = resolver_modo_descubrimiento_entidades(config=config_data, ia_config=config_data.get("ia"))
        descubrimiento_offline = (modo_final == "offline")

        return IAConfigResponse(
            provider=provider_normalizado,
            model=modelo_activo,
            fallback_models=fallbacks_activos,
            available_models=list(CATALOGO_MODELOS_GEMINI),
            api_key_configured=bool(claves_finales),
            has_api_key=bool(claves_finales),
            api_key_masked=_enmascarar_clave(claves_finales),
            active=esta_activa,
            circuit_breaker_state=cb_state,
            cb_state=cb_state,
            status_text=status_text,
            estado_traduccion=estado_traduccion,
            proveedor_activo_traduccion=proveedor_activo,
            fallback_disponible=True,
            modo_descubrimiento_entidades=modo_final,
            descubrimiento_entidades_solo_offline=descubrimiento_offline
        )
    except HTTPException:
        raise
    except Exception as err:
        logger.error(f"Error al actualizar configuración de IA: {err}")
        raise HTTPException(status_code=500, detail=f"No se pudo guardar la configuración: {str(err)}")


@router.post("/ia/test-fallback")
async def test_fallback_endpoint(engine: StudioEngine = Depends(get_engine)):
    """
    Verifica la conectividad y operatividad en tiempo real del motor gratuito de traducción (httpx).
    Permite al usuario comprobar que la capa de fallback está 100% disponible.
    """
    import time
    inicio = time.time()
    texto_muestra = "The ancient bookstore was quiet and cold. Welcome, traveler."
    try:
        traducido = await engine.gestor_ia.async_traducir_lote_gratuito(
            texto_muestra, terminos_protegidos=[]
        )
        latencia = round((time.time() - inicio) * 1000, 1)
        return {
            "status": "ok",
            "proveedor": "free_httpx",
            "latencia_ms": latencia,
            "muestra_original": texto_muestra,
            "muestra_traducida": traducido,
            "mensaje": f"Fallback gratuito operativo ({latencia}ms). Traducción exitosa."
        }
    except Exception as err:
        latencia = round((time.time() - inicio) * 1000, 1)
        logger.warning(f"Fallo probando fallback gratuito ({latencia}ms): {err}")
        return {
            "status": "error",
            "proveedor": "free_httpx",
            "latencia_ms": latencia,
            "mensaje": f"Fallo al conectar con fallback gratuito: {str(err)}"
        }


@router.get("/compilador", response_model=CompiladorConfigResponse)
def obtener_configuracion_compilador(
    engine: StudioEngine = Depends(get_engine)
) -> CompiladorConfigResponse:
    """
    Retorna la configuración activa del compilador y las viñetas vectoriales.
    """
    config = engine.config
    cfg_comp = config.get("compilador", {})
    cfg_ia = config.get("ia", {})

    permitir_fallback = cfg_comp.get(
        "permitir_vinetas_decorativas_genericas",
        cfg_ia.get("permitir_vinetas_decorativas_genericas", False)
    )
    max_vinetas = cfg_comp.get(
        "max_vinetas_por_capitulo",
        cfg_ia.get("max_vinetas_por_capitulo", MAX_VINETAS_DEFECTO)
    )
    max_notas = cfg_comp.get(
        "max_notas_editor_por_capitulo",
        cfg_ia.get("max_notas_editor_por_capitulo", 2)
    )

    return CompiladorConfigResponse(
        permitir_vinetas_decorativas_genericas=bool(permitir_fallback),
        max_vinetas_por_capitulo=int(max_vinetas),
        max_notas_editor_por_capitulo=int(max_notas),
        status="ok"
    )


@router.put("/compilador", response_model=CompiladorConfigResponse)
def actualizar_configuracion_compilador(
    datos: CompiladorConfigRequest,
    engine: StudioEngine = Depends(get_engine)
) -> CompiladorConfigResponse:
    """Actualiza atómicamente la configuración del compilador en config.json."""
    try:
        config_path = engine.config_path
        lock_path = config_path.with_name(f"{config_path.name}.lock")

        def _mutar_comp(raw: Any) -> tuple[Dict[str, Any], bool, Dict[str, Any]]:
            cfg = dict(raw) if isinstance(raw, dict) else dict(engine.config)
            comp = cfg.setdefault("compilador", {})
            comp["permitir_vinetas_decorativas_genericas"] = datos.permitir_vinetas_decorativas_genericas
            comp["max_vinetas_por_capitulo"] = datos.max_vinetas_por_capitulo
            comp["max_notas_editor_por_capitulo"] = datos.max_notas_editor_por_capitulo
            asegurar_prompts_defecto_config(cfg)
            return cfg, True, cfg

        config_data = leer_y_actualizar_json_atomico(config_path, lock_path, _mutar_comp, default_factory=construir_config_defecto)
        engine.recargar_configuracion(config_data)

        logger.info(
            f"Configuración de compilador actualizada: vinetas_genericas={datos.permitir_vinetas_decorativas_genericas}, "
            f"max_vinetas={datos.max_vinetas_por_capitulo}, max_notas={datos.max_notas_editor_por_capitulo}."
        )

        return CompiladorConfigResponse(
            permitir_vinetas_decorativas_genericas=datos.permitir_vinetas_decorativas_genericas,
            max_vinetas_por_capitulo=datos.max_vinetas_por_capitulo,
            max_notas_editor_por_capitulo=datos.max_notas_editor_por_capitulo,
            status="ok"
        )
    except Exception as err:
        logger.error(f"Error al actualizar configuración del compilador: {err}")
        raise HTTPException(status_code=500, detail=f"No se pudo guardar la configuración del compilador: {str(err)}")


