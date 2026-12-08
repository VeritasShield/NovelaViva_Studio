"""
core/ia_gemini_diagnostico.py - Utilidades de timeouts, redacción de secretos y diagnóstico seguro para Gemini (<= 140 LOC).
"""

import asyncio
import json
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import aiohttp

TIMEOUT_TRADUCCION_DEFECTO: float = 150.0
TIMEOUT_FAST_SCAN_DEFECTO: float = 35.0

_RE_URL_KEY = re.compile(r'([?&]key=)[^&\s"\'<>]+', re.IGNORECASE)
_RE_TOKEN_AIZA = re.compile(r'\bAIza[0-9A-Za-z_-]{20,}\b')
_RE_TOKEN_AQ = re.compile(r'\bAQ\.[A-Za-z0-9_-]{15,}\b')
_RE_TOKEN_SK = re.compile(r'\bsk-[A-Za-z0-9]{20,}\b')


def sanitizar_secretos_texto(texto: Optional[str]) -> str:
    """Redacta claves de API y tokens sensibles antes de registrar logs o trazas."""
    if not texto:
        return ""
    limpio = _RE_URL_KEY.sub(r'\1<REDACTED>', str(texto))
    limpio = _RE_TOKEN_AIZA.sub('<REDACTED>', limpio)
    limpio = _RE_TOKEN_AQ.sub('<REDACTED>', limpio)
    return _RE_TOKEN_SK.sub('<REDACTED>', limpio)


def sanitizar_cuerpo_http(texto: Optional[str], max_chars: int = 250) -> str:
    """Compacta espacios, redacta secretos y acota cuerpos HTTP de error."""
    compacto = re.sub(r'\s+', ' ', sanitizar_secretos_texto(texto)).strip()
    if len(compacto) <= max_chars:
        return compacto
    return compacto[: max(1, max_chars - 3)].rstrip() + "..."


def formatear_excepcion_segura(err: BaseException, elapsed_ms: Optional[float] = None) -> str:
    """Formatea cualquier excepción garantizando clase, duración y cero fugas de secretos."""
    cls_name = type(err).__name__
    raw_msg = sanitizar_cuerpo_http(str(err), max_chars=220)
    sufijo_tiempo = f" tras {elapsed_ms / 1000.0:.1f}s" if elapsed_ms is not None else ""
    if not raw_msg:
        if isinstance(err, asyncio.TimeoutError):
            return f"{cls_name}: timeout de socket/solicitud agotado{sufijo_tiempo}"
        return f"{cls_name}: sin detalle{sufijo_tiempo}"
    return f"{cls_name}: {raw_msg}{sufijo_tiempo}"


def construir_timeout_gemini(total_seg: float, connect_seg: float = 15.0) -> aiohttp.ClientTimeout:
    """Construye aiohttp.ClientTimeout acotando conexión y lectura al límite configurado."""
    total = max(1.0, float(total_seg))
    conn = min(float(connect_seg), total)
    return aiohttp.ClientTimeout(total=total, connect=conn, sock_connect=conn, sock_read=total)


def _leer_float_positivo(raw: Any, defecto: float) -> float:
    try:
        val = float(raw)
        return val if val > 0.0 else defecto
    except (TypeError, ValueError):
        return defecto


def resolver_timeouts_gemini(
    ia_config: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
) -> Tuple[float, float]:
    """Resuelve (timeout_traduccion, timeout_fast_scan) respetando overrides de config.json."""
    ia_sec = ia_config if isinstance(ia_config, dict) else {}
    if not ia_sec and isinstance(config, dict):
        cfg_ia = config.get("ia", {})
        ia_sec = cfg_ia if isinstance(cfg_ia, dict) else {}
    gem_sec = ia_sec.get("gemini", {}) if isinstance(ia_sec.get("gemini"), dict) else {}

    t_trad_raw = gem_sec.get("timeout_traduccion") or ia_sec.get("timeout_traduccion")
    t_scan_raw = gem_sec.get("timeout_fast_scan") or ia_sec.get("timeout_fast_scan")
    t_trad = _leer_float_positivo(t_trad_raw, TIMEOUT_TRADUCCION_DEFECTO) if t_trad_raw is not None else TIMEOUT_TRADUCCION_DEFECTO
    t_scan = _leer_float_positivo(t_scan_raw, TIMEOUT_FAST_SCAN_DEFECTO) if t_scan_raw is not None else TIMEOUT_FAST_SCAN_DEFECTO
    return t_trad, t_scan


def obtener_modelos_fallback_gemini(ia_config: Optional[Dict[str, Any]] = None) -> Optional[List[str]]:
    """Extrae la lista opcional ia.gemini.fallback_models sin mutar la configuración."""
    gem_cfg = ia_config.get("gemini", {}) if isinstance(ia_config, dict) else {}
    fallbacks = gem_cfg.get("fallback_models") if isinstance(gem_cfg, dict) else None
    return [m for m in fallbacks if isinstance(m, str)] if isinstance(fallbacks, (list, tuple)) else None


def estado_cb_gemini(cb: Any) -> str:
    """Lee de forma segura el estado textual actual de un CircuitBreaker."""
    if hasattr(cb, "snapshot"):
        return str(cb.snapshot().get("estado", "CLOSED"))
    st = getattr(cb, "state", "CLOSED")
    return str(getattr(st, "value", st))


def extraer_usage_gemini(res_data: Dict[str, Any]) -> Dict[str, Any]:
    """Extrae contadores de tokens de usageMetadata incluyendo thoughtsTokenCount."""
    u = res_data.get("usageMetadata") or {}
    thoughts = u.get("thoughtsTokenCount")
    if thoughts is None:
        thoughts = u.get("thinkingTokenCount", 0)
    return {
        "prompt_tokens": u.get("promptTokenCount", 0),
        "candidates_tokens": u.get("candidatesTokenCount", 0),
        "thoughts_tokens": thoughts or 0,
        "total_tokens": u.get("totalTokenCount", 0),
    }


