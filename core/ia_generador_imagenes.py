"""
core/ia_generador_imagenes.py - Cliente REST bajo demanda para generación de ilustraciones (<= 350 LOC).
Soporta modelos nativos Gemini (:generateContent) e Imagen (:predict) usando cabecera x-goog-api-key,
CircuitBreaker aislado del traductor de texto y persistencia SSOT vía guardar_ilustracion_webp().
"""

import asyncio
import base64
import binascii
import logging
from pathlib import Path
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
from core.ilustraciones_editorial import MAX_BYTES_ILUSTRACION, guardar_ilustracion_webp

logger = logging.getLogger("NovelaViva.GeneradorImagenes")

MODELO_IMAGEN_API_DEFECTO: str = "gemini-2.5-flash-image"
MODELOS_IMAGEN_GEMINI: Tuple[str, ...] = (
    "gemini-2.5-flash-image",
    "gemini-3.1-flash-image-preview",
    "imagen-4.0-generate-001",
    "imagen-3.0-generate-002",
)
CATALOGO_MODELOS_IMAGEN: Tuple[Dict[str, str], ...] = (
    {"id": "gemini-2.5-flash-image", "label": "Gemini 2.5 Flash Image (Nano Banana)"},
    {"id": "gemini-3.1-flash-image-preview", "label": "Gemini 3.1 Flash Image Preview (Nano Banana 2)"},
    {"id": "imagen-4.0-generate-001", "label": "Imagen 4.0 Generate"},
    {"id": "imagen-3.0-generate-002", "label": "Imagen 3.0 Generate"},
)
ASPECT_RATIO_ILUSTRACION_DEFECTO: str = "3:4"
ASPECT_RATIOS_ILUSTRACION: Tuple[str, ...] = ("3:4", "4:3", "1:1", "9:16", "16:9")
TIMEOUT_GENERACION_IMAGEN_SEG: float = 90.0

_MENSAJE_FALLBACK_MANUAL = (
    "Puedes continuar usando 'Copiar Prompt Nano Banana' y arrastrar/soltar el archivo .webp manualmente."
)
_MAX_B64_CHARS: int = ((MAX_BYTES_ILUSTRACION * 4) // 3) + 64

# Dominio de fallo aislado: errores de cuota/auth de imagen JAMÁS abren el CircuitBreaker de traducción.
circuit_breaker_imagenes = CircuitBreaker(failure_threshold=3, recovery_time=45.0)
_pacing_imagenes: Dict[str, float] = {}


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


def es_modelo_imagen_valido(modelo: Any) -> bool:
    return isinstance(modelo, str) and modelo.strip() in MODELOS_IMAGEN_GEMINI


def validar_modelo_imagen_api(modelo: Any, defecto: str = MODELO_IMAGEN_API_DEFECTO) -> str:
    if isinstance(modelo, str) and modelo.strip() in MODELOS_IMAGEN_GEMINI:
        return modelo.strip()
    return defecto


def validar_aspect_ratio_ilustracion(ratio: Any, defecto: str = ASPECT_RATIO_ILUSTRACION_DEFECTO) -> str:
    if isinstance(ratio, str) and ratio.strip() in ASPECT_RATIOS_ILUSTRACION:
        return ratio.strip()
    return defecto


def construir_peticion_imagen(
    modelo: str,
    prompt: str,
    aspect_ratio: str = ASPECT_RATIO_ILUSTRACION_DEFECTO,
) -> Tuple[str, Dict[str, Any]]:
    """Construye (url_sin_clave, payload_json) según protocolo Gemini (:generateContent) o Imagen (:predict)."""
    mod = validar_modelo_imagen_api(modelo, "")
    if not mod:
        raise ValueError(f"Modelo de imagen no permitido: '{modelo}'.")
    ratio = validar_aspect_ratio_ilustracion(aspect_ratio, "")
    if not ratio:
        raise ValueError(f"Aspect ratio no permitido: '{aspect_ratio}'.")
    prompt_limpio = str(prompt or "").strip()
    if not prompt_limpio:
        raise ValueError("El prompt de ilustración está vacío.")

    if mod.startswith("imagen-"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mod}:predict"
        payload = {
            "instances": [{"prompt": prompt_limpio}],
            "parameters": {"sampleCount": 1, "aspectRatio": ratio},
        }
        return url, payload

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{mod}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt_limpio}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": ratio},
        },
    }
    return url, payload


def _extraer_b64_de_respuesta(res_data: Dict[str, Any], modelo: str) -> str:
    if not isinstance(res_data, dict):
        return ""
    if modelo.startswith("imagen-"):
        preds = res_data.get("predictions") or []
        if isinstance(preds, list) and preds and isinstance(preds[0], dict):
            return str(preds[0].get("bytesBase64Encoded") or "").strip()
        return ""

    cands = res_data.get("candidates") or []
    if not isinstance(cands, list) or not cands:
        return ""
    parts = (cands[0].get("content") or {}).get("parts") if isinstance(cands[0], dict) else None
    if not isinstance(parts, list):
        return ""
    for part in parts:
        if not isinstance(part, dict):
            continue
        inline = part.get("inlineData") or part.get("inline_data")
        if isinstance(inline, dict) and inline.get("data"):
            return str(inline["data"]).strip()
    return ""


