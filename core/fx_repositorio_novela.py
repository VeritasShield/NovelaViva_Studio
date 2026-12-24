"""
core/fx_repositorio_novela.py - Persistencia atómica SSOT de FX por novela y resolución de alcance (<= 240 LOC).
Aísla `fx_novela.json`, `fx_propuestas.json` y `fx_rechazados.json` dentro de `biblioteca_novelas/{slug}/`.
"""

import copy
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.fx_deduplicador import formatear_catalogo_fx_compacto, normalizar_slug_fx
from core.repositorio_io import (
    guardar_json_atomico,
    leer_json_con_lock,
    leer_y_actualizar_json_atomico,
)
from core.sanitizador_html_css import validar_identificador_css
from core.seguridad_rutas import RutaInseguraError, resolver_directorio_novela

logger = logging.getLogger("NovelaViva.FxRepositorioNovela")

ARCHIVO_FX_NOVELA: str = "fx_novela.json"
ARCHIVO_FX_PROPUESTAS_NOVELA: str = "fx_propuestas.json"
ARCHIVO_FX_RECHAZADOS_NOVELA: str = "fx_rechazados.json"

_CLASES_RESERVADAS_FX: frozenset[str] = frozenset({"fx-dinamico", "fx-bloque", "fx-materia", "fx-flujo"})


def _lock_de(ruta: Path) -> Path:
    return ruta.with_name(f"{ruta.name}.lock")


def leer_fx_novela(novel_dir: Path) -> List[Dict[str, Any]]:
    """Lee las reglas FX aprobadas exclusivas de la novela (`fx_novela.json`)."""
    ruta = Path(novel_dir) / ARCHIVO_FX_NOVELA
    if not ruta.exists():
        return []
    raw = leer_json_con_lock(ruta, _lock_de(ruta), default={"reglas_combinadas": []})
    if isinstance(raw, dict):
        reglas = raw.get("reglas_combinadas")
        return [r for r in reglas if isinstance(r, dict)] if isinstance(reglas, list) else []
    return [r for r in raw if isinstance(r, dict)] if isinstance(raw, list) else []


def guardar_fx_novela(novel_dir: Path, reglas: List[Dict[str, Any]]) -> None:
    """Guarda atómicamente `fx_novela.json` bajo lock exclusivo por novela."""
    ndir = Path(novel_dir)
    ndir.mkdir(parents=True, exist_ok=True)
    ruta = ndir / ARCHIVO_FX_NOVELA
    limpias = [copy.deepcopy(r) for r in (reglas or ()) if isinstance(r, dict)]
    guardar_json_atomico(ruta, _lock_de(ruta), {"reglas_combinadas": limpias})


