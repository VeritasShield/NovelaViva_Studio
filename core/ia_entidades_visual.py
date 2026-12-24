"""
core/ia_entidades_visual.py - SSOT de continuidad visual de personajes y sitios (<= 260 LOC).
Esquema opcional: base visual + `atuendo_habitual` (reemplazo por arco) + lista evolutiva `desde_capitulo`.
Re-exporta constantes, truncado por palabra y filtros ES/EN desde `core.ia_entidades_visual_filtros`.
"""

import re
from typing import Any, Dict, List, Optional, Tuple, Union

from core.ia_entidades_visual_filtros import (
    MAX_CHARS_ATUENDO_HABITUAL,
    MAX_CHARS_EVENTO_VISUAL,
    MAX_CHARS_GLOSARIO_ATUENDO_PERSONAJE,
    MAX_CHARS_GLOSARIO_VISUAL_PERSONAJE,
    MAX_CHARS_GLOSARIO_VISUAL_SITIO,
    MAX_CHARS_VISUAL_BASE,
    MAX_EVENTOS_VISUALES,
    es_atuendo_situacional_o_efimero,
    es_detalle_visual_efimero,
    es_rasgo_adquirido_evolutivo,
    escena_omite_atuendo_habitual,
    limpiar_descripcion_visual,
    limpiar_descripcion_visual_con_flag,
    normalizar_texto_visual,
    truncar_por_palabras,
)

_RE_NUM = re.compile(r'(\d+)')
_RE_PROLOGO = re.compile(r'prologo|prologue|prefacio')
_RE_EPILOGO = re.compile(r'epilogo|epilogue')

__all__ = [
    "MAX_CHARS_ATUENDO_HABITUAL",
    "MAX_CHARS_EVENTO_VISUAL",
    "MAX_CHARS_GLOSARIO_ATUENDO_PERSONAJE",
    "MAX_CHARS_GLOSARIO_VISUAL_PERSONAJE",
    "MAX_CHARS_GLOSARIO_VISUAL_SITIO",
    "MAX_CHARS_VISUAL_BASE",
    "MAX_EVENTOS_VISUALES",
    "acumular_telemetria_visual",
    "es_atuendo_situacional_o_efimero",
    "es_detalle_visual_efimero",
    "es_rasgo_adquirido_evolutivo",
    "escena_omite_atuendo_habitual",
    "extraer_capitulo_delta",
    "extraer_delta_visual",
    "fusionar_visual_personaje",
    "fusionar_visual_sitio",
    "limpiar_descripcion_visual",
    "limpiar_descripcion_visual_con_flag",
    "normalizar_lista_eventos_visuales",
    "normalizar_texto_visual",
    "obtener_eventos_activos",
    "resolver_limite_capitulo_visual",
    "resumir_atuendo_para_glosario",
    "resumir_visual_para_glosario",
    "truncar_por_palabras",
]


def resolver_limite_capitulo_visual(cap_stem: Optional[str]) -> Union[int, float]:
    """Límite superior de `desde_capitulo` visible: epílogo=inf, prólogo/desconocido=0, capitulo_N=N."""
    s = normalizar_texto_visual(cap_stem)
    if not s:
        return 0
    if _RE_EPILOGO.search(s):
        return float("inf")
    if _RE_PROLOGO.search(s):
        return 0
    m = _RE_NUM.search(s)
    return int(m.group(1)) if m else 0


def extraer_capitulo_delta(nombre_capitulo: Optional[str]) -> int:
    """Número de capítulo con el que se registra un delta permanente (0 si no es numerado)."""
    s = normalizar_texto_visual(nombre_capitulo)
    if not s or _RE_PROLOGO.search(s) or _RE_EPILOGO.search(s):
        return 0
    m = _RE_NUM.search(s)
    return int(m.group(1)) if m else 0


def _es_duplicado(nuevo: str, existentes: List[str]) -> bool:
    toks_n = set(nuevo.split())
    for ex in existentes:
        if nuevo == ex:
            return True
        if min(len(nuevo), len(ex)) >= 15 and (nuevo in ex or ex in nuevo):
            return True
        toks_e = set(ex.split())
        if toks_n and toks_e and len(toks_n & toks_e) / len(toks_n | toks_e) >= 0.85:
            return True
    return False


def _desde_capitulo(item: Any, defecto: int) -> int:
    try:
        return max(0, int(item.get("desde_capitulo", defecto))) if isinstance(item, dict) else max(0, int(defecto))
    except (TypeError, ValueError):
        return max(0, int(defecto))


def _crudo_evento(item: Any, campo_texto: str) -> Any:
    if isinstance(item, dict):
        return item.get(campo_texto) or item.get("rasgo") or item.get("detalle")
    return item


def _texto_evento(item: Any, campo_texto: str) -> str:
    return limpiar_descripcion_visual(_crudo_evento(item, campo_texto), MAX_CHARS_EVENTO_VISUAL)


