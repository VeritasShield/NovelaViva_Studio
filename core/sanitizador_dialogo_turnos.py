"""
core/sanitizador_dialogo_turnos.py - Segmentación segura de turnos de diálogo y propagación ⟦H:id⟧ (<= 180 LOC).
Descompresión modular de core/sanitizador_comillas.py con helpers SSOT para rayas, acotaciones y `—:`.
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
_RE_SPLIT_ACOT_CONT = re.compile(r'—\.[ \t]+(?=(?:⟦H:|—))')
_RE_SPLIT_ACOT_NARR = re.compile(r'—\.[ \t]+(?=(?:⟦H:|[“"«¿¡]|[A-ZÁÉÍÓÚ][^—\n]+—))')
_RE_TAG_H_CUALQUIERA = re.compile(r'⟦H:[^⟧]+⟧')
_RE_LINEA_DIALOGO_CON_H = re.compile(r'^\s*(?:⟦H:[^⟧]+⟧\s*)?—')
_RE_RAYA_DOS_PUNTOS_SPLIT = re.compile(r'—:\s*(?=[¡¿A-ZÁÉÍÓÚ])')
_RE_TURNOS_SIN_PUNTOS = re.compile(
    r'([.!?]|</em>|(?<=\S)(?<!\*)\*(?!\*))[ \t]*(?:</em>|(?<=\S)(?<!\*)\*(?!\*)|<em>)?[ \t]*'
    r'(—(?!\s*[^—\n]+—)(?:\.\.\.|[A-ZÁÉÍÓÚ¡¿«"\']))'
)
_RE_TURNOS_CON_PUNTOS = re.compile(
    r'([.!?:]|</em>|(?<=\S)(?<!\*)\*(?!\*))[ \t]*(?:</em>|(?<=\S)(?<!\*)\*(?!\*)|<em>)?[ \t]*'
    r'(—(?!\s*[^—\n]+—)(?:\.\.\.|[A-ZÁÉÍÓÚ¡¿«"\']))'
)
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


def normalizar_raya_dos_puntos_dialogo(texto: str) -> str:
    """Divide `—:` en narración no dialogal, pero lo conserva intacto en líneas de diálogo habladas (RAE)."""
    if not texto or "—:" not in texto:
        return texto or ""
    lineas_out: List[str] = []
    for linea in texto.splitlines():
        if "—:" not in linea or _RE_LINEA_DIALOGO_CON_H.match(linea):
            lineas_out.append(linea)
        else:
            lineas_out.append(_RE_RAYA_DOS_PUNTOS_SPLIT.sub(":\n\n—", linea))
    resultado = "\n".join(lineas_out)
    if texto.endswith("\n") and not resultado.endswith("\n"):
        resultado += "\n"
    return resultado


def dividir_acotacion_con_propagacion_h(texto: str) -> str:
    """Divide incisos cerrados con `—.` solo ante `⟦P:`, `⟦H:` o nueva `—`, preservando continuaciones RAE."""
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

        pat_linea = _RE_SPLIT_ACOT_CONT if _RE_LINEA_DIALOGO_CON_H.match(linea) else _RE_SPLIT_ACOT_NARR
        lineas_res.append(pat_linea.sub(_reemp_acot, linea))
    resultado = "\n".join(lineas_res)
    if out.endswith("\n") and not resultado.endswith("\n"):
        resultado += "\n"
    return resultado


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
