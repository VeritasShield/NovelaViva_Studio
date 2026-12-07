"""
core/repositorio_cache_curacion.py - Auto-curación determinista en memoria para caché de traducción.
Responsabilidad única: reparar artefactos estructurales y párrafos residuales sin mutar estado global.
"""

import json
import logging
from pathlib import Path
import re
from typing import Callable, Optional, Tuple
import httpx

from core.ia_terminos_y_cache import GestorTerminosYCache
from core.motor_traduccion import MotorTraduccionLiteraria
from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
from core.repositorio_io import leer_json_con_lock
from core.sanitizador_literario import SanitizadorLiterario
from core.traduccion_composicional import (
    PATRON_SPANGLISH_INSTITUCION_REP,
    _reparar_spanglish_institucion_match,
)

logger = logging.getLogger("NovelaViva.CacheCuracion")

PATRON_INSTITUCION_INGLES_SIN_TRADUCIR = re.compile(
    r'\b(?:(?:la|el|the)\s+(?:[A-Z][a-z]+\s+){1,3}(?:Union|Sect|Church|Order|Guild|Cult|Temple|Shrine)\b'
    r'|(?:Church|Order|Cult|Temple|Sect)\s+of\s+(?:the\s+)?[A-Z][a-z]+)\b'
)
PATRON_SPANGLISH_INSTITUCION_INVERTIDA = PATRON_SPANGLISH_INSTITUCION_REP
PATRON_CRIATURA_GENERICA_CAPITALIZADA = re.compile(
    r'\b(una|un|la|el|esta|este|esa|ese|las|los|estas|estos|miles\s+de)\s+'
    r'(G[áa]rgolas?|Estatuas?|Estatuillas?|Marionetas?|T[íi]teres?)\b'
)
PATRON_PARRAFO_INGLES_SIN_TRADUCIR = re.compile(
    r'\b(?:the|and|that|with|from|this|her|his|she|he|they|them|was|were|had|have|having|'
    r'didn[\'’]t|couldn[\'’]t|wouldn[\'’]t|shouldn[\'’]t|glanced|nodded|gestured|looked|'
    r'walked|smiled|replied|asked|thought|observed|noticed|whispered|frowned|turned|'
    r'himself|herself|someone|something|because|before|after|while|without)\b',
    re.IGNORECASE
)


def traducir_parrafo_ingles_sync(texto: str) -> str:
    """Traduce de forma sincrónica un párrafo individual en inglés al español literario ($0 COP)."""
    if not texto or not texto.strip():
        return ""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/122.0.0.0 Safari/537.36"}
    try:
        with httpx.Client(timeout=15.0, headers=headers) as client:
            res = client.post(
                "https://clients5.google.com/translate_a/t",
                params={"client": "dict-chrome-ex", "sl": "en", "tl": "es"},
                data={"q": texto.strip()}
            )
            if res.status_code == 200:
                data = res.json()
                if isinstance(data, list) and data and isinstance(data[0], str):
                    return SanitizadorLiterario.convertir_comillas_a_rayas(data[0].strip())
    except Exception as err:
        logger.warning(f"Error en traducir_parrafo_ingles_sync: {err}")
    return texto


