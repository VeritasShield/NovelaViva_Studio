"""
core/ia_glosario_matching.py - Matching universal EN<->ES de sitios y tokens únicos de personajes (<= 220 LOC).
Reutiliza `extraer_tokens_unicos_personajes` de `core.parser_dialogo_tokens` (DRY, cero duplicación).
Aplica guarda anti-falso-positivo (determinante definido/posesivo o dueño activo) en fallbacks por sustantivo de lugar.
"""

import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import unicodedata

from core.parser_dialogo_tokens import extraer_tokens_unicos_personajes

_GRUPOS_SUSTANTIVOS_LUGAR: Tuple[Tuple[str, ...], ...] = (
    ("libreria", "bookstore", "bookshop"), ("taberna", "posada", "tavern", "inn"),
    ("biblioteca", "library"), ("academia", "escuela", "academy", "school"),
    ("templo", "iglesia", "catedral", "temple", "church", "cathedral"), ("torre", "tower"),
    ("palacio", "castillo", "palace", "castle"), ("bosque", "forest", "woods"),
    ("puerto", "muelle", "port", "harbor", "harbour", "dock"), ("hospital", "clinica", "clinic"),
    ("oficina", "despacho", "office", "study"), ("mansion", "villa", "estate", "manor"),
    ("mercado", "plaza", "market", "square"), ("gremio", "cuartel", "guild", "headquarters"),
    ("laboratorio", "laboratory", "lab"), ("prision", "mazmorra", "calabozo", "prison", "dungeon"),
    ("cafeteria", "cafe", "coffeehouse"), ("callejon", "alley", "alleyway"),
    ("taller", "forja", "workshop", "forge", "smithy"), ("farmacia", "botica", "pharmacy", "apothecary"),
    ("panaderia", "bakery"), ("teatro", "theater", "theatre"), ("museo", "museum"),
    ("estacion", "station"), ("puente", "bridge"), ("jardin", "garden"),
    ("cueva", "caverna", "cave", "cavern"), ("aldea", "pueblo", "village", "town"),
    ("restaurante", "restaurant"), ("hotel",), ("almacen", "bodega", "warehouse"),
    ("santuario", "shrine", "sanctuary"), ("cementerio", "cemetery", "graveyard"),
    ("universidad", "university"), ("comisaria", "precinct", "police station"),
    ("ayuntamiento", "town hall", "city hall"),
)

_MAPA_SINONIMOS_LUGAR: Dict[str, Tuple[str, ...]] = {
    termino: grupo for grupo in _GRUPOS_SUSTANTIVOS_LUGAR for termino in grupo
}

_STOPWORDS_NUCLEO_SITIO = frozenset({
    "el", "la", "los", "las", "un", "una", "unos", "unas", "del", "de", "en",
    "the", "of", "in", "at", "on", "to", "a", "an", "and", "or",
    "pequena", "pequeno", "vieja", "viejo", "antigua", "antiguo", "oscura", "oscuro",
    "silenciosa", "silencioso", "humilde", "grande", "gran", "nuevo", "nueva",
    "little", "small", "old", "ancient", "dark", "quiet", "humble", "great", "new",
    "fuera", "dentro", "salir", "salido", "pelea", "entrada", "puerta", "fondo",
    "calle", "casa", "sala", "cuarto", "camino", "ciudad", "noche", "cielo", "lugar",
    "tienda", "habitacion", "interior", "exterior", "mundo", "edificio", "techo",
    "piso", "suelo", "ventana", "muro", "pared", "mesa", "silla",
})

_RE_ARTICULO_INICIAL = re.compile(r'^(?:el|la|los|las|the|un|una|a|an)\s+')
_RE_POSESIVO_EN = re.compile(r'^[a-z0-9\s]+?\'s\s+')
_RE_POSESIVO_TRAS = re.compile(r'\s+(?:de\s+la|de\s+los|de\s+las|of\s+the|del|de|of)\s+.*$')
_RE_TOKENS_WORD = re.compile(r'[a-z0-9]+')
_RE_DET_DEFINIDO = re.compile(
    r'\b(?:the|his|her|my|our|this|that|la|el|su|mi|nuestr[oa]|aquell[oa]|es[ae]|est[ae]|al|del)\s+(?:[a-z]+\s+){0,2}$'
)
_RE_DET_INDEFINIDO = re.compile(
    r'\b(?:a|an|some|another|any|un|una|otr[oa]|algun[oa]|cualquier)\s+(?:[a-z]+\s+){0,2}$'
)


