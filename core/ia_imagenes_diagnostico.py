"""
core/ia_imagenes_diagnostico.py - Clasificador 429 (limit:0 vs cuota), inspección safety,
decodificación base64 segura, CircuitBreakers por modelo y probe $0 COP (<= 350 LOC).
"""

import asyncio
import base64
import binascii
import hashlib
import logging
import re
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import aiohttp

from core.ia_circuit_breaker import CircuitBreaker
from core.ia_gemini_diagnostico import (
    construir_timeout_gemini,
    formatear_excepcion_segura,
    sanitizar_cuerpo_http,
    sanitizar_secretos_texto,
)
from core.ilustraciones_editorial import MAX_BYTES_ILUSTRACION

logger = logging.getLogger("NovelaViva.ImagenesDiag")

MENSAJE_FALLBACK_MANUAL: str = (
    "Puedes continuar usando 'Copiar Prompt Nano Banana' y arrastrar/soltar el archivo .webp manualmente."
)
_URL_MODELOS_V1BETA: str = "https://generativelanguage.googleapis.com/v1beta/models"
_PROBE_TTL_SEG: float = 120.0
_MAX_B64_CHARS: int = ((MAX_BYTES_ILUSTRACION * 4) // 3) + 64
_RE_LIMIT_ZERO_BILLING = re.compile(
    r'limit\s*:\s*0\b|free_tier_(?:requests|input_token_count)|billing|enable\s+billing|paid\s+tier|purchase\s+a\s+paid',
    re.IGNORECASE,
)

_LOCK_REGISTRO = threading.Lock()
_CBS_POR_MODELO: Dict[str, CircuitBreaker] = {}
_PROBE_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}


class ErrorGeneracionImagenAPI(Exception):
    """Error controlado y redactado al generar ilustraciones mediante API externa."""

    def __init__(
        self,
        mensaje_usuario: str,
        *,
        status_code: int = 502,
        codigo: str = "error_api",
        abortar_lote: bool = False,
    ) -> None:
        limpio = sanitizar_secretos_texto(mensaje_usuario)
        super().__init__(limpio)
        self.status_code = int(status_code)
        self.codigo = codigo
        self.mensaje_usuario = limpio
        self.abortar_lote = bool(abortar_lote)


def obtener_cb_modelo_imagen(modelo: str) -> CircuitBreaker:
    """Retorna un CircuitBreaker thread-safe aislado exclusivamente para `modelo`."""
    clave = str(modelo or "gemini-2.5-flash-image").strip() or "gemini-2.5-flash-image"
    with _LOCK_REGISTRO:
        cb = _CBS_POR_MODELO.get(clave)
        if cb is None:
            cb = CircuitBreaker(failure_threshold=3, recovery_time=45.0)
            _CBS_POR_MODELO[clave] = cb
        return cb


# Alias retrocompatible apuntando al CB del modelo por defecto.
circuit_breaker_imagenes: CircuitBreaker = obtener_cb_modelo_imagen("gemini-2.5-flash-image")


def invalidar_cache_probe_imagenes() -> None:
    """Invalida el caché en memoria del probe $0 COP `/v1beta/models`."""
    with _LOCK_REGISTRO:
        _PROBE_CACHE.clear()


def resetear_circuit_breakers_imagenes() -> int:
    """Reinicia todos los CircuitBreakers de imagen por modelo e invalida el caché del probe."""
    with _LOCK_REGISTRO:
        cbs = list(_CBS_POR_MODELO.values())
        _PROBE_CACHE.clear()
    for cb in cbs:
        cb.reset()
    return len(cbs)


def estado_circuit_breakers_imagenes() -> Dict[str, Dict[str, Any]]:
    """Retorna instantánea thread-safe del estado de CircuitBreakers por modelo de imagen."""
    with _LOCK_REGISTRO:
        items = list(_CBS_POR_MODELO.items())
    return {mod: cb.snapshot() for mod, cb in items}


