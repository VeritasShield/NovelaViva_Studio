"""
NovelaViva Studio - Sistema de Arquetipos, Paleta de Color y CSS Alias
======================================================================
Módulo responsable de:
- Paleta arquetípica universal de 16 colores y emojis temáticos.
- Algoritmo de asignación de arquetipo único con deduplicación estricta.
- Deduplicación de paleta de colores para elencos extensos.
- Slugify, generación de css_alias y distancia de Levenshtein.
"""

import copy
import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger("NovelaViva.ArquetiposPaleta")

PALETA_ARQUETIPOS: List[Dict[str, str]] = [
    {"emoji": "☕", "texto": "#fde68a", "fondo": "rgba(180, 83, 9, 0.45)", "borde": "rgba(245, 158, 11, 0.4)", "arquetipo": "scholar"},
    {"emoji": "🩸", "texto": "#f87171", "fondo": "rgba(153, 27, 27, 0.45)", "borde": "rgba(239, 68, 68, 0.4)", "arquetipo": "hunter"},
    {"emoji": "🛡️", "texto": "#93c5fd", "fondo": "rgba(30, 58, 138, 0.45)", "borde": "rgba(96, 165, 250, 0.4)", "arquetipo": "knight"},
    {"emoji": "👑", "texto": "#6ee7b7", "fondo": "rgba(6, 78, 59, 0.45)", "borde": "rgba(16, 185, 129, 0.4)", "arquetipo": "noble"},
    {"emoji": "🔮", "texto": "#c084fc", "fondo": "rgba(88, 28, 135, 0.45)", "borde": "rgba(168, 85, 247, 0.4)", "arquetipo": "mystic"},
    {"emoji": "⚕️", "texto": "#5eead4", "fondo": "rgba(19, 78, 74, 0.45)", "borde": "rgba(45, 212, 191, 0.4)", "arquetipo": "healer"},
    {"emoji": "📺", "texto": "#38bdf8", "fondo": "rgba(12, 74, 110, 0.6)", "borde": "rgba(56, 189, 248, 0.4)", "arquetipo": "system"},
    {"emoji": "🗡️", "texto": "#fdba74", "fondo": "rgba(124, 45, 18, 0.45)", "borde": "rgba(234, 88, 12, 0.4)", "arquetipo": "blade"},
    {"emoji": "👁️", "texto": "#f472b6", "fondo": "rgba(131, 24, 67, 0.45)", "borde": "rgba(219, 39, 119, 0.4)", "arquetipo": "seer"},
    {"emoji": "📜", "texto": "#fed7aa", "fondo": "rgba(120, 53, 15, 0.45)", "borde": "rgba(217, 119, 6, 0.4)", "arquetipo": "scribe"},
    {"emoji": "🏹", "texto": "#a3e635", "fondo": "rgba(54, 83, 20, 0.45)", "borde": "rgba(101, 163, 13, 0.4)", "arquetipo": "ranger"},
    {"emoji": "⚡", "texto": "#facc15", "fondo": "rgba(113, 63, 18, 0.45)", "borde": "rgba(202, 138, 4, 0.4)", "arquetipo": "storm"},
    {"emoji": "🌙", "texto": "#cbd5e1", "fondo": "rgba(30, 41, 59, 0.55)", "borde": "rgba(148, 163, 184, 0.4)", "arquetipo": "shadow"},
    {"emoji": "🔥", "texto": "#fb923c", "fondo": "rgba(154, 52, 18, 0.45)", "borde": "rgba(234, 88, 12, 0.4)", "arquetipo": "pyro"},
    {"emoji": "❄️", "texto": "#a5f3fc", "fondo": "rgba(22, 78, 99, 0.45)", "borde": "rgba(6, 182, 212, 0.4)", "arquetipo": "frost"},
    {"emoji": "💎", "texto": "#e879f9", "fondo": "rgba(112, 26, 117, 0.45)", "borde": "rgba(192, 38, 211, 0.4)", "arquetipo": "gem"},
]

EMOJIS_EXTENDIDOS: List[str] = [
    "🗝️", "⚖️", "🎭", "🕯️", "🧭", "🃏", "🪞", "⚓", "🪐", "⏳",
    "🍷", "🎻", "🐺", "🦅", "🐉", "🐍", "🦇", "🦁", "🦊", "🦌",
    "🌟", "☄️", "🌪️", "🌊", "🍄", "🪶", "🥀", "💀", "🪓", "🏹",
    "⚔️", "💍", "👑", "🎩", "🧤", "🕶️", "🥽", "🔔", "🧿", "🎲",
    "♟️", "🎯", "🪕", "🏺", "🛡️", "🗡️", "🔮", "📜", "⚡", "🌙"
]


