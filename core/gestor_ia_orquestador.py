"""
core/gestor_ia_orquestador.py - Orquestación asíncrona segura de corrutinas y traducción de capítulos.
Evita la re-ejecución de corrutinas ya consumidas ante RuntimeError y elimina mutaciones compartidas.
"""

import asyncio
import copy
from pathlib import Path
import threading
from typing import Any, Coroutine, Dict, List, Optional, Set

from core.auditoria_hooks import contar_tags_inline
from core.cache_traduccion_meta import (
    MODELO_CACHE_LEGADO, construir_reporte_traduccion as _construir_reporte_trad,
    fusionar_deltas_entidades_acum, guardar_meta_lru, leer_meta_lru, resolver_auditoria_cache_hit,
)
from core.ia_circuit_breaker import GeminiTraduccionError
from core.ia_descubrimiento_offline import DescubridorOffline
from core.ia_entidades_unificadas import aplicar_deltas_entidades_lote
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION, resolver_modo_descubrimiento_entidades
from core.ia_gemini_prompt import formatear_micro_glosario_estructurado
from core.repositorio_cache_traduccion import GestorCacheTraduccion


def _construir_lru_key(cache_key: str, slug: Optional[str], nombre_capitulo: Optional[str], tier_clave: str) -> str:
    if slug and nombre_capitulo:
        return f"{slug}:{nombre_capitulo}:{cache_key}" if tier_clave == "gemini" else f"{slug}:{nombre_capitulo}:{tier_clave}:{cache_key}"
    return cache_key if tier_clave == "gemini" else f"{tier_clave}:{cache_key}"


def obtener_traduccion_cache_gestor(
    gestor: Any, cache_key: str, slug: Optional[str] = None, biblioteca_path: Optional[Path] = None,
    tier: Optional[str] = "gemini", texto_referencia: str = "", nombre_capitulo: Optional[str] = None,
    requerir_schema_actual: bool = False,
) -> Optional[str]:
    """Consulta LRU thread-safe y disco preservando metadatos de esquema por hilo."""
    gestor.ultimo_cache_schema_version = None
    gestor.ultimo_cache_schema_stale = False
    gestor.ultimo_cache_meta = (None, MODELO_CACHE_LEGADO)
    gestor.ultimos_deltas_entidades = {}
    tier_norm = None if tier is None else ("gemini" if tier == "gemini" else "fallback")
    lru_k = _construir_lru_key(cache_key, slug, nombre_capitulo, tier_norm or "gemini")
    with gestor._lock:
        if lru_k in gestor._cache_traduccion:
            schema_ver = gestor._cache_schema_versions.get(lru_k)
            es_stale = schema_ver != PROMPT_SCHEMA_VERSION
            if not (requerir_schema_actual and es_stale):
                gestor._cache_traduccion.move_to_end(lru_k)
                gestor.ultimo_cache_schema_version, gestor.ultimo_cache_schema_stale = schema_ver, es_stale
                gestor.ultimo_cache_meta = leer_meta_lru(gestor, lru_k)
                return gestor._cache_traduccion[lru_k]
    repo = gestor.repositorio or (GestorCacheTraduccion(biblioteca_path or gestor.biblioteca_path) if (slug and (biblioteca_path or gestor.biblioteca_path)) else None)
    if not (repo and slug):
        return None
    txt = repo.obtener_traduccion_cache(
        slug, cache_key, tier=tier_norm, texto_referencia=texto_referencia,
        nombre_capitulo=nombre_capitulo, requerir_schema_actual=requerir_schema_actual,
    )
    if txt is not None:
        gestor.ultimo_cache_schema_version = getattr(repo, "ultimo_cache_schema_version", None)
        gestor.ultimo_cache_schema_stale = bool(getattr(repo, "ultimo_cache_schema_stale", False))
        gestor.ultimo_cache_meta = getattr(repo, "ultimo_cache_meta", (None, MODELO_CACHE_LEGADO))
    return txt


