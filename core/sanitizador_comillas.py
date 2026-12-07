"""
core/sanitizador_comillas.py - Conversión universal de comillas inglesas a rayas y comillas multipárrafo (<= 350 LOC).
"""

import re
from typing import List


def convertir_comillas_a_rayas(texto: str) -> str:
    """Conversor universal de comillas inglesas a rayas de diálogo en español (Engine A)."""
    if not texto:
        return ""

    # Normalizar comillas de obras y manuales asiáticas 《...》 y 〈...〉 a «...»
    texto = re.sub(r'[《〈]([^》〉\n]+)[》〉]', r'«\1»', texto)

    # Fusión de títulos de capítulo multilínea
    def _fusionar_titulo_raw(m: re.Match) -> str:
        num = m.group(1)
        subtit = m.group(2).strip().rstrip('.')
        if any(subtit.startswith(c) for c in ('—', '«', '"', '“', '<', '#', '*')):
            return m.group(0)
        if re.match(r'^(?:había|habían|era|eran|fue|estaba|estaban|had|was|were|is|tenía|sentía)\b', subtit, re.IGNORECASE):
            return m.group(0)
        return f"# Capítulo {num}: {subtit}\n\n"

    texto = re.sub(
        r'(?m)^(?:\#\s*)?(?:Chapter|Cap[íi]tulo|Episode|Episodio)\s+(\d+)\s*\n+([A-ZÁÉÍÓÚ][^\n]{1,55}?)(?=\n|$)',
        _fusionar_titulo_raw,
        texto,
        flags=re.IGNORECASE,
    )

    # Normalizar títulos de solo número sin subtítulo
    texto = re.sub(
        r'(?m)^(#\s*)?(?:Chapter|Cap[íi]tulo|Episode|Episodio)\s+(\d+)\s*$',
        r'# Capítulo \2\n\n',
        texto,
        flags=re.IGNORECASE
    )

    # Desacoplar acotación narrativa terminada en raya-punto pegada a nuevo turno de diálogo
    texto = re.sub(r'—\.\s*(?=⟦[HP]:|[“"«¿¡]|[A-ZÁÉÍÓÚ][^—\n]+—)', '.\n\n—', texto)

    lineas = texto.splitlines()
    lineas_convertidas: List[str] = []

    for linea in lineas:
        linea_limpia = linea.strip()
        if not linea_limpia:
            lineas_convertidas.append("")
            continue

        if (linea_limpia.startswith("<") or linea_limpia.startswith("—") or linea_limpia.startswith("#")
            or re.match(r'^(?:\.{3,}|\.\s\.\s\.|…|\*\*\*|\-\-\-)$', linea_limpia)):
            lineas_convertidas.append(linea)
            continue

        # Diálogos con acotación al final de un párrafo narrativo en inglés
        linea_limpia = re.sub(
            r'^([^“”"\n]{8,}?[\.\!\?:])\s*[“"«]\s*([^”"»\n]{4,})\s*[”"»]\s*,?\s*([a-záéíóúñA-ZÁÉÍÓÚÑ\s]{3,40}\.)$',
            r'\1\n\n—\2 —\3',
            linea_limpia
        )
        if "\n\n" in linea_limpia:
            p_narr, p_dial = linea_limpia.split("\n\n", 1)
            lineas_convertidas.append(p_narr)
            lineas_convertidas.append("")
            lineas_convertidas.append(p_dial)
            continue

        # Regla 0: Diálogo de reacción muda entre comillas ("?", "...", "!", "¿?")
        m_reaccion_muda = re.match(r'^\s*[“"]\s*([?¿!¡.…]+)\s*[”"]\s*$', linea_limpia)
        if m_reaccion_muda:
            simbolos = m_reaccion_muda.group(1).strip()
            lineas_convertidas.append(f"—{simbolos}")
            continue

        # Regla 2: Acotación previa que introduce diálogo
        m_intro = re.match(r'^([^“"”«\n]+?)(?:[,:]|\.(?!\w))\s*[“"”«]\s*([^”"“»\n]+)\s*[”"“»]?$', linea_limpia)
        if m_intro:
            narracion = m_intro.group(1).rstrip(',').strip()
            habla = m_intro.group(2).strip()
            if re.search(r'\b(?:manchas?|gotas?|humedad|sangre|tinta|cenizas?|runas?|stains?|drops?|moisture)\b[^:\n]*$', narracion, re.IGNORECASE):
                if not narracion.endswith(('.', ':')):
                    narracion = f"{narracion}:"
                lineas_convertidas.append(f"{narracion} «{habla}»")
                continue
            if not narracion.endswith(('.', ':', '—')):
                narracion = f"{narracion}:"
            lineas_convertidas.append(f"{narracion}\n\n—{habla}")
            continue

        # Regla 1: Diálogo seguido de acotación (con o sin raya antes del verbo)
        m_acot_final = re.match(
            r'^[“"”«]\s*([^”"“»\n]+?)\s*[,]?\s*[”"“»]\s*,?\s*(?:—\s*)?([a-zA-ZáéíóúñÁÉÍÓÚÑ]+.*)$',
            linea_limpia
        )
        if m_acot_final:
            habla = m_acot_final.group(1).strip()
            acotacion = m_acot_final.group(2).strip()
            tiene_modificador_interno = bool(re.search(
                r'\b(?:to\s+(?:himself|herself|themselves|oneself)|internally|silently|'
                r'para\s+s[ií](?:\s+mism[oa])?|para\s+sus\s+adentros|interiormente|en\s+silencio)\b',
                acotacion,
                re.IGNORECASE
            ))
            tiene_verbo_habla = bool(re.search(
                r'\b(?:said|asked|replied|remarked|probed|exclaimed|whispered|muttered|murmured|'
                r'sighed|chuckled|groaned|gasped|snorted|huffed|breathed|snickered|whined|'
                r'shouted|yelled|added|continued|declared|answered|inquired|stated|noted|grumbled|'
                r'pledged|proclaimed|uttered|roared|barked|hissed|'
                r'dijo|pregunt[oó]|respondi[oó]|exclam[oó]|murmur[oó]|susurr[oó]|suspir[oó]|grit[oó]|coment[oó]|'
                r'remarc[oó]|refunfuñ[oó]|prometi[oó]|inquir[ií][oó]|declar[oó]|añadi[oó]|continu[oó]|'
                r'proclam[oó]|profiri[oó]|rugi[oó]|bram[oó]|sise[oó]|jade[oó]|resopl[oó]|buf[oó]|'
                r'reprendi[oó]|regañ[oó]|amonest[oó]|asinti[oó]|agreg[oó]|sonri[oó]|confes[oó]|'
                r'contest[oó]|replic[oó]|objet[oó]|advirti[oó]|explic[oó]|asegur[oó]|confirm[oó]|brome[oó]|neg[oó])\b',
                acotacion,
                re.IGNORECASE
            )) and not tiene_modificador_interno
            if not tiene_verbo_habla:
                if habla.endswith(('!', '?', '.')):
                    lineas_convertidas.append(f"—{habla}\n\n{acotacion}")
                    continue
                else:
                    lineas_convertidas.append(f"«{habla}» {acotacion}")
                    continue
            lineas_convertidas.append(f"—{habla} —{acotacion}")
            continue

        # Regla 3: Diálogo entrecomillado autónomo o aislado
        if re.match(r'^«\s*(?:S[íi]\.?|Yes\.?|No\.?|\.\.\.|…)\s*»\.?$', linea_limpia, re.IGNORECASE):
            lineas_convertidas.append(linea_limpia)
            continue
        m_aislado = re.match(r'^[“"”«]\s*([^”"“»\n]+?)\s*[”"“»]?$', linea_limpia)
        if m_aislado:
            habla = m_aislado.group(1).strip()
            lineas_convertidas.append(f"—{habla}")
            continue

        # Pensamientos entre comillas simples (‘pensamiento’ / 'thought') a <em> preservando '('
        tags_html: List[str] = []
        linea_prot = re.sub(
            r'<[^>]+>',
            lambda m: (tags_html.append(m.group(0)), f"\x00HTML_{len(tags_html) - 1}\x00")[1],
            linea_limpia,
        )
        linea_mod = re.sub(
            r'(^|[\s(])[‘\']\s*([A-Za-z0-9¿?¡!](?:[a-zA-Z0-9]+[\'’][a-zA-Z0-9]+|[^‘\'\n])*?)\s*[’\'](?=[\s.,!?;)]|$)',
            r'\1<em>\2</em>',
            linea_prot
        ).strip()

        # Normalización de comillas dobles internas en narración como comillas latinas «...»
        linea_mod = re.sub(r'[“"]([^”"\n]+)[”"]', r'«\1»', linea_mod)
        for idx_tag, raw_tag in enumerate(tags_html):
            linea_mod = linea_mod.replace(f"\x00HTML_{idx_tag}\x00", raw_tag)

        lineas_convertidas.append(linea_mod)

    return "\n".join(lineas_convertidas)


def procesar_comillas_multiparrafos(texto: str) -> str:
    """Unifica diálogos en inglés que se extienden a lo largo de múltiples párrafos consecutivos."""
    if not texto:
        return ""

    parrafos = texto.split("\n\n")
    nuevos_parrafos: List[str] = []
    i = 0
    while i < len(parrafos):
        p = parrafos[i]
        p_strip = p.strip()

        abiertas_tip = p_strip.count("“") - p_strip.count("”")
        abiertas_rect = p_strip.count('"') % 2
        tiene_apertura = (abiertas_tip > 0) or (abiertas_rect == 1)
        tiene_cierre_final = bool(re.search(r'[”"]\s*$', p_strip)) and not tiene_apertura

        if tiene_apertura and not tiene_cierre_final and (i + 1 < len(parrafos)):
            sig = parrafos[i + 1].strip()
            if sig.startswith(('“', '"')):
                sig_limpio = re.sub(r'^[“"]\s*', '', sig)
                p_unido = f"{p_strip}\n\n{sig_limpio}"
                parrafos[i + 1] = p_unido
                i += 1
                continue

        nuevos_parrafos.append(p)
        i += 1

    return "\n\n".join(nuevos_parrafos)