def normalizar_busqueda(texto: Any) -> str:
    """Normaliza NFKD sin tildes, minúsculas y espacios colapsados para matching robusto."""
    nfkd = unicodedata.normalize("NFKD", str(texto or ""))
    return re.sub(r'\s+', ' ', "".join(c for c in nfkd if not unicodedata.combining(c))).strip().lower()


def extraer_tokens_unicos_por_pid(db_personajes: Dict[str, Any]) -> Dict[str, List[str]]:
    """Invierte `extraer_tokens_unicos_personajes` en `{pid: [tokens_unicos_ordenados]}`."""
    por_pid: Dict[str, List[str]] = {}
    for tok, pid in sorted(extraer_tokens_unicos_personajes(db_personajes).items()):
        por_pid.setdefault(pid, []).append(tok)
    return por_pid


def coincide_personaje_en_texto(
    pid: str, pdata: Dict[str, Any], texto_lower: str, texto_norm: str,
    tokens_unicos_por_pid: Dict[str, List[str]],
) -> bool:
    """True si el personaje aparece por clave directa o por token nominal único (>=4 chars, límite de palabra)."""
    nombre = str(pdata.get("nombre_mostrar") or pid).strip()
    aliases = [str(a).strip() for a in (pdata.get("alias") or []) if str(a).strip()]
    for cand in (pid, nombre, *aliases):
        c_norm = normalizar_busqueda(cand)
        if c_norm and re.search(rf'(?<!\w){re.escape(c_norm)}(?!\w)', texto_norm):
            return True
    return any(re.search(rf'(?<!\w){re.escape(tok)}(?!\w)', texto_norm) for tok in tokens_unicos_por_pid.get(pid, ()))


def _nucleos_de_frase(frase_norm: str) -> Set[str]:
    if not frase_norm:
        return set()
    limpia = _RE_POSESIVO_EN.sub("", _RE_ARTICULO_INICIAL.sub("", frase_norm))
    sin_pos = _RE_POSESIVO_TRAS.sub("", limpia).strip()
    nucleos: Set[str] = set()
    for frase_eval in (sin_pos, limpia):
        for multi_k in _MAPA_SINONIMOS_LUGAR:
            if " " in multi_k and re.search(rf'(?<!\w){re.escape(multi_k)}(?!\w)', frase_eval):
                nucleos.add(_MAPA_SINONIMOS_LUGAR[multi_k][0])
        for tok in _RE_TOKENS_WORD.findall(frase_eval):
            if tok in _STOPWORDS_NUCLEO_SITIO:
                continue
            if tok in _MAPA_SINONIMOS_LUGAR:
                nucleos.add(_MAPA_SINONIMOS_LUGAR[tok][0])
            elif len(tok) >= 5 and tok.isalpha() and frase_eval == sin_pos:
                nucleos.add(tok)
    return nucleos


def extraer_nucleos_sitio(sdata: Dict[str, Any]) -> Tuple[Set[str], Set[str]]:
    """Deriva `(nucleos_canonicos, terminos_bilingues)` desde título y `nombres_clave` de un sitio."""
    fuentes = [sdata.get("subtitulo_escena"), sdata.get("titulo_ornamental"), *(sdata.get("nombres_clave") or [])]
    nucleos: Set[str] = set()
    for fuente in fuentes:
        nucleos.update(_nucleos_de_frase(normalizar_busqueda(fuente)))
    terminos = {t for nuc in nucleos for t in (nuc, *_MAPA_SINONIMOS_LUGAR.get(nuc, ()))}
    return nucleos, terminos