def aplicar_curacion_memoria(
    texto: str,
    es_slot_gemini: bool,
    cache_dir: Path,
    hash_key: str,
    traducir_parrafo_fn: Optional[Callable[[str], str]] = None,
) -> Tuple[str, int]:
    """Aplica curación determinista en memoria ($0 COP) y retorna `(texto_curado, conteo_curados)`."""
    if re.search(r'<div class=[\'"]special-box[\'"]>[\s\S]*?<(?:ul|li)\b', texto, re.IGNORECASE):
        def _curar_lista(m: re.Match) -> str:
            items = re.findall(r'<li\b[^>]*>([\s\S]*?)</li>', m.group(0), re.IGNORECASE)
            return f'<div class="special-box">\n' + "\n".join(f"<p>{it.strip()}</p>" for it in items if it.strip()) + '\n</div>' if items else m.group(0)
        texto = re.sub(r'<div class=[\'"]special-box[\'"]>[\s\S]*?</div>', _curar_lista, texto, flags=re.IGNORECASE)

    if PATRON_SPANGLISH_INSTITUCION_INVERTIDA.search(texto):
        texto = PATRON_SPANGLISH_INSTITUCION_INVERTIDA.sub(_reparar_spanglish_institucion_match, texto)
    if PATRON_INSTITUCION_INGLES_SIN_TRADUCIR.search(texto):
        texto = MotorTraduccionLiteraria._adaptar_literario_offline(texto)
    if PATRON_CRIATURA_GENERICA_CAPITALIZADA.search(texto):
        texto = PATRON_CRIATURA_GENERICA_CAPITALIZADA.sub(lambda m: f"{m.group(1)} {m.group(2).lower()}", texto)

    if es_slot_gemini:
        texto = MotorTraduccionLiteraria.traducir_reliquias_compuestas(texto)
        if not re.match(r'^#{1,6}\s+(?:Cap[íi]tulo|Chapter)\s+\d+', texto.strip(), re.IGNORECASE):
            fb = cache_dir / f"{hash_key}_fallback.json"
            if fb.exists():
                try:
                    fb_data = leer_json_con_lock(fb, fb.with_suffix(".json.lock"), timeout=3.0)
                    t_fb = fb_data.get("texto_traducido", "") if isinstance(fb_data, dict) else ""
                    m_tit = re.match(r'^(#\s+Cap[íi]tulo\s+\d+:[^\n]+)', t_fb.strip(), re.IGNORECASE)
                    if m_tit:
                        texto = f"{m_tit.group(1)}\n\n{texto.strip()}"
                except Exception as err:
                    logger.warning(f"No se pudo leer título de respaldo en {fb.name}: {err}")
        texto = SanitizadorLiterario.separar_onomatopeya_o_dialogo_de_titulo(texto)
        texto = SanitizadorLiterario.restaurar_dialogo_indirecto_coordinado(texto)
        texto = re.sub(
            r'\b([A-ZÁÉÍÓÚ][a-zñáéíóú]+)\s+(resopl[oó]|buf[oó]|gruñ[oó]|sonri[oó]|ri[oó])\.\s*<em>\s*(¿[^<]+\?)\s*</em>\s*([^<\n]+?\.)\s*<em>\s*(¿[^<]+\?)\s*</em>',
            r'—\3 —\2 \1. \4\n\n—\5', texto
        )
        texto = re.sub(r'\bcon\s+su\s+propio\s+Maestro\s+de\s+([A-ZÁÉÍÓÚ][a-zñáéíóú]+)\b', r'con el propio maestro de \1', texto)

    texto = MotorTraduccionLiteraria.traducir_reliquias_compuestas(texto)
    texto = SanitizadorLiterario.separar_onomatopeya_o_dialogo_de_titulo(texto)
    texto = SanitizadorLiterario.restaurar_dialogo_indirecto_coordinado(texto)
    texto = re.sub(r'\bEncuentro\s+en\s+([A-ZÁÉÍÓÚ][a-zA-Záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-zA-Záéíóúñ]+)*)\b', r'\1', texto)

    traductor = traducir_parrafo_fn or traducir_parrafo_ingles_sync
    parrafos_curados, hubo_curacion, conteo_curados = [], False, 0
    for p in re.split(r'\r?\n\r?\n', texto):
        p_strip = p.strip()
        if len(PATRON_PARRAFO_INGLES_SIN_TRADUCIR.findall(p_strip)) >= 3:
            parrafos_curados.append(traductor(p_strip))
            hubo_curacion, conteo_curados = True, conteo_curados + 1
        else:
            parrafos_curados.append(p)
    if hubo_curacion:
        texto = "\n\n".join(parrafos_curados)
    texto_final = sanitizar_rayas_espurias_y_asteriscos(GestorTerminosYCache.curar_artefactos_estructura_cache(texto))
    return texto_final, conteo_curados
