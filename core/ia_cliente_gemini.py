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
) -> Optional[List[Dict[str, Any]]]:
    """Consulta estructurada JSON a Gemini para descubrimiento de entidades."""
    if not circuit_breaker.can_execute() or not claves:
        return None

    payload = construir_payload_descubrimiento_json(prompt)
    timeout = aiohttp.ClientTimeout(total=20.0)

    modelos_a_probar = resolver_cascada_modelos_gemini(model, fallback_models=fallback_models)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        for m_act in modelos_a_probar:
            for idx_k, clave in enumerate(claves):
                await esperar_pacing_clave(clave, pacing_dict)
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_act}:generateContent?key={clave}"
                try:
                    async with session.post(url, json=payload) as response:
                        if response.status == 200:
                            res_data = await response.json()
                            candidates = res_data.get("candidates", [])
                            if not candidates:
                                continue
                            txt = extraer_texto_partes_candidato(candidates[0])
                            if not txt:
                                continue
                            txt = re.sub(r'^```(?:json)?\s*', '', txt, flags=re.MULTILINE)
                            txt = re.sub(r'```$', '', txt, flags=re.MULTILINE).strip()
                            datos_json = json.loads(txt)
                            circuit_breaker.record_success()
                            return datos_json
                        elif response.status in (429, 503, 404):
                            continue
                except Exception as err:
                    logger.debug(f"[Gemini-Desc] Error {err} con modelo {m_act} clave {idx_k+1}")
                    continue

    circuit_breaker.record_failure("Fallo en descubrimiento de entidades con Gemini API")
    return None


def _estado_cb(cb: Any) -> str:
    if hasattr(cb, "snapshot"):
        return str(cb.snapshot().get("estado", "CLOSED"))
    st = getattr(cb, "state", "CLOSED")
    return str(getattr(st, "value", st))


