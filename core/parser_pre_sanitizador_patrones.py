"""
core/parser_pre_sanitizador_patrones.py - Patrones universales lineales (sin ReDoS) para pre-sanitización (<= 350 LOC).
"""

import re

_PATRON_COMILLAS_OBRA_ASIATICAS = re.compile(r'[《〈]([^》〉\n]+)[》〉]')

_PATRON_FUSION_TITULOS_MULTILINEA = re.compile(
    r'(?m)^(#\s*)?(?i:Cap[íi]tulo|Chapter|Episodio|Episode)\s+(\d+)\s*\n+([A-Za-zÁÉÍÓÚáéíóúÑñ][^\n]{1,55}?)(?=\n|$)'
)

_PATRON_ACOTACION_POST_DIALOGO_SUJETO_VERBO = re.compile(
    r'(?m)^(—[^—\n]+?[!?…]*)\.?\n+([A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?)\s+(dijo|pregunt[oó]|respondi[oó]|exclam[oó]|murmur[oó]|susurr[oó]|añadi[oó]|continu[oó]|inquir[ií][oó]|declar[oó]|grit[oó]|coment[oó]|bram[oó]|rugi[oó]|intervino|repuso|answered|replied|said|asked)\b(.*)$'
)
_PATRON_ACOTACION_POST_DIALOGO_VERBO_SUJETO = re.compile(
    r'(?m)^(—[^—\n]+?[!?…]*)\.?\n+(Dijo|Pregunt[oó]|Respondi[oó]|Exclam[oó]|Murmur[oó]|Susurr[oó]|Añadi[oó]|Continu[oó]|Inquir[ií][oó]|Declar[oó]|Grit[oó]|Coment[oó]|Bram[oó]|Rugi[oó]|Intervino|Repuso|Answered|Replied|Said|Asked)\b(.*)$'
)

