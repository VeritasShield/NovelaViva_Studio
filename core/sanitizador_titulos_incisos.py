"""
core/sanitizador_titulos_incisos.py - Desacoplamiento de títulos, incisos y diálogo indirecto (<= 350 LOC).
"""

import re
from typing import Dict, List

from core.sanitizador_comillas import dividir_acotacion_con_propagacion_h

TITULOS_COMUNES: Dict[str, str] = {
    "welcome": "Bienvenido",
    "prologue": "Prólogo",
    "epilogue": "Epílogo",
    "introduction": "Introducción",
    "the beginning": "El Comienzo",
    "awakening": "El Despertar"
}


def separar_onomatopeya_o_dialogo_de_titulo(texto: str) -> str:
    """Separa deterministamente onomatopeyas, diálogos o narración pegados al encabezado del capítulo."""
    if not texto:
        return ""

    # Normalizar títulos de solo número sin subtítulo para aislar la línea siguiente
    texto = re.sub(
        r'(?m)^(#\s*)?(?:Chapter|Cap[íi]tulo|Episode|Episodio)\s+(\d+)\s*$',
        r'# Capítulo \2\n\n',
        texto,
        flags=re.IGNORECASE
    )

    # Desacoplar acotación narrativa terminada en raya-punto pegada a pensamiento o nuevo turno de diálogo
    texto = dividir_acotacion_con_propagacion_h(texto)

    lineas = texto.splitlines()
    nuevas_lineas: List[str] = []

    patron_tit = re.compile(
        r'^(#{1,6}\s+(?:Cap[íi]tulo|Chapter)\s+\d+[:\s]+|(?:Chapter|Cap[íi]tulo)\s+\d+[:\s]+)(.*)$',
        re.IGNORECASE
    )

    for linea in lineas:
        m = patron_tit.match(linea.strip())
        if not m:
            nuevas_lineas.append(linea)
            continue

        prefijo = m.group(1)
        cuerpo = m.group(2).strip()

        # 1. Título interrogativo o exclamativo seguido inmediatamente de narración o cita
        m_interr = re.match(r'^([^?!\n]+[?!])\s+([A-ZÁÉÍÓÚ“"«\'‘—].*)$', cuerpo)
        if m_interr:
            tit_limpio = m_interr.group(1).strip()
            resto_extraido = m_interr.group(2).strip()
            nuevas_lineas.append(f"{prefijo}{tit_limpio}")
            nuevas_lineas.append("")
            nuevas_lineas.append(resto_extraido)
            continue

        # 2. Título pegado a la primera oración narrativa sin puntuación
        m_narr_pegada = re.match(
            r'^([A-Za-z0-9\s,\'’\-]{2,35}?)\s+((?:The|Todo\s+el|Toda\s+la|Un|Una|El|La|Cuando|Mientras|En)\s+[^.!?\n]+?\s+(?:was|were|had|fue|era|había)\b.*)$',
            cuerpo,
            re.IGNORECASE
        )
        if m_narr_pegada:
            tit_limpio = m_narr_pegada.group(1).strip()
            narr_extraida = m_narr_pegada.group(2).strip()
            nuevas_lineas.append(f"{prefijo}{tit_limpio}")
            nuevas_lineas.append("")
            nuevas_lineas.append(narr_extraida)
            continue

        # 3. Citas o diálogos pegados tras el título (título acotado a <= 40 caracteres)
        m_cita_cuerpo = re.match(r'^([^“"«\'‘\n]{2,40}?)\s+([“"«\'‘][^”"»\'’\n]+[”"»\'’].*)$', cuerpo)
        if m_cita_cuerpo:
            tit_limpio = m_cita_cuerpo.group(1).strip()
            cita_extraida = m_cita_cuerpo.group(2).strip()
            nuevas_lineas.append(f"{prefijo}{tit_limpio}")
            nuevas_lineas.append("")
            nuevas_lineas.append(cita_extraida)
            continue

        # 4. Citas o jadeos entre comillas al final del título
        m_cita = re.search(r'\s+([“"«][^”"»\n]+[”"»]\s*)$', cuerpo)
        if m_cita:
            tit_limpio = cuerpo[:m_cita.start()].strip()
            cita_extraida = m_cita.group(1).strip()
            nuevas_lineas.append(f"{prefijo}{tit_limpio}")
            nuevas_lineas.append("")
            nuevas_lineas.append(cita_extraida)
            continue

        # 5. Onomatopeyas o golpes exclamados al final del título
        m_ono = re.search(
            r'\s+([¡¿]?(?:Toc,\s*toc|Knock\s*knock|Bang|Crack|Boom|Thud|Clang|Gasp|Crash|Crunch)[!¡?]?\s*)$',
            cuerpo,
            re.IGNORECASE
        )
        if m_ono:
            tit_limpio = cuerpo[:m_ono.start()].strip()
            ono_extraida = m_ono.group(1).strip()
            nuevas_lineas.append(f"{prefijo}{tit_limpio}")
            nuevas_lineas.append("")
            nuevas_lineas.append(ono_extraida)
            continue

        nuevas_lineas.append(linea)

    return "\n".join(nuevas_lineas)