def guardar_traduccion_cache_gestor(
    gestor: Any, cache_key: str, texto_traducido: str, slug: Optional[str] = None,
    biblioteca_path: Optional[Path] = None, tier: str = "gemini", nombre_capitulo: Optional[str] = None,
    prompt_schema_version: Optional[str] = PROMPT_SCHEMA_VERSION,
    origen_proveedor: Optional[str] = None, modelo_efectivo: Optional[str] = None,
) -> None:
    """Guarda traducción en LRU (acotada a 50) y en caché persistente con versión de esquema."""
    tier_norm = "gemini" if tier == "gemini" else "fallback"
    lru_k = _construir_lru_key(cache_key, slug, nombre_capitulo, tier_norm)
    with gestor._lock:
        gestor._cache_traduccion[lru_k], gestor._cache_schema_versions[lru_k] = texto_traducido, prompt_schema_version
        guardar_meta_lru(gestor, lru_k, origen_proveedor, modelo_efectivo)
        gestor._cache_traduccion.move_to_end(lru_k)
        if len(gestor._cache_traduccion) > 50:
            evicted_k, _ = gestor._cache_traduccion.popitem(last=False)
            gestor._cache_schema_versions.pop(evicted_k, None)
            (getattr(gestor, "_cache_meta_lru", None) or {}).pop(evicted_k, None)
    repo = gestor.repositorio or (GestorCacheTraduccion(biblioteca_path or gestor.biblioteca_path) if (slug and (biblioteca_path or gestor.biblioteca_path)) else None)
    if repo and slug:
        repo.guardar_traduccion_cache(
            slug, cache_key, texto_traducido, tier=tier_norm, prompt_schema_version=prompt_schema_version,
            origen_proveedor=origen_proveedor, modelo_efectivo=modelo_efectivo,
        )


def resetear_estado_traduccion_hilo(gestor: Any, es_ingles: bool) -> None:
    """Limpia estado thread-local previo entre compilaciones `en -> es` sobre un mismo motor."""
    if gestor is None:
        return
    gestor.ultimo_cache_schema_version = None
    gestor.ultimo_cache_schema_stale = False
    gestor.ultimo_cache_meta = (None, MODELO_CACHE_LEGADO)
    gestor.ultimos_deltas_entidades = {}
    if es_ingles:
        gestor.ultimo_reporte_traduccion = {}
    else:
        gestor.ultimo_reporte_traduccion = _construir_reporte_trad(
            "nativo_espanol", False, False, "", None, False, "100% Nativo (Español)",
        )


def ejecutar_corutina_sync(coro: Coroutine[Any, Any, Any]) -> Any:
    """
    Ejecuta una corrutina desde código síncrono sin capturar RuntimeError del cuerpo de la corrutina.
    Si ya hay un event loop activo en el hilo actual, despacha en un hilo dedicado.
    """
    def _run_in_fresh_loop() -> Any:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()
            asyncio.set_event_loop(None)

    tiene_loop_activo = False
    try:
        asyncio.get_running_loop()
        tiene_loop_activo = True
    except RuntimeError:
        tiene_loop_activo = False

    if not tiene_loop_activo:
        return _run_in_fresh_loop()

    resultado_box: List[Any] = []
    error_box: List[BaseException] = []

    def _thread_runner() -> None:
        try:
            resultado_box.append(_run_in_fresh_loop())
        except BaseException as exc:
            error_box.append(exc)

    hilo = threading.Thread(target=_thread_runner, daemon=True)
    hilo.start()
    hilo.join()
    if error_box:
        raise error_box[0]
    return resultado_box[0] if resultado_box else None