def extraer_bytes_imagen_respuesta(res_data: Dict[str, Any], modelo: str) -> bytes:
    """Extrae y decodifica base64 validando límite estricto <= 15 MB antes y después de decodificar."""
    b64_raw = _extraer_b64_de_respuesta(res_data, modelo)
    if not b64_raw:
        raise ErrorGeneracionImagenAPI(
            f"La API no devolvió ninguna imagen para '{modelo}'. {_MENSAJE_FALLBACK_MANUAL}",
            status_code=502,
            codigo="payload_sin_imagen",
        )
    b64_clean = "".join(b64_raw.split())
    if len(b64_clean) > _MAX_B64_CHARS:
        raise ErrorGeneracionImagenAPI(
            f"La imagen devuelta por '{modelo}' supera el límite de 15 MB. {_MENSAJE_FALLBACK_MANUAL}",
            status_code=413,
            codigo="payload_excede_15mb",
        )
    try:
        raw_bytes = base64.b64decode(b64_clean, validate=True)
    except (binascii.Error, ValueError) as err:
        raise ErrorGeneracionImagenAPI(
            f"Payload base64 inválido recibido desde '{modelo}'. {_MENSAJE_FALLBACK_MANUAL}",
            status_code=502,
            codigo="base64_invalido",
        ) from err
    if not raw_bytes or len(raw_bytes) > MAX_BYTES_ILUSTRACION:
        raise ErrorGeneracionImagenAPI(
            f"Tamaño de imagen inválido ({len(raw_bytes)} bytes, máximo 15 MB). {_MENSAJE_FALLBACK_MANUAL}",
            status_code=413 if len(raw_bytes) > MAX_BYTES_ILUSTRACION else 502,
            codigo="tamano_invalido",
        )
    return raw_bytes


async def _esperar_pacing_imagen(clave: str, pacing_dict: Dict[str, float], pacing_seg: float) -> None:
    if pacing_seg <= 0.0:
        return
    ultimo = pacing_dict.get(clave, 0.0)
    espera = pacing_seg - (time.time() - ultimo)
    if espera > 0:
        await asyncio.sleep(espera)
    pacing_dict[clave] = time.time()