def slugify(texto: str) -> str:
    s = re.sub(r'[^\w\s-]', '', texto.lower()).strip()
    palabras = s.split()
    if len(palabras) >= 3:
        palabras_limpias = [w for w in palabras if w not in {"de", "del", "la", "el", "los", "las", "un", "una"}]
        if palabras_limpias:
            return "_".join(palabras_limpias)
    return re.sub(r'[-\s]+', '_', s)


def generar_css_alias(entidad_id: str) -> str:
    epitetos = {"espada", "lanza", "fuego", "hielo", "sombra", "sangre", "guerra", "muerte", "cielo", "abismo", "luz"}
    honorificos = {
        "lord", "lady", "sir", "conde", "condesa", "duque", "duquesa",
        "capitan", "capitán", "maestro", "maestra", "teacher", "master", "elder",
        "profesor", "profesora", "professor", "doctor", "doctora", "don", "doña",
        "steward", "mayordomo", "brother", "sister", "caballero", "erudito",
        "erudita", "cazador", "cazadora", "sanador", "sanadora", "vidente",
        "rey", "reina", "emperador", "principe", "princesa"
    }
    partes = [p for p in entidad_id.split("_") if p]
    if not partes:
        return "entidad"
    if len(partes) == 2 and partes[0].lower() in honorificos and partes[1].lower() in epitetos:
        return entidad_id
    if len(partes) > 1 and partes[0].lower() in honorificos:
        return partes[-1]
    return partes[0]


def distancia_edicion_levenshtein(s1: str, s2: str) -> int:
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
        v0, v1 = v1, [0] * (len2 + 1)
    return v0[len2]