async def async_traducir_capitulo_orquestado(
    gestor: Any,
    texto: str,
    db_personajes: Optional[Dict[str, Any]] = None,
    db_sitios: Optional[Dict[str, Any]] = None,
    slug: Optional[str] = None,
    biblioteca_path: Optional[Path] = None,
    forzar_re_traduccion: bool = False,
    nombre_capitulo: Optional[str] = None,
    audit: Optional[Any] = None,
) -> str:
    """Orquesta la traducción por lotes respetando la caché por tier sin races sobre estado compartido."""
    if not texto or not texto.strip():
        return ""
    aud_on = bool(audit and getattr(audit, "habilitado", False))

    cache_key = gestor.calcular_hash_traduccion(texto, db_personajes, db_sitios)
    requerir_schema = bool(getattr(gestor, "ia_config", {}).get("requerir_schema_cache_actual", False))
    if not forzar_re_traduccion:
        cached_gemini = gestor._obtener_traduccion_cache(
            cache_key, slug=slug, biblioteca_path=biblioteca_path, tier="gemini",
            texto_referencia=texto, nombre_capitulo=nombre_capitulo,
            requerir_schema_actual=requerir_schema,
        )
        if cached_gemini:
            gestor.ultimos_deltas_entidades = {}
            schema_ver = getattr(gestor, "ultimo_cache_schema_version", None)
            es_stale = bool(getattr(gestor, "ultimo_cache_schema_stale", False))
            prov_rep, prov_aud, mod_aud, cal_lbl = resolver_auditoria_cache_hit(gestor)
            gestor.ultimo_reporte_traduccion = _construir_reporte_trad(prov_rep, False, True, cache_key, schema_ver, es_stale, cal_lbl)
            if aud_on:
                audit.registrar_llamada_ia(
                    "traduccion_cache", proveedor=prov_aud, modelo_efectivo=mod_aud,
                    cache_hit=True, cache_hash=cache_key, es_fallback=False,
                    prompt_schema_version=schema_ver, cache_schema_stale=es_stale,
                    respuesta_cruda=cached_gemini, tags_detectados_raw=contar_tags_inline(cached_gemini),
                )
            return cached_gemini

        cached_free = gestor._obtener_traduccion_cache(
            cache_key, slug=slug, biblioteca_path=biblioteca_path, tier="fallback",
            texto_referencia=texto, nombre_capitulo=nombre_capitulo,
            requerir_schema_actual=requerir_schema,
        )
        if cached_free and gestor.proveedor_activo_traduccion != "gemini":
            gestor.ultimos_deltas_entidades = {}
            schema_ver = getattr(gestor, "ultimo_cache_schema_version", None)
            es_stale = bool(getattr(gestor, "ultimo_cache_schema_stale", False))
            gestor.ultimo_reporte_traduccion = _construir_reporte_trad(
                "fallback_cache", True, True, cache_key, schema_ver, es_stale, "Caché Fallback",
            )
            if aud_on:
                audit.registrar_llamada_ia(
                    "traduccion_cache", proveedor="fallback_cache", modelo_efectivo="free_httpx",
                    cache_hit=True, cache_hash=cache_key, es_fallback=True, motivo_fallback="cache_fallback",
                    prompt_schema_version=schema_ver, cache_schema_stale=es_stale,
                    respuesta_cruda=cached_free, tags_detectados_raw=contar_tags_inline(cached_free),
                )
            return cached_free

    lotes = gestor.dividir_en_lotes(texto)
    partes_traducidas: List[str] = []
    tier_usado = "gemini" if gestor.provider == "gemini" else "fallback"
    lotes_tot = len(lotes)
    modo_desc = resolver_modo_descubrimiento_entidades(config=getattr(gestor, "config", None), ia_config=getattr(gestor, "ia_config", None))
    es_unificado = (gestor.provider == "gemini" and modo_desc == "unificado")
    db_p_trab = copy.deepcopy(db_personajes or {})
    db_s_trab = copy.deepcopy(db_sitios or {"sitios": {}, "cajas_especiales": {}})
    acum_deltas: Dict[str, Any] = {}

    for idx_lote, lote in enumerate(lotes):
        if gestor.provider == "gemini":
            if not gestor.circuit_breaker.can_execute():
                err_actual = gestor.ultimo_error_gemini or "Fallos acumulados"
                raise GeminiTraduccionError(
                    f"Circuit breaker abierto para Gemini: {err_actual}",
                    detalle_api=gestor.ultimo_error_gemini,
                )
            glosario_fn = getattr(gestor, "formatear_micro_glosario_estructurado", formatear_micro_glosario_estructurado)
            kw_g = {"nombre_capitulo": nombre_capitulo} if glosario_fn is formatear_micro_glosario_estructurado else {}
            glosario_str, glosario_meta = glosario_fn(lote, db_p_trab, db_s_trab, **kw_g)
            trad_lote = await gestor.async_traducir_lote_literario(
                lote, glosario=glosario_str, audit=audit, lote_index=idx_lote,
                lotes_total=lotes_tot, micro_glosario=glosario_meta, incluir_entidades_unificadas=es_unificado, slug=slug,
            )
            if not trad_lote:
                err_actual = gestor.ultimo_error_gemini or "Sin respuesta"
                raise GeminiTraduccionError(
                    f"Error en traducción con Gemini API: {err_actual}",
                    detalle_api=gestor.ultimo_error_gemini,
                )
            if es_unificado:
                trad_lote, d_lote = aplicar_deltas_entidades_lote(
                    trad_lote, db_p_trab, db_s_trab, slug=slug,
                    repositorio=getattr(gestor, "repositorio", None),
                    biblioteca_path=biblioteca_path or getattr(gestor, "biblioteca_path", None),
                    nombre_capitulo=nombre_capitulo,
                )
                fusionar_deltas_entidades_acum(acum_deltas, d_lote)
        else:
            tier_usado = "fallback"
            glosario_raw = gestor.extraer_micro_glosario(lote, db_p_trab, db_s_trab)
            glosario_dict = glosario_raw if isinstance(glosario_raw, dict) else {}
            prot = list(gestor._extraer_conocidos(db_p_trab, db_s_trab))
            trad_lote = await gestor.async_traducir_lote_gratuito(lote, terminos_protegidos=prot)
            if aud_on:
                audit.registrar_llamada_ia(
                    "traduccion_lote", lote_index=idx_lote, lotes_total=lotes_tot, proveedor="free_httpx",
                    modelo_solicitado="free_httpx", modelo_efectivo="free_httpx", cache_hit=False,
                    cache_hash=cache_key, es_fallback=True, motivo_fallback="provider_no_gemini",
                    prompt_schema_version=PROMPT_SCHEMA_VERSION, cache_schema_stale=False,
                    prompt_usuario=lote, micro_glosario_inyectado=glosario_dict,
                    terminos_blindados_count=len(prot), respuesta_cruda=trad_lote,
                    tags_detectados_raw=contar_tags_inline(trad_lote),
                )
        partes_traducidas.append(trad_lote)

    gestor.ultimos_deltas_entidades = acum_deltas

    texto_final = "\n\n".join(partes_traducidas)
    if len(texto.strip()) >= 300 and len(texto_final.strip()) < int(len(texto.strip()) * 0.45):
        raise GeminiTraduccionError(
            f"Traducción incompleta detectada ({len(texto_final.strip())} vs {len(texto.strip())} caracteres). Reintentando.",
            detalle_api=gestor.ultimo_error_gemini,
        )
    guardar_traduccion_cache_gestor(
        gestor, cache_key, texto_final, slug=slug, biblioteca_path=biblioteca_path, tier=tier_usado,
        nombre_capitulo=nombre_capitulo, prompt_schema_version=PROMPT_SCHEMA_VERSION,
        origen_proveedor="gemini" if tier_usado == "gemini" else "free_httpx",
        modelo_efectivo=gestor._obtener_modelo_gemini_valido() if tier_usado == "gemini" else "free_httpx",
    )
    gestor.ultimo_reporte_traduccion = _construir_reporte_trad(
        "gemini" if tier_usado == "gemini" else "free_httpx",
        tier_usado != "gemini",
        False,
        cache_key,
        PROMPT_SCHEMA_VERSION,
        False,
        "Gemini API" if tier_usado == "gemini" else "Fallback Gratuito",
        lotes_totales=lotes_tot,
    )
    return texto_final