def restaurar_dialogo_indirecto_coordinado(texto: str) -> str:
    """Restaura morfosintácticamente turnos de diálogo directo colapsados en discurso indirecto coordinado."""
    if not texto:
        return ""

    patron = re.compile(
        r'(?m)^([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)\s+'
        r'(resopl[oó]|buf[oó]|murmur[oó]|suspir[oó]|frunci[oó]\s+el\s+ce[ñn]o|sonri[oó]),\s+'
        r'preguntando\s+((?:(?:de|por|a|con|en)\s+)?(?:qu[eé]|qui[eé]n|c[oó]mo|d[oó]nde|cu[aá]ndo|cu[aá]nto)\s+[^.!?]+?)\.\s+'
        r'([A-ZÁÉÍÓÚ][^.!?]+?)\s+y\s+(?:le\s+)?(inquiri[oó]|pregunt[oó])\s+si\s+([^.!?]+?)\.$'
    )

    def _sub_indirecto(m: re.Match) -> str:
        suj = m.group(1).strip()
        v1 = m.group(2).strip()
        clausula1 = m.group(3).strip()
        accion_mid = m.group(4).strip()
        v2 = m.group(5).strip()
        clausula2 = m.group(6).strip()

        c1_dir = re.sub(r'\bhab[íi]a\s+que\b', 'hay que', clausula1, flags=re.IGNORECASE)
        c1_dir = c1_dir[0].upper() + c1_dir[1:] if c1_dir else c1_dir

        c2_dir = clausula2
        if re.search(r'\bno\s+hab[íi]a\b', c2_dir, re.IGNORECASE):
            c2_dir = re.sub(r'\bno\s+hab[íi]a\b', 'no has', c2_dir, flags=re.IGNORECASE)
            c2_dir = f"¿Acaso {c2_dir}?"
        else:
            c2_dir = re.sub(r'\bhab[íi]a\b', 'has', c2_dir, flags=re.IGNORECASE)
            c2_dir = f"¿{c2_dir[0].upper() + c2_dir[1:]}?"

        if not c1_dir.startswith("¿"):
            c1_dir = f"¿{c1_dir}"
        if not c1_dir.endswith("?"):
            c1_dir = f"{c1_dir}?"

        return f"—{c1_dir} —{v1} {suj}.\n\n{accion_mid}.\n\n—{c2_dir} —{v2} {suj}."

    return patron.sub(_sub_indirecto, texto)


def convertir_introduccion_a_inciso(texto: str) -> str:
    """Convierte introducciones narrativas de diálogo directas a formato incisivo final en español (Engine A2)."""
    if not texto:
        return ""

    patron = re.compile(
        r'^([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+){0,2})\s+(preguntó|dijo|respondió|contestó|comentó|indagó|murmuró|susurró|exclamó)\s*:\s*[^\S\n]*—(.+)$',
        re.MULTILINE
    )

    def _reemplazar_inciso(m: re.Match) -> str:
        sujeto_raw = m.group(1).strip()
        verbo = m.group(2).strip()
        habla = m.group(3).strip()
        if habla.endswith('.'):
            habla = habla[:-1].strip()

        if ',' in sujeto_raw:
            partes_s = sujeto_raw.rsplit(',', 1)
            modificador = partes_s[0].strip()
            sujeto_real = partes_s[1].strip()
            mod_low = modificador[0].lower() + modificador[1:] if modificador else ""
            cola_acotacion = f"—{verbo} {sujeto_real}, {mod_low}."
        else:
            sujeto_real = sujeto_raw
            cola_acotacion = f"—{verbo} {sujeto_real}."

        m_acot_existente = re.search(r'\s*—([a-záéíóúñA-ZÁÉÍÓÚ\s]+)\.?$', habla)
        if m_acot_existente:
            texto_acot_prev = m_acot_existente.group(1).strip()
            if re.match(rf'^dijo\s+{re.escape(sujeto_real)}$', texto_acot_prev, re.IGNORECASE) and verbo != "dijo":
                habla_sin_dijo = habla[:m_acot_existente.start()].strip()
                return f'—{habla_sin_dijo} {cola_acotacion}'
            if sujeto_real.lower() in texto_acot_prev.lower():
                if ',' in sujeto_raw:
                    return f'{sujeto_raw} {verbo}:\n\n—{habla}.'
                return f'—{habla}.'

        return f'—{habla} {cola_acotacion}'

    return patron.sub(_reemplazar_inciso, texto)