def normalizar_lista_eventos_visuales(raw: Any, campo_texto: str) -> List[Dict[str, Any]]:
    """Valida lista `{campo_texto, desde_capitulo}`: sin vacíos ni duplicados, máximo 8 ítems."""
    if not isinstance(raw, (list, tuple)):
        return []
    salida: List[Dict[str, Any]] = []
    vistos: List[str] = []
    for item in raw:
        texto = _texto_evento(item, campo_texto)
        norm = normalizar_texto_visual(texto)
        if not norm or norm in vistos:
            continue
        vistos.append(norm)
        salida.append({campo_texto: texto, "desde_capitulo": _desde_capitulo(item, 0)})
        if len(salida) >= MAX_EVENTOS_VISUALES:
            break
    return salida


def _bump(telemetria: Optional[Dict[str, int]], clave: str) -> None:
    if telemetria is not None:
        telemetria[clave] = telemetria.get(clave, 0) + 1


def _fusionar_atuendo_habitual(
    existente: Dict[str, Any],
    incoming: Dict[str, Any],
    permitir_reemplazar: bool,
    telemetria: Optional[Dict[str, int]],
) -> bool:
    raw = incoming.get("atuendo_habitual")
    if raw is None or not str(raw).strip():
        return False
    atuendo, fue_trunc = limpiar_descripcion_visual_con_flag(raw, MAX_CHARS_ATUENDO_HABITUAL)
    if not atuendo or es_atuendo_situacional_o_efimero(atuendo):
        _bump(telemetria, "rechazados_efimero")
        return False
    actual = str(existente.get("atuendo_habitual") or "").strip()
    if actual and not permitir_reemplazar:
        return False
    if actual and normalizar_texto_visual(actual) == normalizar_texto_visual(atuendo):
        _bump(telemetria, "duplicados")
        return False
    existente["atuendo_habitual"] = atuendo
    if fue_trunc:
        _bump(telemetria, "truncados")
    return True


def _fusionar_visual(
    existente: Dict[str, Any], incoming: Dict[str, Any], cap_num: int, permitir_sobrescribir_base: bool,
    campo_base: str, campo_lista: str, campo_texto: str,
    *, es_personaje: bool = False, permitir_reemplazar_atuendo: bool = True,
    telemetria: Optional[Dict[str, int]] = None,
) -> bool:
    cambiado = False
    raw_base = incoming.get(campo_base)
    if raw_base is not None and str(raw_base).strip():
        base, base_trunc = limpiar_descripcion_visual_con_flag(raw_base, MAX_CHARS_VISUAL_BASE)
        if not base or es_detalle_visual_efimero(base):
            _bump(telemetria, "rechazados_efimero")
        elif permitir_sobrescribir_base or not str(existente.get(campo_base) or "").strip():
            if existente.get(campo_base) != base:
                existente[campo_base] = base
                cambiado = True
                if base_trunc:
                    _bump(telemetria, "truncados")
    if es_personaje and _fusionar_atuendo_habitual(existente, incoming, permitir_reemplazar_atuendo, telemetria):
        cambiado = True
    lista_in = incoming.get(campo_lista)
    if not isinstance(lista_in, (list, tuple)):
        return cambiado
    lista_ex = [dict(x) for x in (existente.get(campo_lista) or []) if isinstance(x, dict)]
    vistos = [normalizar_texto_visual(x.get(campo_texto)) for x in lista_ex]
    lista_mod = False
    for item in lista_in:
        crudo = _crudo_evento(item, campo_texto)
        if crudo is None or not str(crudo).strip():
            continue
        if es_personaje and not str(existente.get(campo_base) or "").strip():
            cand_base, cand_trunc = limpiar_descripcion_visual_con_flag(crudo, MAX_CHARS_VISUAL_BASE)
            norm_base = normalizar_texto_visual(cand_base)
            if es_detalle_visual_efimero(cand_base):
                _bump(telemetria, "rechazados_efimero")
                continue
            if not es_rasgo_adquirido_evolutivo(norm_base):
                existente[campo_base] = cand_base
                cambiado = True
                if cand_trunc:
                    _bump(telemetria, "truncados")
                continue
        if len(lista_ex) >= MAX_EVENTOS_VISUALES:
            break
        texto, fue_trunc = limpiar_descripcion_visual_con_flag(crudo, MAX_CHARS_EVENTO_VISUAL)
        norm = normalizar_texto_visual(texto)
        if es_detalle_visual_efimero(texto):
            _bump(telemetria, "rechazados_efimero")
            continue
        if _es_duplicado(norm, vistos):
            _bump(telemetria, "duplicados")
            continue
        lista_ex.append({campo_texto: texto, "desde_capitulo": _desde_capitulo(item, cap_num)})
        vistos.append(norm)
        cambiado = True
        lista_mod = True
        if fue_trunc:
            _bump(telemetria, "truncados")
    if lista_mod and lista_ex:
        existente[campo_lista] = lista_ex
    return cambiado