def _duenos_de_sitio(
    sdata: Dict[str, Any], db_personajes: Dict[str, Any], tokens_unicos_por_pid: Dict[str, List[str]],
) -> Set[str]:
    textos = [
        normalizar_busqueda(sdata.get("subtitulo_escena")),
        normalizar_busqueda(sdata.get("titulo_ornamental")),
        *(normalizar_busqueda(c) for c in (sdata.get("nombres_clave") or [])),
    ]
    combinado = " | ".join(t for t in textos if t)
    if not combinado:
        return set()
    duenos: Set[str] = set()
    for pid, pdata in db_personajes.items():
        if not isinstance(pdata, dict):
            continue
        candidatos = [
            normalizar_busqueda(pdata.get("nombre_mostrar")),
            *(normalizar_busqueda(a) for a in (pdata.get("alias") or [])),
            *tokens_unicos_por_pid.get(pid, ()),
        ]
        if any(c and len(c) >= 3 and re.search(rf'(?<!\w){re.escape(c)}(?!\w)', combinado) for c in candidatos):
            duenos.add(pid)
    return duenos


def construir_indice_sitios(sitios: Dict[str, Any], db_personajes: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Indexa núcleos canónicos, términos bilingües, dueños asociados y unicidad por núcleo."""
    db_p = db_personajes if isinstance(db_personajes, dict) else {}
    tokens_por_pid = extraer_tokens_unicos_por_pid(db_p) if db_p else {}
    por_sitio: Dict[str, Dict[str, Any]] = {}
    sitios_por_nucleo: Dict[str, Set[str]] = {}
    for sid, sdata in (sitios.items() if isinstance(sitios, dict) else []):
        if not isinstance(sdata, dict):
            continue
        nucleos, terminos = extraer_nucleos_sitio(sdata)
        duenos = _duenos_de_sitio(sdata, db_p, tokens_por_pid)
        por_sitio[sid] = {"nucleos": nucleos, "terminos": terminos, "duenos": duenos}
        for nuc in nucleos:
            sitios_por_nucleo.setdefault(nuc, set()).add(sid)
    return {"por_sitio": por_sitio, "sitios_por_nucleo": sitios_por_nucleo}


def _tiene_guarda_determinante_o_dueno(texto: str, inicio: int, es_dueno_activo: bool) -> bool:
    if es_dueno_activo:
        return True
    pre = texto[max(0, inicio - 32) : inicio]
    return bool(_RE_DET_DEFINIDO.search(pre)) and not bool(_RE_DET_INDEFINIDO.search(pre))


def buscar_match_sitio_en_texto(
    sid: str, sdata: Dict[str, Any], textos_norm: Tuple[str, ...],
    indice_sitios: Dict[str, Any], personajes_activos_ids: Set[str],
    *, claves_directas: Optional[Sequence[str]] = None,
) -> Optional[Tuple[int, int]]:
    """Retorna `(prioridad, offset)` si el sitio coincide de forma directa o segura (bilingüe + guarda)."""
    if claves_directas is not None:
        directas = [normalizar_busqueda(c) for c in claves_directas if normalizar_busqueda(c)]
    else:
        crudas = [sid, sdata.get("subtitulo_escena"), sdata.get("titulo_ornamental"), *(sdata.get("nombres_clave") or [])]
        directas = sorted({normalizar_busqueda(c) for c in crudas if normalizar_busqueda(c)}, key=len, reverse=True)

    mejor: Optional[Tuple[int, int]] = None
    for clave in directas:
        pat = re.compile(rf'(?<!\w){re.escape(clave)}(?!\w)')
        for prio, txt in enumerate(textos_norm):
            m = pat.search(txt)
            if m and (mejor is None or (prio, m.start()) < mejor):
                mejor = (prio, m.start())
    if mejor is not None:
        return mejor

    info = indice_sitios.get("por_sitio", {}).get(sid)
    if not info:
        return None
    sitios_por_nucleo: Dict[str, Set[str]] = indice_sitios.get("sitios_por_nucleo", {})
    es_dueno_activo = bool(info["duenos"] & personajes_activos_ids)
    terminos_validos = [
        t for t in info["terminos"]
        if es_dueno_activo or len(sitios_por_nucleo.get(_MAPA_SINONIMOS_LUGAR.get(t, (t,))[0], set())) == 1
    ]
    for term in sorted(terminos_validos, key=len, reverse=True):
        pat = re.compile(rf'(?<!\w){re.escape(term)}(?!\w)')
        for prio, txt in enumerate(textos_norm):
            for m in pat.finditer(txt):
                if _tiene_guarda_determinante_o_dueno(txt, m.start(), es_dueno_activo):
                    cand = (prio, m.start())
                    if mejor is None or cand < mejor:
                        mejor = cand
                    break
    return mejor
