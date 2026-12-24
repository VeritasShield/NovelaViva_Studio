"""
core/web_bridge_ingesta.py - Validación, ingesta y auditoría del Puente Web Manual ($0 COP, <= 350 LOC).
Separa el pipeline de ingesta manual del ensamblador de prompts en core/web_bridge.py.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Callable, Dict, Optional, Tuple

from core.auditoria_hooks import contar_tags_inline, resumen_texto
from core.compilador_config import resolver_max_ilustraciones
from core.gestor_ia_orquestador import guardar_traduccion_cache_gestor
from core.ia_entidades_unificadas import aplicar_deltas_entidades_lote
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_diagnostico import diagnosticar_completitud_lote
from core.sanitizador_literario import SanitizadorLiterario
from core.sanitizador_svg import procesar_vinetas_svg_en_texto

_RE_BLOQUE_CERCADO_UNICO = re.compile(
    r'^(?:[^\n]*?(?:traducci[óo]n|aqu[íi]\s+tienes|claro|por\s+supuesto|perfecto|resultado|cap[íi]tulo)[^\n]*\n+)?'
    r'```[a-zA-Z0-9_-]*[ \t]*\r?\n([\s\S]*?)\r?\n[ \t]*```'
    r'(?:\s*\n+[^\n]{0,160})?\s*$',
    re.IGNORECASE,
)
_RE_FENCE_APERTURA = re.compile(r'^\s*```[a-zA-Z0-9_-]*[ \t]*\r?\n?')
_RE_FENCE_CIERRE = re.compile(r'\r?\n?[ \t]*```\s*$')
_RE_HR_SCENE_BREAK = re.compile(r'<hr\b[^>]*scene-break[^>]*>', re.IGNORECASE)


class WebBridgeIncompletoError(ValueError):
    """Error controlado cuando la respuesta pegada en Puente Web está vacía o truncada."""

    def __init__(self, razon: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.razon = razon
        self.mensaje = mensaje


def _clamping_vinetas(valor: Any) -> int:
    try:
        return max(0, min(2, int(valor)))
    except (TypeError, ValueError):
        return 0


def limpiar_respuesta_pegada_web_bridge(texto_pegado: str) -> str:
    """Remueve el cerco exterior (```text / ```) preservando íntegros <svg> y <div> internos."""
    bruto = (texto_pegado or "").strip()
    if not bruto:
        return ""
    if bruto.startswith("```") and bruto.endswith("```"):
        sin_apertura = _RE_FENCE_APERTURA.sub("", bruto, count=1)
        return _RE_FENCE_CIERRE.sub("", sin_apertura, count=1).strip()
    m_cercado = _RE_BLOQUE_CERCADO_UNICO.match(bruto)
    if m_cercado:
        return m_cercado.group(1).strip()
    return bruto


def _formatear_mensaje_incompleto(razon: str) -> str:
    if razon == "respuesta_vacia":
        return "La respuesta pegada está vacía. Pega el texto traducido del chat externo antes de compilar."
    if razon == "solo_propuestas_sin_prosa":
        return "La respuesta solo contiene propuestas/viñetas sin prosa narrativa traducida."
    return (
        f"La respuesta pegada parece incompleta o truncada ({razon}). "
        "Revisa el texto en el chat o activa 'Forzar compilación de todos modos' para continuar."
    )


def ejecutar_ingesta_web_bridge(
    engine: Any,
    slug: str,
    nombre_capitulo: str,
    texto_crudo: str,
    traduccion_externa: Dict[str, Any],
    metadata: Dict[str, Any],
    db_personajes: Dict[str, Any],
    db_sitios: Dict[str, Any],
    audit: Any,
    aud_on: bool,
    t_s1: float,
    callback_progreso: Optional[Callable[[str, int, str], None]] = None,
    *,
    construir_paquete_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Tuple[str, Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Valida, ingesta entidades/SVGs, cachea bajo hash unificado y registra Audit Trace con 0 llamadas API."""
    if callback_progreso:
        callback_progreso("TRADUCCION", 20, "Pre-sanitizando fuente y validando respuesta del Puente Web ($0 COP)...")

    texto_limpio_fuente = SanitizadorLiterario.limpiar_ruido_scraper(texto_crudo)
    texto_segmentado = SanitizadorLiterario.segmentar_bloques_narrativos(texto_limpio_fuente)
    if aud_on:
        es_ingles_fuente = bool(getattr(audit, "idioma_detectado", "en") == "en")
        audit.registrar_etapa(
            "entrada_y_presanitizacion",
            t_s1,
            audit.elapsed_ms() - t_s1,
            resumen_texto(texto_crudo),
            resumen_texto(texto_segmentado),
            {"es_ingles": es_ingles_fuente, "bypass_traduccion_es": False, "origen_externo": "web_bridge"},
        )

    t_s2 = audit.elapsed_ms() if aud_on else 0.0
    p_pre, s_pre = len(db_personajes), len(db_sitios.get("sitios", {}))
    respuesta_limpia = limpiar_respuesta_pegada_web_bridge(str(traduccion_externa.get("texto_respuesta") or ""))
    forzar_incompleto = bool(traduccion_externa.get("forzar_incompleto", False))
    razon_inc = diagnosticar_completitud_lote(respuesta_limpia, texto_segmentado)
    if razon_inc and not forzar_incompleto:
        raise WebBridgeIncompletoError(razon_inc, _formatear_mensaje_incompleto(razon_inc))
    if razon_inc and forzar_incompleto and aud_on:
        audit.registrar_advertencia(f"web_bridge_completitud_forzada:{razon_inc}")

    max_vinetas_svg = _clamping_vinetas(traduccion_externa.get("max_vinetas_svg", 0))
    with engine._config_lock:
        cfg_snap = copy.deepcopy(engine.config)

    if construir_paquete_fn is None:
        from core.web_bridge import _construir_paquete_prompt
        construir_paquete_fn = _construir_paquete_prompt

    paquete = construir_paquete_fn(
        cfg_snap,
        texto_segmentado,
        db_personajes,
        db_sitios,
        max_vinetas_svg,
        max_ilustraciones=resolver_max_ilustraciones(config=cfg_snap),
        nombre_capitulo=nombre_capitulo,
        slug=slug,
        biblioteca_path=engine.biblioteca_path,
    )

    if callback_progreso:
        callback_progreso("LEXICO", 35, "Ingestando deltas de entidades y cajas del universo ($0 COP)...")

    _, nuevas_cajas = engine.gestor_ia.descubrir_sitios_y_sistemas_offline(texto_segmentado, db_sitios)
    for cid, cdata in nuevas_cajas.items():
        engine.gestor_ia.persistir_caja_especial(slug, cid, cdata)

    respuesta_con_hr = _RE_HR_SCENE_BREAK.sub("——", respuesta_limpia)
    texto_ent, deltas_ent = aplicar_deltas_entidades_lote(
        respuesta_con_hr,
        copy.deepcopy(db_personajes),
        copy.deepcopy(db_sitios),
        slug=slug,
        repositorio=engine.repositorio,
        biblioteca_path=engine.biblioteca_path,
        nombre_capitulo=nombre_capitulo,
    )
    metadata, db_personajes, db_sitios = engine.cargar_datos_novela(slug)

    texto_sanitizado, svg_stats = procesar_vinetas_svg_en_texto(texto_ent, max_vinetas=max_vinetas_svg)
    cache_key = engine.gestor_ia.calcular_hash_traduccion(texto_segmentado, db_personajes, db_sitios)

    if callback_progreso:
        callback_progreso("TRADUCCION", 45, "Persistiendo traducción del Puente Web en caché compartida ($0 COP)...")

    guardar_traduccion_cache_gestor(
        engine.gestor_ia,
        cache_key,
        texto_sanitizado,
        slug=slug,
        biblioteca_path=engine.biblioteca_path,
        tier="gemini",
        nombre_capitulo=nombre_capitulo,
        prompt_schema_version=PROMPT_SCHEMA_VERSION,
        origen_proveedor="web_bridge",
        modelo_efectivo="web_bridge_manual",
    )
    engine.repositorio.consolidar_cache_traduccion(slug)

    engine.gestor_ia.ultimos_deltas_entidades = dict(deltas_ent)
    engine.gestor_ia.ultimo_reporte_traduccion = {
        "proveedor_usado": "web_bridge",
        "es_fallback": False,
        "cache_hit": False,
        "cache_hash": cache_key,
        "prompt_schema_version": PROMPT_SCHEMA_VERSION,
        "cache_schema_stale": False,
        "calidad_ia": "100% Puente Web ($0 COP)",
        "porcentaje_procesado": 100,
        "lotes_totales": 1,
        "lotes_completados": 1,
        "advertencias": ["completitud_forzada"] if razon_inc else [],
    }

    if aud_on:
        dur_ingesta = max(0.0, audit.elapsed_ms() - t_s2)
        audit.registrar_etapa(
            "cache_y_roster",
            t_s2,
            0.0,
            delta_stats={
                "cache_hit": False,
                "cache_hash": cache_key,
                "cache_prompt_schema_version": PROMPT_SCHEMA_VERSION,
                "cache_schema_stale": False,
                "personajes_antes": p_pre,
                "personajes_despues": len(db_personajes),
                "sitios_antes": s_pre,
                "sitios_despues": len(db_sitios.get("sitios", {})),
            },
        )
        audit.registrar_llamada_ia(
            "traduccion_lote",
            lote_index=0,
            lotes_total=1,
            proveedor="web_bridge",
            modelo_solicitado="web_bridge_manual",
            modelo_efectivo="web_bridge_manual",
            cache_hit=False,
            cache_hash=cache_key,
            es_fallback=False,
            latencia_ms=dur_ingesta,
            reintentos=0,
            prompt_schema_version=PROMPT_SCHEMA_VERSION,
            cache_schema_stale=False,
            system_instruction=paquete["system_instruction"],
            prompt_usuario=paquete["user_prompt"],
            micro_glosario_inyectado=paquete["micro_glosario"],
            respuesta_cruda=respuesta_con_hr,
            tags_detectados_raw=contar_tags_inline(respuesta_con_hr),
        )
        audit.registrar_etapa(
            "traduccion_ia",
            t_s2,
            dur_ingesta,
            resumen_texto(texto_segmentado),
            resumen_texto(texto_sanitizado),
            {
                "bypass_ia": False,
                "web_bridge": True,
                "llamadas_api": 0,
                "personajes_post_trad": len(db_personajes),
                "modo_descubrimiento": "unificado",
                "deltas_entidades": dict(deltas_ent),
                "svg_stats": svg_stats,
            },
        )

    return texto_sanitizado, metadata, db_personajes, db_sitios
