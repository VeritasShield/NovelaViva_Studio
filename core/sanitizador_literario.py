"""
NovelaViva Studio - Literary Sanitizer & Narrative Segmentation Engine (Facade)
=======================================================================
Universal preprocessing, scraper noise purging, morphological OCR split-word repair,
and structural quotation-to-em-dash conversion driven by linguistic patterns.

Decomposed into specialized sub-modules (each <= 350 LOC):
- core.sanitizador_ocr_scraper: OCR repair & scraper noise purge.
- core.sanitizador_titulos_incisos: Title decoupling & speech inciso formatting.
- core.sanitizador_comillas: Quotation-to-em-dash conversion & multi-paragraph handling.
- core.sanitizador_segmentacion: Narrative block segmentation & multiple dialogue unpacking.
"""

from typing import Dict, Set

from core.sanitizador_comillas import (
    convertir_comillas_a_rayas,
    procesar_comillas_multiparrafos,
)
from core.sanitizador_ocr_scraper import (
    VALID_SHORT_WORDS,
    limpiar_ruido_scraper,
    reparar_roturas_ocr_morfologicas,
)
from core.sanitizador_segmentacion import (
    desempaquetar_dialogos_multiples,
    segmentar_bloques_narrativos,
)
from core.sanitizador_titulos_incisos import (
    TITULOS_COMUNES,
    convertir_introduccion_a_inciso,
    restaurar_dialogo_indirecto_coordinado,
    separar_onomatopeya_o_dialogo_de_titulo,
)


class SanitizadorLiterario:
    """Motor especializado en preprocesamiento, limpieza de scrapers y segmentación narrativa."""

    VALID_SHORT_WORDS: Set[str] = VALID_SHORT_WORDS
    TITULOS_COMUNES: Dict[str, str] = TITULOS_COMUNES

    @classmethod
    def reparar_roturas_ocr_morfologicas(cls, texto: str) -> str:
        """Motor morfológico universal de reparación de roturas OCR (Engine B)."""
        return reparar_roturas_ocr_morfologicas(texto)

    @classmethod
    def limpiar_ruido_scraper(cls, texto: str) -> str:
        """Purga heurística y morfológica de firmas de scrapers y pies de página."""
        return limpiar_ruido_scraper(texto)

    @classmethod
    def separar_onomatopeya_o_dialogo_de_titulo(cls, texto: str) -> str:
        """Separa deterministamente onomatopeyas, diálogos o narración pegados al encabezado del capítulo."""
        return separar_onomatopeya_o_dialogo_de_titulo(texto)

    @classmethod
    def restaurar_dialogo_indirecto_coordinado(cls, texto: str) -> str:
        """Restaura cláusulas de diálogo indirecto coordinadas."""
        return restaurar_dialogo_indirecto_coordinado(texto)

    @classmethod
    def convertir_introduccion_a_inciso(cls, texto: str) -> str:
        """Convierte construcciones de introducción atributiva a incisos canónicos de diálogo en español."""
        return convertir_introduccion_a_inciso(texto)

    @classmethod
    def convertir_comillas_a_rayas(cls, texto: str) -> str:
        """Conversor universal de comillas inglesas a rayas de diálogo en español (Engine A)."""
        return convertir_comillas_a_rayas(texto)

    @classmethod
    def procesar_comillas_multiparrafos(cls, texto: str) -> str:
        """Procesa y convierte bloques de comillas dobles que abarcan múltiples párrafos continuos."""
        return procesar_comillas_multiparrafos(texto)

    @classmethod
    def desempaquetar_dialogos_multiples(cls, texto: str) -> str:
        """Desempaqueta párrafos que contienen múltiples turnos de diálogo o inscripciones efímeras colapsadas."""
        return desempaquetar_dialogos_multiples(texto)

    @classmethod
    def segmentar_bloques_narrativos(cls, texto: str) -> str:
        """Segmentador universal de bloques narrativos, preservando acotaciones compuestas."""
        return segmentar_bloques_narrativos(texto)


__all__ = [
    "SanitizadorLiterario",
    "VALID_SHORT_WORDS",
    "TITULOS_COMUNES",
    "reparar_roturas_ocr_morfologicas",
    "limpiar_ruido_scraper",
    "separar_onomatopeya_o_dialogo_de_titulo",
    "restaurar_dialogo_indirecto_coordinado",
    "convertir_introduccion_a_inciso",
    "convertir_comillas_a_rayas",
    "procesar_comillas_multiparrafos",
    "desempaquetar_dialogos_multiples",
    "segmentar_bloques_narrativos",
]