_PATRON_MANCHAS_FORMABAN_INTRO = re.compile(
    r'(?i:(\b(?:(?:manchas|gotas|rastros?|trazos?|runas?|marcas?|stains?|drops?)\s+(?:de\s+(?:humedad|agua|sangre|tinta|ceniza)|h[uú]medas?|of\s+\w+)|las\s+manchas|las\s+gotas)\b[^:\n]*:\s*))\n*(?:⟦H:[^⟧]+⟧\s*)?(?:—+|«)\s*([^—»\n]+?)\s*(?:»\.?|»)?(?:\s*—\s*(?i:revel[oó]|dijo|afirm[oó]|respondi[oó]|asegur[oó])\s+[^\n.]+?\.)?\s*(?=(?:\n|$|(?:Tod[oa]\s+(?:clase|tipo)|[A-ZÁÉÍÓÚ][a-zñáéíóú]+\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+\s+[a-záéíóúñ]+)))'
)
_PATRON_SEPARAR_NARRATIVA_ANTES_DE_P = re.compile(r'(?<=[.!?])[ \t]+(?=⟦P:[^⟧]+⟧)')
_PATRON_DESACOPLAR_PENSAMIENTO_EFIMERA = re.compile(r'(⟦P:[^⟧]+⟧)\s*(«(?:S[íi]|No|\.\.\.|…)\.?»\.?)', re.IGNORECASE)
_PATRON_DESACOPLAR_EFIMERAS_CONSECUTIVAS = re.compile(r'(«(?:S[íi]|No|\.\.\.|…)\.?»\.?)\s*(«(?:S[íi]|No|\.\.\.|…)\.?»\.?)', re.IGNORECASE)
_PATRON_DESACOPLAR_EFIMERA_DE_NARRATIVA_O_TAG = re.compile(
    r'(«(?:S[íi]|No|\.\.\.|…)\.?»\.?)\s+(?!(?:asinti|dijo|respondi|pregunt|se\s+quej|coment|[a-zñáéíóú]+\s+(?:⟦H:[^⟧]+⟧\s*)?[A-ZÁÉÍÓÚ]))(?=(?:[A-ZÁÉÍÓÚ\w]|⟦[HPF]))'
)
_PATRON_SEPARAR_NARRATIVA_ANTES_DE_FX = re.compile(
    r'(?<![—-]\.)(?<!\.\.)(?<=[.!?])[ \t]+(?=⟦FX:(?:[^⟧|]*\b(?:escala-grito|escala-rugido|escala-colosal)\b[^⟧|]*)\|)'
)
_PATRON_NORMALIZAR_GUION_ANTES_DE_TAG = re.compile(r'(?m)^([ \t]*)—+[ \t]*(⟦H:[^⟧]+⟧)[ \t]*')
_PATRON_DESENVOLVER_EM_DIALOGO = re.compile(r'(?m)^(\s*(?:⟦H:[^⟧]+⟧\s*)?)<em>\s*(—[^<\n]+?)\s*</em>\s*$')
_PATRON_CONVERTIR_CITA_TRAS_INTRO_DICENDI = re.compile(
    r'(\b(?:dijo|pregunt[oó]|respondi[oó]|murmur[oó]|susurr[oó]|exclam[oó]|contest[oó]|replic[oó]|relat[oó])[^:\n]{0,65}:\s*)«([^»\n]{15,})»\.?\s*'
)
_PATRON_ENVOLVER_PENSAMIENTO_NO_ITALICO_CON_ATRIB = re.compile(
    r'(?:(?<=[.!?]\s)|(?<=^))([¡¿]?[A-ZÁÉÍÓÚ][^<>\n.!?]{8,140}?),\s*'
    r'((?:pens[oó]|reflexion[oó]|medit[oó]|cavil[oó]|se\s+dijo)\s+'
    r'[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?'
    r'(?:\s+(?:para\s+sus\s+adentros|para\s+s[ií](?:\s+mism[oa])?|en\s+silencio|interiormente))?\.)'
)
_PATRON_UNIR_PARRAFO_TRUNCADO = re.compile(
    r'([a-záéíóúñ]{2,})[ \t]*\n[ \t]*((?:«[^»\n]{1,25}»\s+)?[a-záéíóúñ][^\n]+)'
)
_PATRON_DESACOPLAR_RESPUESTAS_EFIMERAS_ALUCINADAS = re.compile(
    r'(?:⟦H:[^⟧]+⟧\s*)?—+\s*((?i:S[ií]|No))\s*—\s*(?i:respondi[oó]|afirm[oó]|confirm[oó]|dijo|revel[oó])\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?\.'
)
_PATRON_VOCAL_RESCUE_COLGADO = re.compile(
    r'(?m)^[ \t]*<em>([^<]+?)</em>[ \t]*(?:(⟦H:[^⟧]+⟧)[ \t]*)?—(?!—)[ \t]*((?:pregunt[oó]|dijo|exclam[oó]|murmur[oó]|cuestion[oó]|inquir[ií][oó]|averigu[oó])\s+[A-ZÁÉÍÓÚ][^.\n]+\.)'
)
_PATRON_ELIMINAR_ECO_NARRATIVO = re.compile(
    r'(—\s*([a-záéíóúñ]+)\s+([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)\.)[ \t]*\n+[ \t]*(?i:\2\s+\3\.)[ \t]*'
)
_PATRON_SEPARAR_DOS_PUNTOS_H_DIALOGO = re.compile(
    r':[ \t]*(?=(?:(?:⟦H:[^⟧]+⟧[ \t]*)?—+[ \t]*[¡¿A-ZÁÉÍÓÚ\.\w]|⟦H:[^⟧]+⟧[ \t]*«|«[^»\n]*[.!?¿¡]|«[ \t]*(?:S[íi]|No|\.\.\.|…)\.?»))'
)
_PATRON_DESACOPLAR_PENSAMIENTO_TRAS_SI = re.compile(r'(?:⟦H:[^⟧]+⟧\s*)?—+(S[íi]|No)\.\s+(Solo\s+[^—\n]+|Just\s+[^—\n]+)', re.IGNORECASE)
_PATRON_CONVERTIR_RESPUESTAS_EFIMERAS_CONSECUTIVAS = re.compile(r'(?<=\n)(?:⟦H:[^⟧]+⟧\s*)?—+(S[íi]|No)\.\s*—+(?:⟦H:[^⟧]+⟧\s*)?—+(\.\.\.|…)')
_PATRON_SEPARAR_STACKED_H_DIALOGO = re.compile(r'(?<=[.!?—])[ \t]+(?:—(?!—)[ \t]*)?(?=⟦H:[^⟧]+⟧[ \t]*—)')
_PATRON_SEPARAR_NARRATIVA_TRAS_GUION_CIERRE = re.compile(
    r'(—[^—\n]+?[.!?])[ \t]*—(?!—)[ \t]*(?![^\n]*—)((?:Toda?\s+clase\s+de\s+pensamientos|Todo\s+tipo\s+de\s+pensamientos|Tras\s+eso|[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?\s+(?:tamborile[oó]|observ[oó]|mir[oó]|asinti[oó]|sonri[oó]|frunci[oó]|hizo|intent[oó]|trat[oó]|dio|tom[oó]|sali[oó]|se\s+[a-záéíóúñ]+))[^—\n]+)'
)
_PATRON_CONVERTIR_DIALOGO_COMILLAS_A_GUIONES = re.compile(
    r'(?m)^\s*«([^»\n]+)»,?\s*((?:se\s+|le\s+)?[a-záéíóúñ]+)\s+(?:(⟦H:[^⟧]+⟧)\s*)?([A-ZÁÉÍÓÚ][^\n]+)$'
)
_PATRON_DESACOPLAR_MANCHAS_RESPUESTAS_EFIMERAS = re.compile(
    r'\s*(?:Las|The)\s+(?:manchas|gotas|marcas|runas|stains|drops)(?:\s+(?:de|of)\s+(?:humedad|agua|sangre|tinta|\w+)|\s+h[uú]medas)?\s+(?:formaron|trazaron|formed)\s+(?:un|una|a)?\s*«(S[íi]|No|Yes)\.?»\.?\s*',
    re.IGNORECASE
)
_PATRON_ACOTACION_RAYA_ESPURIA = re.compile(
    r'(—\s*(?:se\s+|le\s+)?[a-záéíóúñ]+(?:\s+(?:el\s+ceño|la\s+cabeza|la\s+voz|en\s+voz\s+baja))?)\s*—+\s*(?=[A-ZÁÉÍÓÚ][a-záéíóúñ]+)'
)
_PATRON_TITULO_TRIPLE_ASTERISCO = re.compile(r'\*{2,3}\s*([^*\n]+?)\s*\*{2,3}')
_PATRON_SPOKEN_COMILLAS_LATINAS = re.compile(
    r'(?m)^\s*«([^»\n]+)»\s*(?:—+\s*)?([A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?\s+(?:asinti[oó]|sonri[oó]|dijo|respondi[oó]|pregunt[oó]|añadi[oó]|murmur[oó]|susurr[oó]|exclam[oó]|frunci[oó]|mir[oó]|observ[oó])[^\n]*)$'
)
_PATRON_RAYA_ESPURIA_MITAD_ORACION = re.compile(
    r'(?<![:\n⟧!?])([ \t]+)—+\s*(?=[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?(?:\s+[a-záéíóúñ]+|[.,;:!?]))'
)
_PATRON_CIERRE_CORRUPTO_DIALOGO = re.compile(r'\s*—\.\s*(?=(?:\*|<em>|⟦P:))')
_PATRON_ASTERISCOS_PENSAMIENTO = re.compile(
    r'(?<!\*)(?<!\w)\*([^\s*\n](?:[^*\n]*?[^\s*\n])?)\*(?!\*)(?!\w)'
)
_RE_SPLIT_HTML_TAGS = re.compile(r'(<[^>]+>)')
_RE_PALABRAS_LEX = re.compile(r'[a-zA-ZáéíóúñÁÉÍÓÚÑ]+')


