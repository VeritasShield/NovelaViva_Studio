"""
core/traduccion_composicional.py - Adaptación composicional universal de instituciones y reliquias (<= 350 LOC).
SRP: Traducción morfosintáctica y reversa de sectas, templos, órdenes y reliquias compuestas de 3 palabras.
"""

import logging
import re
from typing import Any, Dict

from core.repositorio_global import repositorio_global

logger = logging.getLogger("NovelaViva.TraduccionComposicional")
_LEXICO_CACHE: Dict[str, Any] = {"version": -1, "data": {}}

MAPA_TIPO_INSTITUCION: Dict[str, str] = {
    "church": "Iglesia",
    "order": "Orden",
    "cult": "Culto",
    "temple": "Templo",
    "sect": "Secta",
    "union": "Unión",
    "guild": "Gremio",
    "shrine": "Santuario",
    "cathedral": "Catedral",
    "covenant": "Pacto",
}

MAPA_SUSTANTIVO_INSTITUCION: Dict[str, str] = {
    "dome": "la Cúpula",
    "pestilence": "la Pestilencia",
    "truth": "la Verdad",
    "sun": "el Sol",
    "moon": "la Luna",
    "star": "la Estrella",
    "stars": "las Estrellas",
    "night": "la Noche",
    "storm": "la Tormenta",
    "light": "la Luz",
    "darkness": "la Oscuridad",
    "shadow": "la Sombra",
    "shadows": "las Sombras",
    "flame": "la Llama",
    "fire": "el Fuego",
    "blood": "la Sangre",
    "death": "la Muerte",
    "life": "la Vida",
    "earth": "la Tierra",
    "war": "la Guerra",
    "peace": "la Paz",
    "knowledge": "el Conocimiento",
    "wisdom": "la Sabiduría",
    "fate": "el Destino",
    "void": "el Vacío",
    "abyss": "el Abismo",
    "rot": "la Podredumbre",
    "decay": "la Descomposición",
}

PATRON_INSTITUCION_OF = re.compile(
    r'\b((?i:Church|Order|Cult|Temple|Sect|Union|Guild|Shrine|Cathedral|Covenant))\s+(?i:of)\s+(?:(?i:the)\s+)?([A-Z][a-z]+)\b'
)
PATRON_INSTITUCION_INV = re.compile(
    r'\b((?:[A-Z][a-z]+[\s-]+){1,3})(Union|Guild|Sect|Order|Church|Cult|Temple|Shrine|Cathedral|Covenant)\b'
)
PATRON_SPANGLISH_INSTITUCION_REP = re.compile(
    r'\b([A-Z][a-z]+)\s+(Secta|Iglesia|Orden|Uni[oó]n|Gremio|Culto|Templo)\s+de\s+([A-Z][a-z]+)\b'
)
PATRON_RELIQUIA_COMPUESTA_3W = re.compile(
    r'\b([A-Z][a-z]+)\s+([A-Z][a-z]+)\s+(Mirror|Sword|Stone|Orb|Crown|Altar|Grimoire|Seal|Chalice|Dagger|Spear|Bell)\b'
)


def _get_lexico_efectos_cached() -> Dict[str, Any]:
    ver = getattr(repositorio_global, "_version", 0)
    if ver > 0 and _LEXICO_CACHE["version"] == ver:
        return _LEXICO_CACHE["data"]
    try:
        lexico = repositorio_global.get_lexico_efectos()
        if ver > 0:
            _LEXICO_CACHE["version"] = ver
            _LEXICO_CACHE["data"] = lexico
        return lexico
    except Exception as err:
        logger.warning(f"No se pudo cargar léxico composicional desde repositorio_global: {err}")
        return {}


def _get_reliquias_compuestas_cfg() -> Dict[str, Any]:
    return _get_lexico_efectos_cached().get("reliquias_compuestas_universales", {})


