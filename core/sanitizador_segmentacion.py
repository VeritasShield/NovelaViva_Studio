"""
core/sanitizador_segmentacion.py - Segmentación narrativa y desempaquetado de diálogos múltiples (<= 350 LOC).
"""

import re
from typing import List

from core.parser_pensamiento_proteccion import (
    proteger_interior_marcadores,
    restaurar_marcadores_semanticos,
)
from core.sanitizador_comillas import (
    convertir_comillas_a_rayas,
    dividir_turnos_raya_preservando_h,
    procesar_comillas_multiparrafos,
)
from core.sanitizador_ocr_scraper import limpiar_ruido_scraper
from core.sanitizador_titulos_incisos import (
    TITULOS_COMUNES,
    convertir_introduccion_a_inciso,
    restaurar_dialogo_indirecto_coordinado,
    separar_onomatopeya_o_dialogo_de_titulo,
)


def desempaquetar_dialogos_multiples(texto: str) -> str:
    """Desempaqueta párrafos que contienen múltiples turnos de diálogo o inscripciones efímeras colapsadas."""
    if not texto:
        return ""

    texto, locks_sem = proteger_interior_marcadores(texto, prefijos=("P:", "FX:"))
    pat_tag_apertura = r'(?:⟦H:[^⟧]+⟧[ \t]*(?:—|--|[«“"])|⟦P:[^⟧|]+\|)'
    texto = re.sub(rf'(?<=[.!?])[ \t]+([A-ZÁÉÍÓÚ][^.\n⟧]+:[ \t]*(?:{pat_tag_apertura}|—))', r'\n\n\1', texto)
    texto = re.sub(rf'(?<=:)[ \t]+(?={pat_tag_apertura}|—)', r'\n\n', texto)
    texto = re.sub(rf'([.!?»”"])[ \t]+(?={pat_tag_apertura})', r'\1\n\n', texto)
    texto = re.sub(r'(?<=[.!?])\s+(?=(?:Como\s+era\s+su\s+rutina|Mientras\s+tanto|Por\s+su\s+parte|Por\s+otro\s+lado|En\s+cambio)\b)', r'\n\n', texto)

    parrafos = texto.split("\n\n")
    salida: List[str] = []
    ultimo_suj_manchas: str = ""

    patron_verbo_habla = re.compile(
        r'\b(?:dijo|pregunt[oó]|respondi[oó]|contest[oó]|exclam[oó]|murmur[oó]|susurr[oó]|grit[oó]|'
        r'coment[oó]|remarc[oó]|refunfuñ[oó]|prometi[oó]|inquir[ií][oó]|declar[oó]|añadi[oó]|continu[oó]|'
        r'exigi[oó]|orden[oó]|proclam[oó]|profiri[oó]|rugi[oó]|bram[oó]|sise[oó]|jade[oó]|resopl[oó]|buf[oó]|'
        r'said|asked|replied|remarked|probed|exclaimed|whispered|muttered|shouted|'
        r'yelled|added|continued|declared|answered|inquired|grumbled|pledged|'
        r'proclaimed|uttered|roared|barked|hissed|gasped|snorted|huffed)\b',
        re.IGNORECASE
    )

    for p in parrafos:
        p_strip = p.strip()
        if not p_strip:
            continue

        # Desempaquetar diálogos en formato script/chat
        m_script = re.match(
            r'^([A-ZÁÉÍÓÚ][a-zA-ZáéíóúñÁÉÍÓÚÑ]+(?:\s+[A-ZÁÉÍÓÚ][a-zA-ZáéíóúñÁÉÍÓÚÑ]+)?)\s*:\s*[“"«]([^”"»]+)[”"»]\s*(.*)$',
            p_strip
        )
        if m_script:
            nom_suj = m_script.group(1).strip()
            habla_txt = m_script.group(2).strip()
            resto_txt = m_script.group(3).strip()
            salida.append(f"—{habla_txt} —dijo {nom_suj}.")
            if resto_txt:
                salida.append(f"⟦P:{nom_suj}⟧ {resto_txt}")
            continue

        # Normalizar continuación de diálogo tras acotación en una misma línea
        if p_strip.startswith("—"):
            p_strip = re.sub(
                r'^(—[^—\n]+—[^—\n.!?]+)\.[ \t]+—([A-ZÁÉÍÓÚ¡¿])',
                r'\1—. \2',
                p_strip
            )

        # Desempaquetar párrafos donde signos efímeros sobre superficies responden
        if re.search(r'(?:Las|The)\s+(?:manchas|gotas|marcas|runas|stains|drops)(?:\s+(?:de|of)\s+\w+|\s+h[uú]medas)?\s+(?:formaron|trazaron|formed)\s+(?:un|una|a)?\s*«(?:S[íi]|No|Yes)\.?»', p_strip, re.IGNORECASE):
            m_suj_manchas = re.search(
                r'\b([A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?)\s+(?:observ[oó]|tamborile[oó]|prometi[oó]|pidi[oó])\b',
                p_strip
            )
            suj_m = m_suj_manchas.group(1).strip() if m_suj_manchas else ""
            p_manchas = p_strip
            p_manchas = re.sub(
                r'<em>(¡?Haa[^<]+?)</em>\s*([A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?)\s+(prometi[oó])\s+([^:\n]+):\s*(?:⟦E:[^⟧]+⟧)?«([^»]+)»(?:⟦/E⟧)?\.?',
                r'\n\n—\1 \5 —\3 \2 \4.\n\n',
                p_manchas,
                flags=re.IGNORECASE
            )
            p_manchas = re.sub(
                r'^([\s\S]*?\bformaban:\s*«[^»]+»\.?)\s+',
                r'\1\n\n',
                p_manchas
            )
            p_manchas = re.sub(
                r'\s*(?:Las|The)\s+(?:manchas|gotas|marcas|runas|stains|drops)(?:\s+(?:de|of)\s+\w+|\s+h[uú]medas)?\s+(?:formaron|trazaron|formed)\s+(?:un|una|a)?\s*«(S[íi]|No|Yes)\.?»\.?\s*',
                r'\n\n«\1.»\n\n',
                p_manchas,
                flags=re.IGNORECASE
            )
            p_manchas = re.sub(r'<em>\s*(\.\.\.|…)\s*</em>', r'\n\n—...\n\n', p_manchas)
            sub_preg = rf'\n\n—\1 —preguntó {suj_m}.\n\n' if suj_m else r'\n\n—\1\n\n'
            p_manchas = re.sub(
                r'<em>\s*(¿[^<]+?\?)\s*</em>',
                sub_preg,
                p_manchas
            )
            for sub_p in p_manchas.split("\n\n"):
                if sub_p.strip():
                    salida.append(sub_p.strip())
            continue

        # Separar falsa acotación de acción no verbal
        m_falsa_acot = re.match(
            r'^(?:⟦H:(?P<hid>[^⟧]+)⟧\s*)?—(?P<habla>[^—\n]+?[!?\.])\s+—(?P<accion>[A-ZÁÉÍÓÚ][a-zA-ZáéíóúñÁÉÍÓÚÑ]+(?:\s+[A-ZÁÉÍÓÚ][a-zA-ZáéíóúñÁÉÍÓÚÑ]+)?\s+'
            r'(?:se\s+calm[oó]|se\s+sent[oó]|se\s+levant[oó]|se\s+puso\s+de\s+pie|dio\s+un\s+paso|hizo|'
            r'calmed\s+himself|sat\s+down|stood\s+up|walked\s+away)[^—\n]*)$',
            p_strip
        )
        if m_falsa_acot and not patron_verbo_habla.search(m_falsa_acot.group("accion")):
            hid = m_falsa_acot.group("hid")
            pref = f"⟦H:{hid}⟧ " if hid else ""
            salida.append(f"{pref}—{m_falsa_acot.group('habla').strip()}")
            salida.append(m_falsa_acot.group("accion").strip())
            continue

        m_narr_con_guion = re.match(
            r'^—\s*([A-ZÁÉÍÓÚ][a-zA-ZáéíóúñÁÉÍÓÚÑ]+(?:\s+[A-ZÁÉÍÓÚ][a-zA-ZáéíóúñÁÉÍÓÚÑ]+)?\s+'
            r'(?:se\s+calm[oó]|se\s+sent[oó]|se\s+levant[oó]|se\s+puso\s+de\s+pie|dio\s+un\s+paso|'
            r'calmed\s+himself|sat\s+down|stood\s+up|walked\s+away)[^—\n]*)$',
            p_strip
        )
        if m_narr_con_guion and not patron_verbo_habla.search(m_narr_con_guion.group(1)):
            salida.append(m_narr_con_guion.group(1).strip())
            continue

        # Desempaquetar bloque colapsado de intercambio con signos efímeros sobre superficies
        citas_latinas = re.findall(r'«[^»]+»|[“"][^”"]+[”"]', p_strip)
        es_intercambio_efimero_em = bool(
            len(citas_latinas) >= 2 and re.search(
                r'<em>\s*«[^»]+»[,.\s]*</em>\s*<em>\s*«(?:S[íi]|Yes|No)\.?»[,.\s]*</em>',
                p_strip,
                re.IGNORECASE
            )
        )
        if es_intercambio_efimero_em or (
            len(citas_latinas) >= 4 and re.search(
                r'\b(?:manchas|gotas|marcas|runas|stains|drops|moisture)\b[^:\n]{0,30}\b(?:formaban|formaron|formed)\s*:',
                p_strip,
                re.IGNORECASE
            )
        ):
            p_norm = re.sub(r'<em>\s*(«[^»]+»)[,.\s]*</em>', r'\1', p_strip)

            def _reemplazar_cierre_mixto(m: re.Match) -> str:
                pens = m.group(1).strip()
                pens = re.sub(r'^(?:Solo|Just)\.\.\.\s*', '', pens, flags=re.IGNORECASE).strip()
                habla_fin = m.group(2).strip()
                suj = m.group(3).strip()
                verbo = m.group(4).strip()
                adv = m.group(5).strip().rstrip('.')
                return f"\n\n<em>{pens}</em>\n\n—{habla_fin} —{verbo} {suj} {adv}."

            p_norm = re.sub(
                r'<em>([^<«»]+?)\s*«([^»]+)»\s*</em>\s*([A-ZÁÉÍÓÚ][a-zA-ZáéíóúñÁÉÍÓÚÑ\s]{1,25}?)\s+(prometi[oó]|pledged)\s+([^.\n]+)\.?',
                _reemplazar_cierre_mixto,
                p_norm
            )
            p_norm = re.sub(
                r'(?:Just\.\.\.\s*)?(Fine,\s*it[’\']s\s+straightforward\s+and\s+concise\.)\s*[“"«]([^”"»]+)[”"»]\s*([A-Z][a-zA-Z\s]{1,25}?)\s+(pledged|promised)\s+([^.\n]+)\.?',
                r'\n\n<em>\1</em>\n\n—\2 —\4 \3 \5.',
                p_norm
            )

            m_intro_efimera = re.match(
                r'^([\s\S]*?(?:formaban|formed)\s*:\s*(?:«[^»]+»|[“"][^”"]+[”"])\.?)\s+([\s\S]+)$',
                p_norm
            )
            if m_intro_efimera:
                salida.append(m_intro_efimera.group(1).strip())
                resto = m_intro_efimera.group(2).strip()
            else:
                resto = p_norm

            m_suj_exp = re.search(
                r'\b([A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?)\s+(?:observ[oó]|watched|tamborile[oó]|tapped|prometi[oó]|pledged)\b',
                p_strip
            ) or re.search(r'\bmente\s+de\s+([A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?)\b', p_strip)
            if m_suj_exp:
                ultimo_suj_manchas = m_suj_exp.group(1).strip()
            suj_hablante = ultimo_suj_manchas

            patron_tokens_intercambio = re.compile(
                r'(<em>[\s\S]*?</em>|—[^\n]+|«[^»]+»|[“"][^”"]+[”"]|[^«»“”—<\n]+?\.)'
            )
            for m_tok in patron_tokens_intercambio.finditer(resto):
                frag = m_tok.group(1).strip()
                if not frag:
                    continue
                if frag.startswith("<em>") or frag.startswith("—"):
                    salida.append(frag)
                elif (frag.startswith("«") and frag.endswith("»")) or (frag[0] in '“"' and frag[-1] in '”"'):
                    interior = frag[1:-1].strip()
                    if re.match(r'^(?:S[íi]|Yes|No)\.?$', interior, re.IGNORECASE):
                        if not interior.endswith('.'):
                            interior += '.'
                        salida.append(f"«{interior}»")
                    elif re.match(r'^(?:\.\.\.|…)$', interior):
                        salida.append("«...»")
                    elif ('?' in interior or '¿' in interior) and suj_hablante:
                        salida.append(f"—{interior} —preguntó {suj_hablante}.")
                    else:
                        salida.append(f"—{interior}")
                else:
                    salida.append(frag)
            continue

        salida.append(p_strip)

    return restaurar_marcadores_semanticos("\n\n".join(salida), locks_sem)


