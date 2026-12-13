"""
core/ia_gemini_diagnostico.py - Utilidades de timeouts, redacción de secretos, completitud y diagnóstico seguro para Gemini (<= 350 LOC).
"""

import asyncio
import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import aiohttp

from core.auditoria_redaccion import redactar_texto

logger_cfg = logging.getLogger("NovelaViva.ClienteGeminiConfig")

TIMEOUT_TRADUCCION_DEFECTO: float = 150.0
TIMEOUT_FAST_SCAN_DEFECTO: float = 35.0
_RE_AUTH_403_CREDENCIAL = re.compile(
    r'API_KEY_INVALID|ACCESS_TOKEN_TYPE_UNSUPPORTED|UNAUTHENTICATED|API\s+key\s+not\s+valid|INVALID_API_KEY',
    re.IGNORECASE,
)
_RE_PROPUESTA_LINEA = re.compile(r'^\s*⟦PROPUESTA_(?:ENTIDAD|FX):\s*\{[^⟧\n]*\}\s*⟧\s*$')
_RE_COLA_PROPUESTA_INLINE = re.compile(r'\s+⟦PROPUESTA_(?:ENTIDAD|FX):\s*\{[^⟧\n]*\}\s*⟧\s*$')
_RE_VINETA_SVG_COMPLETA = re.compile(r'⟦VINETA_SVG:\s*<svg\b[\s\S]*?</svg>\s*⟧', re.IGNORECASE)
_RE_COLA_VINETA_SVG = re.compile(r'(?:\s|^)⟦VINETA_SVG:\s*<svg\b[\s\S]*?</svg>\s*⟧\s*$', re.IGNORECASE)
_RE_ILUSTRACION_COMPLETA = re.compile(r'⟦ILUSTRACION\s*:[^\n⟧]*⟧', re.IGNORECASE)
_RE_COLA_ILUSTRACION = re.compile(r'(?:\s|^)⟦ILUSTRACION\s*:[^\n⟧]*⟧\s*$', re.IGNORECASE)
_RE_TAG_ABIERTO_FINAL = re.compile(r'⟦[^⟧]*$')
_RE_PUNTUACION_TERMINAL = re.compile(
    r'(?:[:.!?»”"’\'…\-_#*\]\)\>]|⟦/[A-Z]+⟧|⟦(?:P|FX):[^\n⟧]+⟧)$'
)
_RE_HR_SCENE_BREAK = re.compile(r'<hr\b[^>]*scene-break[^>]*>', re.IGNORECASE)


def sanitizar_secretos_texto(texto: Optional[str]) -> str:
    """Redacta claves de API y tokens sensibles delegando en el SSOT de auditoria_redaccion."""
    if not texto:
        return ""
    return redactar_texto(str(texto), token="<REDACTED>")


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


def extraer_texto_partes_candidato(candidato: Dict[str, Any]) -> str:
    """Extrae y concatena íntegramente todos los fragmentos de texto descartando pensamientos internos."""
    parts = candidato.get("content", {}).get("parts", [])
    if not parts:
        return ""
    textos = [p.get("text", "") for p in parts if not p.get("thought") and "text" in p]
    return "".join(textos).strip()


def es_error_auth_clave_invalida(status: int, err_text: Optional[str] = "") -> bool:
    """Identifica rechazos de autenticación/credencial Gemini (HTTP 401 o 403 de clave inválida)."""
    if status == 401:
        return True
    return status == 403 and bool(_RE_AUTH_403_CREDENCIAL.search(err_text or ""))


def construir_error_claves_invalidas(fallos_previos: Optional[List[str]] = None) -> str:
    """Genera un diagnóstico accionable y redactado cuando todas las claves fallan por auth."""
    base = (
        "Todas las claves Gemini configuradas fueron rechazadas por autenticación (HTTP 401/403). "
        "Verifica tu API Key en Configuración del Sistema."
    )
    ultimo = sanitizar_cuerpo_http((fallos_previos or [""])[-1], max_chars=120) if fallos_previos else ""
    return f"{base} Detalle: {ultimo}" if ultimo else base


