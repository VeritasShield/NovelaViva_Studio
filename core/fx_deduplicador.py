"""
core/fx_deduplicador.py - Catálogo compacto single-call y deduplicación determinista de propuestas FX (<= 350 LOC).
"""

from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
import unicodedata

from core.fx_calidad_filtro import buscar_casi_duplicado_fx
from core.fx_catalogo_data import ESTILOS_DINAMICOS_ATOMICOS
from core.repositorio_io import leer_json_con_lock, leer_y_actualizar_json_atomico
from core.sanitizador_html_css import validar_identificador_css

_ARCHIVO_RECHAZADOS = "lexico_efectos_rechazados.json"
_CLASES_GENERICAS = {"fx-dinamico", "dinamico", ""}
MAX_ESTILOS_CUSTOM_PROMPT: int = 12
MAX_REGLAS_AUTO_PROMPT: int = 20
_ESTILOS_INTEGRADOS_OMITIR: frozenset[str] = frozenset({
    "grito", "terror", "impacto", "revelacion", "locura", "susurro",
    "sangre", "corte", "fuego", "hielo", "veneno", "luz", "oscuridad",
})


def _quitar_diacriticos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def normalizar_slug_fx(valor: Any) -> str:
    """Normaliza identificadores de efecto eliminando tildes y unificando guiones/espacios a '_'."""
    base = _quitar_diacriticos(str(valor or "")).strip().lower()
    base = re.sub(r'[-\s]+', '_', base)
    base = re.sub(r'[^a-z0-9_]', '', base)
    return re.sub(r'_+', '_', base).strip('_')


def normalizar_gatillo_fx(texto: Any) -> str:
    """Normaliza disparadores/contextos eliminando tildes, mayúsculas y espacios extra."""
    sin_tildes = _quitar_diacriticos(str(texto or "")).lower()
    return re.sub(r'\s+', ' ', sin_tildes).strip()


def extraer_gatillos_normalizados(regla: Dict[str, Any]) -> Set[str]:
    """Extrae el conjunto normalizado de gatillos y contextos no vacíos de una regla/propuesta."""
    if not isinstance(regla, dict):
        return set()
    claves = ("frases_o_palabras_dialogo", "palabras_gatillo", "contexto_previo_requerido", "contexto_requerido")
    salida: Set[str] = set()
    for campo in claves:
        raw = regla.get(campo)
        items = [raw] if isinstance(raw, str) else (list(raw) if isinstance(raw, (list, tuple, set)) else [])
        for it in items:
            norm = normalizar_gatillo_fx(it)
            if norm:
                salida.add(norm)
    return salida


def _clases_especificas(regla: Dict[str, Any]) -> Set[str]:
    raw = regla.get("clases_aplicar") if isinstance(regla, dict) else None
    if not isinstance(raw, (list, tuple, set)):
        return set()
    res: Set[str] = set()
    for c in raw:
        limpia = validar_identificador_css(str(c or ""), "")
        if limpia and limpia not in _CLASES_GENERICAS:
            res.add(limpia)
    return res


