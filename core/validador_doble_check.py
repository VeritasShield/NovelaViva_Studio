"""
validador_doble_check.py - Motor de Validación y Doble Verificación ($0 COP)
SRP: Garantiza la paridad estructural de diálogos, eliminación de rayas alucinadas,
traducción de residuos en inglés y normalización de turnos sin coste de API ($0 COP).
"""

from dataclasses import dataclass, field
from enum import Enum
import logging
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from core.auditoria_hooks import resumen_texto
from core.parser_modelos import es_linea_separador_escena
from core.validador_alineacion_bp import alinear_y_corregir_traduccion as _alinear_bp_impl
from core.validador_blueprint import (
    RE_CITAS_INGLES,
    SegmentoOrigen,
    extraer_blueprint_origen as _extraer_blueprint_origen_impl,
)

logger = logging.getLogger("NovelaViva.ValidadorDobleCheck")

_RE_DIV_OPEN = re.compile(r'<div\b[^>]*>', re.IGNORECASE)
_RE_DIV_CLOSE = re.compile(r'</div>', re.IGNORECASE)
_PREFIJOS_HTML_BLOQUE = (
    "<div", "</div", "<figure", "</figure", "<svg", "</svg",
    "<p", "</p", "<ul", "</ul", "<li", "</li", "<h",
)


class ModoValidacion(str, Enum):
    BILINGUE = "bilingue"       # Origen inglés -> traducción española
    MONOLINGUE = "monolingue"   # Origen nativo español