def _es_enfasis_asterisco_breve(contenido: str, match_completo: str, linea: str) -> bool:
    palabras = _RE_PALABRAS_LEX.findall(contenido)
    if not (1 <= len(palabras) <= 3):
        return False
    if contenido.startswith(('¡', '¿', '«', '"', '“', '—')) or any(c in contenido for c in ('?', '!', '¿', '¡')):
        return False
    if contenido[0].isupper() and contenido.endswith(('.', '…')):
        return False
    esta_incrustado = len(linea.strip()) > len(match_completo)
    es_termino_corto_minus = len(palabras) <= 2 and contenido[0].islower()
    return esta_incrustado or es_termino_corto_minus


def convertir_asteriscos_markdown_seguro(texto: str, *, marcar_enfasis_lexico: bool = False) -> str:
    """Convierte *...* Markdown a <em> (o <em class="enfasis-lexico">) solo fuera de etiquetas HTML."""
    if not texto or "*" not in texto:
        return texto
    partes = _RE_SPLIT_HTML_TAGS.split(texto)
    for idx in range(0, len(partes), 2):
        seg = partes[idx]
        if "*" not in seg:
            continue
        lineas_out = []
        for ln in seg.splitlines(keepends=True):
            if "*" not in ln:
                lineas_out.append(ln)
                continue
            cuerpo_ln = ln.rstrip("\r\n")
            salto = ln[len(cuerpo_ln):]

            def _reemp(m: re.Match, _ln: str = cuerpo_ln) -> str:
                contenido = m.group(1)
                if marcar_enfasis_lexico and _es_enfasis_asterisco_breve(contenido, m.group(0), _ln):
                    return f'<em class="enfasis-lexico">{contenido}</em>'
                return f"<em>{contenido}</em>"

            lineas_out.append(_PATRON_ASTERISCOS_PENSAMIENTO.sub(_reemp, cuerpo_ln) + salto)
        partes[idx] = "".join(lineas_out)
    return "".join(partes)