def fusionar_visual_personaje(
    existente: Dict[str, Any], incoming: Dict[str, Any], cap_num: int = 0,
    permitir_sobrescribir_base: bool = False,
    *, permitir_reemplazar_atuendo: bool = True,
    telemetria: Optional[Dict[str, int]] = None,
) -> bool:
    """Backfill de `apariencia_visual`, reemplazo de `atuendo_habitual` y fusión de `rasgos_evolutivos`."""
    return _fusionar_visual(
        existente, incoming or {}, cap_num, permitir_sobrescribir_base,
        "apariencia_visual", "rasgos_evolutivos", "rasgo",
        es_personaje=True, permitir_reemplazar_atuendo=permitir_reemplazar_atuendo,
        telemetria=telemetria,
    )


def fusionar_visual_sitio(
    existente: Dict[str, Any], incoming: Dict[str, Any], cap_num: int = 0,
    permitir_sobrescribir_base: bool = False,
    *, telemetria: Optional[Dict[str, int]] = None,
) -> bool:
    """Backfill de `descripcion_visual` y fusión idempotente de `cambios_visuales`. True si hubo cambio."""
    return _fusionar_visual(
        existente, incoming or {}, cap_num, permitir_sobrescribir_base,
        "descripcion_visual", "cambios_visuales", "detalle",
        es_personaje=False, telemetria=telemetria,
    )


def obtener_eventos_activos(lista_raw: Any, campo_texto: str, cap_stem: Optional[str], limite: int = 3) -> List[str]:
    """Textos con `desde_capitulo <= capítulo actual` (los más recientes, orden cronológico)."""
    if not isinstance(lista_raw, (list, tuple)):
        return []
    tope = resolver_limite_capitulo_visual(cap_stem)
    activos = [
        _texto_evento(it, campo_texto) for it in lista_raw
        if isinstance(it, dict) and _desde_capitulo(it, 0) <= tope
    ]
    activos = [a for a in activos if a]
    return activos[-max(0, int(limite)):] if limite > 0 else []


def resumir_atuendo_para_glosario(entidad: Dict[str, Any]) -> str:
    """Resumen compacto e independiente de `atuendo_habitual` para `[GLOSARIO ESTRUCTURADO]`."""
    if not isinstance(entidad, dict) or not entidad.get("atuendo_habitual"):
        return ""
    atuendo = limpiar_descripcion_visual(entidad.get("atuendo_habitual"), 1000).rstrip(".…").replace("|", "/")
    return truncar_por_palabras(atuendo, MAX_CHARS_GLOSARIO_ATUENDO_PERSONAJE)[0]


def resumir_visual_para_glosario(entidad: Dict[str, Any], tipo: str, cap_stem: Optional[str] = None) -> str:
    """Resumen compacto filtrado por capítulo para `[GLOSARIO ESTRUCTURADO]` (solo anatomía/escenario)."""
    if not isinstance(entidad, dict):
        return ""
    es_sitio = tipo == "sitio"
    campo_base, campo_lista, campo_texto = (
        ("descripcion_visual", "cambios_visuales", "detalle") if es_sitio else ("apariencia_visual", "rasgos_evolutivos", "rasgo")
    )
    tope_chars = MAX_CHARS_GLOSARIO_VISUAL_SITIO if es_sitio else MAX_CHARS_GLOSARIO_VISUAL_PERSONAJE
    partes = [limpiar_descripcion_visual(entidad.get(campo_base), 1000).rstrip(".…")]
    partes.extend(a.rstrip(".…") for a in obtener_eventos_activos(entidad.get(campo_lista), campo_texto, cap_stem, 3))
    resumen = "; ".join(p for p in partes if p).replace("|", "/")
    return truncar_por_palabras(resumen, tope_chars)[0]


def extraer_delta_visual(
    item: Dict[str, Any], base: str, lista: str, singular: Tuple[str, ...], cap_num: int,
) -> Dict[str, Any]:
    """Normaliza campos visuales de un delta (base + `atuendo_habitual` + lista + singular) para fusionar."""
    crudo = item.get(lista)
    inc: Dict[str, Any] = {base: item.get(base), lista: list(crudo) if isinstance(crudo, list) else []}
    if base == "apariencia_visual" and (item.get("atuendo_habitual") or item.get("atuendo")):
        inc["atuendo_habitual"] = item.get("atuendo_habitual") or item.get("atuendo")
    unico = next((item.get(k) for k in singular if item.get(k)), None)
    if unico:
        inc[lista].append({singular[0]: unico, "desde_capitulo": cap_num})
    return inc


def acumular_telemetria_visual(
    stats: Dict[str, Any], tel: Dict[str, int], ent_id: Optional[str] = None, *, es_inicial: bool = False,
) -> None:
    """Acumula contadores visuales; separa perfiles iniciales de entidades nuevas respecto a `cambios_visuales_ids`."""
    stats["cambios_visuales_rechazados_efimero"] += tel.get("rechazados_efimero", 0)
    stats["cambios_visuales_duplicados"] += tel.get("duplicados", 0)
    stats["cambios_visuales_truncados"] += tel.get("truncados", 0)
    if ent_id:
        clave = "perfiles_visuales_iniciales_ids" if es_inicial else "cambios_visuales_ids"
        ids = stats.setdefault(clave, [])
        if ent_id not in ids:
            ids.append(ent_id)