def _traducir_reliquia_compuesta_match(match: re.Match) -> str:
    cfg = _get_reliquias_compuestas_cfg()
    nucleos = cfg.get("nucleos", {})
    susts = cfg.get("sustantivos_intermedios", {})
    mods = cfg.get("modificadores_iniciales", {})

    mod_raw = match.group(1).lower()
    sust_raw = match.group(2).lower()
    core_raw = match.group(3).lower()

    core_info = nucleos.get(core_raw, {})
    core_es = core_info.get("es", match.group(3))

    sust_info = susts.get(sust_raw, {})
    sust_es = sust_info.get("es", match.group(2))
    prep = sust_info.get("prep", "del")
    genero_sust = sust_info.get("genero", "m")

    mod_info = mods.get(mod_raw, {})
    mod_es = mod_info.get(genero_sust, mod_info.get("m", match.group(1)))

    return f"{core_es} {prep} {sust_es} {mod_es}"


def traducir_reliquias_compuestas(texto: str) -> str:
    """Traduce de forma 100% universal reliquias compuestas de 3 palabras en inglés usando SSOT global."""
    if not texto:
        return ""
    return PATRON_RELIQUIA_COMPUESTA_3W.sub(_traducir_reliquia_compuesta_match, texto)


def _get_instituciones_cfg() -> Dict[str, Any]:
    return _get_lexico_efectos_cached().get("instituciones_universales", {})


def _traducir_institucion_match(match: re.Match) -> str:
    cfg = _get_instituciones_cfg()
    tipos_cfg = cfg.get("tipos", {})
    sust_cfg = cfg.get("sustantivos", {})

    tipo = match.group(1).lower()
    sust = match.group(2).lower()
    tipo_esp = tipos_cfg.get(tipo, {}).get("es") or MAPA_TIPO_INSTITUCION.get(tipo, match.group(1))

    sust_esp = None
    if sust in sust_cfg and isinstance(sust_cfg[sust], dict):
        sust_esp = sust_cfg[sust].get("singular")
    elif sust in MAPA_SUSTANTIVO_INSTITUCION:
        sust_esp = MAPA_SUSTANTIVO_INSTITUCION[sust]

    if sust_esp:
        if sust_esp.startswith("el "):
            return f"{tipo_esp} del {sust_esp[3:]}"
        return f"{tipo_esp} de {sust_esp}"
    return f"{tipo_esp} de {match.group(2)}"


def _traducir_institucion_invertida_match(match: re.Match) -> str:
    cfg = _get_instituciones_cfg()
    tipos_cfg = cfg.get("tipos", {})
    part_cfg = cfg.get("participios_activos", {})
    sust_cfg = cfg.get("sustantivos", {})

    modificadores_raw = match.group(1).strip()
    tipo = match.group(2).lower()
    palabras_mod = [p for p in re.split(r'[\s-]+', modificadores_raw) if p]

    info_tipo = tipos_cfg.get(tipo, {})
    tipo_esp = info_tipo.get("es") or MAPA_TIPO_INSTITUCION.get(tipo, match.group(2))
    genero = info_tipo.get("genero", "f")

    prefijo_art = ""
    if len(palabras_mod) >= 2 and palabras_mod[0].lower() in ("the", "la", "el", "las", "los"):
        es_mayus_art = palabras_mod[0][0].isupper()
        if palabras_mod[0].lower() == "the":
            art_es = ("La " if genero == "f" else "El ") if es_mayus_art else ("la " if genero == "f" else "el ")
        else:
            art_es = f"{palabras_mod[0]} "
        prefijo_art = art_es
        palabras_mod = palabras_mod[1:]
        modificadores_raw = " ".join(palabras_mod)

    # Caso 1: Sustantivo Objeto + Participio Activo (-ing) + Institución
    if len(palabras_mod) == 2 and palabras_mod[1].lower() in part_cfg:
        obj_low = palabras_mod[0].lower()
        part_low = palabras_mod[1].lower()
        part_esp = part_cfg[part_low].get(genero, part_cfg[part_low].get("f", palabras_mod[1]))
        if obj_low in sust_cfg and isinstance(sust_cfg[obj_low], dict):
            obj_esp = sust_cfg[obj_low].get("plural", palabras_mod[0])
        else:
            obj_esp = palabras_mod[0]
        return f"{prefijo_art}{tipo_esp} {part_esp} {obj_esp}"

    # Caso 2: 1 Modificador Sustantivo + Institución
    if len(palabras_mod) == 1:
        sust = palabras_mod[0].lower()
        sust_esp = None
        if sust in sust_cfg and isinstance(sust_cfg[sust], dict):
            sust_esp = sust_cfg[sust].get("singular")
        elif sust in MAPA_SUSTANTIVO_INSTITUCION:
            sust_esp = MAPA_SUSTANTIVO_INSTITUCION[sust]
        if sust_esp:
            if sust_esp.startswith("el "):
                return f"{prefijo_art}{tipo_esp} del {sust_esp[3:]}"
            return f"{prefijo_art}{tipo_esp} de {sust_esp}"
        return f"{prefijo_art}{tipo_esp} de {palabras_mod[0]}"

    return f"{prefijo_art}{tipo_esp} de {modificadores_raw}"