def extraer_conocidos_entidades(db_personajes: Dict[str, Any], db_sitios: Dict[str, Any]) -> Set[str]:
    """Construye el conjunto de identificadores y alias conocidos para evitar duplicados."""
    conocidos = set(db_personajes.keys()) | set(db_sitios.get("sitios", {}).keys())
    for pdata in db_personajes.values():
        if pdata.get("nombre_mostrar"):
            conocidos.add(pdata["nombre_mostrar"].lower())
        for al in pdata.get("alias", []):
            conocidos.add(al.lower())
    for sdata in db_sitios.get("sitios", {}).values():
        for nc in sdata.get("nombres_clave", []):
            conocidos.add(nc.lower())
    return conocidos


def persistir_personaje_entidad(repositorio: Any, novel_slug: str, entidad: Any) -> bool:
    """Persiste un personaje nuevo protegiendo ediciones previas del usuario."""
    css_alias = getattr(entidad, "css_alias", None) or DescubridorOffline.generar_css_alias(entidad.id)
    datos_p = {
        "nombre_mostrar": entidad.nombre_mostrar, "alias": entidad.alias, "genero": getattr(entidad, "genero", "O"),
        "es_protagonista_1ra_persona": False, "emoji": entidad.emoji, "css_alias": css_alias,
        "color_texto": entidad.color_texto, "color_fondo": entidad.color_fondo, "color_borde": entidad.color_borde,
        "fuente_especial": entidad.fuente_especial, "personalidad": entidad.personalidad,
    }
    repositorio.actualizar_o_crear_personaje(novel_slug, entidad.id, datos_p, proteger_existente=True)
    return True


def persistir_sitio_entidad(repositorio: Any, novel_slug: str, entidad: Any) -> bool:
    """Persiste un sitio o escenario nuevo en la base de la novela."""
    datos_s = {
        "nombres_clave": entidad.alias, "subtitulo_escena": entidad.nombre_mostrar,
        "titulo_ornamental": entidad.nombre_mostrar, "cita_impacto": None,
        "svg_predeterminado": None, "color_atmosfera": "#1e1b4b", "clase_extra": "",
    }
    repositorio.actualizar_o_crear_sitio(novel_slug, entidad.id, datos_s)
    return True
