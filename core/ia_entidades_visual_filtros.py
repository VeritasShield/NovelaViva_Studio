"""
core/ia_entidades_visual_filtros.py - Constantes, truncado limpio por palabra y filtros ES/EN (<= 160 LOC).
Módulo puro sin dependencias de UI ni términos específicos de ninguna novela.
"""

import re
import unicodedata
from typing import Any, Tuple

MAX_CHARS_VISUAL_BASE: int = 220
MAX_CHARS_ATUENDO_HABITUAL: int = 140
MAX_CHARS_EVENTO_VISUAL: int = 120
MAX_EVENTOS_VISUALES: int = 8
MAX_CHARS_GLOSARIO_VISUAL_PERSONAJE: int = 80
MAX_CHARS_GLOSARIO_ATUENDO_PERSONAJE: int = 70
MAX_CHARS_GLOSARIO_VISUAL_SITIO: int = 90

_RE_HTML = re.compile(r'<[^>]+>')
_RE_CTRL = re.compile(r'[\x00-\x1f\x7f]+')
_RE_PLACEHOLDER = re.compile(
    r'^(?:personaje detectado|nuevo personaje|entidad|sin descripcion|ninguno|n/?a|desconocido|personaje rescatado)\b'
)
_RE_EFIMERO = re.compile(
    r'sangrado nasal|hemorragia nasal|nariz sangr|sangrando ligeramente|rasguno(?:s)? leve|moreton(?:es)?|hematoma|'
    r'golpe reciente|herida leve|cortada leve|bajo la lluvia|empapad[oa]|mojad[oa]|calad[oa] hasta los huesos|'
    r'cubiert[oa] de (?:lluvia|barro|polvo|lodo|nieve)|manchad[oa] de (?:barro|tierra|polvo|salsa|vino)|sucio de barro|'
    r'ropa sucia|sudor|sudando|lagrimas|llorando|ojos llorosos|temblando|sonrojad[oa]|palid[oa] por el susto|'
    r'con el ceno fruncido|sonriendo|frunciendo|mirando hacia|sosteniendo un[ao]? (?:taza|vaso|hoja|carta|pluma|linterna)|'
    r'ropa rasgada temporal|temporalmente|momentaneamente|por un instante|en ese momento'
)
_RE_ATUENDO_SITUACIONAL = re.compile(
    r'\b(?:traje de bano|banador(?:es)?|bikini|biquini|pijama(?:s)?|camison|bata(?: de (?:bano|hospital|casa|seda))?|'
    r'disfraz(?:ado)?|mascara de fiesta|traje de gala|vestido de gala|esmoquin|smoking|'
    r'ropa (?:mojada|empapada|rasgada|rota|sucia|manchada|de dormir|de playa|interior)|'
    r'toalla|desnud[oa]|semidesnud[oa]|swimsuit|swimwear|bathing suit|pajamas|pyjamas|'
    r'nightgown|bathrobe|disguise|gala (?:dress|suit|attire)|tuxedo|hospital gown|'
    r'wet clothes|soaked clothes|torn clothes|muddy clothes|towel)\b'
)
_RE_ESCENA_ATUENDO_O_ENTORNO = re.compile(
    r'\b(?:traje de bano|banador(?:es)?|bikini|biquini|armadura|tunica|vestido|traje|uniforme|'
    r'abrigo|capa|chaqueta|gabardina|camisa|pantalon(?:es)?|falda|pijama(?:s)?|bata|disfraz|'
    r'kimono|hanfu|sudadera|sueter|chaleco|viste|vestid[oa]|lleva puest[oa]|ataviad[oa]|'
    r'swimsuit|swimwear|armor|robe|dress|suit|uniform|coat|cloak|pajamas|wearing|'
    r'playa|piscina|alberca|orilla del mar|oleaje|ducha|banera|tina|aguas termales|'
    r'onsen|sauna|cama|dormitorio|sabanas|hospital|quirofano|'
    r'beach|pool|shower|bathtub|hot spring|bedroom)\b'
)
_RE_RASGO_ADQUIRIDO = re.compile(
    r'\b(?:cicatriz|cicatrices|quemadura(?:s)?|protesis|amputa[a-z]*|manco|tuerto|cojera|'
    r'tatuaje(?:s)?|sello|marca|ojo faltante|brazo mecanico|pierna mecanica|'
    r'herida permanente|vendaje permanente|perdida de|'
    r'scar(?:s)?|burn(?:s)?|prosthetic|tattoo(?:s)?|missing eye|mechanical arm)\b'
)


