"""
NovelaViva Studio - Cliente Asíncrono de API Gemini (Free Tier & Cascading Rotation)
=====================================================================================
Módulo responsable de:
- Extracción y rotación de claves de API (GEMINI_API_KEY).
- Cascada resiliente de modelos anti-503 y auto-corrección para Free Tier.
- Concatenación exhaustiva multi-part (solución definitiva al truncamiento parts[0]).
- Consultas JSON estructuradas para descubrimiento y propuestas.
- Traducción literaria por lotes con recuperación inteligente anti-503/404/429.
"""

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import aiohttp

from core.auditoria_hooks import contar_tags_inline
from core import ia_gemini_diagnostico as _diag
from core.ia_gemini_config import (
    MODELOS_CASCADA_DEFECTO,
    MODELOS_CON_THINKING_ZERO,
    PROMPT_SCHEMA_VERSION,
    construir_payload_descubrimiento_json,
    extraer_claves_api,
    obtener_modelo_gemini_valido,
    resolver_cascada_modelos_gemini,
)
from core.ia_gemini_prompt import (
    construir_payload_traduccion_nativo,
    construir_prompt_descubrimiento,
    construir_prompt_usuario_traduccion,
    construir_system_instruction_traduccion,
)

logger = logging.getLogger("NovelaViva.ClienteGemini")
extraer_texto_partes_candidato = _diag.extraer_texto_partes_candidato


async def esperar_pacing_clave(clave: str, pacing_dict: Dict[str, float], segundos: float = 2.0) -> None:
    ultimo = pacing_dict.get(clave, 0.0)
    ahora = time.time()
    espera = segundos - (ahora - ultimo)
    if espera > 0:
        await asyncio.sleep(espera)
    pacing_dict[clave] = time.time()


async def async_consultar_gemini(
    prompt: str,
    circuit_breaker: Any,
    claves: List[str],
    model: str,
    pacing_dict: Dict[str, float],
    fallback_models: Optional[List[str]] = None,
    timeout_seg: Optional[float] = None,
) -> Optional[List[Dict[str, Any]]]:
    """Consulta estructurada JSON a Gemini para descubrimiento de entidades."""
    if not circuit_breaker.can_execute() or not claves:
        return None

    timeout = _diag.construir_timeout_gemini(timeout_seg or _diag.TIMEOUT_FAST_SCAN_DEFECTO)
    modelos_a_probar = resolver_cascada_modelos_gemini(model, fallback_models=fallback_models)
    claves_invalidas: set[int] = set()
    num_claves = len(claves)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        for m_act in modelos_a_probar:
            if len(claves_invalidas) >= num_claves:
                break
            payload = construir_payload_descubrimiento_json(prompt, modelo=m_act)
            for idx_k, clave in enumerate(claves):
                if idx_k in claves_invalidas:
                    continue
                await esperar_pacing_clave(clave, pacing_dict)
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_act}:generateContent?key={clave}"
                t_intento = time.perf_counter()
                try:
                    async with session.post(url, json=payload) as response:
                        if response.status == 200:
                            datos_json = _diag.extraer_json_respuesta_gemini(await response.json(), extraer_texto_partes_candidato)
                            if datos_json is None:
                                continue
                            circuit_breaker.record_success()
                            return datos_json
                        err_status = response.status
                        err_txt = _diag.sanitizar_cuerpo_http(await response.text())
                        if err_status == 400 and m_act in MODELOS_CON_THINKING_ZERO:
                            logger.warning(f"[Gemini-Desc-400-Retry] Reintentando {m_act} sin thinkingConfig: {err_txt}")
                            async with session.post(url, json=_diag.payload_sin_thinking_config(payload)) as resp_st:
                                if resp_st.status == 200:
                                    datos_st = _diag.extraer_json_respuesta_gemini(await resp_st.json(), extraer_texto_partes_candidato)
                                    if datos_st is not None:
                                        circuit_breaker.record_success()
                                        return datos_st
                                err_status = resp_st.status
                                err_txt = _diag.sanitizar_cuerpo_http(await resp_st.text())
                        if _diag.es_error_auth_clave_invalida(err_status, err_txt):
                            if _diag.registrar_clave_invalida_gemini(idx_k, num_claves, m_act, err_status, claves_invalidas, logger, "Gemini-Desc"):
                                circuit_breaker.record_failure(_diag.construir_error_claves_invalidas())
                                return None
                            continue
                        logger.warning(f"[Gemini-Desc] HTTP {err_status} con {m_act} (clave {idx_k + 1}): {err_txt}")
                        if err_status in (503, 404):
                            break
                except asyncio.TimeoutError as err:
                    msg_err = _diag.formatear_excepcion_segura(err, (time.perf_counter() - t_intento) * 1000.0)
                    logger.warning(f"[Gemini-Desc] Timeout con {m_act} (clave {idx_k + 1}): {msg_err}. Rotando al siguiente modelo.")
                    break
                except Exception as err:
                    msg_err = _diag.formatear_excepcion_segura(err, (time.perf_counter() - t_intento) * 1000.0)
                    logger.warning(f"[Gemini-Desc] Error con {m_act} (clave {idx_k + 1}): {msg_err}")
                    continue

    circuit_breaker.record_failure("Fallo en descubrimiento de entidades con Gemini API")
    return None