def clasificar_http_429_imagen(err_txt: Optional[str], modelo: str, num_claves: int) -> Dict[str, Any]:
    """Distingue bloqueo Free-Tier (`limit: 0` / billing) de cuota temporal RPM/RPD."""
    det = sanitizar_cuerpo_http(err_txt, max_chars=240)
    if _RE_LIMIT_ZERO_BILLING.search(det):
        return {
            "es_bloqueo_billing": True,
            "codigo": "cuota_billing_limit_0",
            "detalle_sanitizado": det,
            "mensaje": (
                f"Tu clave de Google AI Studio (Free Tier) reporta límite 0 (billing requerido) "
                f"para generar imágenes con '{modelo}'. Activa facturación en Google Cloud o cambia de modelo; "
                f"{MENSAJE_FALLBACK_MANUAL}"
            ),
        }
    sufijo_clave = "en todas las claves" if int(num_claves) > 1 else "en tu clave configurada"
    return {
        "es_bloqueo_billing": False,
        "codigo": "cuota",
        "detalle_sanitizado": det,
        "mensaje": (
            f"Cuota temporal (HTTP 429) agotada {sufijo_clave} para '{modelo}'. "
            f"Espera unos segundos e inténtalo de nuevo. {MENSAJE_FALLBACK_MANUAL}"
        ),
    }


def extraer_motivo_sin_imagen(res_data: Any) -> str:
    """Inspecciona `promptFeedback.blockReason`, `finishReason` y rechazo textual cuando faltan bytes."""
    if not isinstance(res_data, dict):
        return ""
    motivos: List[str] = []
    pf = res_data.get("promptFeedback")
    if isinstance(pf, dict):
        br = str(pf.get("blockReason") or "").strip()
        bm = sanitizar_cuerpo_http(pf.get("blockReasonMessage"), max_chars=140)
        if br:
            motivos.append(f"promptFeedback.blockReason={br}" + (f" ({bm})" if bm else ""))

    cands = res_data.get("candidates")
    if isinstance(cands, list) and cands and isinstance(cands[0], dict):
        cand = cands[0]
        fr = str(cand.get("finishReason") or "").strip()
        if fr and fr.upper() not in ("STOP", "FINISH_REASON_UNSPECIFIED"):
            motivos.append(f"finishReason={fr}")
        parts = (cand.get("content") or {}).get("parts") if isinstance(cand.get("content"), dict) else None
        if isinstance(parts, list):
            textos = [str(p.get("text") or "").strip() for p in parts if isinstance(p, dict) and p.get("text")]
            txt_clean = sanitizar_cuerpo_http(" ".join(textos), max_chars=160)
            if txt_clean:
                motivos.append(f"respuesta_texto='{txt_clean}'")
    return "; ".join(motivos)


def _extraer_b64_de_respuesta(res_data: Dict[str, Any], modelo: str) -> str:
    if not isinstance(res_data, dict):
        return ""
    if modelo.startswith("imagen-"):
        preds = res_data.get("predictions") or []
        if isinstance(preds, list) and preds and isinstance(preds[0], dict):
            return str(preds[0].get("bytesBase64Encoded") or "").strip()
        return ""
    cands = res_data.get("candidates") or []
    if not isinstance(cands, list) or not cands or not isinstance(cands[0], dict):
        return ""
    parts = (cands[0].get("content") or {}).get("parts")
    if not isinstance(parts, list):
        return ""
    for part in parts:
        inline = (part.get("inlineData") or part.get("inline_data")) if isinstance(part, dict) else None
        if isinstance(inline, dict) and inline.get("data"):
            return str(inline["data"]).strip()
    return ""