def _extraer_estilos_custom_prompt(
    reglas: Iterable[Any],
    ids_base: Set[str],
    ids_prioritarios: Optional[Iterable[str]] = None,
    ids_novela: Optional[Iterable[str]] = None,
) -> List[str]:
    """Extrae estilos fx-* (priorizando novela -> global usuario -> resto) acotados a MAX_ESTILOS_CUSTOM_PROMPT."""
    set_nov = {str(x).strip() for x in (ids_novela or ()) if str(x).strip()}
    set_prio = {str(x).strip() for x in (ids_prioritarios or ()) if str(x).strip()}
    reglas_lista = [r for r in (reglas or ()) if isinstance(r, dict)]
    if set_nov or set_prio or any(r.get("origen") == "usuario" for r in reglas_lista):
        reglas_nov = [
            r for r in reglas_lista
            if str(r.get("id_efecto") or "").strip() in set_nov or r.get("alcance") == "novela"
        ]
        ids_nov_obj = {id(r) for r in reglas_nov}
        reglas_usr = [
            r for r in reglas_lista
            if id(r) not in ids_nov_obj and (str(r.get("id_efecto") or "").strip() in set_prio or r.get("origen") == "usuario")
        ]
        ids_excl = ids_nov_obj | {id(r) for r in reglas_usr}
        reglas_ord: List[Dict[str, Any]] = (
            list(reversed(reglas_nov))
            + list(reversed(reglas_usr))
            + [r for r in reglas_lista if id(r) not in ids_excl]
        )
    else:
        reglas_ord = reglas_lista

    custom: List[str] = []
    vistos: Set[str] = set()
    for regla in reglas_ord:
        raw_clases = regla.get("clases_aplicar")
        lista = raw_clases if isinstance(raw_clases, (list, tuple, set)) else ([raw_clases] if raw_clases else [])
        for raw_cls in lista:
            limpia = validar_identificador_css(str(raw_cls or ""), "")
            if not limpia or not limpia.startswith("fx-") or limpia in _CLASES_GENERICAS:
                continue
            estilo_id = limpia[3:]
            if (
                not estilo_id
                or estilo_id in ids_base
                or estilo_id in _ESTILOS_INTEGRADOS_OMITIR
                or estilo_id in vistos
            ):
                continue
            vistos.add(estilo_id)
            custom.append(estilo_id)
            if len(custom) >= MAX_ESTILOS_CUSTOM_PROMPT:
                return custom
    return custom