def payload_sin_thinking_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Retorna una copia del payload Gemini removiendo generationConfig.thinkingConfig."""
    copia = dict(payload)
    copia["generationConfig"] = {
        k: v for k, v in payload.get("generationConfig", {}).items() if k != "thinkingConfig"
    }
    return copia


def extraer_json_respuesta_gemini(
    res_data: Dict[str, Any],
    extraer_partes_fn: Callable[[Dict[str, Any]], str],
) -> Optional[List[Dict[str, Any]]]:
    """Parsea la respuesta JSON estructurada de Gemini descartando fences markdown."""
    cands = res_data.get("candidates", [])
    if not cands:
        return None
    txt = extraer_partes_fn(cands[0])
    if not txt:
        return None
    limpio = re.sub(r'^```(?:json)?\s*', '', txt, flags=re.MULTILINE)
    limpio = re.sub(r'```$', '', limpio, flags=re.MULTILINE).strip()
    return json.loads(limpio)


def registrar_auditoria_traduccion_gemini(
    audit: Any, *, lote_index: int, lotes_total: int, model: str, mod_cand: str,
    cb_antes: str, circuit_breaker: Any, sys_instr: str, prompt: str,
    micro_glosario: Optional[Dict[str, Any]], prompt_schema_version: str,
    latencia_ms: float, reintentos: int, key_slot_index: Optional[int] = None,
    r_data: Optional[Dict[str, Any]] = None, cand: Optional[Dict[str, Any]] = None,
    txt_res: Optional[str] = None, tags_raw: Optional[Dict[str, Any]] = None,
    fallos_previos: Optional[List[str]] = None, motivo_error: Optional[str] = None,
) -> None:
    """Registra éxito o fallo de traducción Gemini en el colector de auditoría."""
    if not (audit and getattr(audit, "habilitado", False)):
        return
    es_fallo = motivo_error is not None
    es_fb = es_fallo or (mod_cand != model)
    motivo_fb: Optional[str] = motivo_error
    if not es_fallo and mod_cand != model:
        prev = "; ".join(fallos_previos or ())
        motivo_fb = f"cascada:{mod_cand}" + (f" | previos: {prev}" if prev else "")
        if prev:
            audit.registrar_advertencia(f"Fallback Gemini de '{model}' a '{mod_cand}': {prev}")
    elif es_fallo:
        audit.registrar_advertencia(f"Fallo total de cascada Gemini en '{model}': {motivo_error}")
    audit.registrar_llamada_ia(
        operacion="traduccion_lote", lote_index=lote_index, lotes_total=lotes_total, proveedor="gemini",
        modelo_solicitado=model, modelo_efectivo=mod_cand, key_slot_index=key_slot_index, cache_hit=False,
        cb_estado_antes=cb_antes, cb_estado_despues=estado_cb_gemini(circuit_breaker), es_fallback=es_fb,
        motivo_fallback=motivo_fb, latencia_ms=round(latencia_ms, 2), reintentos=reintentos,
        finish_reason=(cand or {}).get("finishReason"), safety_ratings=(cand or {}).get("safetyRatings") or (),
        usage_metadata=extraer_usage_gemini(r_data) if r_data else {},
        prompt_schema_version=prompt_schema_version, cache_schema_stale=False,
        system_instruction=sys_instr, prompt_usuario=prompt, micro_glosario_inyectado=micro_glosario or {},
        respuesta_cruda=txt_res, tags_detectados_raw=tags_raw or {},
    )


def construir_nuevas_entidades_gemini(datos_json: List[Dict[str, Any]], db_personajes: Dict[str, Any]) -> List[Any]:
    """Convierte la respuesta JSON de Gemini en entidades NuevaEntidad con arquetipos únicos."""
    from core.ia_circuit_breaker import NuevaEntidad
    from core.ia_descubrimiento_offline import DescubridorOffline

    emojis_usados = {p.get("emoji") for p in db_personajes.values() if p.get("emoji")}
    colores_usados = {p.get("color_texto") for p in db_personajes.values() if p.get("color_texto")}
    resultado: List[NuevaEntidad] = []
    for item in datos_json:
        gen = str(item.get("genero", "O")).strip().upper()
        gen = gen if gen in ("M", "F", "O", "N") else "O"
        nom = item.get("nombre_mostrar", "Desconocido")
        estilo = DescubridorOffline.asignar_arquetipo_unico(nom, item.get("personalidad", ""), emojis_usados, colores_usados)
        g_em = item.get("emoji") if (item.get("emoji") and item.get("emoji") not in emojis_usados) else estilo["emoji"]
        g_col = (
            item.get("color_texto")
            if (item.get("color_texto") and not any(item["color_texto"].lower() == c.lower() for c in colores_usados))
            else estilo["texto"]
        )
        emojis_usados.add(g_em)
        colores_usados.add(g_col)
        resultado.append(
            NuevaEntidad(
                id=DescubridorOffline.slugify(item.get("id", nom)),
                tipo=item.get("tipo", "personaje"),
                nombre_mostrar=nom,
                alias=item.get("alias", []),
                genero=gen,
                emoji=g_em,
                color_texto=g_col,
                color_fondo=item.get("color_fondo") or estilo["fondo"],
                color_borde=item.get("color_borde") or estilo["borde"],
                fuente_especial="Cinzel",
                personalidad=item.get("personalidad", ""),
            )
        )
    return resultado