async def async_traducir_lote_literario(
    texto: str,
    glosario: str,
    circuit_breaker: Any,
    claves: List[str],
    model: str,
    pacing_dict: Dict[str, float],
    prompts: Dict[str, Any],
    indice_clave_actual: int = 0,
    audit: Optional[Any] = None,
    lote_index: int = 0,
    lotes_total: int = 1,
    micro_glosario: Optional[Dict[str, Any]] = None,
    thinking_budget: int = 0,
    fallback_models: Optional[List[str]] = None,
    timeout_seg: Optional[float] = None,
    max_notas_editor: Optional[int] = None,
    catalogo_fx_texto: str = "",
    incluir_entidades_unificadas: bool = False,
    max_vinetas_svg: Optional[int] = None,
) -> Tuple[Optional[str], int, Optional[str]]:
    """Traduce un fragmento literario con Gemini usando `systemInstruction` nativa y cascada anti-503."""
    aud_on = bool(audit and getattr(audit, "habilitado", False))
    cb_antes = _diag.estado_cb_gemini(circuit_breaker)
    sys_instr = construir_system_instruction_traduccion(
        prompts, max_notas_editor=max_notas_editor, catalogo_fx_texto=catalogo_fx_texto,
        incluir_entidades_unificadas=incluir_entidades_unificadas, max_vinetas_svg=max_vinetas_svg,
    )
    prompt = construir_prompt_usuario_traduccion(texto, glosario)
    t_ini = time.perf_counter()

    if not circuit_breaker.can_execute() or not claves:
        msg_cb = "Circuit breaker abierto o sin claves"
        if aud_on:
            audit.registrar_llamada_ia(
                "traduccion_lote", lote_index=lote_index, lotes_total=lotes_total, proveedor="gemini",
                modelo_solicitado=model, modelo_efectivo=model, cb_estado_antes=cb_antes,
                cb_estado_despues=_diag.estado_cb_gemini(circuit_breaker), es_fallback=True, motivo_fallback=msg_cb,
                prompt_schema_version=PROMPT_SCHEMA_VERSION, cache_schema_stale=False,
                system_instruction=sys_instr, prompt_usuario=prompt, micro_glosario_inyectado=micro_glosario or {},
            )
        return None, indice_clave_actual, msg_cb

    num_claves = len(claves)
    start_idx = indice_clave_actual % num_claves
    claves_ordenadas = [claves[(start_idx + i) % num_claves] for i in range(num_claves)]

    modelos_cascada = resolver_cascada_modelos_gemini(model, fallback_models=fallback_models)
    modelos_descartados: set[str] = set()
    claves_invalidas: set[int] = set()
    fallos_previos: List[str] = []
    ultimo_error: Optional[str] = None
    reintentos = 0
    timeout = _diag.construir_timeout_gemini(timeout_seg or _diag.TIMEOUT_TRADUCCION_DEFECTO)

    def _registrar_exito(mod_cand: str, key_slot: int, r_data: Dict[str, Any], cand: Dict[str, Any], txt_res: str, t_inicio_intento: float) -> None:
        _diag.registrar_auditoria_traduccion_gemini(
            audit, lote_index=lote_index, lotes_total=lotes_total, model=model, mod_cand=mod_cand,
            cb_antes=cb_antes, circuit_breaker=circuit_breaker, sys_instr=sys_instr, prompt=prompt,
            micro_glosario=micro_glosario, prompt_schema_version=PROMPT_SCHEMA_VERSION,
            latencia_ms=(time.perf_counter() - t_inicio_intento) * 1000.0, reintentos=reintentos,
            key_slot_index=key_slot, r_data=r_data, cand=cand, txt_res=txt_res,
            tags_raw=contar_tags_inline(txt_res), fallos_previos=fallos_previos,
        )

    def _registrar_rechazo_200(mod_cand: str, idx_k: int, t_inicio_intento: float, razon: Optional[str]) -> None:
        nonlocal ultimo_error, reintentos
        dur_ms = (time.perf_counter() - t_inicio_intento) * 1000.0
        ultimo_error = f"HTTP 200 rechazado ({mod_cand}, {dur_ms:.0f}ms): {razon or 'respuesta_invalida'}"
        fallos_previos.append(ultimo_error)
        reintentos += 1
        logger.warning(f"[Gemini-Trad] {ultimo_error} (clave {idx_k + 1}). Rotando al siguiente modelo.")

    for intento_rotacion in range(2):
        if len(claves_invalidas) >= num_claves:
            break
        async with aiohttp.ClientSession(timeout=timeout) as session:
            for mod_candidato in modelos_cascada:
                if mod_candidato in modelos_descartados or len(claves_invalidas) >= num_claves:
                    continue
                payload = construir_payload_traduccion_nativo(prompt, mod_candidato, sys_instr, thinking_budget=thinking_budget)
                for idx_k, clave in enumerate(claves_ordenadas):
                    slot_real = (start_idx + idx_k) % num_claves
                    if slot_real in claves_invalidas:
                        continue
                    await esperar_pacing_clave(clave, pacing_dict)
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{mod_candidato}:generateContent?key={clave}"
                    t_intento = time.perf_counter()
                    try:
                        async with session.post(url, json=payload) as response:
                            if response.status == 200:
                                res_data = await response.json()
                                cand_ok, txt_ok, razon = _diag.extraer_y_validar_candidato_gemini(res_data, texto, extraer_texto_partes_candidato)
                                if cand_ok is not None and txt_ok is not None:
                                    sig_idx = (start_idx + idx_k + 1) % num_claves
                                    circuit_breaker.record_success()
                                    _registrar_exito(mod_candidato, slot_real, res_data, cand_ok, txt_ok, t_intento)
                                    return txt_ok, sig_idx, None
                                _registrar_rechazo_200(mod_candidato, idx_k, t_intento, razon)
                                break
                            err_status = response.status
                            err_text = _diag.sanitizar_cuerpo_http(await response.text())
                            if err_status == 400 and mod_candidato in MODELOS_CON_THINKING_ZERO:
                                reintentos += 1
                                logger.warning(f"[Gemini-400-Retry] Reintentando {mod_candidato} sin thinkingConfig: {err_text}")
                                t_retry = time.perf_counter()
                                async with session.post(url, json=_diag.payload_sin_thinking_config(payload)) as resp_st:
                                    if resp_st.status == 200:
                                        r_st_data = await resp_st.json()
                                        cand_st, txt_st, razon_st = _diag.extraer_y_validar_candidato_gemini(r_st_data, texto, extraer_texto_partes_candidato)
                                        if cand_st is not None and txt_st is not None:
                                            sig_idx = (start_idx + idx_k + 1) % num_claves
                                            circuit_breaker.record_success()
                                            _registrar_exito(mod_candidato, slot_real, r_st_data, cand_st, txt_st, t_retry)
                                            return txt_st, sig_idx, None
                                        _registrar_rechazo_200(mod_candidato, idx_k, t_retry, razon_st)
                                        break
                                    err_status = resp_st.status
                                    err_text = _diag.sanitizar_cuerpo_http(await resp_st.text())
                            ultimo_error = f"HTTP {err_status} ({mod_candidato}): {err_text}"
                            fallos_previos.append(ultimo_error)
                            reintentos += 1
                            if _diag.es_error_auth_clave_invalida(err_status, err_text):
                                if _diag.registrar_clave_invalida_gemini(slot_real, num_claves, mod_candidato, err_status, claves_invalidas, logger, "Gemini-Trad"):
                                    ultimo_error = _diag.construir_error_claves_invalidas(fallos_previos)
                                    break
                                continue
                            if err_status == 429:
                                logger.info(f"[Rate-Limit 429] Clave {idx_k + 1}/{num_claves} limitada en {mod_candidato}. Rotando clave.")
                                continue
                            if err_status in (503, 404):
                                if err_status == 404:
                                    modelos_descartados.add(mod_candidato)
                                logger.info(f"[Anti-503 Cascade] Modelo {mod_candidato} devolvió {err_status}. Rotando al siguiente modelo.")
                                break
                            logger.warning(f"[Gemini-Trad] HTTP {err_status} con {mod_candidato} (clave {idx_k + 1}): {err_text}")
                    except asyncio.TimeoutError as err:
                        msg_err = _diag.formatear_excepcion_segura(err, (time.perf_counter() - t_intento) * 1000.0)
                        modelos_descartados.add(mod_candidato)
                        ultimo_error = f"{mod_candidato}: {msg_err}"
                        fallos_previos.append(ultimo_error)
                        reintentos += 1
                        logger.warning(f"[Gemini-Trad] Timeout con {mod_candidato} (clave {idx_k + 1}): {msg_err}. Rotando al siguiente modelo.")
                        break
                    except Exception as err:
                        msg_err = _diag.formatear_excepcion_segura(err, (time.perf_counter() - t_intento) * 1000.0)
                        ultimo_error = f"{mod_candidato}: {msg_err}"
                        fallos_previos.append(ultimo_error)
                        reintentos += 1
                        logger.warning(f"[Gemini-Trad] Excepción con {mod_candidato} (clave {idx_k + 1}): {msg_err}")
                        continue
        if intento_rotacion == 0 and len(claves_invalidas) < num_claves and any(m not in modelos_descartados for m in modelos_cascada):
            await asyncio.sleep(2.5)

    resumen_fallo = _diag.sanitizar_cuerpo_http(ultimo_error or "Todos los modelos de la cascada fallaron", max_chars=300)
    circuit_breaker.record_failure(resumen_fallo)
    _diag.registrar_auditoria_traduccion_gemini(
        audit, lote_index=lote_index, lotes_total=lotes_total, model=model, mod_cand=model,
        cb_antes=cb_antes, circuit_breaker=circuit_breaker, sys_instr=sys_instr, prompt=prompt,
        micro_glosario=micro_glosario, prompt_schema_version=PROMPT_SCHEMA_VERSION,
        latencia_ms=(time.perf_counter() - t_ini) * 1000.0, reintentos=reintentos, motivo_error=resumen_fallo,
    )
    return None, start_idx, resumen_fallo


async def async_descubrir_entidades_gemini(
    texto: str,
    conocidos: set,
    db_personajes: Dict[str, Any],
    circuit_breaker: Any,
    claves: List[str],
    model: str,
    pacing_dict: Dict[str, float],
    prompts: Dict[str, Any],
    fallback_models: Optional[List[str]] = None,
    timeout_seg: Optional[float] = None,
) -> Optional[List[Any]]:
    """Consulta la API de Gemini para identificar y estilizar nuevas entidades."""
    try:
        prompt = construir_prompt_descubrimiento(texto, conocidos, prompts)
        datos_json = await async_consultar_gemini(
            prompt, circuit_breaker, claves, model, pacing_dict,
            fallback_models=fallback_models, timeout_seg=timeout_seg,
        )
        if datos_json is not None and isinstance(datos_json, list):
            return _diag.construir_nuevas_entidades_gemini(datos_json, db_personajes)
    except Exception as err:
        logger.warning(f"Fallo en descubrimiento Gemini ({_diag.formatear_excepcion_segura(err)}).")
    return None
