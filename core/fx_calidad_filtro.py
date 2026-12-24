"""
core/fx_calidad_filtro.py - Filtros puros de calidad, casi-duplicados semánticos y sanitización de nombres propios (<= 220 LOC).
SRP: Sin E/S ni dependencias hacia `ui/`, `fx_deduplicador` o `fx_repositorio_novela` (DAG acíclico).
"""

from difflib import SequenceMatcher
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
import unicodedata

from core.fx_estilos_dinamicos import _ARQUETIPOS_SEMANTICOS, _normalizar_texto_clave

_STOPWORDS_ES: frozenset[str] = frozenset({
    "de", "del", "la", "el", "los", "las", "en", "con", "por", "para", "un", "una", "al", "y", "o",
})
_PREFIJOS_FX_GENERICOS: frozenset[str] = frozenset({
    "sello", "aura", "eco", "pulso", "brillo", "golpe", "impacto", "rayo", "llama", "onda", "corte",
    "manto", "velo", "marca", "ruido", "escudo", "fuerza", "voz", "grito", "aliento", "mirada",
    "sombras", "sombra", "presencia", "resplandor", "destello",
})
_PARES_CONTRASTIVOS: Tuple[frozenset[str], ...] = (
    frozenset({"lunar", "solar", "luna", "sol"}), frozenset({"luz", "oscuridad", "sombra", "tinieblas"}),
    frozenset({"fuego", "hielo", "agua", "tierra", "viento", "rayo"}), frozenset({"vida", "muerte"}),
    frozenset({"cielo", "infierno", "abismo"}), frozenset({"dia", "noche"}),
    frozenset({"oro", "plata", "bronce", "hierro", "acero"}),
    frozenset({"rojo", "azul", "negro", "blanco", "verde", "dorado", "carmesi", "violeta"}),
    frozenset({"calor", "frio", "escarcha", "llama"}), frozenset({"interno", "externo"}), frozenset({"fuga", "mutacion"}),
)
_SUSTANTIVOS_COMUNES_SEGUROS: frozenset[str] = frozenset({
    "torre", "llama", "sombra", "luz", "oscuridad", "alma", "sangre", "espada", "puerta", "libro",
    "fuego", "hielo", "viento", "niebla", "bruma", "corona", "sello", "runa", "abismo", "vacio",
    "ciudad", "templo", "noche", "dia", "sol", "luna", "piedra", "acero", "metal", "mano", "voz",
    "silencio", "caballero", "dragon", "leon", "gato", "serpiente", "reliquia", "cristal", "espejo",
    "hoja", "filo", "tajo", "golpe", "estruendo", "eco", "pulso", "aura", "energia", "magia", "poder",
    "terror", "horror", "agua", "tierra", "rayo", "trueno", "tormenta", "lluvia", "escarcha", "veneno",
    "herida", "hueso", "carne", "ojo", "ojos", "mirada", "aliento", "cielo", "infierno", "ceniza",
    "humo", "nieve", "invierno", "oro", "plata", "bronce", "hierro", "cadena", "armadura", "escudo",
    "daga", "santuario", "cueva", "palacio", "calle", "mesa", "silla", "taza", "libreria", "puente",
    "bosque", "rio", "mar", "estrella", "estrellas", "espiritu", "conciencia", "mente", "sueno",
    "pesadilla", "calma", "furia", "ira", "miedo", "panico", "dolor", "muerte", "vida",
})
_CLASES_GENERICAS_FX: frozenset[str] = frozenset({"fx-dinamico", "dinamico", "fx-bloque", "fx-materia", "fx-flujo", ""})


