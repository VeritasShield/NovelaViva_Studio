"""
core/nlp_hablante_intro.py - Submódulo NLP de detección de hablante introductorio (<= 350 LOC).
Responsabilidad: Inferencia de interlocutor previo, dos puntos y fallback de 4 pasos para sujetos tácitos.
"""

import logging
import re
from typing import Any, Optional, Tuple

from core.nlp_lexico_dialogo import PATRON_IDIOMAS_SOMATICOS_BLOQUEADOS, PATRON_SUJETO_ROL_GENERICO

logger = logging.getLogger("NovelaViva.NLPHablanteIntro")


def detectar_introduccion_habla(
    parrafo: str,
    pov_actual_id: Optional[str],
    gestor_nlp: Any
) -> Optional[Tuple[str, str]]:
    """
    Detecta si un párrafo narrativo introduce el diálogo de la línea siguiente.
    Implementa un fallback robusto de 4 pasos para sujetos tácitos.
    Retorna (personaje_id, verbo_habla) o None.
    """
    p_strip = parrafo.strip()
    if not p_strip:
        return None

    # Salvaguarda universal: formación de signos efímeros sobre superficies
    if re.search(
        r'\b(?:manchas?|gotas?|humedad|sangre|tinta|cenizas?|sombras?|marcas?|runas?|stains?|drops?|moisture|ink|ashes?|runes?)\b[\s\S]*?\b(?:formar(?:on)?|formaban|trazar(?:on)?|dibujar(?:on)?|formed|traced|spelled)\b',
        p_strip,
        re.IGNORECASE
    ):
        return None

    termina_dos_puntos = p_strip.endswith(":")

    # Segmentar oraciones del párrafo
    oraciones = [s.strip() for s in re.split(r'(?<=[.!?])\s+', p_strip) if s.strip()]
    oracion_final = oraciones[-1] if oraciones else p_strip

    # Identificar verbo de habla filtrando modismos somáticos bloqueados
    verbo_match_raw = list(gestor_nlp.re_verbo_habla.finditer(oracion_final))
    verbo_match = []
    for vm in verbo_match_raw:
        entorno = oracion_final[max(0, vm.start() - 20):min(len(oracion_final), vm.end() + 30)]
        if not PATRON_IDIOMAS_SOMATICOS_BLOQUEADOS.search(entorno):
            verbo_match.append(vm)

    verbo = verbo_match[-1].group(1).lower() if verbo_match else ("dijo" if termina_dos_puntos else None)

    if not termina_dos_puntos and not verbo:
        return None

    if not verbo:
        verbo = "dijo"

    # Paso A: Sujetos explícitos en la última oración (es_objeto == False)
    menciones_final = gestor_nlp.buscar_menciones_personajes(oracion_final)
    sujetos_final = [pid for _, _, _, pid, es_obj in menciones_final if not es_obj]
    if sujetos_final:
        return (sujetos_final[-1], verbo)

    # Multi-Novel Rule 8.4: Interlocutor con rol no registrado
    m_rol = PATRON_SUJETO_ROL_GENERICO.search(oracion_final)
    if m_rol:
        prefijo_rol = oracion_final[:m_rol.start()].rstrip().lower()
        palabras_pre = re.split(r'[\s,]+', prefijo_rol)
        es_obj = bool(palabras_pre and palabras_pre[-1] in gestor_nlp.PREPOSICIONES_OBJETO)
        texto_posterior = oracion_final[m_rol.end():]
        conector_tacito = bool(re.search(r'\b(?:mientras|cuando|al\s+tiempo\s+que|a\s+la\s+vez\s+que)\b', texto_posterior, re.IGNORECASE))
        if not es_obj and not conector_tacito:
            return ("__ROL_ANONIMO__", verbo)

    # Paso A.5: Detección dinámica de rol ocupacional/temático contra db_personajes
    orac_final_low = oracion_final.lower()
    m_rol_oficio = re.search(
        r'\b(?:el|la|the)\s+(dueñ[oa](?:\s+de\s+la\s+(?:librer[íi]a|tienda|posada))?|librer[oa]|herrer[oa]|taberner[oa]|alquimista|maestr[oa]|director(?:a)?|bookstore\s+owner|shopkeeper|innkeeper)\b',
        orac_final_low,
    )
    if m_rol_oficio:
        clave_rol = m_rol_oficio.group(1)
        tokens_clave = [t for t in re.split(r'\s+', clave_rol) if len(t) >= 4]
        pid_rol_ctx = next(
            (
                pid for pid, pdata in gestor_nlp.db_personajes.items()
                if any(
                    tok in str(pdata.get("personalidad", "")).lower()
                    or tok in " ".join(str(a) for a in pdata.get("alias", [])).lower()
                    for tok in tokens_clave
                )
            ),
            None,
        )
        if pid_rol_ctx:
            return (pid_rol_ctx, verbo)

    # Paso A.7: Auditoría de Pronombre de Género Introductorio ("Ella...", "Él...")
    m_fem = re.match(r'^(?:Ella|La\s+(?:joven|chica|dama|muchacha|mujer|clienta|cazadora))\b', oracion_final, re.IGNORECASE)
    m_masc = re.match(r'^(?:Él|El\s+(?:joven|chico|hombre|muchacho|cliente|cazador))\b', oracion_final, re.IGNORECASE)
    if m_fem:
        for p_cand in reversed(gestor_nlp.interlocutores_activos):
            if (gestor_nlp.db_personajes.get(p_cand) or {}).get("genero") == "F":
                return (p_cand, verbo)
        for pid, pdata in gestor_nlp.db_personajes.items():
            if pdata.get("genero") == "F":
                return (pid, verbo)
    elif m_masc:
        for p_cand in reversed(gestor_nlp.interlocutores_activos):
            if (gestor_nlp.db_personajes.get(p_cand) or {}).get("genero") == "M":
                return (p_cand, verbo)
        for pid, pdata in gestor_nlp.db_personajes.items():
            if pdata.get("genero") == "M":
                return (pid, verbo)

    # Paso B: Fallback de sujeto tácito en el párrafo completo (primer sujeto agente)
    menciones_parrafo = gestor_nlp.buscar_menciones_personajes(p_strip)
    sujetos_parrafo = [pid for _, _, _, pid, es_obj in menciones_parrafo if not es_obj]
    if sujetos_parrafo:
        return (sujetos_parrafo[0], verbo)

    # Paso C: Fallback a continuador del diálogo si el verbo es de continuidad
    verbos_continuidad = {"continuó", "continuo", "prosiguió", "prosiguio", "añadió", "anadio", "agregó", "agrego"}
    if verbo in verbos_continuidad and gestor_nlp.ultimo_hablante:
        return (gestor_nlp.ultimo_hablante, verbo)

    # Paso D: Fallback a perspectiva activa (POV)
    objetos_final = {pid for _, _, _, pid, es_obj in menciones_final if es_obj}
    if pov_actual_id and pov_actual_id not in objetos_final:
        return (pov_actual_id, verbo)

    return None


def extraer_hablante_introduccion_dos_puntos(
    texto_previo: str,
    pov_actual_id: Optional[str],
    gestor_nlp: Any
) -> Optional[str]:
    """Extrae el hablante cuando el diálogo es introducido por dos puntos o narración previa."""
    intro = detectar_introduccion_habla(texto_previo, pov_actual_id=pov_actual_id, gestor_nlp=gestor_nlp)
    if intro:
        return intro[0]
    return None

