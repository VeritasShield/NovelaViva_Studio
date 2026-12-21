"""
core/ia_generador_imagenes.py - Cliente REST bajo demanda para generación de ilustraciones (< 295 LOC).
Soporta modelos nativos Gemini (:generateContent) e Imagen (:predict) usando cabecera x-goog-api-key,
CircuitBreakers aislados por modelo y persistencia SSOT vía guardar_ilustracion_webp().
"""

import asyncio
import logging
from pathlib import Path
import time
from typing import Any, Dict, Optional, Sequence, Tuple

import aiohttp

from core.ia_circuit_breaker import CircuitBreaker
from core.ia_gemini_diagnostico import (
    construir_timeout_gemini,
    formatear_excepcion_segura,
    sanitizar_cuerpo_http,
)
from core.ia_imagenes_diagnostico import (
    ErrorGeneracionImagenAPI,
    MENSAJE_FALLBACK_MANUAL as _MENSAJE_FALLBACK_MANUAL,
    circuit_breaker_imagenes,
    clasificar_http_429_imagen,
    extraer_bytes_imagen_respuesta,
    obtener_cb_modelo_imagen,
    resetear_circuit_breakers_imagenes,
)
from core.ilustraciones_editorial import guardar_ilustracion_webp

logger = logging.getLogger("NovelaViva.GeneradorImagenes")

MODELO_IMAGEN_API_DEFECTO: str = "gemini-2.5-flash-image"
MODELOS_IMAGEN_GEMINI: Tuple[str, ...] = (
    "gemini-2.5-flash-image",
    "gemini-3.1-flash-image-preview",
    "imagen-4.0-generate-001",
    "imagen-4.0-fast-generate-001",
)
CATALOGO_MODELOS_IMAGEN: Tuple[Dict[str, str], ...] = (
    {"id": "gemini-2.5-flash-image", "label": "Gemini 2.5 Flash Image (Nano Banana)"},
    {"id": "gemini-3.1-flash-image-preview", "label": "Gemini 3.1 Flash Image Preview (Nano Banana 2)"},
    {"id": "imagen-4.0-generate-001", "label": "Imagen 4.0 Generate"},
    {"id": "imagen-4.0-fast-generate-001", "label": "Imagen 4.0 Fast Generate"},
)
ASPECT_RATIO_ILUSTRACION_DEFECTO: str = "3:4"
ASPECT_RATIOS_ILUSTRACION: Tuple[str, ...] = ("3:4", "4:3", "1:1", "9:16", "16:9")
TIMEOUT_GENERACION_IMAGEN_SEG: float = 90.0

_pacing_imagenes: Dict[str, float] = {}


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
        return (
            f"https://generativelanguage.googleapis.com/v1beta/models/{mod}:predict",
            {"instances": [{"prompt": prompt_limpio}], "parameters": {"sampleCount": 1, "aspectRatio": ratio}},
        )

    return (
        f"https://generativelanguage.googleapis.com/v1beta/models/{mod}:generateContent",
        {
            "contents": [{"parts": [{"text": prompt_limpio}]}],
            "generationConfig": {
                "responseModalities": ["TEXT", "IMAGE"],
                "imageConfig": {"aspectRatio": ratio},
            },
        },
    )


