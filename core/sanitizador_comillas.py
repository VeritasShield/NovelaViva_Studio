"""
core/sanitizador_comillas.py - Conversión universal de comillas inglesas a rayas y comillas multipárrafo (<= 350 LOC).
"""

from functools import lru_cache
from pathlib import Path
import re
from typing import List, Set
import unicodedata

from core.nlp_lexico_dialogo import VERBOS_GESTO_REACCION
from core.repositorio_global import repositorio_global


def _sin_tildes(txt: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", txt) if unicodedata.category(c) != "Mn")


@lru_cache(maxsize=1)
def _obtener_regex_verbos_habla_ssot() -> re.Pattern:
    """Compila el patrón de verbos dicendi y gesto desde SSOT global_db/verbos_dialogo.json."""
    global_db_dir = Path(__file__).resolve().parent.parent / "global_db"
    if not getattr(repositorio_global, "_inicializado", False):
        repositorio_global.inicializar(global_db_dir)
    verbos_cfg = repositorio_global.get_verbos_dialogo() or {}
    formas_es: Set[str] = set()
    for lista in (verbos_cfg.get("categorias") or {}).values():
        if isinstance(lista, list):
            for v in lista:
                v_str = str(v).strip().lower()
                if v_str:
                    formas_es.add(v_str)
                    formas_es.add(_sin_tildes(v_str))
    for v_g in VERBOS_GESTO_REACCION:
        v_str = str(v_g).strip().lower()
        if v_str:
            formas_es.add(v_str)
            formas_es.add(_sin_tildes(v_str))

    partes: List[str] = [re.escape(v) for v in sorted(formas_es, key=len, reverse=True)]
    raices_en = (verbos_cfg.get("morfologia") or {}).get("ingles", {}).get("raices_verbos_habla", [])
    for raiz in raices_en:
        r_str = str(raiz).strip().lower()
        if not r_str:
            continue
        stem = r_str[:-1] if r_str.endswith("i") and len(r_str) > 2 else r_str
        partes.append(rf"{re.escape(stem)}(?:ied|ies|ed|d|ing|es|s)?")
    if not partes:
        partes = ["said", "asked", "dijo", "pregunt[oó]"]
    return re.compile(rf"\b(?:{'|'.join(partes)})\b", re.IGNORECASE)


_RE_SPLIT_P_TRAS_RAYA = re.compile(r'—\.\s*(?=⟦P:)')
_RE_SPLIT_ACOT_CONT = re.compile(r'—\.[ \t]+(?=(?:⟦H:|[“"«¿¡]|[A-ZÁÉÍÓÚ][^—\n]+—))')
_RE_TAG_H_CUALQUIERA = re.compile(r'⟦H:[^⟧]+⟧')
_RE_TURNOS_SIN_PUNTOS = re.compile(
    r'([.!?]|</em>|(?<=\S)(?<!\*)\*(?!\*))[ \t]*(?:</em>|(?<=\S)(?<!\*)\*(?!\*)|<em>)?[ \t]*'
    r'(—(?!\s*[^—\n]+—)(?:\.\.\.|[A-ZÁÉÍÓÚ¡¿«"\']))'
)
_RE_TURNOS_CON_PUNTOS = re.compile(
    r'([.!?:]|</em>|(?<=\S)(?<!\*)\*(?!\*))[ \t]*(?:</em>|(?<=\S)(?<!\*)\*(?!\*)|<em>)?[ \t]*'
    r'(—(?!\s*[^—\n]+—)(?:\.\.\.|[A-ZÁÉÍÓÚ¡¿«"\']))'
)


def dividir_acotacion_con_propagacion_h(texto: str) -> str:
    """Divide incisos cerrados con `—.` propagando `⟦H:id⟧` sin anteponer raya antes de tags `⟦H:...⟧`."""
    if not texto or "—." not in texto:
        return texto or ""
    out = _RE_SPLIT_P_TRAS_RAYA.sub('.\n\n', texto)
    lineas_res: List[str] = []
    for linea in out.splitlines():
        if "—." not in linea:
            lineas_res.append(linea)
            continue

        def _reemp_acot(m: re.Match) -> str:
            resto = linea[m.end():]
            if resto.startswith("⟦H:"):
                return ".\n\n"
            tags_prev = _RE_TAG_H_CUALQUIERA.findall(linea[:m.start()])
            tag_h = tags_prev[-1] if tags_prev else ""
            if resto.startswith("—"):
                return f".\n\n{tag_h} " if tag_h else ".\n\n"
            return f".\n\n{tag_h} —" if tag_h else ".\n\n—"

        lineas_res.append(_RE_SPLIT_ACOT_CONT.sub(_reemp_acot, linea))
    resultado = "\n".join(lineas_res)
    if out.endswith("\n") and not resultado.endswith("\n"):
        resultado += "\n"
    return resultado


_RE_ACOT_SUJETO_TERCERA = re.compile(
    r'^(?:[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?|(?:El|La|Sus|Su)\s+[a-záéíóúñ]+)\s+'
    r'(?:(?:se|le|les|lo|la)\s+)?'
    r'(?:baj[oó]|inclin[oó]|rasc[oó]|alz[oó]|levant[oó]|mir[oó]|observ[oó]|volvi[oó]|gir[oó]|abri[oó]|cerr[oó]|'
    r'dej[oó]|tom[oó]|sac[oó]|dio|puso|asinti[oó]|sonri[oó]|suspir[oó]|frunci[oó]|camin[oó]|avanz[oó]|retrocedi[oó]|'
    r'inspir[oó]|exhal[oó]|apoy[oó]|sacudi[oó]|hizo|apret[oó]|extendi[oó]|cruz[oó]|llev[oó]|[a-záéíóúñ]+)\b'
)
_RE_VERBOS_ACCION_TERCERA = re.compile(
    r'\b(?:baj[oó]|inclin[oó]|rasc[oó]|alz[oó]|levant[oó]|mir[oó]|observ[oó]|volvi[oó]|gir[oó]|abri[oó]|cerr[oó]|'
    r'dej[oó]|tom[oó]|sac[oó]|dio|puso|asinti[oó]|sonri[oó]|suspir[oó]|frunci[oó]|camin[oó]|avanz[oó]|retrocedi[oó]|'
    r'inspir[oó]|exhal[oó]|apoy[oó]|sacudi[oó]|hizo|apret[oó]|extendi[oó]|cruz[oó]|llev[oó])\b',
    re.IGNORECASE,
)
_RE_COLA_MULTIORACION = re.compile(r'[.!?][ \t]+(?:[¡¿A-ZÁÉÍÓÚ]|⟦FX:)')


def _es_acotacion_narrativa_tercera(cola: str) -> bool:
    """True cuando el texto tras `—` inicia como acción narrativa/acotación en 3ra persona (sin comillas de habla)."""
    c = (cola or "").strip()
    if not c or c[0] in '¿¡«"\'“—.':
        return False
    m = _RE_ACOT_SUJETO_TERCERA.match(c)
    if not m:
        return False
    pref = c[:min(len(c), 70)]
    return bool(_RE_VERBOS_ACCION_TERCERA.search(pref) or _obtener_regex_verbos_habla_ssot().search(pref))


def _es_cola_narrativa_multioracion_o_fx(cola: str) -> bool:
    """True si la cola narrativa contiene 2+ oraciones o marcadores FX/HTML narrativos."""
    return bool("⟦FX:" in cola or "<span" in cola or _RE_COLA_MULTIORACION.search(cola))


def dividir_turnos_raya_preservando_h(texto: str, incluir_dos_puntos: bool = False) -> str:
    """Separa turnos `—` tras puntuación terminal propagando `⟦H:id⟧` sin clonar sobre narrativa en 3ra persona."""
    if not texto or "—" not in texto:
        return texto or ""
    patron = _RE_TURNOS_CON_PUNTOS if incluir_dos_puntos else _RE_TURNOS_SIN_PUNTOS
    lineas_res: List[str] = []
    for linea in texto.splitlines():
        if "—" not in linea:
            lineas_res.append(linea)
            continue

        def _reemp_turno(m: re.Match) -> str:
            cola_tras_raya = linea[m.start(2) + 1:].lstrip()
            if _es_acotacion_narrativa_tercera(cola_tras_raya):
                if _es_cola_narrativa_multioracion_o_fx(cola_tras_raya):
                    return f"{m.group(1)}\n\n{m.group(2)[1:]}"
                return m.group(0)
            tags_prev = _RE_TAG_H_CUALQUIERA.findall(linea[:m.start()])
            tag_h = tags_prev[-1] if tags_prev else ""
            pref = f"{tag_h} " if tag_h else ""
            return f"{m.group(1)}\n\n{pref}{m.group(2)}"

        lineas_res.append(patron.sub(_reemp_turno, linea))
    resultado = "\n".join(lineas_res)
    if texto.endswith("\n") and not resultado.endswith("\n"):
        resultado += "\n"
    return resultado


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

    # Desacoplar acotación narrativa terminada en raya-punto pegada a pensamiento o nuevo turno de diálogo
    texto = dividir_acotacion_con_propagacion_h(texto)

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
            r'^[“"”«]\s*([^”"“»\n]+?)\s*[,]?\s*[”"“»]\s*(,)?\s*(?:—\s*)?([a-zA-ZáéíóúñÁÉÍÓÚÑ]+.*)$',
            linea_limpia
        )
        if m_acot_final:
            habla = m_acot_final.group(1).strip()
            coma_post = m_acot_final.group(2) or ""
            acotacion = m_acot_final.group(3).strip()
            tiene_modificador_interno = bool(re.search(
                r'\b(?:to\s+(?:himself|herself|themselves|oneself)|internally|silently|'
                r'para\s+s[ií](?:\s+mism[oa])?|para\s+sus\s+adentros|interiormente|en\s+silencio)\b',
                acotacion,
                re.IGNORECASE
            ))
            tiene_verbo_habla = bool(_obtener_regex_verbos_habla_ssot().search(acotacion)) and not tiene_modificador_interno
            if not tiene_verbo_habla:
                if habla.endswith(('!', '?', '.')):
                    lineas_convertidas.append(f"—{habla}\n\n{acotacion}")
                    continue
                else:
                    lineas_convertidas.append(f"«{habla}»{coma_post} {acotacion}")
                    continue
            lineas_convertidas.append(f"—{habla} —{acotacion}")
            continue

        # Regla 3: Diálogo entrecomillado autónomo o aislado
        if re.match(r'^«\s*(?:S[íi]\.?|Yes\.?|No\.?|\.\.\.|…)\s*»\.?$', linea_limpia, re.IGNORECASE):
            lineas_convertidas.append(linea_limpia)
            continue
        m_lat_cerrado = re.match(r'^«\s*([^»\n]+?)\s*»\s*([.!?]?)$', linea_limpia)
        if m_lat_cerrado:
            habla = m_lat_cerrado.group(1).strip()
            lineas_convertidas.append(f"—{habla}{m_lat_cerrado.group(2)}")
            continue
        m_aislado = re.match(r'^[“"”]\s*([^”"“\n]+?)\s*[”"“]?$', linea_limpia)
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
        abiertas_lat = p_strip.count("«") - p_strip.count("»")
        tiene_apertura = (abiertas_tip > 0) or (abiertas_rect == 1) or (abiertas_lat > 0)
        tiene_cierre_final = bool(re.search(r'[”"»]\s*$', p_strip)) and not tiene_apertura

        if tiene_apertura and not tiene_cierre_final and (i + 1 < len(parrafos)):
            sig = parrafos[i + 1].strip()
            if sig.startswith(('“', '"', '«')):
                sig_limpio = re.sub(r'^[“"«]\s*', '', sig)
                p_unido = f"{p_strip}\n\n{sig_limpio}"
                parrafos[i + 1] = p_unido
                i += 1
                continue

        nuevos_parrafos.append(p)
        i += 1

    return "\n\n".join(nuevos_parrafos)