def guardar_regla_fx_novela(novel_dir: Path, regla: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Inserta o actualiza atómicamente una regla FX en `fx_novela.json` (defecto: modo etiqueta)."""
    ndir = Path(novel_dir)
    ndir.mkdir(parents=True, exist_ok=True)
    ruta = ndir / ARCHIVO_FX_NOVELA
    id_norm = normalizar_slug_fx(regla.get("id_efecto"))
    if not id_norm:
        raise ValueError("La regla FX de novela requiere un 'id_efecto' válido.")

    regla_limpia = copy.deepcopy(regla)
    regla_limpia.setdefault("modo_aplicacion", "etiqueta")
    regla_limpia["alcance"] = "novela"

    def _upsert(raw: Any) -> Tuple[Dict[str, Any], bool, List[Dict[str, Any]]]:
        lista_raw = raw.get("reglas_combinadas") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
        lista = [
            r for r in (lista_raw if isinstance(lista_raw, list) else [])
            if isinstance(r, dict) and normalizar_slug_fx(r.get("id_efecto")) != id_norm
        ]
        lista.append(regla_limpia)
        return {"reglas_combinadas": lista}, True, list(lista)

    return leer_y_actualizar_json_atomico(ruta, _lock_de(ruta), _upsert, default_factory=lambda: {"reglas_combinadas": []})


def leer_propuestas_fx_novela(novel_dir: Path) -> List[Dict[str, Any]]:
    """Lee propuestas FX pendientes exclusivas de la novela (`fx_propuestas.json`)."""
    ruta = Path(novel_dir) / ARCHIVO_FX_PROPUESTAS_NOVELA
    if not ruta.exists():
        return []
    raw = leer_json_con_lock(ruta, _lock_de(ruta), default=[])
    return [p for p in raw if isinstance(p, dict)] if isinstance(raw, list) else []


def guardar_propuestas_fx_novela(novel_dir: Path, propuestas: List[Dict[str, Any]]) -> None:
    """Guarda atómicamente `fx_propuestas.json` bajo lock exclusivo por novela."""
    ndir = Path(novel_dir)
    ndir.mkdir(parents=True, exist_ok=True)
    ruta = ndir / ARCHIVO_FX_PROPUESTAS_NOVELA
    limpias = [copy.deepcopy(p) for p in (propuestas or ()) if isinstance(p, dict)]
    guardar_json_atomico(ruta, _lock_de(ruta), limpias)


def leer_rechazados_fx_novela(novel_dir: Path) -> List[str]:
    """Lee tombstones de propuestas FX rechazadas en la novela (`fx_rechazados.json`)."""
    ruta = Path(novel_dir) / ARCHIVO_FX_RECHAZADOS_NOVELA
    if not ruta.exists():
        return []
    raw = leer_json_con_lock(ruta, _lock_de(ruta), default=[])
    return [str(x) for x in raw if str(x).strip()] if isinstance(raw, list) else []


def guardar_rechazados_fx_novela(novel_dir: Path, rechazados: List[str]) -> None:
    """Guarda atómicamente `fx_rechazados.json` bajo lock exclusivo por novela."""
    ndir = Path(novel_dir)
    ndir.mkdir(parents=True, exist_ok=True)
    ruta = ndir / ARCHIVO_FX_RECHAZADOS_NOVELA
    limpias = list(dict.fromkeys(normalizar_slug_fx(x) for x in (rechazados or ()) if normalizar_slug_fx(x)))
    guardar_json_atomico(ruta, _lock_de(ruta), limpias)


def registrar_rechazado_fx_novela(novel_dir: Path, id_efecto: str) -> bool:
    """Agrega un ID normalizado al tombstone `fx_rechazados.json` de la novela."""
    slug_norm = normalizar_slug_fx(id_efecto)
    if not slug_norm:
        return False
    ndir = Path(novel_dir)
    ndir.mkdir(parents=True, exist_ok=True)
    ruta = ndir / ARCHIVO_FX_RECHAZADOS_NOVELA

    def _mutar(raw: Any) -> Tuple[List[str], bool, bool]:
        lista = [str(x) for x in raw if str(x).strip()] if isinstance(raw, list) else []
        if slug_norm in {normalizar_slug_fx(x) for x in lista}:
            return lista, False, False
        lista.append(slug_norm)
        return lista, True, True

    return bool(leer_y_actualizar_json_atomico(ruta, _lock_de(ruta), _mutar, default_factory=list))


def extraer_clases_fx_novela(novel_dir: Optional[Path]) -> Tuple[frozenset[str], frozenset[str]]:
    """Retorna `(clases_aprobadas_100pct, slugs_rechazados_norm)` sin límite de truncamiento del prompt."""
    if novel_dir is None:
        return frozenset(), frozenset()
    ndir = Path(novel_dir)
    rechazados = frozenset(normalizar_slug_fx(x) for x in leer_rechazados_fx_novela(ndir) if normalizar_slug_fx(x))
    clases: set[str] = set()
    for regla in leer_fx_novela(ndir):
        rid_norm = normalizar_slug_fx(regla.get("id_efecto"))
        if rid_norm and rid_norm in rechazados:
            continue
        raw_clases = regla.get("clases_aplicar") or ()
        lista = raw_clases if isinstance(raw_clases, (list, tuple, set)) else [raw_clases]
        for raw_cls in lista:
            cls_val = validar_identificador_css(str(raw_cls or ""), "")
            if cls_val and cls_val.startswith("fx-") and cls_val not in _CLASES_RESERVADAS_FX:
                clases.add(cls_val)
    return frozenset(clases), rechazados


def resolver_lexico_efectos_novela(
    base_lexico: Dict[str, Any],
    ruta_novela: Optional[Path] = None,
    incluir_legado_sin_alcance: bool = False,
) -> Dict[str, Any]:
    """
    Construye el léxico FX efectivo acotado a una novela (Decisión 3-A):
    - Sin `ruta_novela`: retorna copia intacta del léxico recibido (compatibilidad global).
    - Con `ruta_novela`: incluye base universal + reglas de usuario con `alcance == "global"`
      + `fx_novela.json` (las reglas legadas sin alcance NO se filtran entre novelas).
    """
    if ruta_novela is None:
        return copy.deepcopy(base_lexico) if isinstance(base_lexico, dict) else {}

    combinado: Dict[str, Any] = copy.deepcopy(base_lexico) if isinstance(base_lexico, dict) else {}
    raw_reglas = combinado.get("reglas_combinadas")
    lista_actual = [r for r in raw_reglas if isinstance(r, dict)] if isinstance(raw_reglas, list) else []
    ids_usr_global = {str(x).strip() for x in (combinado.get("_ids_fx_usuario") or ()) if str(x).strip()}

    reglas_filtradas: List[Dict[str, Any]] = []
    ids_usr_visibles: List[str] = []
    for r in lista_actual:
        rid = str(r.get("id_efecto") or "").strip()
        es_usuario = (rid in ids_usr_global) or (r.get("origen") == "usuario")
        alcance = str(r.get("alcance") or "").strip().lower()
        if es_usuario and not incluir_legado_sin_alcance and alcance != "global":
            continue
        reglas_filtradas.append(r)
        if es_usuario and rid:
            ids_usr_visibles.append(rid)

    reglas_novela = leer_fx_novela(Path(ruta_novela))
    por_slug_novela = {
        normalizar_slug_fx(r.get("id_efecto")): copy.deepcopy(r)
        for r in reglas_novela
        if normalizar_slug_fx(r.get("id_efecto"))
    }
    ids_novela_ord: List[str] = []
    resultado: List[Dict[str, Any]] = []
    vistos_norm: set[str] = set()

    for r in reglas_filtradas:
        slug_r = normalizar_slug_fx(r.get("id_efecto"))
        if slug_r and slug_r in por_slug_novela:
            if slug_r not in vistos_norm:
                r_nov = por_slug_novela[slug_r]
                resultado.append(r_nov)
                vistos_norm.add(slug_r)
                ids_novela_ord.append(str(r_nov.get("id_efecto") or "").strip())
        else:
            if slug_r:
                vistos_norm.add(slug_r)
            resultado.append(r)

    for r_nov in reglas_novela:
        slug_n = normalizar_slug_fx(r_nov.get("id_efecto"))
        if slug_n and slug_n not in vistos_norm:
            resultado.append(copy.deepcopy(r_nov))
            vistos_norm.add(slug_n)
            ids_novela_ord.append(str(r_nov.get("id_efecto") or "").strip())

    combinado["reglas_combinadas"] = resultado
    if ids_usr_visibles:
        combinado["_ids_fx_usuario"] = ids_usr_visibles
    else:
        combinado.pop("_ids_fx_usuario", None)
    if ids_novela_ord:
        combinado["_ids_fx_novela"] = ids_novela_ord
    return combinado


def obtener_catalogo_fx_prompt_novela(
    lexico_global: Dict[str, Any],
    biblioteca_path: Optional[Path],
    slug: Optional[str],
) -> str:
    """Resuelve el bloque compacto `[FX ACTIVOS]` estrictamente acotado a la novela activa."""
    novel_dir: Optional[Path] = None
    if biblioteca_path and slug:
        try:
            cand = resolver_directorio_novela(Path(biblioteca_path), slug, debe_existir=False)
            if cand.is_dir():
                novel_dir = cand
        except (RutaInseguraError, OSError) as err:
            logger.debug("No se pudo resolver directorio de novela '%s' para FX: %s", slug, err)
    lex_scoped = resolver_lexico_efectos_novela(lexico_global, ruta_novela=novel_dir)
    return formatear_catalogo_fx_compacto(lex_scoped)


def extraer_propuesta_fx_novela(novel_dir: Path, id_efecto: str) -> Optional[Dict[str, Any]]:
    """Extrae y elimina atómicamente una propuesta pendiente de `fx_propuestas.json`."""
    ruta = Path(novel_dir) / ARCHIVO_FX_PROPUESTAS_NOVELA
    id_norm = normalizar_slug_fx(id_efecto)
    if not ruta.exists() or not id_norm:
        return None

    def _extraer(raw: Any) -> Tuple[List[Dict[str, Any]], bool, Optional[Dict[str, Any]]]:
        lista = [p for p in raw if isinstance(p, dict)] if isinstance(raw, list) else []
        sel = next((p for p in lista if normalizar_slug_fx(p.get("id_efecto")) == id_norm), None)
        if sel is None:
            return lista, False, None
        restantes = [p for p in lista if normalizar_slug_fx(p.get("id_efecto")) != id_norm]
        return restantes, True, copy.deepcopy(sel)

    return leer_y_actualizar_json_atomico(ruta, _lock_de(ruta), _extraer, default_factory=list)


def obtener_regla_fx_novela(novel_dir: Path, id_efecto: str) -> Optional[Dict[str, Any]]:
    """Retorna copia de una regla de `fx_novela.json` por id exacto o normalizado."""
    id_norm = normalizar_slug_fx(id_efecto)
    if not id_norm:
        return None
    for regla in leer_fx_novela(novel_dir):
        if normalizar_slug_fx(regla.get("id_efecto")) == id_norm:
            return copy.deepcopy(regla)
    return None


def eliminar_regla_fx_novela(novel_dir: Path, id_efecto: str) -> bool:
    """Elimina atómicamente una regla de `fx_novela.json`; retorna True si existía."""
    ruta = Path(novel_dir) / ARCHIVO_FX_NOVELA
    id_norm = normalizar_slug_fx(id_efecto)
    if not ruta.exists() or not id_norm:
        return False

    def _eliminar(raw: Any) -> Tuple[Dict[str, Any], bool, bool]:
        lista_raw = raw.get("reglas_combinadas") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
        lista = [r for r in (lista_raw if isinstance(lista_raw, list) else []) if isinstance(r, dict)]
        filtradas = [r for r in lista if normalizar_slug_fx(r.get("id_efecto")) != id_norm]
        if len(filtradas) == len(lista):
            return {"reglas_combinadas": lista}, False, False
        return {"reglas_combinadas": filtradas}, True, True

    return bool(leer_y_actualizar_json_atomico(
        ruta, _lock_de(ruta), _eliminar, default_factory=lambda: {"reglas_combinadas": []}
    ))


def actualizar_modo_fx_novela(novel_dir: Path, id_efecto: str, modo_aplicacion: str) -> Optional[Dict[str, Any]]:
    """Actualiza atómicamente `modo_aplicacion` (`etiqueta` | `automatico`) en `fx_novela.json`."""
    modo_norm = str(modo_aplicacion or "").strip().lower()
    if modo_norm not in ("etiqueta", "automatico"):
        raise ValueError(f"Modo de aplicación FX inválido: '{modo_aplicacion}'.")
    ruta = Path(novel_dir) / ARCHIVO_FX_NOVELA
    id_norm = normalizar_slug_fx(id_efecto)
    if not ruta.exists() or not id_norm:
        return None

    def _actualizar(raw: Any) -> Tuple[Dict[str, Any], bool, Optional[Dict[str, Any]]]:
        lista_raw = raw.get("reglas_combinadas") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
        lista = [r for r in (lista_raw if isinstance(lista_raw, list) else []) if isinstance(r, dict)]
        actualizada: Optional[Dict[str, Any]] = None
        for r in lista:
            if normalizar_slug_fx(r.get("id_efecto")) == id_norm:
                r["modo_aplicacion"] = modo_norm
                actualizada = copy.deepcopy(r)
                break
        if actualizada is None:
            return {"reglas_combinadas": lista}, False, None
        return {"reglas_combinadas": lista}, True, actualizada

    return leer_y_actualizar_json_atomico(
        ruta, _lock_de(ruta), _actualizar, default_factory=lambda: {"reglas_combinadas": []}
    )
