"""
core/parser_pre_sanitizador.py - Pre-sanitizador Universal de Rayas Espurias y Asteriscos (<= 350 LOC).
Limpia universalmente rayas espurias inyectadas antes de antropónimos, normaliza asteriscos *...* a <em>...</em>,
desempaqueta múltiples marcadores ⟦H:...⟧ colapsados, rescata pensamientos orales y estructura escritura efímera líquida.
Cero nombres propios hardcodeados (Regla Invariante #2).
"""

import logging
import re

logger = logging.getLogger("NovelaViva.PreSanitizador")

from core.parser_pensamiento_proteccion import (
    proteger_interior_marcadores,
    restaurar_marcadores_semanticos,
)
from core.parser_pre_sanitizador_patrones import (
    _PATRON_ACOTACION_POST_DIALOGO_SUJETO_VERBO,
    _PATRON_ACOTACION_POST_DIALOGO_VERBO_SUJETO,
    _PATRON_ACOTACION_RAYA_ESPURIA,
    _PATRON_CIERRE_CORRUPTO_DIALOGO,
    convertir_asteriscos_markdown_seguro,
    _PATRON_COMILLAS_OBRA_ASIATICAS,
    _PATRON_CONVERTIR_CITA_TRAS_INTRO_DICENDI,
    _PATRON_CONVERTIR_DIALOGO_COMILLAS_A_GUIONES,
    _PATRON_CONVERTIR_RESPUESTAS_EFIMERAS_CONSECUTIVAS,
    _PATRON_DESACOPLAR_ACCION_ENTRE_COMILLAS,
    _PATRON_DESACOPLAR_EFIMERAS_CONSECUTIVAS,
    _PATRON_DESACOPLAR_EFIMERA_DE_NARRATIVA_O_TAG,
    _PATRON_DESACOPLAR_MANCHAS_RESPUESTAS_EFIMERAS,
    _PATRON_DESACOPLAR_NARRATIVA_PENSAMIENTO,
    _PATRON_DESACOPLAR_PENSAMIENTO_EFIMERA,
    _PATRON_DESACOPLAR_PENSAMIENTO_TRAS_SI,
    _PATRON_DESACOPLAR_PREGUNTAS_COMILLAS,
    _PATRON_DESACOPLAR_RESPUESTAS_EFIMERAS_ALUCINADAS,
    _PATRON_DESENVOLVER_EM_DIALOGO,
    _PATRON_ELIMINAR_ECO_NARRATIVO,
    _PATRON_ENVOLVER_MONOLOGO_EXTENSO,
    _PATRON_ENVOLVER_PENSAMIENTO_NO_ITALICO_CON_ATRIB,
    _PATRON_FUSION_TITULOS_MULTILINEA,
    _PATRON_LEY_3A_UNIVERSAL,
    _PATRON_MANCHAS_FORMABAN_INTRO,
    _PATRON_NORMALIZAR_ACOTACION_PROMETIO,
    _PATRON_NORMALIZAR_GUION_ANTES_DE_TAG,
    _PATRON_NORMALIZAR_PENSAMIENTO_DIRECTO_CONCISO,
    _PATRON_NORMALIZAR_PUNTOS_SUSPENSIVOS_EFIMEROS,
    _PATRON_NORMALIZAR_RESPUESTAS_EFIMERAS,
    _PATRON_RAYA_ESPURIA_MITAD_ORACION,
    _PATRON_RAYA_TRAS_EM_COGNITIVO,
    _PATRON_RESCATAR_MONOLOGO_EVALUATIVO_FALSO_DIALOGO,
    _PATRON_SEPARAR_DOS_PUNTOS_H_DIALOGO,
    _PATRON_SEPARAR_NARRATIVA_ANTES_DE_FX,
    _PATRON_SEPARAR_NARRATIVA_ANTES_DE_P,
    _PATRON_SEPARAR_NARRATIVA_INICIAL_PENSAMIENTOS,
    _PATRON_SEPARAR_NARRATIVA_TRAS_GUION_CIERRE,
    _PATRON_SEPARAR_PREFACIO_INDIRECTO_DE_PENSAMIENTO,
    _PATRON_SEPARAR_STACKED_H_DIALOGO,
    _PATRON_SPOKEN_COMILLAS_LATINAS,
    _PATRON_TITULO_TRIPLE_ASTERISCO,
    _PATRON_UNIR_PARRAFO_TRUNCADO,
    _PATRON_VOCAL_RESCUE_COLGADO,
)