def _quitar_diacriticos(texto: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", str(texto or "")) if not unicodedata.combining(ch))


def normalizar_slug_fx_tokens(slug: Any) -> Tuple[str, List[str]]:
    """Normaliza un slug FX y devuelve `(slug_normalizado, tokens_significativos)`."""
    base = re.sub(r'[^a-z0-9_]', '', re.sub(r'[-\s]+', '_', _quitar_diacriticos(str(slug or "")).strip().lower()))
    limpio = re.sub(r'_+', '_', base).strip('_')
    return limpio, [t for t in limpio.split('_') if t and t not in _STOPWORDS_ES]


def _normalizar_frase(texto: Any) -> str:
    return re.sub(r'\s+', ' ', _quitar_diacriticos(str(texto or "")).lower()).strip()


def _extraer_gatillos(regla: Dict[str, Any]) -> Set[str]:
    salida: Set[str] = set()
    for campo in ("frases_o_palabras_dialogo", "palabras_gatillo", "contexto_previo_requerido", "contexto_requerido"):
        raw = regla.get(campo)
        items = [raw] if isinstance(raw, str) else (list(raw) if isinstance(raw, (list, tuple, set)) else [])
        salida.update(n for it in items if (n := _normalizar_frase(it)))
    return salida


def _pista_semantica(regla: Dict[str, Any]) -> str:
    partes = [str(regla.get("id_efecto") or "")]
    for campo in ("contexto_previo_requerido", "contexto_requerido", "frases_o_palabras_dialogo", "palabras_gatillo"):
        raw = regla.get(campo)
        if isinstance(raw, (list, tuple, set)):
            partes.extend(str(x) for x in raw)
        elif isinstance(raw, str):
            partes.append(raw)
    return " ".join(partes)


def _clase_principal_regla(regla: Dict[str, Any]) -> str:
    raw = regla.get("clases_aplicar")
    if isinstance(raw, (list, tuple)):
        for c in raw:
            cs = str(c or "").strip().lower()
            if cs and cs not in _CLASES_GENERICAS_FX:
                return cs
    slug_norm, _ = normalizar_slug_fx_tokens(regla.get("id_efecto"))
    return f"fx-{slug_norm.replace('_', '-')}" if slug_norm else ""


def _arquetipo_explicito_fx(clase_css: str, pista_semantica: str) -> Optional[str]:
    """Retorna el color del arquetipo semántico por palabra clave explícita o None si cae a hash."""
    texto_busq = _normalizar_texto_clave(f"{clase_css} {pista_semantica}")
    for keywords, estilo in _ARQUETIPOS_SEMANTICOS:
        if any(kw in texto_busq for kw in keywords):
            return estilo["color"]
    return None


def _son_modificadores_contrastivos(toks_a: List[str], toks_b: List[str]) -> bool:
    """Impide colisiones entre efectos hermanos/opuestos como `sello-lunar` vs `sello-solar`."""
    set_a, set_b = set(toks_a), set(toks_b)
    diff_a, diff_b = set_a - set_b, set_b - set_a
    if not diff_a or not diff_b:
        return False
    if any((diff_a & g) and (diff_b & g) for g in _PARES_CONTRASTIVOS):
        return True
    shared = set_a & set_b
    if shared and all(t in _PREFIJOS_FX_GENERICOS for t in shared):
        return SequenceMatcher(None, "_".join(sorted(diff_a)), "_".join(sorted(diff_b))).ratio() < 0.70
    return False


def buscar_casi_duplicado_fx(
    prop_data: Dict[str, Any], existentes: Iterable[Dict[str, Any]], umbral_gatillos: float = 0.5,
) -> Optional[Tuple[str, str, str]]:
    """Detecta duplicados exactos o casi-duplicados semánticos; retorna `(razon, id_canonico, clase)` o `None`."""
    if not isinstance(prop_data, dict):
        return None
    slug_p, toks_p = normalizar_slug_fx_tokens(prop_data.get("id_efecto"))
    if not slug_p:
        return None
    cls_p = _clase_principal_regla(prop_data)
    gat_p = _extraer_gatillos(prop_data)
    arq_p = _arquetipo_explicito_fx(cls_p, _pista_semantica(prop_data))

    for ex in existentes or ():
        if not isinstance(ex, dict):
            continue
        id_ex_raw = str(ex.get("id_efecto") or "").strip()
        slug_e, toks_e = normalizar_slug_fx_tokens(id_ex_raw)
        if not slug_e:
            continue
        cls_e = _clase_principal_regla(ex)
        if slug_p == slug_e:
            return "slug_exacto", id_ex_raw, cls_e
        if cls_p and cls_e and cls_p == cls_e and cls_p not in _CLASES_GENERICAS_FX:
            return "clase_exacta", id_ex_raw, cls_e
        gat_e = _extraer_gatillos(ex)
        if gat_p and gat_e and (inter := len(gat_p & gat_e)) > 0:
            if (inter / max(1, len(gat_p | gat_e))) >= umbral_gatillos or (inter / max(1, len(gat_p))) >= 0.6:
                return "gatillos_solapados", id_ex_raw, cls_e
        if _son_modificadores_contrastivos(toks_p, toks_e):
            continue
        arq_e = _arquetipo_explicito_fx(cls_e, _pista_semantica(ex))
        if arq_p is not None and arq_e is not None and arq_p != arq_e:
            continue
        ratio_slug = SequenceMatcher(None, slug_p, slug_e).ratio()
        shared_dist = [t for t in (set(toks_p) & set(toks_e)) if len(t) >= 5 and t not in _PREFIJOS_FX_GENERICOS]
        diff_p = [t for t in toks_p if t not in toks_e]
        diff_e = [t for t in toks_e if t not in toks_p]
        if shared_dist and ratio_slug >= 0.72:
            if not (diff_p and diff_e):
                return "casi_duplicado_slug", id_ex_raw, cls_e
            ratio_diff = SequenceMatcher(None, "_".join(diff_p), "_".join(diff_e)).ratio()
            pref_comun = len(diff_p[0]) >= 5 and len(diff_e[0]) >= 5 and diff_p[0][:4] == diff_e[0][:4]
            if ratio_diff >= 0.58 or pref_comun:
                return "casi_duplicado_slug", id_ex_raw, cls_e
        elif ratio_slug >= 0.86:
            return "casi_duplicado_slug", id_ex_raw, cls_e
    return None


def _extraer_entidades_propias(
    db_personajes: Optional[Dict[str, Any]], db_sitios: Optional[Dict[str, Any]],
) -> Tuple[List[str], Set[str]]:
    """Extrae `(entidades_multipalabra, nombres_propios_simples)` evitando sustantivos comunes seguros."""
    multi: Set[str] = set()
    simples: Set[str] = set()

    def _registrar(raw: Any) -> None:
        palabras = [w for w in re.split(r'[^a-z0-9]+', _normalizar_frase(raw)) if w]
        if len(palabras) >= 2:
            multi.add(" ".join(palabras))
        elif len(palabras) == 1 and len(palabras[0]) >= 3 and palabras[0] not in _SUSTANTIVOS_COMUNES_SEGUROS:
            simples.add(palabras[0])

    for pdata in (db_personajes or {}).values() if isinstance(db_personajes, dict) else ():
        if isinstance(pdata, dict):
            _registrar(pdata.get("nombre_mostrar"))
            for alias in (pdata.get("alias") or ()):
                _registrar(alias)
    if isinstance(db_sitios, dict):
        for sdata in (db_sitios.get("sitios") or {}).values():
            if isinstance(sdata, dict):
                _registrar(sdata.get("subtitulo_escena"))
                _registrar(sdata.get("titulo_ornamental"))
                for clave in (sdata.get("nombres_clave") or ()):
                    _registrar(clave)
        for tdata in (db_sitios.get("glosario_terminos") or {}).values():
            if isinstance(tdata, dict):
                _registrar(tdata.get("termino_es"))
    return sorted(multi, key=len, reverse=True), simples


def sanitizar_propuesta_fx_entidades(
    prop_data: Dict[str, Any], db_personajes: Optional[Dict[str, Any]] = None, db_sitios: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Limpia nombres propios de entidades en disparadores/contextos preservando sustantivos comunes."""
    if not isinstance(prop_data, dict):
        return prop_data
    limpia = dict(prop_data)
    multi, simples = _extraer_entidades_propias(db_personajes, db_sitios)
    modo = str(limpia.get("modo_aplicacion") or "etiqueta").strip().lower()

    def _filtrar_lista(raw_val: Any) -> List[str]:
        items = [raw_val] if isinstance(raw_val, str) else (list(raw_val) if isinstance(raw_val, (list, tuple)) else [])
        out: List[str] = []
        for it in items:
            txt, norm = str(it or "").strip(), _normalizar_frase(it)
            if not norm or (modo == "automatico" and len(norm.split()) > 4):
                continue
            norm_tok = " ".join(w for w in re.split(r'[^a-z0-9]+', norm) if w)
            if any(re.search(rf'(?<!\w){re.escape(ent)}(?!\w)', norm_tok) for ent in multi) or (set(norm_tok.split()) & simples):
                continue
            out.append(txt)
        return out

    for campo in ("contexto_previo_requerido", "frases_o_palabras_dialogo", "contexto_requerido", "palabras_gatillo"):
        if campo in limpia:
            limpia[campo] = _filtrar_lista(limpia[campo])
    if modo == "automatico":
        if not ((limpia.get("contexto_previo_requerido") or limpia.get("contexto_requerido")) and (limpia.get("frases_o_palabras_dialogo") or limpia.get("palabras_gatillo"))):
            limpia["modo_aplicacion"] = "etiqueta"
    return limpia