def extraer_bytes_imagen_respuesta(res_data: Dict[str, Any], modelo: str) -> bytes:
    """Extrae y decodifica base64 validando límite estricto <= 15 MB e inspeccionando rechazos de seguridad."""
    b64_raw = _extraer_b64_de_respuesta(res_data, modelo)
    if not b64_raw:
        motivo = extraer_motivo_sin_imagen(res_data)
        detalle = f" Motivo: {motivo}." if motivo else ""
        raise ErrorGeneracionImagenAPI(
            f"La API no devolvió ninguna imagen para '{modelo}'.{detalle} {MENSAJE_FALLBACK_MANUAL}",
            status_code=502, codigo="payload_sin_imagen",
        )
    b64_clean = "".join(b64_raw.split())
    if len(b64_clean) > _MAX_B64_CHARS:
        raise ErrorGeneracionImagenAPI(
            f"La imagen devuelta por '{modelo}' supera el límite de 15 MB. {MENSAJE_FALLBACK_MANUAL}",
            status_code=413, codigo="payload_excede_15mb",
        )
    try:
        raw_bytes = base64.b64decode(b64_clean, validate=True)
    except (binascii.Error, ValueError) as err:
        raise ErrorGeneracionImagenAPI(
            f"Payload base64 inválido recibido desde '{modelo}'. {MENSAJE_FALLBACK_MANUAL}",
            status_code=502, codigo="base64_invalido",
        ) from err
    if not raw_bytes or len(raw_bytes) > MAX_BYTES_ILUSTRACION:
        raise ErrorGeneracionImagenAPI(
            f"Tamaño de imagen inválido ({len(raw_bytes)} bytes, máximo 15 MB). {MENSAJE_FALLBACK_MANUAL}",
            status_code=413 if len(raw_bytes) > MAX_BYTES_ILUSTRACION else 502, codigo="tamano_invalido",
        )
    return raw_bytes


def _es_modelo_imagen_visible(model_id: str) -> bool:
    low = model_id.lower()
    return low.startswith("imagen-") or ("gemini" in low and "image" in low)


async def consultar_modelos_imagen_disponibles(
    claves: Sequence[str],
    *,
    forzar_refresh: bool = False,
    timeout_seg: float = 12.0,
    ttl_seg: float = _PROBE_TTL_SEG,
) -> Dict[str, Any]:
    """Probe $0 COP vía GET `/v1beta/models` (cabecera `x-goog-api-key`, cacheado por huella hash)."""
    claves_limpias = [str(k).strip() for k in (claves or ()) if str(k).strip()]
    if not claves_limpias:
        return {
            "ok": False, "motivo": "sin_claves", "modelos_imagen": [],
            "total_modelos_api": 0, "cache_hit": False, "error": "Sin Gemini API Key configurada.",
        }

    huella = hashlib.sha256("\n".join(claves_limpias).encode("utf-8")).hexdigest()[:20]
    ahora = time.time()
    if not forzar_refresh:
        with _LOCK_REGISTRO:
            cached = _PROBE_CACHE.get(huella)
            if cached and (ahora - cached[0]) < ttl_seg:
                return {**cached[1], "cache_hit": True}

    timeout = construir_timeout_gemini(max(3.0, float(timeout_seg)))
    headers = {"x-goog-api-key": claves_limpias[0]}
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(_URL_MODELOS_V1BETA, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    raw_models = data.get("models") if isinstance(data, dict) else []
                    ids_todos = [
                        str(m.get("name") or "").removeprefix("models/").strip()
                        for m in (raw_models or []) if isinstance(m, dict) and m.get("name")
                    ]
                    img_models = sorted({mid for mid in ids_todos if _es_modelo_imagen_visible(mid)})
                    resultado = {
                        "ok": True, "motivo": "ok", "modelos_imagen": img_models,
                        "total_modelos_api": len(ids_todos), "cache_hit": False, "error": None,
                    }
                    with _LOCK_REGISTRO:
                        _PROBE_CACHE[huella] = (time.time(), resultado)
                    return dict(resultado)

                err_txt = sanitizar_cuerpo_http(await resp.text(), max_chars=200)
                motivo = "auth" if resp.status in (401, 403) else f"http_{resp.status}"
                return {
                    "ok": False, "motivo": motivo, "modelos_imagen": [],
                    "total_modelos_api": 0, "cache_hit": False,
                    "error": f"Probe /v1beta/models respondió HTTP {resp.status}: {err_txt}",
                }
    except asyncio.TimeoutError as err_to:
        return {
            "ok": False, "motivo": "timeout", "modelos_imagen": [], "total_modelos_api": 0,
            "cache_hit": False, "error": formatear_excepcion_segura(err_to),
        }
    except aiohttp.ClientError as err_cli:
        return {
            "ok": False, "motivo": "red", "modelos_imagen": [], "total_modelos_api": 0,
            "cache_hit": False, "error": formatear_excepcion_segura(err_cli),
        }