async def _esperar_pacing_imagen(clave: str, pacing_dict: Dict[str, float], pacing_seg: float) -> None:
    if pacing_seg <= 0.0:
        return
    espera = pacing_seg - (time.time() - pacing_dict.get(clave, 0.0))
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
    """Genera bytes crudos de imagen bajo demanda usando cabecera x-goog-api-key y CB aislado por modelo."""
    try:
        url, payload = construir_peticion_imagen(modelo, prompt, aspect_ratio)
    except ValueError as err:
        raise ErrorGeneracionImagenAPI(str(err), status_code=400, codigo="parametros_invalidos") from err

    modelo_valido = validar_modelo_imagen_api(modelo)
    cb = circuit_breaker if circuit_breaker is not None else obtener_cb_modelo_imagen(modelo_valido)
    pacing = pacing_dict if pacing_dict is not None else _pacing_imagenes

    if not cb.can_execute():
        raise ErrorGeneracionImagenAPI(
            f"El modelo '{modelo_valido}' está en pausa temporal por fallos recientes (Circuit Breaker abierto). {_MENSAJE_FALLBACK_MANUAL}",
            status_code=503, codigo="circuit_open", abortar_lote=True,
        )

    claves_limpias = [str(k).strip() for k in (claves or ()) if str(k).strip()]
    if not claves_limpias:
        raise ErrorGeneracionImagenAPI(
            f"No hay ninguna Gemini API Key configurada para generación de imágenes. {_MENSAJE_FALLBACK_MANUAL}",
            status_code=400, codigo="sin_claves", abortar_lote=True,
        )

    timeout = construir_timeout_gemini(max(60.0, float(timeout_seg)))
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
                    err_txt = sanitizar_cuerpo_http(await resp.text(), max_chars=240)
                    if err_status in (401, 403):
                        cb.record_failure(f"HTTP {err_status}: {err_txt}")
                        logger.warning("[ImgAPI-Auth %s] Fast-fail en clave %s/%s: %s", err_status, idx_k + 1, num_claves, err_txt)
                        raise ErrorGeneracionImagenAPI(
                            f"Credencial rechazada por la API de imágenes (HTTP {err_status}). Revisa tu clave/permisos o usa el modo manual. {_MENSAJE_FALLBACK_MANUAL}",
                            status_code=err_status, codigo="auth", abortar_lote=True,
                        )
                    if err_status == 429:
                        clas = clasificar_http_429_imagen(err_txt, modelo_valido, num_claves)
                        if clas["es_bloqueo_billing"]:
                            logger.warning("[ImgAPI-429-Billing] %s clave %s/%s: %s", modelo_valido, idx_k + 1, num_claves, clas["detalle_sanitizado"])
                            raise ErrorGeneracionImagenAPI(clas["mensaje"], status_code=429, codigo=clas["codigo"], abortar_lote=True)
                        suf_log = "; rotando." if (num_claves > 1 and (idx_k + 1) < num_claves) else "."
                        logger.info("[ImgAPI-429] Cuota en clave %s/%s para %s (%s)%s", idx_k + 1, num_claves, modelo_valido, clas["detalle_sanitizado"], suf_log)
                        ultimo_err = ErrorGeneracionImagenAPI(clas["mensaje"], status_code=429, codigo=clas["codigo"], abortar_lote=True)
                        continue

                    cb.record_failure(f"HTTP {err_status}: {err_txt}")
                    logger.warning("[ImgAPI-%s] Error en %s: %s", err_status, modelo_valido, err_txt)
                    raise ErrorGeneracionImagenAPI(
                        f"La API de imágenes ({modelo_valido}) respondió HTTP {err_status}: {err_txt}. {_MENSAJE_FALLBACK_MANUAL}",
                        status_code=err_status, codigo="http_error",
                    )
            except ErrorGeneracionImagenAPI as err_api:
                if err_api.codigo in ("payload_sin_imagen", "payload_excede_15mb", "base64_invalido", "tamano_invalido"):
                    cb.record_failure(err_api.mensaje_usuario)
                raise
            except asyncio.TimeoutError as err_to:
                seg = time.perf_counter() - t_ini
                det = formatear_excepcion_segura(err_to, seg * 1000.0)
                cb.record_failure(det)
                logger.warning("[ImgAPI-Timeout] %s tras %.1fs: %s", modelo_valido, seg, det)
                raise ErrorGeneracionImagenAPI(
                    f"Tiempo de espera agotado al generar ilustración con '{modelo_valido}'. {_MENSAJE_FALLBACK_MANUAL}",
                    status_code=504, codigo="timeout",
                ) from err_to
            except aiohttp.ClientError as err_cli:
                det = formatear_excepcion_segura(err_cli, (time.perf_counter() - t_ini) * 1000.0)
                cb.record_failure(det)
                logger.warning("[ImgAPI-Red] Error de transporte con %s: %s", modelo_valido, det)
                raise ErrorGeneracionImagenAPI(
                    f"Error de red al conectar con la API de imágenes: {det}. {_MENSAJE_FALLBACK_MANUAL}",
                    status_code=502, codigo="red",
                ) from err_cli

    if ultimo_err is not None:
        cb.record_failure(ultimo_err.mensaje_usuario)
        raise ultimo_err
    raise ErrorGeneracionImagenAPI(
        f"No se pudo completar la generación de imagen con '{modelo_valido}'. {_MENSAJE_FALLBACK_MANUAL}",
        status_code=502, codigo="error_desconocido",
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
    from core.novela_ciclo_vida import registrar_operacion_activa

    ratio_valido = validar_aspect_ratio_ilustracion(aspect_ratio)
    with registrar_operacion_activa(novel_dir.name):
        img_bytes, modelo_usado = await generar_imagen_bytes_api(
            prompt, claves=claves, modelo=modelo, aspect_ratio=ratio_valido,
            circuit_breaker=circuit_breaker, timeout_seg=timeout_seg,
        )
        res = await asyncio.to_thread(guardar_ilustracion_webp, novel_dir, cap_stem, slot_id, img_bytes)
    return {**res, "modelo_usado": modelo_usado, "aspect_ratio": ratio_valido}
