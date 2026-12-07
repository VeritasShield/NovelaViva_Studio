"""
core/motor_traduccion.py - Motor de Traducción y Adaptación Narrativa (<= 350 LOC).
Detecta idioma y adapta capítulos en inglés a español literario de calidad editorial.
"""

import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set

from core.ia_circuit_breaker import GeminiTraduccionError
from core.sanitizador_literario import SanitizadorLiterario
from core.traduccion_composicional import (
    MAPA_SUSTANTIVO_INSTITUCION,
    MAPA_TIPO_INSTITUCION,
    PATRON_INSTITUCION_INV,
    PATRON_INSTITUCION_OF,
    PATRON_RELIQUIA_COMPUESTA_3W,
    PATRON_SPANGLISH_INSTITUCION_REP,
    adaptar_instituciones_y_reliquias,
    traducir_reliquias_compuestas,
)

logger = logging.getLogger("NovelaViva.MotorTraduccion")


class MotorTraduccionLiteraria:
    """Motor especializado en traducción literaria y adaptación de prosa extranjera."""

    PALABRAS_INGLES: Set[str] = {
        "the", "and", "was", "were", "with", "from", "that", "this", "they",
        "she", "her", "his", "him", "before", "after", "into", "bookstore",
        "hunter", "blood", "rain", "door", "young", "looked", "asked", "said"
    }

    PALABRAS_ESPANOL: Set[str] = {
        "el", "la", "los", "las", "un", "una", "de", "del", "en", "por",
        "con", "sin", "sobre", "tras", "que", "era", "estaba", "había",
        "dijo", "preguntó", "librería", "cazadora", "sangre", "lluvia", "puerta"
    }

    MAPA_TIPO_INSTITUCION = MAPA_TIPO_INSTITUCION
    MAPA_SUSTANTIVO_INSTITUCION = MAPA_SUSTANTIVO_INSTITUCION
    PATRON_INSTITUCION_OF = PATRON_INSTITUCION_OF
    PATRON_INSTITUCION_INV = PATRON_INSTITUCION_INV
    PATRON_SPANGLISH_INSTITUCION_REP = PATRON_SPANGLISH_INSTITUCION_REP
    PATRON_RELIQUIA_COMPUESTA_3W = PATRON_RELIQUIA_COMPUESTA_3W

    @classmethod
    def traducir_reliquias_compuestas(cls, texto: str) -> str:
        return traducir_reliquias_compuestas(texto)

    @classmethod
    def detectar_idioma(cls, texto: str) -> str:
        """Determina si un texto está en inglés ('en') o español ('es')."""
        if not texto:
            return "es"
        tokens = re.findall(r'[a-zA-ZáéíóúñÁÉÍÓÚÑ]+', texto.lower())
        if not tokens:
            return "es"
        cuenta_en = sum(1 for t in tokens if t in cls.PALABRAS_INGLES)
        cuenta_es = sum(1 for t in tokens if t in cls.PALABRAS_ESPANOL)
        if cuenta_en > cuenta_es and cuenta_en >= 3:
            return "en"
        return "es"

    @classmethod
    def traducir_capitulo(
        cls,
        texto: str,
        gestor_ia: Optional[Any] = None,
        db_personajes: Optional[Dict[str, Any]] = None,
        db_sitios: Optional[Dict[str, Any]] = None,
        slug: Optional[str] = None,
        biblioteca_path: Optional[Path] = None,
        forzar_re_traduccion: bool = False,
        nombre_capitulo: Optional[str] = None,
        audit: Optional[Any] = None,
    ) -> str:
        """Traduce y adapta el texto del capítulo a español literario de calidad editorial."""
        if not texto or not texto.strip():
            return ""

        idioma = cls.detectar_idioma(texto)
        if idioma == "es":
            if gestor_ia is not None:
                gestor_ia.ultimo_reporte_traduccion = {
                    "proveedor_usado": "nativo_espanol",
                    "es_fallback": False,
                    "calidad_ia": "100% Nativo (Español)",
                    "porcentaje_procesado": 100,
                    "lotes_totales": 1,
                    "lotes_completados": 1,
                    "advertencias": []
                }
            return texto

        if gestor_ia is not None:
            try:
                resultado_ai = gestor_ia.traducir_capitulo_literario(
                    texto,
                    db_personajes=db_personajes,
                    db_sitios=db_sitios,
                    slug=slug,
                    biblioteca_path=biblioteca_path,
                    forzar_re_traduccion=forzar_re_traduccion,
                    nombre_capitulo=nombre_capitulo,
                    audit=audit,
                )
                if resultado_ai and resultado_ai.strip():
                    res = resultado_ai.strip()
                    m_tit = re.match(r'^(#\s+(?:Cap[íi]tulo|Chapter)\s+\d+[^#\n]*)', texto.strip(), re.IGNORECASE)
                    if m_tit and not re.match(r'^(?:#\s*)?(?:Cap[íi]tulo|Chapter)\s+\d+', res, re.IGNORECASE):
                        encabezado = m_tit.group(1)
                        encabezado = re.sub(r'^#\s+Chapter\b', '# Capítulo', encabezado, flags=re.IGNORECASE)
                        m_sub = re.match(r'^#\s+Cap[íi]tulo\s+(\d+):\s*(.+)$', encabezado)
                        if m_sub:
                            num_c, sub_c = m_sub.group(1), m_sub.group(2).strip()
                            if cls.detectar_idioma(sub_c) == "en":
                                sub_trad = SanitizadorLiterario.TITULOS_COMUNES.get(sub_c.lower())
                                if not sub_trad and gestor_ia and hasattr(gestor_ia, "_traducir_lote_fallback"):
                                    try:
                                        sub_trad = gestor_ia._traducir_lote_fallback(sub_c).strip()
                                    except Exception as err:
                                        logger.warning(f"Fallo traduciendo subtítulo '{sub_c}': {err}")
                                if sub_trad:
                                    encabezado = f"# Capítulo {num_c}: {sub_trad}"
                        res = f"{encabezado}\n\n{res}"
                    return cls._adaptar_literario_offline(res)
            except GeminiTraduccionError:
                raise
            except Exception as err:
                if getattr(gestor_ia, "provider", "offline") == "gemini":
                    raise GeminiTraduccionError(f"Error inesperado en traducción con Gemini: {err}") from err
                logger.warning(f"Fallo en traducción con GestorIA ({err}). Activando ruta universal offline.")

        return cls._adaptar_literario_offline(texto)

    @classmethod
    def _adaptar_literario_offline(cls, texto: str) -> str:
        """Ruta universal de adaptación literaria offline."""
        texto_segmentado = SanitizadorLiterario.segmentar_bloques_narrativos(texto)
        lineas = texto_segmentado.splitlines()
        parrafos_finales: List[str] = []

        for linea in lineas:
            linea_limpia = linea.strip()
            if not linea_limpia:
                continue

            linea_limpia = adaptar_instituciones_y_reliquias(linea_limpia)

            if linea_limpia.startswith("#") or linea_limpia.startswith("<"):
                parrafos_finales.append(linea_limpia)
                continue

            if re.match(r'^(?:——|—|–|-{2,3}|\*{2,3})$', linea_limpia):
                parrafos_finales.append("——")
                continue

            if re.match(r'^[¡¿]?\s*(?:Grieta|Crack|Crujido)\s*[!¡?]?$', linea_limpia, re.IGNORECASE):
                parrafos_finales.append("¡CRACK!")
                continue

            if re.match(r'^[¡¿]?\s*(?:Shing|Ching)\s*[!¡?]?$', linea_limpia, re.IGNORECASE):
                parrafos_finales.append("¡SHING!")
                continue

            if re.match(r'^(?:.*?\bemiti[oó]\s+un\s+gurk\b.*|[—"“\'«]?\s*gurk(?:\.{1,3}|!|…)?\s*[—"”\'»]?)$', linea_limpia, re.IGNORECASE):
                parrafos_finales.append("Gurk...")
                continue

            parrafos_finales.append(linea_limpia)

        return "\n\n".join(parrafos_finales)
