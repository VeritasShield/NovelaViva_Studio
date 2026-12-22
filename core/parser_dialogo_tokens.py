"""
core/parser_dialogo_tokens.py - Resolución segura de tokens nominales únicos en acotaciones (<= 120 LOC).
"""

import re
import unicodedata
from typing import Any, Callable, Dict, Set, Tuple

_STOPWORDS_TOKENS_PERSONAJE = frozenset({
    "lord", "lady", "sr", "sra", "srta", "don", "dona", "maestro", "maestra",
    "master", "captain", "capitan", "capitana", "doctor", "doctora", "profesor",
    "profesora", "professor", "padre", "madre", "father", "mother", "hermano",
    "hermana", "brother", "sister", "joven", "viejo", "vieja", "anciano",
    "anciana", "elder", "dueno", "duena", "owner", "senor", "senora", "senorita",
    "conde", "condesa", "duque", "duquesa", "principe", "princesa", "prince",
    "princess", "king", "queen", "reina", "general", "oficial", "guardia",
    "guard", "caballero", "knight", "sacerdote", "mago", "mage", "witch",
    "bruja", "cazador", "cazadora", "hunter", "mercader", "merchant", "cliente",
    "customer", "para", "como", "sobre", "entre", "desde", "hasta", "pero",
    "todo", "toda", "este", "esta", "otro", "otra", "aqui", "alla", "then",
    "that", "this", "with", "from", "into", "over", "they", "them", "their",
    "negro", "negra", "blanco", "blanca", "rojo", "roja", "azul", "verde", "gris",
    "oscuro", "oscura", "dorado", "dorada", "plateado", "plateada", "carmesi",
    "rosa", "sombra", "sangre", "noche", "black", "white", "dark", "crimson",
    "shadow", "night", "blood", "rose", "wolf", "iron", "gold", "silver",
})

_RE_TOKEN_ALFA = re.compile(r'[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{4,}')
_RE_ARTICULO_PREVIO = re.compile(r'\b(?:el|la)\s+$', re.IGNORECASE)


def _normalizar_token(token: str) -> str:
    nfkd = unicodedata.normalize("NFKD", token)
    ascii_tok = "".join(c for c in nfkd if not unicodedata.combining(c))
    return ascii_tok.lower().strip()


def extraer_tokens_unicos_personajes(db_personajes: Dict[str, Any]) -> Dict[str, str]:
    """Devuelve {token_ascii_normalizado: pid} solo para tokens alfabéticos >=4 chars de dueño único."""
    if not isinstance(db_personajes, dict):
        return {}
    owners: Dict[str, Set[str]] = {}
    for pid, pdata in db_personajes.items():
        if not isinstance(pdata, dict):
            continue
        fuentes = [str(pdata.get("nombre", "") or ""), str(pdata.get("nombre_mostrar", "") or "")]
        alias = pdata.get("alias", [])
        if isinstance(alias, list):
            fuentes.extend(str(a or "") for a in alias)
        for fuente in fuentes:
            for tok in _RE_TOKEN_ALFA.findall(fuente):
                t_norm = _normalizar_token(tok)
                if len(t_norm) < 4 or not t_norm.isalpha() or t_norm in _STOPWORDS_TOKENS_PERSONAJE:
                    continue
                owners.setdefault(t_norm, set()).add(pid)
    return {tok: next(iter(pids)) for tok, pids in owners.items() if len(pids) == 1}


def resolver_token_unico_en_acotacion(
    acotacion: str,
    target_pid: str,
    db_personajes: Dict[str, Any],
    badge_html: str,
    dialogo_nlp: Any,
    esta_dentro_badge_fn: Callable[[str, int, int], bool],
) -> Tuple[str, Any]:
    """Reemplaza en `acotacion` un token único (ej. apellido) que pertenezca exclusivamente a `target_pid`."""
    if not acotacion or not target_pid or not badge_html:
        return acotacion, None
    unicos = extraer_tokens_unicos_personajes(db_personajes)
    if not unicos:
        return acotacion, None

    for m in _RE_TOKEN_ALFA.finditer(acotacion):
        tok_norm = _normalizar_token(m.group(0))
        if unicos.get(tok_norm) != target_pid:
            continue
        ini, fin = m.span()
        if esta_dentro_badge_fn(acotacion, ini, fin):
            continue
        if dialogo_nlp.es_objeto_preposicional(acotacion, ini, fin):
            continue
        m_art = _RE_ARTICULO_PREVIO.search(acotacion[:ini])
        if m_art:
            ini = m_art.start()
        nueva = acotacion[:ini] + badge_html + acotacion[fin:]
        nueva = re.sub(r'[ \t]{2,}', ' ', nueva)
        return nueva, target_pid

    return acotacion, None
