"""
NovelaViva Studio - Motor Asíncrono de Traducción Gratuita (Free HTTPX Tier)
=============================================================================
Provee traducción por contingencia sin costo cuando Gemini agota cuota:
1. Fallback primario: clients5 (Google Chrome extension endpoint)
2. Fallback secundario: MyMemory Translated API
3. Fallback terciario: adaptación morfosintáctica determinista offline
"""

import logging
import re
from typing import Callable, Dict, List, Optional
import unicodedata

import httpx

logger = logging.getLogger("NovelaViva.TraductorGratuito")


def dividir_en_sublotes(sub_texto: str, max_long: int) -> List[str]:
    """Divide un texto en fragmentos respetando oraciones y párrafos."""
    if len(sub_texto) <= max_long:
        return [sub_texto]
    lineas = re.split(r'(\n\s*\n|(?<=[.!?])\s+)', sub_texto)
    partes: List[str] = []
    actual: List[str] = []
    chars = 0
    for l in lineas:
        if chars + len(l) > max_long and actual:
            partes.append("".join(actual))
            actual = [l]
            chars = len(l)
        else:
            actual.append(l)
            chars += len(l)
    if actual:
        partes.append("".join(actual))
    return partes


def es_error_longitud(res_texto: str) -> bool:
    if not res_texto:
        return False
    norm = unicodedata.normalize('NFKD', res_texto).encode('ascii', 'ignore').decode('ascii').upper()
    return "EXCEDIDO EL LIMITE" in norm or "QUERY LENGTH LIMIT" in norm


async def async_traducir_lote_gratuito(
    texto: str,
    terminos_protegidos: Optional[List[str]] = None,
    blindar_fn: Optional[Callable[[str, List[str]], tuple]] = None,
    restaurar_fn: Optional[Callable[[str, Dict[str, str]], str]] = None
) -> str:
    """Traduce un fragmento sin costo mediante pipeline multicapa clients5/MyMemory/offline."""
    if not texto or not texto.strip():
        return ""

    if blindar_fn:
        texto_blindado, mapa_tokens = blindar_fn(texto, terminos_protegidos or [])
    else:
        texto_blindado, mapa_tokens = texto, {}

    def _restaurar(t: str) -> str:
        return restaurar_fn(t, mapa_tokens) if restaurar_fn else t

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36"
    }

    # 1. Fallback primario clients5 (sub-bloques <= 2500 caracteres)
    sublotes_g = dividir_en_sublotes(texto_blindado, 2500)
    resultados_g: List[str] = []
    g_exito = True

    try:
        async with httpx.AsyncClient(timeout=25.0, headers=headers) as client:
            for sub_g in sublotes_g:
                res = await client.post(
                    "https://clients5.google.com/translate_a/t",
                    params={"client": "dict-chrome-ex", "sl": "en", "tl": "es"},
                    data={"q": sub_g}
                )
                if res.status_code == 200:
                    data = res.json()
                    if isinstance(data, list) and data and isinstance(data[0], str):
                        trad_g = data[0].strip()
                        if trad_g and not es_error_longitud(trad_g):
                            resultados_g.append(trad_g)
                            continue
                g_exito = False
                break
    except Exception as err:
        logger.warning(f"Fallo en fallback HTTPX primario (Google Chrome ext): {err}")
        g_exito = False

    if g_exito and len(resultados_g) == len(sublotes_g):
        return _restaurar("\n\n".join(resultados_g))

    # 2. Fallback secundario MyMemory (micro-bloques <= 420 caracteres)
    sublotes_m = dividir_en_sublotes(texto_blindado, 420)
    resultados_m: List[str] = []
    m_exito = True

    try:
        async with httpx.AsyncClient(timeout=20.0, headers=headers) as client:
            for sub_m in sublotes_m:
                res2 = await client.get(
                    "https://api.mymemory.translated.net/get",
                    params={"q": sub_m, "langpair": "en|es"}
                )
                if res2.status_code == 200:
                    data2 = res2.json()
                    trad2 = data2.get("responseData", {}).get("translatedText")
                    if trad2 and trad2.strip() and not es_error_longitud(trad2):
                        resultados_m.append(trad2.strip())
                        continue
                m_exito = False
                break
    except Exception as err:
        logger.warning(f"Fallo en fallback HTTPX secundario (MyMemory): {err}")
        m_exito = False

    if m_exito and len(resultados_m) == len(sublotes_m):
        return _restaurar(" ".join(resultados_m))

    # 3. Fallback terciario offline por reglas morfológicas
    try:
        from core.motor_traduccion import MotorTraduccionLiteraria
        offline_trad = MotorTraduccionLiteraria._adaptar_literario_offline(texto_blindado)
        if offline_trad and offline_trad.strip() and not es_error_longitud(offline_trad):
            return _restaurar(offline_trad.strip())
    except Exception as err:
        logger.warning(f"Fallo en fallback terciario offline: {err}")

    return _restaurar(texto_blindado)