def _reparar_spanglish_institucion_match(match: re.Match) -> str:
    mod1 = match.group(1)
    inst_es = match.group(2).lower()
    mod2 = match.group(3)
    mapa_inv_es_en = {
        "secta": "Sect",
        "iglesia": "Church",
        "orden": "Order",
        "unión": "Union",
        "union": "Union",
        "gremio": "Guild",
        "culto": "Cult",
        "templo": "Temple",
    }
    inst_en = mapa_inv_es_en.get(inst_es, "Sect")
    reconstruido = f"{mod1} {mod2} {inst_en}"
    return PATRON_INSTITUCION_INV.sub(_traducir_institucion_invertida_match, reconstruido)


_MAPA_ADJ_PLURAL_ES: Dict[str, str] = {
    "white": "Blancos", "black": "Negros", "red": "Rojos", "blue": "Azules",
    "green": "Verdes", "golden": "Dorados", "silver": "Plateados",
    "iron": "de Hierro", "blood": "de Sangre", "shadow": "de las Sombras",
    "dark": "Oscuros", "gray": "Grises", "grey": "Grises",
}
_MAPA_SUST_PLURAL_ES: Dict[str, str] = {
    "wolves": "Lobos", "ravens": "Cuervos", "eagles": "Águilas", "lions": "Leones",
    "knights": "Caballeros", "guards": "Guardias", "hunters": "Cazadores", "mages": "Magos",
}
_PATRON_CIUDAD_OFICIAL = re.compile(r'\b([A-Z][a-zñáéíóú]+)\s+City\b')
_PATRON_BANDA_PLURAL = re.compile(
    r'\b(White|Black|Red|Blue|Green|Golden|Silver|Iron|Blood|Shadow|Dark|Gray|Grey)\s+'
    r'(Wolves|Ravens|Eagles|Lions|Knights|Guards|Hunters|Mages)\b'
)


def adaptar_instituciones_y_reliquias(linea: str) -> str:
    """Aplica la traducción y reparación morfológica de instituciones, topónimos y reliquias."""
    if linea.startswith(("<svg", "<figure", "</figure")):
        return linea
    linea = PATRON_SPANGLISH_INSTITUCION_REP.sub(_reparar_spanglish_institucion_match, linea)
    linea = PATRON_INSTITUCION_OF.sub(_traducir_institucion_match, linea)
    linea = PATRON_INSTITUCION_INV.sub(_traducir_institucion_invertida_match, linea)
    linea = traducir_reliquias_compuestas(linea)
    linea = _PATRON_CIUDAD_OFICIAL.sub(r'Ciudad de \1', linea)
    linea = _PATRON_BANDA_PLURAL.sub(
        lambda m: f"{_MAPA_SUST_PLURAL_ES[m.group(2).lower()]} {_MAPA_ADJ_PLURAL_ES[m.group(1).lower()]}",
        linea,
    )
    if linea.startswith("#"):
        linea = re.sub(r'\bRites\s+and\s+Ceremonies\b', 'Ritos y Ceremonias', linea, flags=re.IGNORECASE)
    return linea