def sanitizar_rayas_espurias_y_asteriscos(texto: str) -> str:
    """Pre-sanitizador universal con 0 nombres propios hardcodeados (Regla Invariante #2)."""
    if not texto:
        return texto

    # 0. Normalización de comillas de obras y manuales asiáticas 《...》 y 〈...〉 a «...»
    texto = _PATRON_COMILLAS_OBRA_ASIATICAS.sub(r'«\1»', texto)

    # 0.1. Normalizar orden de etiqueta de hablante cuando la raya precede a ⟦H:...⟧ y desenvolver <em>—...</em>
    texto = _PATRON_NORMALIZAR_GUION_ANTES_DE_TAG.sub(r'\1\2 —', texto)
    texto = _PATRON_DESENVOLVER_EM_DIALOGO.sub(r'\1\2', texto)
    texto = _PATRON_UNIR_PARRAFO_TRUNCADO.sub(r'\1 \2', texto)

    # 0.2. Convertir parlamento entre comillas angulares tras verbo dicendi + dos puntos en línea de diálogo
    texto = _PATRON_CONVERTIR_CITA_TRAS_INTRO_DICENDI.sub(r'\1\n\n—\2\n\n', texto)

    # 0.3. Envolver pensamientos no itálicos seguidos de atribución cognitiva explícita (, pensó X para sus adentros.)
    texto = _PATRON_ENVOLVER_PENSAMIENTO_NO_ITALICO_CON_ATRIB.sub(r'<em>\1,</em> \2', texto)

    # 0.5. Fusión de títulos de capítulo multilínea (# Chapter 1 \n Lee Hyun.)
    def _fusionar_titulo_multilinea(m: re.Match) -> str:
        num = m.group(2)
        subtit = m.group(3).strip().rstrip('.')
        if any(subtit.startswith(c) for c in ('—', '«', '"', '“', '<', '#', '*')):
            return m.group(0)
        if re.match(r'^(?:había|habían|era|eran|fue|estaba|estaban|had|was|were|is|tenía|sentía)\b', subtit, re.IGNORECASE):
            return m.group(0)
        return f"# Capítulo {num}: {subtit}\n\n"

    texto = _PATRON_FUSION_TITULOS_MULTILINEA.sub(_fusionar_titulo_multilinea, texto)

    # 0.8. Convertir diálogos inline entre comillas latinas a formato estándar con guion
    def _convertir_comillas_habla(m: re.Match) -> str:
        tag = (m.group(3) + ' ') if m.group(3) else ''
        return f"{tag}—{m.group(1)} —{m.group(2)} {m.group(4)}"

    texto = _PATRON_CONVERTIR_DIALOGO_COMILLAS_A_GUIONES.sub(_convertir_comillas_habla, texto)
    texto = _PATRON_SPOKEN_COMILLAS_LATINAS.sub(r'—\1 —\2', texto)

    # 0.9. Proteger interiores de ⟦P:...⟧ y ⟦FX:...⟧ frente a regex de segmentación
    texto, locks_sem = proteger_interior_marcadores(texto, prefijos=("P:", "FX:"))

    # 1. Escritura efímera sobre superficies físicas introduciendo texto
    texto = _PATRON_MANCHAS_FORMABAN_INTRO.sub(r'\1«\2»\n\n', texto)

    # 1.1. Desacoplar narrativa antes de pensamientos ⟦P:...⟧
    texto = _PATRON_SEPARAR_NARRATIVA_ANTES_DE_P.sub('\n\n', texto)

    # 1.2. Desacoplar respuestas efímeras tras etiquetas de pensamiento ⟦P:...⟧
    texto = _PATRON_DESACOPLAR_PENSAMIENTO_EFIMERA.sub(r'\1\n\n\2', texto)

    # 1.3. Desacoplar respuestas efímeras consecutivas «Sí». «...»
    texto = _PATRON_DESACOPLAR_EFIMERAS_CONSECUTIVAS.sub(r'\1\n\n\2', texto)

    # 1.4. Desacoplar respuestas efímeras seguidas de narrativa o etiquetas
    texto = _PATRON_DESACOPLAR_EFIMERA_DE_NARRATIVA_O_TAG.sub(r'\1\n\n', texto)

    # 1.5. Desacoplar narrativa antes de etiquetas de efectos ⟦FX:...⟧ solo en líneas NO dialogales
    def _separar_fx_no_dialogo(m_lin: re.Match) -> str:
        lin = m_lin.group(0)
        if re.match(r'^\s*(?:⟦H:[^⟧]+⟧\s*)*(?:—|--|[«“"])', lin):
            return lin
        return _PATRON_SEPARAR_NARRATIVA_ANTES_DE_FX.sub('\n\n', lin)

    texto = re.sub(r'(?m)^.+$', _separar_fx_no_dialogo, texto)

    # 2. Desacoplar respuestas efímeras alucinadas con atribución
    texto = _PATRON_DESACOPLAR_RESPUESTAS_EFIMERAS_ALUCINADAS.sub(
        lambda m: f"\n\n«{m.group(1)}.»\n\n",
        texto
    )

    # 2.5. Acotaciones post-diálogo (estilo coreano/xianxia): "—Diálogo." \n\n "Wang Jin respondió..."
    texto = _PATRON_ACOTACION_POST_DIALOGO_SUJETO_VERBO.sub(
        lambda m: f"{m.group(1)} —{m.group(3).lower()} {m.group(2)}{m.group(4)}",
        texto
    )
    texto = _PATRON_ACOTACION_POST_DIALOGO_VERBO_SUJETO.sub(
        lambda m: f"{m.group(1)} —{m.group(2).lower()}{m.group(3)}",
        texto
    )

    # 3. Rescate vocal para pensamientos colgados seguidos de ⟦H:id⟧ y verbo dicendi
    texto = _PATRON_VOCAL_RESCUE_COLGADO.sub(
        lambda m: f"\n\n{(m.group(2) + ' ') if m.group(2) else ''}—{m.group(1).strip()} —{m.group(3)}\n\n",
        texto
    )

    # 4. Eliminar eco narrativo duplicado de acotación [Verbo] [Nombre].
    texto = _PATRON_ELIMINAR_ECO_NARRATIVO.sub(r'\1\n\n', texto)

    # 5. Separar diálogo o cita líquida pegada después de dos puntos
    texto = _PATRON_SEPARAR_DOS_PUNTOS_H_DIALOGO.sub(':\n\n', texto)

    # 6. Separar pensamiento reflexivo pegado tras respuesta lacónica efímera "—Sí. Solo..."
    texto = _PATRON_DESACOPLAR_PENSAMIENTO_TRAS_SI.sub(r'«\1.»\n\n<em>\2</em>', texto)

    # 7. Convertir respuestas efímeras consecutivas "—Sí. —..."
    texto = _PATRON_CONVERTIR_RESPUESTAS_EFIMERAS_CONSECUTIVAS.sub(r'«\1.»\n\n«\2»', texto)

    # 8. Insertar \n\n antes de marcadores ⟦H:...⟧ encadenados en la misma línea
    texto = _PATRON_SEPARAR_STACKED_H_DIALOGO.sub('\n\n', texto)

    # 9. Separar narrativa en 3ra persona pegada tras guion de cierre
    texto = _PATRON_SEPARAR_NARRATIVA_TRAS_GUION_CIERRE.sub(r'\1\n\n\2', texto)

    # 11. Desempaquetar párrafos donde las manchas forman palabras
    texto = _PATRON_DESACOPLAR_MANCHAS_RESPUESTAS_EFIMERAS.sub(r'\n\n«\1.»\n\n', texto)

    # 12. Limpiar raya espuria antes de nombre propio dentro de acotaciones
    texto = _PATRON_ACOTACION_RAYA_ESPURIA.sub(r'\1 ', texto)

    # 13. Limpiar raya espuria en mitad de oración antes de Nombre Propio (solo fuera de diálogos)
    def _limpiar_raya_espuria_linea(m_lin: re.Match) -> str:
        lin = m_lin.group(0)
        if re.match(r'^\s*(?:—|--|⟦H:[^⟧]+⟧\s*—)', lin):
            return lin
        return _PATRON_RAYA_ESPURIA_MITAD_ORACION.sub(r'\1', lin)

    texto = re.sub(r'(?m)^.+$', _limpiar_raya_espuria_linea, texto)

    # 14. Separar cierre corrupto de diálogo antes de pensamiento
    texto = _PATRON_CIERRE_CORRUPTO_DIALOGO.sub('.\n\n', texto)

    # 14.5. Títulos de obras entre triples/dobles asteriscos ***...***
    texto = _PATRON_TITULO_TRIPLE_ASTERISCO.sub(r'«\1»', texto)

    # 15. Convertir pensamientos entre asteriscos simples (*...*) a <em>...</em> ANTES de Ley 3C
    texto = convertir_asteriscos_markdown_seguro(texto, marcar_enfasis_lexico=True)

    # 15.5. Normalizar em anidados sin corromper texto entre etiquetas separadas
    texto = re.sub(r'<em>([^<]*)<em>([^<]+)</em>([^<]*)</em>', r'<em>\1«\2»\3</em>', texto)

    # 16. Si tras '</em>' hay una raya espuria antes de verbo cognitivo/somático
    texto = _PATRON_RAYA_TRAS_EM_COGNITIVO.sub('</em> ', texto)

    # 17. Desempaquetar narrativa + pensamiento pegados tras la acotación de un diálogo
    texto = _PATRON_DESACOPLAR_NARRATIVA_PENSAMIENTO.sub(r'\1\n\n\2', texto)

    # 18. Ley 3A Universal: Quitar '—' al inicio de línea si sigue [Antropónimo] + [Verbo narrativo no-dicendi]
    texto = _PATRON_LEY_3A_UNIVERSAL.sub(r'\1', texto)

    texto = restaurar_marcadores_semanticos(texto, locks_sem)

    # 19. Normalización de erratas léxicas y residuos de traducción en caché ($0 COP)
    texto = re.sub(
        r'(?m)^(⟦FX:[^⟧|]+\|([^⟧]+)⟧)\s*—(asinti[oó]|sonri[oó]|suspir[oó])\s+([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)\s+([^\n]+)$',
        r'<em>\2</em>\n\n\4 \3 \5',
        texto
    )
    for pat, rep in [
        (r'\b[Ll]ée\s+bien\b', 'Lee bien'), (r'\bmarchar\s+darse\s+prisa\b', 'marcharse a toda prisa'),
        (r'\bResolución\s+de\s+Acero\b', 'Determinación de Acero'), (r'(?m)^Thump\s+Thump\s+Thump\.?$', 'Tum, tum, tum.'),
    ]:
        texto = re.sub(pat, rep, texto, flags=re.IGNORECASE)

    # 20. Desacoplar pensamiento y acción subordinada en estilo indirecto / monólogo
    texto = re.sub(r'([,;]\s*)¡(?=pero\b[^!\n]*(?:\n|$))', r'\1', texto, flags=re.IGNORECASE)
    texto = _PATRON_SEPARAR_PREFACIO_INDIRECTO_DE_PENSAMIENTO.sub(r'\1\n\n', texto)
    texto = _PATRON_RESCATAR_MONOLOGO_EVALUATIVO_FALSO_DIALOGO.sub(r'<em>\1</em>', texto)

    texto = _PATRON_ENVOLVER_MONOLOGO_EXTENSO.sub(
        lambda m: f"<em>{'¡' if not m.group(1).strip().startswith('¡') and m.group(1).strip().endswith('!') else ''}{m.group(1).strip()}</em>",
        texto
    )
    # 22. Desacoplar pensamiento inicial colapsado con cambio de foco actoral
    texto = re.sub(
        r'(?m)^(<em>[¡¿]?[^<]+?[!?]</em>)[ \t\n]+(?:⟦H:[^⟧]+⟧\s*)?(?:—+\s*)?([A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?\s+(?:estaba|se\s+encontraba|miraba|observaba|caminaba|entr[oó]|avanz[oó])\b[^\n]*)',
        r'\1\n\n***\n\n\2',
        texto
    )

    # 21. Desacoplar bloque colapsado de intercambio con escritura efímera y diálogo
    def _desacoplar_bloque_efim_dialogo(m: re.Match) -> str:
        blq = re.sub(r'[,.]?\s*«\s*»\s*[,.]?', '', m.group(0))
        blq = _PATRON_DESACOPLAR_ACCION_ENTRE_COMILLAS.sub(r'\n\n\1.\n\n', blq)
        blq = _PATRON_DESACOPLAR_PREGUNTAS_COMILLAS.sub(r'\n\n—\1\n\n', blq)
        blq = _PATRON_NORMALIZAR_RESPUESTAS_EFIMERAS.sub(r'\n\n«\1.»\n\n', blq)
        blq = _PATRON_NORMALIZAR_PUNTOS_SUSPENSIVOS_EFIMEROS.sub(r'\n\n«...»\n\n', blq)
        blq = _PATRON_NORMALIZAR_PENSAMIENTO_DIRECTO_CONCISO.sub(lambda mp: f"\n\n<em>{mp.group(1).strip()}</em>\n\n", blq)
        blq = _PATRON_NORMALIZAR_ACOTACION_PROMETIO.sub(lambda mp: f"\n\n—{mp.group(1)} —{mp.group(2)} solemnemente {mp.group(3) or mp.group(4)}.\n\n", blq)
        blq = _PATRON_SEPARAR_NARRATIVA_INICIAL_PENSAMIENTOS.sub(r'\1\n\n', blq)
        blq = re.sub(r'</?em>', '', blq)
        blq = re.sub(r'(«?(?:Entonces|¿Así\s+que|So)[^»<\n]+?\?»?)', r'<em>\1</em>', blq)
        return re.sub(r'\n{3,}', '\n\n', blq)

    texto = re.sub(
        r'(?:Toda?\s+clase|Todo\s+tipo)\s+de\s+pensamientos\s+(?:inundaron|se\s+arremolinaron\s+en)\s+la\s+mente(?:[^\n]+\n?){0,25}?(?:prometi[oó]|jur[oó]|declar[oó])[^\n.]*\.?',
        _desacoplar_bloque_efim_dialogo,
        texto
    )

    return texto