def normalizar_texto_visual(texto: Any) -> str:
    """Normaliza NFKD sin tildes, minúsculas y espacios colapsados para comparar/deduplicar."""
    nfkd = unicodedata.normalize("NFKD", str(texto or ""))
    sin_tildes = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r'\s+', ' ', sin_tildes).strip().lower()


def truncar_por_palabras(texto: str, max_chars: int) -> Tuple[str, bool]:
    """Trunca respetando límites de palabra/cláusula; nunca corta un token a mitad."""
    limpio = str(texto or "")
    if len(limpio) <= max_chars:
        return limpio, False
    limite = max(1, max_chars - 3)
    corte = limpio[:limite]
    if limite < len(limpio) and not limpio[limite].isspace() and " " in corte:
        prefijo, _ = corte.rsplit(" ", 1)
        if len(prefijo) >= int(limite * 0.45):
            corte = prefijo
    corte = corte.rstrip(" ,;:-–—(.…")
    if not corte:
        corte = limpio[:limite].rstrip(" .…")
    return f"{corte}...", True


def limpiar_descripcion_visual_con_flag(
    valor: Any, max_chars: int = MAX_CHARS_VISUAL_BASE,
) -> Tuple[str, bool]:
    """Elimina HTML/control, colapsa espacios y trunca por palabra devolviendo (texto, fue_truncado)."""
    limpio = _RE_CTRL.sub(" ", _RE_HTML.sub(" ", str(valor or "")))
    limpio = re.sub(r'\s+', ' ', limpio).strip()
    return truncar_por_palabras(limpio, max_chars)


def limpiar_descripcion_visual(valor: Any, max_chars: int = MAX_CHARS_VISUAL_BASE) -> str:
    """Elimina HTML/control, colapsa espacios y trunca de forma limpia por palabra."""
    return limpiar_descripcion_visual_con_flag(valor, max_chars)[0]


def es_detalle_visual_efimero(texto: Any) -> bool:
    """True si el detalle es vacío, placeholder o un estado transitorio de un solo capítulo."""
    norm = normalizar_texto_visual(texto)
    if len(norm) < 6 or _RE_PLACEHOLDER.match(norm):
        return True
    return bool(_RE_EFIMERO.search(norm))


def es_atuendo_situacional_o_efimero(texto: Any) -> bool:
    """True si el atuendo es vacío, efímero o vestimenta temporal/situacional (playa, pijama, gala, etc.)."""
    if es_detalle_visual_efimero(texto):
        return True
    return bool(_RE_ATUENDO_SITUACIONAL.search(normalizar_texto_visual(texto)))


def escena_omite_atuendo_habitual(escena_norm: str, pie_norm: str = "") -> bool:
    """True cuando la escena ya especifica ropa o transcurre en un entorno situacional incompatible."""
    combinado = f"{escena_norm} {pie_norm}".strip()
    if not combinado:
        return False
    return bool(_RE_ESCENA_ATUENDO_O_ENTORNO.search(combinado))


def es_rasgo_adquirido_evolutivo(texto_norm: str) -> bool:
    """True para marcas/lesiones permanentes adquiridas que pertenecen a `rasgos_evolutivos`."""
    return bool(_RE_RASGO_ADQUIRIDO.search(texto_norm))
