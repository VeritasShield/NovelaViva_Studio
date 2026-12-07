"""
ia_terminos_y_cache.py - Blindaje de glosario y gestión determinista de caché SHA-256.
SRP: Aislamiento del blindaje de nombres propios y la serialización hash de traducción.
"""

import hashlib
import json
import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger("NovelaViva.TerminosCache")


class GestorTerminosYCache:
    """Gestiona el blindaje de términos con marcadores y la caché SHA-256 de traducciones."""

    @staticmethod
    def calcular_hash_capitulo(
        texto: str,
        nombre_capitulo: Optional[str] = None
    ) -> str:
        """
        Calcula un hash SHA-256 determinista y estable para el capítulo.
        Depende estrictamente del texto crudo normalizado (y opcionalmente del identificador de capítulo),
        garantizando que mutaciones dinámicas de glosarios (personajes/sitios) no alteren la clave de caché.
        """
        hasher = hashlib.sha256()
        if nombre_capitulo:
            hasher.update(nombre_capitulo.strip().lower().encode("utf-8"))
        texto_norm = re.sub(r'\s+', ' ', texto.strip())
        hasher.update(texto_norm.encode("utf-8"))
        return hasher.hexdigest()

    @classmethod
    def calcular_hash_traduccion(
        cls,
        texto: str,
        db_personajes: Optional[Dict[str, Any]] = None,
        db_sitios: Optional[Dict[str, Any]] = None,
        proveedor: str = "free_httpx"
    ) -> str:
        """
        Calcula el hash determinista del capítulo independiente de mutaciones léxicas dinámicas.
        Preserva compatibilidad con la firma existente.
        """
        return cls.calcular_hash_capitulo(texto)

    @staticmethod
    def dividir_en_lotes(texto: str, max_chars: int = 30000) -> List[str]:
        """
        Divide un texto extenso en lotes de párrafos coherentes sin cortar oraciones,
        optimizando el rendimiento y respetando los límites de contexto de la IA.
        """
        if not texto:
            return []

        parrafos = re.split(r'(\n\s*\n)', texto)
        lotes: List[str] = []
        lote_actual: List[str] = []
        chars_actuales = 0

        for parte in parrafos:
            if chars_actuales + len(parte) > max_chars and lote_actual:
                lotes.append("".join(lote_actual).strip())
                lote_actual = []
                chars_actuales = 0

            lote_actual.append(parte)
            chars_actuales += len(parte)

        if lote_actual:
            lotes.append("".join(lote_actual).strip())

        return [l for l in lotes if l.strip()]

    @staticmethod
    def extraer_terminos_protegidos(
        db_personajes: Dict[str, Any],
        db_sitios: Dict[str, Any]
    ) -> List[Tuple[str, str]]:
        """
        Extrae todos los nombres propios y alias de personajes y sitios para blindaje.
        Ordena por longitud descendente para evitar reemplazos de subcadenas parciales.
        """
        terminos: Set[str] = set()

        for pid, pdata in db_personajes.items():
            nombre = pdata.get("nombre_mostrar")
            if nombre and len(nombre.strip()) > 1:
                terminos.add(nombre.strip())
            for alias in pdata.get("alias", []):
                if alias and len(alias.strip()) > 1:
                    terminos.add(alias.strip())

        sitios = db_sitios.get("sitios", {})
        for sid, sdata in sitios.items():
            for clave in sdata.get("nombres_clave", []):
                if clave and len(clave.strip()) > 1:
                    terminos.add(clave.strip())

        lista_ordenada = sorted(list(terminos), key=len, reverse=True)
        return [(t, f"⟦ENT_{i}⟧") for i, t in enumerate(lista_ordenada)]

    @classmethod
    def blindar_terminos(
        cls,
        texto: str,
        terminos_o_db_p: Any,
        db_sitios: Optional[Dict[str, Any]] = None
    ) -> Tuple[str, Dict[str, str]]:
        """
        Reemplaza nombres propios capitalizados por tokens inmutables ⟦ENT_i⟧.
        Preserva sustantivos comunes en minúsculas y absorbe sufijos posesivos ('s o ’s).
        """
        if isinstance(terminos_o_db_p, list):
            candidatos = []
            for t in terminos_o_db_p:
                t_str = str(t).strip()
                if t_str and t_str[0].isupper():
                    candidatos.append(t_str)
            candidatos.sort(key=len, reverse=True)
            mapeo_tokens = [(t, f"⟦ENT_{i}⟧") for i, t in enumerate(candidatos)]
        else:
            db_p = terminos_o_db_p or {}
            db_s = db_sitios or {}
            mapeo_tokens = cls.extraer_terminos_protegidos(db_p, db_s)

        texto_blindado = texto
        token_a_termino: Dict[str, str] = {}

        for termino, token in mapeo_tokens:
            patron = rf'\b{re.escape(termino)}(?:\'s|’s)?\b'
            if re.search(patron, texto_blindado):
                texto_blindado = re.sub(patron, token, texto_blindado)
                token_a_termino[token] = termino

        return texto_blindado, token_a_termino

    @staticmethod
    def restaurar_terminos(texto_traducido: str, token_a_termino: Dict[str, str]) -> str:
        """
        Restaura los nombres originales y maneja variaciones corruptas introducidas
        por modelos de traducción (como espacios internos, corchetes ASCII [ENT_0],
        corchetes anidados [[⟦ENT_0⟧]] o sufijos posesivos absorbidos).
        """
        texto_restaurado = texto_traducido
        patron_token = re.compile(r'[\[⟦]+[\s\[⟦]*ENT_(\d+)[\s\]⟧]*[\]⟧]+(?:\'s|’s)?', re.IGNORECASE)

        def _reemplazar(match: re.Match) -> str:
            num = match.group(1)
            token_canonico = f"⟦ENT_{num}⟧"
            if token_canonico in token_a_termino:
                return token_a_termino[token_canonico]
            patron_exacto = re.compile(rf'^(?:⟦ENT_|__NV_TERM_){re.escape(num)}(?:⟧|__)$')
            for k, v in token_a_termino.items():
                if patron_exacto.fullmatch(k):
                    return v
            return match.group(0)

        texto_restaurado = patron_token.sub(_reemplazar, texto_restaurado)

        patron_corrupto = re.compile(r'__\s*NV\s*TERM\s*(\d+)\s*__(?:\'s|’s)?', re.IGNORECASE)

        def _reemplazar_corrupto(match: re.Match) -> str:
            num = match.group(1)
            token_normalizado = f"__NV_TERM_{num}__"
            return token_a_termino.get(token_normalizado, match.group(0))

        texto_restaurado = patron_corrupto.sub(_reemplazar_corrupto, texto_restaurado)

        for token, termino_original in token_a_termino.items():
            texto_restaurado = texto_restaurado.replace(token, termino_original)

        return texto_restaurado

    @staticmethod
    def extraer_micro_glosario(
        texto: str,
        db_personajes: Optional[Dict[str, Any]] = None,
        db_sitios: Optional[Dict[str, Any]] = None
    ) -> Dict[str, str]:
        """Extrae los términos relevantes para inyectar en prompts o glosarios."""
        glosario: Dict[str, str] = {}
        texto_lower = texto.lower() if texto and texto.strip() else None

        db_p = db_personajes or {}
        for pid, pdata in db_p.items():
            if not isinstance(pdata, dict):
                continue
            nombre = pdata.get("nombre_mostrar", pid)
            if texto_lower is None or (nombre and nombre.lower() in texto_lower):
                glosario[nombre] = nombre
            for alias in pdata.get("alias", []):
                if alias and (texto_lower is None or alias.lower() in texto_lower):
                    glosario[alias] = nombre

        db_s = db_sitios or {}
        sitios = db_s.get("sitios", {}) if isinstance(db_s, dict) else {}
        for sid, sdata in sitios.items():
            if not isinstance(sdata, dict):
                continue
            subt = sdata.get("subtitulo_escena")
            if subt and texto_lower is None:
                glosario[subt] = subt
            for clave in sdata.get("nombres_clave", []):
                if clave and (texto_lower is None or clave.lower() in texto_lower):
                    glosario[clave] = clave

        return glosario

    @staticmethod
    def curar_artefactos_estructura_cache(texto: str, texto_referencia: Optional[str] = None, audit: Optional[Any] = None) -> str:
        """
        Elimina encabezados '# Capítulo X' alucinados a mitad de capítulo y eslóganes
        finales alucinados con ⟦E:...⟧ o .fx-impacto que no existen en el texto original.
        """
        if not texto:
            return ""
        aud_on = bool(audit and getattr(audit, "habilitado", False))

        # 1. Preservar únicamente el primer encabezado de capítulo y eliminar duplicados intermedios
        primer_h1_visto = False
        duplicados_h1 = 0
        lineas_limpias: List[str] = []
        for lin in texto.splitlines():
            if re.match(r'^\s*#{1,6}\s+(?:Cap[íi]tulo|Chapter)\s+\d+\b', lin, re.IGNORECASE):
                if not primer_h1_visto:
                    primer_h1_visto = True
                    lineas_limpias.append(lin)
                else:
                    duplicados_h1 += 1
                    continue
            else:
                lineas_limpias.append(lin)

        texto_curado = "\n".join(lineas_limpias).strip()
        if aud_on and duplicados_h1:
            audit.registrar_decision_validador("cache_curador", "h1_duplicado", 0, "eliminado", "", "", f"{duplicados_h1} encabezado(s) repetido(s)")

        # 2. Eliminar eslóganes alucinados al final del capítulo o tras cierres de viñeta </figure>
        pre_eslogan = texto_curado
        texto_curado = re.sub(
            r'(?:</figure>\s*\n+\s*)(?:⟦E:(?:Revelacion|Sangre|Locura)⟧[^\n]*⟦/E⟧\.?|<div class=["\']fx-impacto[^\n]+</div>)\s*$',
            '</figure>',
            texto_curado,
            flags=re.IGNORECASE
        )
        texto_curado = re.sub(
            r'\n+\s*⟦E:(?:Revelacion|Sangre|Locura)⟧«?¡[^»\n]{3,60}!»?⟦/E⟧\.?\s*$',
            '',
            texto_curado,
            flags=re.IGNORECASE
        )
        if aud_on and texto_curado != pre_eslogan:
            audit.registrar_decision_validador("cache_curador", "eslogan_alucinado", 0, "eliminado", pre_eslogan[-80:], texto_curado[-80:], "Eslogan final eliminado")
        # 3. Purgar bloques <figure> crudos inyectados en caché y normalizar etiquetas inline corruptas
        pre_norm = texto_curado
        texto_curado = re.sub(r'<figure\b[\s\S]*?</figure>', '', texto_curado, flags=re.IGNORECASE)
        texto_curado = re.sub(r'<strong>([^<\n]+)</strong>', r'«\1»', texto_curado, flags=re.IGNORECASE)
        texto_curado = re.sub(r'⟦H:([a-zA-Z0-9_\s]+)\|\s*—', r'⟦H:\1⟧ —', texto_curado)
        texto_curado = re.sub(r'⟦H:[^⟧]+⟧(?![ \t]*(?:—|--|[«"“]))\s*', '', texto_curado)
        texto_curado = re.sub(
            r'«((?:pens[oó]|reflexion[oó]|medit[oó]|cavil[oó]|se\s+dijo)\s+[^»\n]+?)»',
            r'</em> \1 <em>',
            texto_curado,
            flags=re.IGNORECASE
        )
        texto_curado = re.sub(r'«\s*»', ' ', texto_curado)
        texto_curado = re.sub(
            r'«+([Ss][íi]|[Nn]o)\.?»+\.?»?\s*(\.\.\.|…)(?:</em>)?',
            r'</em>\n\n«\1.»\n\n«...»\n\n',
            texto_curado
        )
        if aud_on and texto_curado != pre_norm:
            audit.registrar_decision_validador("cache_curador", "normalizacion_cache_markup", 0, "modificado", "", "", "Normalización de tags/marcado residual")
        return texto_curado.strip()