def deduplicar_paleta_colores(db_personajes: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    colores_vistos: Dict[str, str] = {}
    modificado = False
    copia_db = copy.deepcopy(db_personajes)
    colores_ocupados = {
        p.get("color_texto").lower()
        for p in copia_db.values()
        if isinstance(p, dict) and p.get("color_texto")
    }

    for pid, pdata in copia_db.items():
        if not isinstance(pdata, dict):
            continue
        color = pdata.get("color_texto")
        if not color:
            continue
        color_low = color.lower()
        if color_low in colores_vistos:
            pid_previo = colores_vistos[color_low]
            nuevo_arq = next((
                arq for arq in PALETA_ARQUETIPOS
                if arq["texto"].lower() not in colores_ocupados
            ), None)
            if nuevo_arq:
                pdata["color_texto"] = nuevo_arq["texto"]
                pdata["color_fondo"] = nuevo_arq["fondo"]
                pdata["color_borde"] = nuevo_arq["borde"]
                colores_ocupados.add(nuevo_arq["texto"].lower())
                colores_vistos[nuevo_arq["texto"].lower()] = pid
                modificado = True
                logger.info(
                    f"Deduplicación de paleta: {pid} colisionaba con {pid_previo} ({color}); "
                    f"reasignado a {nuevo_arq['texto']}."
                )
        else:
            colores_vistos[color_low] = pid

    return copia_db, modificado


def asignar_arquetipo_unico(
    nombre: str,
    contexto: str,
    emojis_usados: Set[str],
    colores_usados: Set[str]
) -> Dict[str, str]:
    ctx = f"{nombre} {contexto}".lower()
    candidato: Optional[Dict[str, str]] = None

    if any(w in ctx for w in ["águila", "aguila", "eagle", "halcón", "halcon", "informando", "reportando", "reporting", "vigía"]):
        candidato = {"emoji": "🦅", "texto": "#94a3b8", "fondo": "rgba(30, 41, 59, 0.6)", "borde": "rgba(148, 163, 184, 0.45)", "arquetipo": "scout"}
    elif any(w in ctx for w in ["brujo", "hechicero", "nigromante", "warlock", "sorcerer", "necromancer", "bastón", "cane"]):
        candidato = {"emoji": "🐍", "texto": "#3dd648", "fondo": "rgba(185, 28, 28, 0.45)", "borde": "rgba(239, 68, 68, 0.4)", "arquetipo": "warlock"}
    elif any(w in ctx for w in ["té", "taza", "libro", "librería", "libreria", "lectura", "librero", "book", "tea", "scholar"]):
        candidato = PALETA_ARQUETIPOS[0]
    elif any(w in ctx for w in ["sangre", "cazador", "cazadora", "asesino", "herida", "garras", "hunter", "blood", "beast", "bestia"]):
        candidato = PALETA_ARQUETIPOS[1]
    elif any(w in ctx for w in ["guardia", "caballero", "soldado", "escudo", "capitán", "capitan", "guard", "knight", "soldier"]):
        candidato = PALETA_ARQUETIPOS[2]
    elif any(w in ctx for w in ["noble", "duque", "conde", "príncipe", "principe", "reina", "oro", "riqueza", "lady"]):
        candidato = PALETA_ARQUETIPOS[3]
    elif any(w in ctx for w in ["mago", "maga", "místico", "mistico", "arcano", "hechizo", "culto", "ritual", "mage", "mystic"]):
        candidato = PALETA_ARQUETIPOS[4]
    elif any(w in ctx for w in ["doctor", "médico", "medico", "curandero", "enfermera", "sanador", "healer"]):
        candidato = PALETA_ARQUETIPOS[5]
    elif any(w in ctx for w in ["meteorológico", "meteorologico", "noticias", "radio", "televisión", "tv", "broadcast"]):
        candidato = PALETA_ARQUETIPOS[6]
    elif any(w in ctx for w in ["espada", "acero", "hoja", "filo", "sword", "blade"]):
        candidato = PALETA_ARQUETIPOS[7]

    colores_usados_low = {str(c).lower() for c in colores_usados if c}

    if candidato and candidato["emoji"] not in emojis_usados and candidato["texto"].lower() not in colores_usados_low:
        emojis_usados.add(candidato["emoji"])
        colores_usados.add(candidato["texto"].lower())
        return dict(candidato)

    offset = len(colores_usados) or len(emojis_usados)
    for idx in range(len(PALETA_ARQUETIPOS)):
        arq = PALETA_ARQUETIPOS[(idx + offset) % len(PALETA_ARQUETIPOS)]
        if arq["emoji"] not in emojis_usados and arq["texto"].lower() not in colores_usados_low:
            emojis_usados.add(arq["emoji"])
            colores_usados.add(arq["texto"].lower())
            return dict(arq)

    idx_libre = len(colores_usados)
    hue = int((idx_libre * 137.5) % 360)
    color_texto = ""
    niveles_hsl = ((85, 75), (75, 65), (90, 80), (65, 55), (80, 70))
    for sat, light in niveles_hsl:
        for paso in range(360):
            cand_hue = int(((idx_libre + paso) * 137.5) % 360)
            cand_color = f"hsl({cand_hue}, {sat}%, {light}%)"
            if cand_color.lower() not in colores_usados_low:
                hue, color_texto = cand_hue, cand_color
                break
        if color_texto:
            break
    if not color_texto:
        color_texto = f"#{((idx_libre * 2654435761) & 0xFFFFFF):06x}"

    color_fondo = f"hsla({hue}, 70%, 15%, 0.45)"
    color_borde = f"hsla({hue}, 80%, 45%, 0.4)"

    emoji_candidato = None
    for em in EMOJIS_EXTENDIDOS:
        if em not in emojis_usados:
            emoji_candidato = em
            break

    if not emoji_candidato:
        runas = ["᚛", "᚜", "ᚠ", "ᚢ", "ᚦ", "ᚨ", "ᚱ", "ᚲ", "ᚷ", "ᚹ", "ᚺ", "ᚾ", "ᛁ", "ᛃ", "ᛈ", "ᛇ", "ᛉ", "ᛊ", "ᛏ", "ᛒ", "ᛖ", "ᛗ", "ᛚ", "ᛜ", "ᛞ", "ᛟ"]
        for r in runas:
            if r not in emojis_usados:
                emoji_candidato = r
                break

    if not emoji_candidato:
        emoji_candidato = f"👤_{idx_libre}"

    emojis_usados.add(emoji_candidato)
    colores_usados.add(color_texto)

    return {
        "emoji": emoji_candidato,
        "texto": color_texto,
        "fondo": color_fondo,
        "borde": color_borde,
        "arquetipo": "extra"
    }

