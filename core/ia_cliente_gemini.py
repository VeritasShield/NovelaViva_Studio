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
import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import aiohttp

from core.auditoria_hooks import contar_tags_inline
from core.ia_gemini_config import (
    MODELOS_CASCADA_DEFECTO,
    MODELOS_CON_THINKING_ZERO,
    PROMPT_SCHEMA_VERSION,
    REGLAS_MARCADORES_TRADUCCION,
    SAFETY_SETTINGS_BLOCK_NONE,
    construir_payload_descubrimiento_json,
    construir_payload_traduccion,
    obtener_modelo_gemini_valido,
    resolver_cascada_modelos_gemini,
    validar_completitud_lote,
)
from core.ia_gemini_diagnostico import (
    TIMEOUT_FAST_SCAN_DEFECTO,
    TIMEOUT_TRADUCCION_DEFECTO,
    construir_timeout_gemini,
    estado_cb_gemini,
    extraer_json_respuesta_gemini,
    formatear_excepcion_segura,
    payload_sin_thinking_config,
    registrar_auditoria_traduccion_gemini,
    sanitizar_cuerpo_http,
)
from core.ia_gemini_prompt import (
    construir_payload_traduccion_nativo,
    construir_prompt_descubrimiento,
    construir_prompt_usuario_traduccion,
    construir_system_instruction_traduccion,
)

logger = logging.getLogger("NovelaViva.ClienteGemini")


def extraer_texto_partes_candidato(candidato: Dict[str, Any]) -> str:
    """Extrae y concatena íntegramente todos los fragmentos de texto descartando pensamientos internos."""
    parts = candidato.get("content", {}).get("parts", [])
    if not parts:
        return ""
    textos = [p.get("text", "") for p in parts if not p.get("thought") and "text" in p]
    return "".join(textos).strip()