class ValidadorDobleCheck:
    """
    Capa de doble verificación post-traducción y pre-parseo HTML.
    Alinea el texto traducido con el plano estructural (blueprint) del texto de origen.
    """

    RE_CITAS_INGLES = RE_CITAS_INGLES
    RE_HONORIFICOS_INGLES = re.compile(
        r'\b(?:Teacher|Master|Elder|Steward|Professor|Senior|Junior|Brother|Sister|Young Master|Young Mistress|Uncle|Aunt)\s+([A-Z][a-z]+)\b'
    )
    REPOSITORIO_FRASES_RESIDUALES: Dict[str, str] = {
        "boss, what the hell are you doing?!": "Jefe, ¡¿qué demonios estás haciendo?!", "what the hell are you doing?!": "¡¿Qué demonios estás haciendo?!", "who are you?": "¿Quién eres?", "what do you mean?": "¿A qué te refieres?", "are you crazy?": "¿Estás loco?", "is that so?": "¿Es así?", "shut up!": "¡Cierra la boca!", "let's go.": "Vámonos.", "wait a moment.": "Espera un momento."
    }
    TRADUCCION_TITULOS_INGLES: Dict[str, str] = {}

    @classmethod
    def extraer_blueprint_origen(
        cls,
        texto_ingles: str,
        db_personajes: Dict[str, Any]
    ) -> List[SegmentoOrigen]:
        """Extrae el plano estructural de citas, sujetos y verbos del texto original en inglés."""
        return _extraer_blueprint_origen_impl(texto_ingles, db_personajes)

    @classmethod
    def alinear_y_corregir_traduccion(
        cls,
        texto_traducido: str,
        blueprint: List[SegmentoOrigen],
        db_personajes: Dict[str, Any],
        texto_crudo: str = "",
        audit: Optional[Any] = None,
    ) -> str:
        """Alinea el texto traducido con el blueprint delegando en la guardia estricta != 0."""
        return _alinear_bp_impl(
            texto_traducido=texto_traducido,
            blueprint=blueprint,
            db_personajes=db_personajes,
            texto_crudo=texto_crudo,
            re_honorificos=cls.RE_HONORIFICOS_INGLES,
            frases_residuales=cls.REPOSITORIO_FRASES_RESIDUALES,
            limpiar_em_fn=cls._limpiar_em_narrativo,
            audit=audit,
        )

    @staticmethod
    def _limpiar_em_narrativo(match: re.Match) -> str:
        bloque = match.group(1).strip()
        tiene_1ra = bool(re.search(r'\b(?:yo|mí|mi|mis|me|conmigo|estoy|soy|siento)\b', bloque, re.IGNORECASE))
        tiene_preg = "?" in bloque or "¿" in bloque
        es_pasado = bool(re.search(r'\b(?:no\s+lamentaba|no\s+había|al\s+principio|los\s+aldeanos|esperaba\s+que)\b', bloque, re.IGNORECASE))
        return bloque if (es_pasado and not tiene_1ra and not tiene_preg) else f"<em>{bloque}</em>"

    @classmethod
    def normalizar_monolingue_espanol(
        cls,
        texto_espanol: str,
        db_personajes: Dict[str, Any],
        audit: Optional[Any] = None,
        *,
        texto_adaptado_preservado: bool = False,
    ) -> str:
        """Modo Monolingüe: estandariza rayas dialogales protegiendo bloques/divisores y registra métricas."""
        if not texto_espanol:
            return ""
        aud_on = bool(audit and getattr(audit, "habilitado", False))
        ini_ms = audit.elapsed_ms() if aud_on else 0.0
        lineas_procesadas: List[str] = []
        rayas_norm = 0
        div_depth = 0
        for l in texto_espanol.splitlines():
            l_strip = l.strip()
            if not l_strip:
                continue
            opens = len(_RE_DIV_OPEN.findall(l_strip))
            closes = len(_RE_DIV_CLOSE.findall(l_strip))
            es_protegida = (
                div_depth > 0
                or opens > 0
                or closes > 0
                or l_strip.lower().startswith(_PREFIJOS_HTML_BLOQUE)
                or l_strip.startswith("⟦")
                or es_linea_separador_escena(l_strip)
            )
            if not es_protegida and l_strip.startswith(("--", "- ", "-")):
                cuerpo = l_strip.lstrip("- ")
                if cuerpo:
                    l_strip = "—" + cuerpo
                    rayas_norm += 1
            lineas_procesadas.append(l_strip)
            div_depth = max(0, div_depth + opens - closes)
        unido = "\n\n".join(lineas_procesadas)
        res = re.sub(r'<em>([\s\S]*?)</em>', cls._limpiar_em_narrativo, unido)
        if aud_on:
            dur_ms = max(0.0, audit.elapsed_ms() - ini_ms)
            if rayas_norm:
                audit.registrar_decision_validador(
                    "validador_doble_check", "normalizar_rayas_es", 0, "modificado", "", "", f"{rayas_norm} rayas normalizadas"
                )
            audit.registrar_etapa(
                "validador_doble_check",
                ini_ms,
                dur_ms,
                entrada_resumen=resumen_texto(texto_espanol),
                salida_resumen=resumen_texto(res),
                delta_stats={
                    "modo": ModoValidacion.MONOLINGUE.value,
                    "rayas_normalizadas": rayas_norm,
                    "texto_adaptado_preservado": bool(texto_adaptado_preservado),
                },
            )
        return res

    @classmethod
    def validar_capitulo(
        cls,
        texto_crudo: str,
        texto_traducido: Optional[str],
        es_ingles: bool,
        db_personajes: Dict[str, Any],
        audit: Optional[Any] = None,
    ) -> str:
        """
        Punto de entrada universal del validador.
        Enruta según idioma: BILINGUE (inglés a español) o MONOLINGUE (preservando texto adaptado si existe).
        """
        aud_on = bool(audit and getattr(audit, "habilitado", False))
        tiene_trad = isinstance(texto_traducido, str) and bool(texto_traducido.strip())
        texto_a_validar = texto_traducido if tiene_trad else texto_crudo
        if not es_ingles:
            logger.info("[ValidadorDobleCheck] Modo MONOLINGUE activo (fuente en español). Bypass de alineación bilingüe.")
            return cls.normalizar_monolingue_espanol(
                texto_a_validar,
                db_personajes,
                audit=audit,
                texto_adaptado_preservado=tiene_trad,
            )

        logger.info("[ValidadorDobleCheck] Modo BILINGUE activo ($0 COP). Extrayendo blueprint y alineando traducción...")
        m_c_raw = re.search(r'(?:#{1,6}\s*)?(?:Cap[íi]tulo|Chapter)\s*(\d+)\b', str(texto_crudo)[:300], re.IGNORECASE)
        m_c_tra = re.search(r'(?:#{1,6}\s*)?(?:Cap[íi]tulo|Chapter)\s*(\d+)\b', str(texto_a_validar)[:300], re.IGNORECASE)
        if m_c_raw and m_c_tra and m_c_raw.group(1) != m_c_tra.group(1):
            logger.warning(f"[ValidadorDobleCheck] Discrepancia de capítulo ({m_c_raw.group(1)} vs {m_c_tra.group(1)}). Bypass de alineación de hablantes.")
            if aud_on:
                audit.registrar_decision_validador("validador_doble_check", "bypass_discrepancia_capitulo", 0, "bypass", m_c_raw.group(1), m_c_tra.group(1), "Discrepancia numérica de capítulo")
            return cls.normalizar_monolingue_espanol(
                texto_a_validar,
                db_personajes,
                audit=audit,
                texto_adaptado_preservado=tiene_trad,
            )
        blueprint = cls.extraer_blueprint_origen(texto_crudo, db_personajes)
        return cls.alinear_y_corregir_traduccion(texto_a_validar, blueprint, db_personajes, texto_crudo=texto_crudo, audit=audit)

    @classmethod
    def traducir_titulo_si_ingles(cls, titulo: str) -> str:
        """Traduce títulos en inglés residuales de forma composicional universal ($0 COP)."""
        if not titulo:
            return ""
        t_clean = titulo.strip()
        m_wrap = re.match(r'^((?:<h1>)?\s*(?:Cap[íi]tulo\s+\d+:\s*))(.+?)((?:</h1>)?)$', t_clean, re.IGNORECASE)
        prefijo, sub_tit, sufijo = (m_wrap.group(1), m_wrap.group(2).strip(), m_wrap.group(3)) if m_wrap else ("", t_clean, "")
        sub_low = sub_tit.lower()
        if sub_low in cls.TRADUCCION_TITULOS_INGLES:
            return f"{prefijo}{cls.TRADUCCION_TITULOS_INGLES[sub_low]}{sufijo}"

        vocab = {
            "the": "el", "a": "un", "an": "un", "of": "de", "in": "en", "on": "sobre", "and": "y",
            "is": "es", "are": "son", "was": "era", "never": "nunca", "love": "amor", "war": "guerra",
            "peace": "paz", "truth": "verdad", "blood": "sangre", "beast": "bestia", "night": "noche",
            "shadow": "sombra", "light": "luz", "battlefield": "campo de batalla", "storm": "tormenta",
            "tower": "torre", "crown": "corona", "sword": "espada", "words": "palabras", "teach": "enseñan",
            "heal": "curan", "turn": "retroceden", "hunters": "cazadores", "death": "muerte",
        }
        tokens = sub_tit.split()
        hits_en = sum(1 for tok in tokens if tok.lower().strip(".,!?") in vocab)
        if tokens and hits_en >= max(2, (len(tokens) + 1) // 2):
            trad_tokens = [vocab.get(tok.lower(), tok.lower()) for tok in tokens]
            if len(trad_tokens) >= 3 and trad_tokens[1] in ("es", "son", "era") and trad_tokens[0] not in ("el", "la", "un", "una"):
                art = "la" if trad_tokens[0].endswith(("a", "ad", "tud", "ión", "ion")) else "el"
                trad_tokens.insert(0, art)
            frase = " ".join(trad_tokens)
            frase = frase[0].upper() + frase[1:]
            return f"{prefijo}{frase}{sufijo}"
        return titulo

    @classmethod
    def limpiar_elementos_finales(
        cls,
        elementos: List[Any],
        notas_editor: List[Any],
        vinetas: List[Any],
        permitir_genericas: bool = False,
        db_personajes: Optional[Dict[str, Any]] = None,
        parser_ref: Optional[Any] = None,
        audit: Optional[Any] = None,
    ) -> Tuple[List[Any], List[Any], List[Any]]:
        """
        Filtro de compuerta final ($0 COP) antes de compilar el HTML.
        Aplica las 4 auditorías de autocorrección DOM, elimina notas de editor genéricas,
        filtra viñetas decorativas no autorizadas y traduce títulos h1 en inglés.
        """
        from core.validador_auditorias_dom import AuditoriasDOM
        elementos_curados = AuditoriasDOM.ejecutar_auditorias(elementos, db_personajes=db_personajes, parser_ref=parser_ref, audit=audit)
        notas_filtradas = [
            n for n in notas_editor
            if "trascienden la comprensión humana" not in str(
                getattr(n, "texto", None) if getattr(n, "texto", None) is not None else getattr(n, "contenido", "") or n
            )
        ]
        vinetas_filtradas = list(vinetas)
        for elem in elementos_curados:
            if getattr(elem, "tipo", "") == "h1":
                elem.contenido_html = cls.traducir_titulo_si_ingles(elem.contenido_html)
                if getattr(elem, "metadata", None) and "titulo" in elem.metadata:
                    elem.metadata["titulo"] = cls.traducir_titulo_si_ingles(elem.metadata["titulo"])
            elif "editor-note" in (getattr(elem, "contenido_html", "") or ""):
                if "trascienden la comprensión humana" in elem.contenido_html:
                    elem.contenido_html = ""
        return [
            e for e in elementos_curados
            if e.contenido_html != "" or getattr(e, "tipo", "") == "ilustracion_slot"
        ], notas_filtradas, vinetas_filtradas