def _extraer_usage(res_data: Dict[str, Any]) -> Dict[str, Any]:
    u = res_data.get("usageMetadata") or {}
    return {
        "prompt_tokens": u.get("promptTokenCount", 0),
        "candidates_tokens": u.get("candidatesTokenCount", 0),
        "thoughts_tokens": u.get("thoughtsTokenCount", 0),
        "total_tokens": u.get("totalTokenCount", 0),
    }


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
) -> Tuple[Optional[str], int, Optional[str]]:
    """Traduce un fragmento literario con Gemini usando `systemInstruction` nativa y cascada anti-503."""
    aud_on = bool(audit and getattr(audit, "habilitado", False))
    cb_antes = _estado_cb(circuit_breaker)
    sys_instr = construir_system_instruction_traduccion(prompts)
    prompt = construir_prompt_usuario_traduccion(texto, glosario)
    t_ini = time.perf_counter()

    if not circuit_breaker.can_execute() or not claves:
        msg_cb = "Circuit breaker abierto o sin claves"
        if aud_on:
            audit.registrar_llamada_ia(
                "traduccion_lote", lote_index=lote_index, lotes_total=lotes_total, proveedor="gemini",
                modelo_solicitado=model, modelo_efectivo=model, cb_estado_antes=cb_antes,
                cb_estado_despues=_estado_cb(circuit_breaker), es_fallback=True, motivo_fallback=msg_cb,
                prompt_schema_version=PROMPT_SCHEMA_VERSION, cache_schema_stale=False,
                system_instruction=sys_instr, prompt_usuario=prompt, micro_glosario_inyectado=micro_glosario or {},
            )
        return None, indice_clave_actual, msg_cb

    num_claves = len(claves)
    start_idx = indice_clave_actual % num_claves
    claves_ordenadas = [claves[(start_idx + i) % num_claves] for i in range(num_claves)]

    modelos_cascada = resolver_cascada_modelos_gemini(model, fallback_models=fallback_models)
    ultimo_error: Optional[str] = None
    reintentos = 0
    timeout = aiohttp.ClientTimeout(total=95.0)

    def _registrar_exito(mod_cand: str, key_slot: int, r_data: Dict[str, Any], cand: Dict[str, Any], txt_res: str) -> None:
        if aud_on:
            audit.registrar_llamada_ia(
                operacion="traduccion_lote", lote_index=lote_index, lotes_total=lotes_total, proveedor="gemini",
                modelo_solicitado=model, modelo_efectivo=mod_cand, key_slot_index=key_slot, cache_hit=False,
                cb_estado_antes=cb_antes, cb_estado_despues=_estado_cb(circuit_breaker), es_fallback=(mod_cand != model),
                motivo_fallback=f"cascada:{mod_cand}" if mod_cand != model else None,
                latencia_ms=round((time.perf_counter() - t_ini) * 1000.0, 2), reintentos=reintentos,
                finish_reason=cand.get("finishReason"), safety_ratings=cand.get("safetyRatings") or (),
                usage_metadata=_extraer_usage(r_data), prompt_schema_version=PROMPT_SCHEMA_VERSION,
                cache_schema_stale=False, system_instruction=sys_instr, prompt_usuario=prompt,
                micro_glosario_inyectado=micro_glosario or {}, respuesta_cruda=txt_res,
                tags_detectados_raw=contar_tags_inline(txt_res),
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
                payload = construir_payload_traduccion_nativo(prompt, mod_candidato, sys_instr, thinking_budget=thinking_budget)
                for idx_k, clave in enumerate(claves_ordenadas):
                    await esperar_pacing_clave(clave, pacing_dict)
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{mod_candidato}:generateContent?key={clave}"
                    slot_real = (start_idx + idx_k) % num_claves
                    try:
                        async with session.post(url, json=payload) as response:
                            if response.status == 200:
                                res_data = await response.json()
                                ok_res = _extraer_texto_valido(res_data)
                                if ok_res:
                                    sig_idx = (start_idx + idx_k + 1) % num_claves
                                    circuit_breaker.record_success()
                                    _registrar_exito(mod_candidato, slot_real, res_data, ok_res[0], ok_res[1])
                                    return ok_res[1], sig_idx, None
                                reintentos += 1
                                continue
                            elif response.status == 400 and mod_candidato in MODELOS_CON_THINKING_ZERO:
                                reintentos += 1
                                payload_sin_think = dict(payload)
                                payload_sin_think["generationConfig"] = {
                                    k: v for k, v in payload["generationConfig"].items() if k != "thinkingConfig"
                                }
                                async with session.post(url, json=payload_sin_think) as resp_st:
                                    if resp_st.status == 200:
                                        r_st_data = await resp_st.json()
                                        ok_st = _extraer_texto_valido(r_st_data)
                                        if ok_st:
                                            sig_idx = (start_idx + idx_k + 1) % num_claves
                                            circuit_breaker.record_success()
                                            _registrar_exito(mod_candidato, slot_real, r_st_data, ok_st[0], ok_st[1])
                                            return ok_st[1], sig_idx, None
                            err_text = await response.text()
                            ultimo_error = f"HTTP {response.status} ({mod_candidato}): {err_text[:250]}"
                            reintentos += 1
                            if response.status == 429:
                                logger.info(f"[Rate-Limit 429] Clave {idx_k + 1}/{num_claves} limitada en {mod_candidato}. Rotando clave.")
                                continue
                            if response.status in (503, 404):
                                logger.info(f"[Anti-503 Cascade] Modelo {mod_candidato} devolvió {response.status}. Rotando al siguiente modelo.")
                                break
                    except Exception as err:
                        ultimo_error = f"Excepción en {mod_candidato}: {str(err)}"
                        reintentos += 1
                        logger.warning(f"[Gemini-Trad] Excepción con {mod_candidato} (clave {idx_k + 1}): {err}")
                        continue
        if intento_rotacion == 0:
            await asyncio.sleep(2.5)

    circuit_breaker.record_failure(ultimo_error or "Todos los modelos de la cascada fallaron")
    if aud_on:
        audit.registrar_llamada_ia(
            "traduccion_lote", lote_index=lote_index, lotes_total=lotes_total, proveedor="gemini",
            modelo_solicitado=model, modelo_efectivo=model, cb_estado_antes=cb_antes,
            cb_estado_despues=_estado_cb(circuit_breaker), es_fallback=True, motivo_fallback=ultimo_error,
            latencia_ms=round((time.perf_counter() - t_ini) * 1000.0, 2), reintentos=reintentos,
            prompt_schema_version=PROMPT_SCHEMA_VERSION, cache_schema_stale=False,
            system_instruction=sys_instr, prompt_usuario=prompt, micro_glosario_inyectado=micro_glosario or {},
        )
    return None, start_idx, ultimo_error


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
) -> Optional[List[Any]]:
    """Consulta la API de Gemini para identificar y estilizar nuevas entidades."""
    from core.ia_circuit_breaker import NuevaEntidad
    from core.ia_descubrimiento_offline import DescubridorOffline
    try:
        prompt = construir_prompt_descubrimiento(texto, conocidos, prompts)
        datos_json = await async_consultar_gemini(prompt, circuit_breaker, claves, model, pacing_dict, fallback_models=fallback_models)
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
        logger.warning(f"Fallo en descubrimiento Gemini ({err}).")
    return None