def registrar_clave_invalida_gemini(
    slot_real: int,
    num_claves: int,
    mod_cand: str,
    err_status: int,
    claves_invalidas: Set[int],
    logger_cli: Any,
    prefijo: str,
) -> bool:
    """Marca un slot de clave como inválido y retorna True si ya se agotaron todas las claves."""
    claves_invalidas.add(slot_real)
    todas_agotadas = len(claves_invalidas) >= max(1, num_claves)
    logger_cli.warning(
        f"[{prefijo}-Auth {err_status}] Clave slot {slot_real + 1}/{num_claves} rechazada en {mod_cand}. "
        + ("Todas las claves rechazadas; abortando cascada." if todas_agotadas else "Descartada para el resto de la cascada.")
    )
    return todas_agotadas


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


def diagnosticar_completitud_lote(texto_trad: str, texto_orig: str) -> Optional[str]:
    """Verifica completitud sobre la prosa limpia tras retirar propuestas y SVGs finales; None si es válido."""
    if not texto_trad or not texto_trad.strip():
        return "respuesta_vacia"
    cuerpo = texto_trad.strip()
    while True:
        prev = cuerpo
        m_svg = _RE_COLA_VINETA_SVG.search(cuerpo)
        if m_svg:
            cuerpo = cuerpo[: m_svg.start()].rstrip()
            continue
        m_ilus = _RE_COLA_ILUSTRACION.search(cuerpo)
        if m_ilus:
            cuerpo = cuerpo[: m_ilus.start()].rstrip()
            continue
        lineas = cuerpo.splitlines()
        while lineas:
            ultima = lineas[-1].strip()
            if not ultima or _RE_PROPUESTA_LINEA.match(ultima):
                lineas.pop()
                continue
            m_inline = _RE_COLA_PROPUESTA_INLINE.search(lineas[-1])
            if m_inline:
                lineas[-1] = lineas[-1][: m_inline.start()].rstrip()
                continue
            break
        cuerpo = "\n".join(lineas).strip()
        if cuerpo == prev:
            break
    cuerpo_prosa = cuerpo
    if not cuerpo_prosa:
        logger_cfg.warning("[Completitud] Lote rechazado: solo contiene propuestas o viñetas sin prosa traducida.")
        return "solo_propuestas_sin_prosa"
    if _RE_TAG_ABIERTO_FINAL.search(cuerpo_prosa):
        logger_cfg.warning(f"[Completitud] Lote rechazado por marcador sin cerrar: '{cuerpo_prosa[-35:]}'.")
        return f"tag_sin_cerrar ('{cuerpo_prosa[-35:]}')"
    prosa_sin_svgs = _RE_VINETA_SVG_COMPLETA.sub("", cuerpo_prosa)
    prosa_sin_svgs = _RE_ILUSTRACION_COMPLETA.sub("", prosa_sin_svgs).strip()
    t_orig = texto_orig.strip()
    if len(t_orig) >= 300 and len(prosa_sin_svgs) < int(len(t_orig) * 0.45):
        logger_cfg.warning(
            f"[Completitud] Lote rechazado por longitud insuficiente: {len(prosa_sin_svgs)} vs {len(t_orig)} chars."
        )
        return f"longitud_insuficiente ({len(prosa_sin_svgs)}/{len(t_orig)} chars)"
    if len(t_orig) >= 300 and not _RE_PUNTUACION_TERMINAL.search(cuerpo_prosa):
        logger_cfg.warning(
            f"[Completitud] Lote rechazado por terminar cortado sin puntuación terminal: '{cuerpo_prosa[-35:]}'."
        )
        return f"sin_puntuacion_terminal ('{cuerpo_prosa[-35:]}')"
    return None


def extraer_y_validar_candidato_gemini(
    res_data: Dict[str, Any],
    texto_orig: str,
    extraer_partes_fn: Callable[[Dict[str, Any]], str],
) -> Tuple[Optional[Dict[str, Any]], Optional[str], Optional[str]]:
    """Extrae el primer candidato Gemini, valida su completitud y retorna (candidato, texto, razon_rechazo)."""
    cands = res_data.get("candidates", [])
    if not cands:
        return None, None, "sin_candidatos"
    txt = extraer_partes_fn(cands[0])
    if not txt:
        return None, None, "texto_vacio"
    razon = diagnosticar_completitud_lote(txt, texto_orig)
    if razon:
        return None, None, f"completitud:{razon}"
    return cands[0], _RE_HR_SCENE_BREAK.sub("——", txt), None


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