_PATRON_RAYA_TRAS_EM_COGNITIVO = re.compile(
    r'</em>[ \t]*—(?!—)[ \t]*(?=(?:frunci[oó]|pens[oó]|pensaba|reflexion[oó]|reflexionaba|medit[oó]|cavil[oó]|[A-ZÁÉÍÓÚ][a-záéíóúñ]+\s+(?:asinti[oó]|pens[oó])))'
)
_PATRON_DESACOPLAR_NARRATIVA_PENSAMIENTO = re.compile(
    r'(?m)^(\s*—[^—\n]+—\s*[^.\n]+?\.)\s+((?:Sin\s+embargo|No\s+obstante|Luego|Después|Entonces|Mientras|Ella|Él|[A-ZÁÉÍÓÚ][a-záéíóúñ]+)[^\n]*?(?:<em>|⟦P:))'
)
_VERBOS_NARRATIVOS_NO_HABLA = (
    r'(?:había|habían|fue|fueron|era|eran|estaba|estaban|sabía|conocía|tenía|podía|'
    r'quería|sentía|pensaba|creía|descubrió|determinó|empleaba|asintió|negó|tomó|'
    r'abrió|cerró|miró|observó|notó|vio|hizo|se\s+(?:esforzó|levantó|sentó|aclaró|quedó|puso))'
)
_PATRON_LEY_3A_UNIVERSAL = re.compile(
    rf'(?m)^[ \t]*—(?!—)[ \t]*([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?\s+{_VERBOS_NARRATIVOS_NO_HABLA}\b[^—\n]*)$'
)
_PATRON_SEPARAR_PREFACIO_INDIRECTO_DE_PENSAMIENTO = re.compile(
    r'([.!?…])\s+(?=[¡¿]?[A-ZÁÉÍÓÚ][^<>\n!?]*!,\s*«?\s*(?i:pens[oó]|medit[oó]|reflexion[oó]|se\s+dijo)\b)'
)
_PATRON_RESCATAR_MONOLOGO_EVALUATIVO_FALSO_DIALOGO = re.compile(
    r'(?m)^[—«]\s*([¡¿]?(?i:Definitivamente|Sin\s+duda|Resulta\s+evidente|Est[aá]\s+claro\s+que|Es\s+obvio\s+que|No\s+cabe\s+duda)[^—»\n]+?[!?])[—»]?\s*$'
    r'(?=\n+([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?\s+(?i:observ[oó]|observaba|mir[oó]|miraba|pens[oó]|pensaba|sinti[oó]|sent[íi]a|not[oó]|vio)\b))'
)
_PATRON_DESACOPLAR_ACCION_ENTRE_COMILLAS = re.compile(
    r'[,.]?\s*«?([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?\s+(?:tamborile[oó]|asinti[oó]|mir[oó]|observ[oó]|frunci[oó]|suspir[oó])[^»\n.]+)[»\.]*'
)
_PATRON_DESACOPLAR_PREGUNTAS_COMILLAS = re.compile(r'[,.]?\s*«(¿[^»\n]+?\?|Entonces\.\.\.\s*¿[^»\n]+?\?)»\.?')
_PATRON_NORMALIZAR_RESPUESTAS_EFIMERAS = re.compile(r'[,.]?\s*«+(S[íi]|Yes|No)\.?»+\.?', re.IGNORECASE)
_PATRON_NORMALIZAR_PUNTOS_SUSPENSIVOS_EFIMEROS = re.compile(r'[,.]?\s*(?:«(\.\.\.|…)»\.?|(?<=»)\s*(\.\.\.|…)(?=</em>|\s))')
_PATRON_NORMALIZAR_PENSAMIENTO_DIRECTO_CONCISO = re.compile(
    r'<em>([^<\n]{5,80}?[.!?])</em>', re.IGNORECASE
)
_PATRON_NORMALIZAR_ACOTACION_PROMETIO = re.compile(
    r'(?:⟦[^⟧]+⟧)?\s*«([^»\n]+)»\s*(?:⟦/[^⟧]+⟧)?,?\s*(prometi[oó]|dijo|asegur[oó]|declar[oó])\s+(?:solemne(?:mente)?\s+([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)|([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)\s+con\s+solemnidad)'
)
_PATRON_SEPARAR_NARRATIVA_INICIAL_PENSAMIENTOS = re.compile(
    r'(Toda?\s+clase\s+de\s+pensamientos\s+(?:inundaron|se\s+arremolinaron\s+en)\s+la\s+mente\s+de\s+[^\n.]+?\.)\s*(?:<em>)?'
)
_PATRON_ENVOLVER_MONOLOGO_EXTENSO = re.compile(
    r'(?m)^[«"]?\s*([¡¿]?[A-ZÁÉÍÓÚ][^\n]{1,60}?(?:debi[oó]\s+haber\s+notado|must\s+have\s+seen)[^\n]*?)[»"]?(?:</em>)?$'
)