async def generar_imagen_bytes_api(
    prompt: str,
    *,
    claves: Sequence[str],
    modelo: str = MODELO_IMAGEN_API_DEFECTO,
    aspect_ratio: str = ASPECT_RATIO_ILUSTRACION_DEFECTO,
    circuit_breaker: Optional[CircuitBreaker] = None,
    pacing_dict: Optional[Dict[str, float]] = None,
    timeout_seg: float = TIMEOUT_GENERACION_IMAGEN_SEG,
    pacing_seg: float = 1.0,
) -> Tuple[bytes, str]:
    """Genera bytes crudos de imagen bajo demanda usando cabecera x-goog-api-key y CircuitBreaker aislado."""
    cb = circuit_breaker if circuit_breaker is not None else circuit_breaker_imagenes
    pacing = pacing_dict if pacing_dict is not None else _pacing_imagenes

    if not cb.can_execute():
        raise ErrorGeneracionImagenAPI(
            f"El generador de imágenes está en pausa temporal por fallos recientes (Circuit Breaker abierto). {_MENSAJE_FALLBACK_MANUAL}",
            status_code=503,
            codigo="circuit_open",
            abortar_lote=True,
        )

    claves_limpias = [str(k).strip() for k in (claves or ()) if str(k).strip()]
    if not claves_limpias:
        raise ErrorGeneracionImagenAPI(
            f"No hay ninguna Gemini API Key configurada para generación de imágenes. {_MENSAJE_FALLBACK_MANUAL}",
            status_code=400,
            codigo="sin_claves",
            abortar_lote=True,
        )

    try:
        url, payload = construir_peticion_imagen(modelo, prompt, aspect_ratio)
    except ValueError as err:
        raise ErrorGeneracionImagenAPI(str(err), status_code=400, codigo="parametros_invalidos") from err

    modelo_valido = validar_modelo_imagen_api(modelo)
    timeout_efectivo = max(60.0, float(timeout_seg))
    timeout = construir_timeout_gemini(timeout_efectivo)
    num_claves = len(claves_limpias)
    ultimo_err: Optional[ErrorGeneracionImagenAPI] = None

    async with aiohttp.ClientSession(timeout=timeout) as session:
        for idx_k, clave in enumerate(claves_limpias):
            if num_claves > 1 and idx_k > 0:
                await _esperar_pacing_imagen(clave, pacing, pacing_seg)
            headers = {"x-goog-api-key": clave, "Content-Type": "application/json"}
            t_ini = time.perf_counter()
            try:
                async with session.post(url, json=payload, headers=headers) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        img_bytes = extraer_bytes_imagen_respuesta(data, modelo_valido)
                        cb.record_success()
                        return img_bytes, modelo_valido

                    err_status = resp.status
                    err_txt = sanitizar_cuerpo_http(await resp.text(), max_chars=200)
                    if err_status in (401, 403):
                        msg_auth = (
                            f"Credencial rechazada por la API de imágenes (HTTP {err_status}). "
                            f"Revisa tu clave/permisos o usa el modo manual. {_MENSAJE_FALLBACK_MANUAL}"
                        )
                        cb.record_failure(f"HTTP {err_status}: {err_txt}")
                        logger.warning("[ImgAPI-Auth %s] Fast-fail inmediato en clave %s/%s: %s", err_status, idx_k + 1, num_claves, err_txt)
                        raise ErrorGeneracionImagenAPI(
                            msg_auth, status_code=err_status, codigo="auth", abortar_lote=True
                        )

                    if err_status == 429:
                        logger.info("[ImgAPI-429] Cuota agotada en clave %s/%s para %s; rotando.", idx_k + 1, num_claves, modelo_valido)
                        ultimo_err = ErrorGeneracionImagenAPI(
                            f"Cuota o límite de peticiones (HTTP 429) alcanzado en todas las claves para '{modelo_valido}'. {_MENSAJE_FALLBACK_MANUAL}",
                            status_code=429,
                            codigo="cuota",
                            abortar_lote=True,
                        )
                        continue

                    msg_http = f"La API de imágenes ({modelo_valido}) respondió HTTP {err_status}: {err_txt}. {_MENSAJE_FALLBACK_MANUAL}"
                    cb.record_failure(f"HTTP {err_status}: {err_txt}")
                    logger.warning("[ImgAPI-%s] Error en %s: %s", err_status, modelo_valido, err_txt)
                    raise ErrorGeneracionImagenAPI(msg_http, status_code=err_status, codigo="http_error")

            except ErrorGeneracionImagenAPI as err_api:
                if err_api.codigo in ("payload_sin_imagen", "payload_excede_15mb", "base64_invalido", "tamano_invalido"):
                    cb.record_failure(err_api.mensaje_usuario)
                raise
            except asyncio.TimeoutError as err_to:
                seg = (time.perf_counter() - t_ini)
                det = formatear_excepcion_segura(err_to, seg * 1000.0)
                cb.record_failure(det)
                logger.warning("[ImgAPI-Timeout] %s tras %.1fs: %s", modelo_valido, seg, det)
                raise ErrorGeneracionImagenAPI(
                    f"Tiempo de espera agotado al generar ilustración con '{modelo_valido}'. {_MENSAJE_FALLBACK_MANUAL}",
                    status_code=504,
                    codigo="timeout",
                ) from err_to
            except aiohttp.ClientError as err_cli:
                det = formatear_excepcion_segura(err_cli, (time.perf_counter() - t_ini) * 1000.0)
                cb.record_failure(det)
                logger.warning("[ImgAPI-Red] Error de transporte con %s: %s", modelo_valido, det)
                raise ErrorGeneracionImagenAPI(
                    f"Error de red al conectar con la API de imágenes: {det}. {_MENSAJE_FALLBACK_MANUAL}",
                    status_code=502,
                    codigo="red",
                ) from err_cli

    if ultimo_err is not None:
        cb.record_failure(ultimo_err.mensaje_usuario)
        raise ultimo_err

    raise ErrorGeneracionImagenAPI(
        f"No se pudo completar la generación de imagen con '{modelo_valido}'. {_MENSAJE_FALLBACK_MANUAL}",
        status_code=502,
        codigo="error_desconocido",
    )


async def generar_y_guardar_ilustracion_api(
    novel_dir: Path,
    cap_stem: str,
    slot_id: str,
    prompt: str,
    *,
    claves: Sequence[str],
    modelo: str = MODELO_IMAGEN_API_DEFECTO,
    aspect_ratio: str = ASPECT_RATIO_ILUSTRACION_DEFECTO,
    circuit_breaker: Optional[CircuitBreaker] = None,
    timeout_seg: float = TIMEOUT_GENERACION_IMAGEN_SEG,
) -> Dict[str, Any]:
    """Solicita la imagen a la API bajo demanda y la convierte/persiste atómicamente vía guardar_ilustracion_webp()."""
    ratio_valido = validar_aspect_ratio_ilustracion(aspect_ratio)
    img_bytes, modelo_usado = await generar_imagen_bytes_api(
        prompt,
        claves=claves,
        modelo=modelo,
        aspect_ratio=ratio_valido,
        circuit_breaker=circuit_breaker,
        timeout_seg=timeout_seg,
    )
    res = await asyncio.to_thread(
        guardar_ilustracion_webp,
        novel_dir,
        cap_stem,
        slot_id,
        img_bytes,
    )
    return {
        **res,
        "modelo_usado": modelo_usado,
        "aspect_ratio": ratio_valido,
    }
