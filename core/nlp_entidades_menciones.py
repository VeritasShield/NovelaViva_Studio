"""
core/nlp_entidades_menciones.py - Submódulo NLP de discriminación sintáctica y entidades (<= 350 LOC).
Responsabilidad: Levenshtein, resolución difusa universal y búsqueda de menciones sujeto vs objeto.
"""

import difflib
import logging
import re
from typing import Any, Dict, List, Optional, Pattern, Set, Tuple

from core.ia_identidad_difusa import resolver_identidad_difusa_universal as _resolver_identidad_difusa_ssot
from core.nlp_lexico_dialogo import PATRON_VERBO_TRANSITIVO_SOMATICO

logger = logging.getLogger("NovelaViva.NLPEntidadesMenciones")


def distancia_edicion_levenshtein(s1: str, s2: str) -> int:
    """Calcula la distancia de edición pura de Levenshtein entre dos cadenas de caracteres."""
    if s1 == s2:
        return 0
    len1, len2 = len(s1), len(s2)
    if len1 == 0:
        return len2
    if len2 == 0:
        return len1
    v0 = list(range(len2 + 1))
    v1 = [0] * (len2 + 1)
    for i in range(len1):
        v1[0] = i + 1
        for j in range(len2):
            cost = 0 if s1[i] == s2[j] else 1
            v1[j + 1] = min(v1[j] + 1, v0[j + 1] + 1, v0[j] + cost)
        v0 = list(v1)
    return v0[len2]


def resolver_identidad_difusa_universal(
    nombre_candidato: str,
    db_entidades: Dict[str, Any]
) -> Optional[str]:
    """Delega en el SSOT core.ia_identidad_difusa exigiendo longitud mínima >= 5 en tokens únicos."""
    return _resolver_identidad_difusa_ssot(nombre_candidato, db_entidades, min_longitud_uni=5)


def es_objeto_preposicional(
    texto: str,
    inicio: int,
    fin: Optional[int],
    re_somatico_preposicional: Pattern,
    preposiciones_objeto: Set[str]
) -> bool:
    """
    Determina si el antropónimo está precedido por una preposición de objeto o giros de nominación/referencia.
    Si es un objeto (oyente/receptor o mención referencial), NUNCA debe seleccionarse como sujeto agente.
    """
    if fin is not None and fin < len(texto):
        sufijo = texto[fin:].lstrip()
        if re.match(r'^(?:\.\.\.|\?|¿|:)', sufijo):
            return True

    prefijo = texto[:inicio].rstrip().lower()
    m_som = re_somatico_preposicional.search(prefijo)
    if m_som:
        antes_som = prefijo[:m_som.start()].rstrip()
        if PATRON_VERBO_TRANSITIVO_SOMATICO.search(antes_som):
            return True
        return False

    if re.search(
        r'\b(?:'
        r'(?:sospechaba|sospech[oó]|pensaba|pens[oó]|cre[ií]a|sab[ií]a|imaginaba|supon[ií]a|dec[ií]a|ve[ií]a|not[oó]|sent[ií]a|parec[ií]a|esperaba|tem[ií]a)\s+que'
        r'|proveniente\s+de|acerca\s+de|en\s+cuanto\s+a|respecto\s+a'
        r'|el\s+nombre\s+de|se\s+llama|llamada|llamado|tambi[eé]n|por\s+el\s+nombre\s+de'
        r')(?:\s+(?:el|la|los|las|un|una))?$',
        prefijo,
        re.IGNORECASE
    ):
        return True

    palabras = re.split(r'[\s,]+', prefijo)
    if not palabras:
        return False
    ultima_palabra = palabras[-1].lower()
    if ultima_palabra in preposiciones_objeto:
        return True
    if ultima_palabra in {"el", "la", "los", "las"} and len(palabras) >= 2:
        return palabras[-2].lower() in preposiciones_objeto
    return False


def buscar_menciones_personajes(
    texto: str,
    mapeo_alias: List[Tuple[str, str]],
    db_personajes: Dict[str, Any],
    re_somatico_preposicional: Pattern,
    preposiciones_objeto: Set[str]
) -> List[Tuple[int, int, str, str, bool]]:
    """
    Encuentra menciones de personajes retornando (inicio, fin, texto_coincidencia, personaje_id, es_objeto).
    Integra fuzzy matching con difflib.SequenceMatcher (threshold >= 0.84) para capturar typos OCR.
    """
    menciones: List[Tuple[int, int, str, str, bool]] = []
    ocupados: List[Tuple[int, int]] = []

    # 1. Búsqueda exacta de alias canónicos
    for alias, pid in mapeo_alias:
        patron = rf'\b{re.escape(alias)}\b'
        es_mono_token = " " not in alias.strip()
        for match in re.finditer(patron, texto, flags=re.IGNORECASE):
            if es_mono_token and match.group(0) and match.group(0)[0].islower():
                continue
            ini, fin = match.start(), match.end()
            if not any(o_ini <= ini and fin <= o_fin for o_ini, o_fin in ocupados):
                es_obj = es_objeto_preposicional(texto, ini, fin, re_somatico_preposicional, preposiciones_objeto)
                menciones.append((ini, fin, match.group(0), pid, es_obj))
                ocupados.append((ini, fin))

    # 2. Fuzzy matching para nombres propios con typo
    patron_nombres_propios = re.compile(
        r'\b[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?\b'
    )
    for m in patron_nombres_propios.finditer(texto):
        ini, fin = m.start(), m.end()
        if any(o_ini <= ini and fin <= o_fin for o_ini, o_fin in ocupados):
            continue
        candidato = m.group(0).strip()
        if len(candidato) < 4:
            continue

        pid_fuzzy = resolver_identidad_difusa_universal(candidato, db_personajes)
        if pid_fuzzy:
            es_obj = es_objeto_preposicional(texto, ini, fin, re_somatico_preposicional, preposiciones_objeto)
            menciones.append((ini, fin, candidato, pid_fuzzy, es_obj))
            ocupados.append((ini, fin))
            continue

        for alias, pid in mapeo_alias:
            if len(alias) >= 4:
                similitud = difflib.SequenceMatcher(None, candidato.lower(), alias.lower()).ratio()
                if similitud >= 0.84:
                    es_obj = es_objeto_preposicional(texto, ini, fin, re_somatico_preposicional, preposiciones_objeto)
                    menciones.append((ini, fin, candidato, pid, es_obj))
                    ocupados.append((ini, fin))
                    break

    menciones.sort(key=lambda x: x[0])
    return menciones