_RE_VINETA_SVG_BLOCK = re.compile(
    r'⟦VINETA_SVG:\s*<svg\b[\s\S]*?</svg>\s*⟧|<figure\b[^>]*vineta-solo-imagen[^>]*>[\s\S]*?</figure>',
    re.IGNORECASE,
)


def segmentar_bloques_narrativos(texto: str) -> str:
    """Convierte bloques monolíticos de texto en párrafos narrativos y líneas de diálogo independientes."""
    if not texto:
        return ""

    svg_locks: List[str] = []
    if "⟦VINETA_SVG:" in texto or "vineta-solo-imagen" in texto:
        def _lock_svg(m: re.Match) -> str:
            idx = len(svg_locks)
            svg_locks.append(m.group(0))
            return f"\n\n⟦NVSVGLOCK{idx}⟧\n\n"
        texto = _RE_VINETA_SVG_BLOCK.sub(_lock_svg, texto)

    texto_limpio = limpiar_ruido_scraper(texto)

    patron_cap_inline = r'^(?:Chapter|Cap[íi]tulo)\s+(\d+)[:\s]+([A-Za-z0-9\s,&\'\-’]{2,40}?)(?=\s+(?:The|A|An|In|On|At|When|While|After|Before|Although|Though|As|He|She|It|They|I|We)\s+[a-z]|\s{2,}|\.\s+|\n|$)'
    m_cap = re.match(patron_cap_inline, texto_limpio, flags=re.IGNORECASE)
    prefijo_titulo = ""
    if m_cap:
        num = m_cap.group(1)
        tit = m_cap.group(2).strip()
        tit_traducido = TITULOS_COMUNES.get(tit.lower(), tit)
        prefijo_titulo = f"# Capítulo {num}: {tit_traducido}\n\n"
        texto_limpio = texto_limpio[m_cap.end():].strip()
    else:
        m_cap_num = re.match(r'^(?:Chapter|Cap[íi]tulo)\s+(\d+)\s*(?:\n|$)', texto_limpio, flags=re.IGNORECASE)
        if m_cap_num:
            num = m_cap_num.group(1)
            prefijo_titulo = f"# Capítulo {num}\n\n"
            texto_limpio = texto_limpio[m_cap_num.end():].strip()

    lineas = texto_limpio.splitlines()
    max_longitud = max((len(l) for l in lineas), default=0)
    if len(lineas) <= 5 and max_longitud > 300:
        bloques = re.split(r'\s{2,}', texto_limpio)
        parrafos_reconstruidos: List[str] = []
        for b in bloques:
            b_str = b.strip()
            if not b_str:
                continue
            if b_str in ("——", "---", "***"):
                parrafos_reconstruidos.append(b_str)
                continue
            parrafos_reconstruidos.append(b_str)
        texto_limpio = "\n\n".join(parrafos_reconstruidos)

    if prefijo_titulo:
        texto_limpio = f"{prefijo_titulo}{texto_limpio}"
        prefijo_titulo = ""

    texto_limpio = separar_onomatopeya_o_dialogo_de_titulo(texto_limpio)
    texto_limpio = restaurar_dialogo_indirecto_coordinado(texto_limpio)

    patron_doble_cita_intercalada = re.compile(
        r'^([^“"«\n]+?[,:]\s*[“"«][^”"»\n]+[”"»])\s+([A-ZÁÉÍÓÚ][^“"«\n]+?[.!?]\s*[“"«][^”"»\n]+[”"»].*)$',
        re.MULTILINE
    )
    texto_limpio = patron_doble_cita_intercalada.sub(r'\1\n\n\2', texto_limpio)

    patron_ono_inicio = re.compile(
        r'(?m)^([¡¿]?(?:Crack|Shing|Thud|Boom|Clang|Slash|Snap|Bang|Crash|Crunch)[!.]?)\s+([A-ZÁÉÍÓÚ])',
        re.IGNORECASE
    )
    texto_limpio = patron_ono_inicio.sub(r'\1\n\n\2', texto_limpio)

    texto_limpio = procesar_comillas_multiparrafos(texto_limpio)

    texto_limpio = re.sub(
        r'(^|\n)(—[^—\n]+—[^—\n.!?]+)\.[ \t]+—([A-ZÁÉÍÓÚ¡¿])',
        r'\1\2—. \3',
        texto_limpio
    )
    texto_limpio = dividir_turnos_raya_preservando_h(texto_limpio, incluir_dos_puntos=True)
    texto_limpio = re.sub(
        r'(</em>)\s+((?:Por\s+otro\s+lado|Mientras\s+tanto|En\s+cambio|Por\s+su\s+parte),\s+[A-ZÁÉÍÓÚ])',
        r'\1\n\n\2',
        texto_limpio
    )

    texto_limpio = convertir_comillas_a_rayas(texto_limpio)
    texto_limpio = desempaquetar_dialogos_multiples(texto_limpio)

    if prefijo_titulo:
        texto_limpio = f"{prefijo_titulo}{texto_limpio}"

    for idx_svg, blk_svg in enumerate(svg_locks):
        texto_limpio = texto_limpio.replace(f"⟦NVSVGLOCK{idx_svg}⟧", blk_svg)

    return texto_limpio