def extraer_claves_api(
    api_key_raw: Optional[str] = None,
    ia_config: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None
) -> List[str]:
    """Extrae y normaliza un pool de claves de API a partir de string o configuración."""
    if not api_key_raw:
        gemini_cfg: Dict[str, Any] = {}
        if isinstance(ia_config, dict):
            gemini_cfg = ia_config.get("gemini", {})
        if not gemini_cfg and isinstance(config, dict):
            gemini_cfg = config.get("gemini", {})
        api_key_env = gemini_cfg.get("api_key_env", "GEMINI_API_KEY")
        api_key_raw = (
            gemini_cfg.get("api_key")
            or os.environ.get(api_key_env, "")
            or os.environ.get("GEMINI_API_KEY", "")
        )
    if not api_key_raw or not isinstance(api_key_raw, str):
        return []
    tokens = re.split(r'[,;\r\n]+', api_key_raw.strip())
    return [t.strip() for t in tokens if t.strip()]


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

    timeout = construir_timeout_gemini(timeout_seg or TIMEOUT_FAST_SCAN_DEFECTO)
    modelos_a_probar = resolver_cascada_modelos_gemini(model, fallback_models=fallback_models)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        for m_act in modelos_a_probar:
            payload = construir_payload_descubrimiento_json(prompt, modelo=m_act)
            for idx_k, clave in enumerate(claves):
                await esperar_pacing_clave(clave, pacing_dict)
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_act}:generateContent?key={clave}"
                t_intento = time.perf_counter()
                try:
                    async with session.post(url, json=payload) as response:
                        if response.status == 200:
                            datos_json = extraer_json_respuesta_gemini(await response.json(), extraer_texto_partes_candidato)
                            if datos_json is None:
                                continue
                            circuit_breaker.record_success()
                            return datos_json
                        err_txt = sanitizar_cuerpo_http(await response.text())
                        if response.status == 400 and m_act in MODELOS_CON_THINKING_ZERO:
                            logger.warning(f"[Gemini-Desc-400-Retry] Reintentando {m_act} sin thinkingConfig: {err_txt}")
                            async with session.post(url, json=payload_sin_thinking_config(payload)) as resp_st:
                                if resp_st.status == 200:
                                    datos_st = extraer_json_respuesta_gemini(await resp_st.json(), extraer_texto_partes_candidato)
                                    if datos_st is not None:
                                        circuit_breaker.record_success()
                                        return datos_st
                                err_txt = sanitizar_cuerpo_http(await resp_st.text())
                        logger.warning(f"[Gemini-Desc] HTTP {response.status} con {m_act} (clave {idx_k + 1}): {err_txt}")
                        if response.status in (503, 404):
                            break
                except asyncio.TimeoutError as err:
                    msg_err = formatear_excepcion_segura(err, (time.perf_counter() - t_intento) * 1000.0)
                    logger.warning(f"[Gemini-Desc] Timeout con {m_act} (clave {idx_k + 1}): {msg_err}. Rotando al siguiente modelo.")
                    break
                except Exception as err:
                    msg_err = formatear_excepcion_segura(err, (time.perf_counter() - t_intento) * 1000.0)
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
) -> Tuple[Optional[str], int, Optional[str]]:
    """Traduce un fragmento literario con Gemini usando `systemInstruction` nativa y cascada anti-503."""
    aud_on = bool(audit and getattr(audit, "habilitado", False))
    cb_antes = estado_cb_gemini(circuit_breaker)
    sys_instr = construir_system_instruction_traduccion(prompts)
    prompt = construir_prompt_usuario_traduccion(texto, glosario)
    t_ini = time.perf_counter()

    if not circuit_breaker.can_execute() or not claves:
        msg_cb = "Circuit breaker abierto o sin claves"
        if aud_on:
            audit.registrar_llamada_ia(
                "traduccion_lote", lote_index=lote_index, lotes_total=lotes_total, proveedor="gemini",
                modelo_solicitado=model, modelo_efectivo=model, cb_estado_antes=cb_antes,
                cb_estado_despues=estado_cb_gemini(circuit_breaker), es_fallback=True, motivo_fallback=msg_cb,
                prompt_schema_version=PROMPT_SCHEMA_VERSION, cache_schema_stale=False,
                system_instruction=sys_instr, prompt_usuario=prompt, micro_glosario_inyectado=micro_glosario or {},
            )
        return None, indice_clave_actual, msg_cb

    num_claves = len(claves)
    start_idx = indice_clave_actual % num_claves
    claves_ordenadas = [claves[(start_idx + i) % num_claves] for i in range(num_claves)]

    modelos_cascada = resolver_cascada_modelos_gemini(model, fallback_models=fallback_models)
    modelos_agotados_timeout: set[str] = set()
    fallos_previos: List[str] = []
    ultimo_error: Optional[str] = None
    reintentos = 0
    timeout = construir_timeout_gemini(timeout_seg or TIMEOUT_TRADUCCION_DEFECTO)

    def _registrar_exito(mod_cand: str, key_slot: int, r_data: Dict[str, Any], cand: Dict[str, Any], txt_res: str, t_inicio_intento: float) -> None:
        registrar_auditoria_traduccion_gemini(
            audit, lote_index=lote_index, lotes_total=lotes_total, model=model, mod_cand=mod_cand,
            cb_antes=cb_antes, circuit_breaker=circuit_breaker, sys_instr=sys_instr, prompt=prompt,
            micro_glosario=micro_glosario, prompt_schema_version=PROMPT_SCHEMA_VERSION,
            latencia_ms=(time.perf_counter() - t_inicio_intento) * 1000.0, reintentos=reintentos,
            key_slot_index=key_slot, r_data=r_data, cand=cand, txt_res=txt_res,
            tags_raw=contar_tags_inline(txt_res), fallos_previos=fallos_previos,
        )

    def _extraer_texto_valido(res_data: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], str]]:
        cands = res_data.get("candidates", [])
        if not cands:
            return None
        txt = extraer_texto_partes_candidato(cands[0])
        if not txt or not validar_completitud_lote(txt, texto):
            return None
        return cands[0], re.sub(r'<hr\b[^>]*scene-break[^>]*>', '——', txt, flags=re.IGNORECASE)

    for intento_rotacion in range(2):
        async with aiohttp.ClientSession(timeout=timeout) as session:
            for mod_candidato in modelos_cascada:
                if mod_candidato in modelos_agotados_timeout:
                    continue
                payload = construir_payload_traduccion_nativo(prompt, mod_candidato, sys_instr, thinking_budget=thinking_budget)
                for idx_k, clave in enumerate(claves_ordenadas):
                    await esperar_pacing_clave(clave, pacing_dict)
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{mod_candidato}:generateContent?key={clave}"
                    slot_real = (start_idx + idx_k) % num_claves
                    t_intento = time.perf_counter()
                    try:
                        async with session.post(url, json=payload) as response:
                            if response.status == 200:
                                res_data = await response.json()
                                ok_res = _extraer_texto_valido(res_data)
                                if ok_res:
                                    sig_idx = (start_idx + idx_k + 1) % num_claves
                                    circuit_breaker.record_success()
                                    _registrar_exito(mod_candidato, slot_real, res_data, ok_res[0], ok_res[1], t_intento)
                                    return ok_res[1], sig_idx, None
                                reintentos += 1
                                continue
                            err_status = response.status
                            err_text = sanitizar_cuerpo_http(await response.text())
                            if err_status == 400 and mod_candidato in MODELOS_CON_THINKING_ZERO:
                                reintentos += 1
                                logger.warning(f"[Gemini-400-Retry] Reintentando {mod_candidato} sin thinkingConfig: {err_text}")
                                t_retry = time.perf_counter()
                                async with session.post(url, json=payload_sin_thinking_config(payload)) as resp_st:
                                    if resp_st.status == 200:
                                        r_st_data = await resp_st.json()
                                        ok_st = _extraer_texto_valido(r_st_data)
                                        if ok_st:
                                            sig_idx = (start_idx + idx_k + 1) % num_claves
                                            circuit_breaker.record_success()
                                            _registrar_exito(mod_candidato, slot_real, r_st_data, ok_st[0], ok_st[1], t_retry)
                                            return ok_st[1], sig_idx, None
                                    err_status = resp_st.status
                                    err_text = sanitizar_cuerpo_http(await resp_st.text())
                            ultimo_error = f"HTTP {err_status} ({mod_candidato}): {err_text}"
                            fallos_previos.append(ultimo_error)
                            reintentos += 1
                            if err_status == 429:
                                logger.info(f"[Rate-Limit 429] Clave {idx_k + 1}/{num_claves} limitada en {mod_candidato}. Rotando clave.")
                                continue
                            if err_status in (503, 404):
                                logger.info(f"[Anti-503 Cascade] Modelo {mod_candidato} devolvió {err_status}. Rotando al siguiente modelo.")
                                break
                            logger.warning(f"[Gemini-Trad] HTTP {err_status} con {mod_candidato} (clave {idx_k + 1}): {err_text}")
                    except asyncio.TimeoutError as err:
                        msg_err = formatear_excepcion_segura(err, (time.perf_counter() - t_intento) * 1000.0)
                        modelos_agotados_timeout.add(mod_candidato)
                        ultimo_error = f"{mod_candidato}: {msg_err}"
                        fallos_previos.append(ultimo_error)
                        reintentos += 1
                        logger.warning(f"[Gemini-Trad] Timeout con {mod_candidato} (clave {idx_k + 1}): {msg_err}. Rotando al siguiente modelo.")
                        break
                    except Exception as err:
                        msg_err = formatear_excepcion_segura(err, (time.perf_counter() - t_intento) * 1000.0)
                        ultimo_error = f"{mod_candidato}: {msg_err}"
                        fallos_previos.append(ultimo_error)
                        reintentos += 1
                        logger.warning(f"[Gemini-Trad] Excepción con {mod_candidato} (clave {idx_k + 1}): {msg_err}")
                        continue
        if intento_rotacion == 0 and any(m not in modelos_agotados_timeout for m in modelos_cascada):
            await asyncio.sleep(2.5)

    resumen_fallo = sanitizar_cuerpo_http(ultimo_error or "Todos los modelos de la cascada fallaron", max_chars=300)
    circuit_breaker.record_failure(resumen_fallo)
    registrar_auditoria_traduccion_gemini(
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
    from core.ia_circuit_breaker import NuevaEntidad
    from core.ia_descubrimiento_offline import DescubridorOffline
    try:
        prompt = construir_prompt_descubrimiento(texto, conocidos, prompts)
        datos_json = await async_consultar_gemini(
            prompt, circuit_breaker, claves, model, pacing_dict,
            fallback_models=fallback_models, timeout_seg=timeout_seg,
        )
        if datos_json is not None and isinstance(datos_json, list):
            emojis_usados = {p.get("emoji") for p in db_personajes.values() if p.get("emoji")}
            colores_usados = {p.get("color_texto") for p in db_personajes.values() if p.get("color_texto")}
            resultado: List[NuevaEntidad] = []
            for item in datos_json:
                gen = str(item.get("genero", "O")).strip().upper()
                gen = gen if gen in ("M", "F", "O", "N") else "O"
                nom = item.get("nombre_mostrar", "Desconocido")
                estilo = DescubridorOffline.asignar_arquetipo_unico(nom, item.get("personalidad", ""), emojis_usados, colores_usados)
                g_em = item.get("emoji") if (item.get("emoji") and item.get("emoji") not in emojis_usados) else estilo["emoji"]
                g_col = item.get("color_texto") if (item.get("color_texto") and not any(item["color_texto"].lower() == c.lower() for c in colores_usados)) else estilo["texto"]
                emojis_usados.add(g_em)
                colores_usados.add(g_col)
                resultado.append(NuevaEntidad(id=DescubridorOffline.slugify(item.get("id", nom)), tipo=item.get("tipo", "personaje"), nombre_mostrar=nom, alias=item.get("alias", []), genero=gen, emoji=g_em, color_texto=g_col, color_fondo=item.get("color_fondo") or estilo["fondo"], color_borde=item.get("color_borde") or estilo["borde"], fuente_especial="Cinzel", personalidad=item.get("personalidad", "")))
            return resultado
    except Exception as err:
        logger.warning(f"Fallo en descubrimiento Gemini ({formatear_excepcion_segura(err)}).")
    return None