def formatear_catalogo_fx_compacto(
    lexico_efectos: Optional[Dict[str, Any]] = None,
    estilos_atomicos: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Genera resumen acotado de estilos ⟦FX:...⟧ (<=12 custom) y reglas automáticas activas (<=20)."""
    catalogo = estilos_atomicos if estilos_atomicos is not None else ESTILOS_DINAMICOS_ATOMICOS
    ids_estilos = [str(e.get("id", "")).strip() for e in catalogo if isinstance(e, dict) and e.get("id")]
    reglas = (lexico_efectos or {}).get("reglas_combinadas", []) if isinstance(lexico_efectos, dict) else []
    ids_usr = lexico_efectos.get("_ids_fx_usuario") if isinstance(lexico_efectos, dict) else None
    ids_nov = lexico_efectos.get("_ids_fx_novela") if isinstance(lexico_efectos, dict) else None
    ids_estilos.extend(_extraer_estilos_custom_prompt(reglas, set(ids_estilos), ids_prioritarios=ids_usr, ids_novela=ids_nov))
    ids_reglas = [
        str(r.get("id_efecto", "")).strip()
        for r in reglas
        if isinstance(r, dict) and r.get("id_efecto") and str(r.get("modo_aplicacion") or "automatico").strip().lower() != "etiqueta"
    ][:MAX_REGLAS_AUTO_PROMPT]
    linea_est = f"- Estilos ⟦FX:estilo|texto⟧ disponibles: {', '.join(ids_estilos)}." if ids_estilos else ""
    linea_reg = f"- Reglas automáticas activas (NO re-proponer): {', '.join(ids_reglas)}." if ids_reglas else ""
    return "\n".join(p for p in (linea_est, linea_reg) if p)


def evaluar_propuesta_fx_con_redireccion(
    prop_data: Dict[str, Any],
    lexico_activo: Optional[Dict[str, Any]],
    pendientes: List[Dict[str, Any]],
    rechazados: Iterable[str],
    umbral_solapamiento: float = 0.6,
) -> Tuple[bool, str, Optional[str]]:
    """Evalúa duplicados exactos, casi-duplicados semánticos y tombstones; retorna `(dup, razon, clase_redirect)`."""
    if not isinstance(prop_data, dict):
        return True, "payload_invalido", None
    slug_prop = normalizar_slug_fx(prop_data.get("id_efecto"))
    if not slug_prop:
        return True, "id_vacio", None

    rechazados_norm = {normalizar_slug_fx(r) for r in (rechazados or ()) if normalizar_slug_fx(r)}
    if slug_prop in rechazados_norm:
        return True, "rechazado", None

    reglas_activas = (lexico_activo or {}).get("reglas_combinadas", []) if isinstance(lexico_activo, dict) else []
    for regla in reglas_activas:
        if isinstance(regla, dict) and normalizar_slug_fx(regla.get("id_efecto")) == slug_prop:
            cls_r = next(iter(_clases_especificas(regla)), None)
            return True, "activo_id", cls_r

    for pend in pendientes or ():
        if isinstance(pend, dict) and normalizar_slug_fx(pend.get("id_efecto")) == slug_prop:
            return True, "pendiente_id", None

    clases_prop = _clases_especificas(prop_data)
    if len(clases_prop) == 1:
        for regla in reglas_activas:
            clases_act = _clases_especificas(regla)
            if len(clases_act) == 1 and clases_prop == clases_act:
                return True, "activo_clase", next(iter(clases_act))

    gatillos_prop = extraer_gatillos_normalizados(prop_data)
    if gatillos_prop:
        for regla in reglas_activas:
            gatillos_act = extraer_gatillos_normalizados(regla)
            if not gatillos_act:
                continue
            inter = len(gatillos_prop & gatillos_act)
            if inter > 0 and (inter / len(gatillos_prop)) >= umbral_solapamiento:
                return True, "activo_gatillos", next(iter(_clases_especificas(regla)), None)

    casi_act = buscar_casi_duplicado_fx(prop_data, reglas_activas)
    if casi_act is not None:
        return True, casi_act[0], casi_act[2] or None

    casi_pend = buscar_casi_duplicado_fx(prop_data, pendientes or ())
    if casi_pend is not None:
        return True, f"pendiente_{casi_pend[0]}", None

    return False, "ok", None


def es_propuesta_fx_duplicada_o_rechazada(
    prop_data: Dict[str, Any],
    lexico_activo: Optional[Dict[str, Any]],
    pendientes: List[Dict[str, Any]],
    rechazados: Iterable[str],
    umbral_solapamiento: float = 0.6,
) -> Tuple[bool, str]:
    """Detecta duplicados por slug normalizado, colisión CSS, gatillos, casi-duplicados o rechazo previo."""
    dup, razon, _ = evaluar_propuesta_fx_con_redireccion(
        prop_data, lexico_activo, pendientes, rechazados, umbral_solapamiento=umbral_solapamiento
    )
    return dup, razon


def leer_fx_rechazados(global_db: Path) -> List[str]:
    """Lee de forma segura la lista de IDs de propuestas FX descartadas previamente."""
    ruta = Path(global_db) / _ARCHIVO_RECHAZADOS
    if not ruta.exists():
        return []
    raw = leer_json_con_lock(ruta, ruta.with_name(f"{_ARCHIVO_RECHAZADOS}.lock"), default=[])
    return [str(x) for x in raw if str(x).strip()] if isinstance(raw, list) else []


def registrar_fx_rechazado(global_db: Path, id_efecto: str) -> bool:
    """Agrega un ID normalizado al archivo de tombstones de FX rechazados."""
    slug = normalizar_slug_fx(id_efecto)
    if not slug:
        return False
    gdb = Path(global_db)
    gdb.mkdir(parents=True, exist_ok=True)
    ruta = gdb / _ARCHIVO_RECHAZADOS

    def _mutar(raw: Any) -> Tuple[List[str], bool, bool]:
        lista = [str(x) for x in raw if str(x).strip()] if isinstance(raw, list) else []
        if slug in {normalizar_slug_fx(x) for x in lista}:
            return lista, False, False
        lista.append(slug)
        return lista, True, True

    return bool(leer_y_actualizar_json_atomico(ruta, ruta.with_name(f"{_ARCHIVO_RECHAZADOS}.lock"), _mutar, default_factory=list))


def remover_fx_rechazado(global_db: Path, id_efecto: str) -> bool:
    """Elimina un ID del tombstone si el usuario lo vuelve a crear manualmente."""
    slug = normalizar_slug_fx(id_efecto)
    ruta = Path(global_db) / _ARCHIVO_RECHAZADOS
    if not slug or not ruta.exists():
        return False

    def _mutar(raw: Any) -> Tuple[List[str], bool, bool]:
        lista = [str(x) for x in raw if str(x).strip()] if isinstance(raw, list) else []
        filtrada = [x for x in lista if normalizar_slug_fx(x) != slug]
        if len(filtrada) == len(lista):
            return lista, False, False
        return filtrada, True, True

    return bool(leer_y_actualizar_json_atomico(ruta, ruta.with_name(f"{_ARCHIVO_RECHAZADOS}.lock"), _mutar, default_factory=list))
