"""
core/web_bridge.py - Servicio de Puente Web Manual ($0 COP, 0 llamadas API Gemini) <= 350 LOC.
Permite exportar el paquete completo Schema v2.4 para chats externos e ingerir la respuesta pegada.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Callable, Dict, Optional, Tuple

from core.auditoria_hooks import contar_tags_inline, resumen_texto
from core.fx_deduplicador import formatear_catalogo_fx_compacto
from core.gestor_ia_orquestador import guardar_traduccion_cache_gestor
from core.ia_entidades_unificadas import aplicar_deltas_entidades_lote
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_diagnostico import diagnosticar_completitud_lote
from core.compilador_config import (
    resolver_max_ilustraciones,
    resolver_max_notas_editor,
)
from core.ia_gemini_prompt import (
    construir_prompt_usuario_traduccion,
    construir_system_instruction_traduccion,
    formatear_micro_glosario_estructurado,
)
from core.repositorio_global import repositorio_global
from core.sanitizador_literario import SanitizadorLiterario
from core.sanitizador_svg import procesar_vinetas_svg_en_texto
from core.seguridad_rutas import resolver_directorio_novela, resolver_ruta_segura, sanitizar_nombre_capitulo, sanitizar_slug

MAX_CHARS_RECOMENDADOS_WEB_BRIDGE: int = 18000

_RE_BLOQUE_CERCADO_UNICO = re.compile(
    r'^(?:[^\n]*?(?:traducci[óo]n|aqu[íi]\s+tienes|claro|por\s+supuesto|perfecto|resultado|cap[íi]tulo)[^\n]*\n+)?'
    r'```[a-zA-Z0-9_-]*[ \t]*\r?\n([\s\S]*?)\r?\n[ \t]*```'
    r'(?:\s*\n+[^\n]{0,160})?\s*$',
    re.IGNORECASE,
)
_RE_FENCE_APERTURA = re.compile(r'^\s*```[a-zA-Z0-9_-]*[ \t]*\r?\n?')
_RE_FENCE_CIERRE = re.compile(r'\r?\n?[ \t]*```\s*$')
_RE_HR_SCENE_BREAK = re.compile(r'<hr\b[^>]*scene-break[^>]*>', re.IGNORECASE)

_DIRECTIVA_CHAT_EXTERNO = (
    "INSTRUCCIONES PARA CHAT EXTERNO (MODO PUENTE WEB — SCHEMA v{schema}):\n"
    "OBLIGATORIO: Envuelve TODA tu respuesta íntegramente dentro de un ÚNICO bloque de código delimitado por "
    "```text al inicio y ``` al final (así la interfaz web no ocultará ni eliminará etiquetas `<svg>`, "
    "`<div class=\"special-box\">` ni `<div class=\"editor-note\">` al copiar).\n"
    "Dentro de ese único bloque ```text, devuelve ÚNICAMENTE la traducción completa aplicando al pie de la letra "
    "las reglas editoriales, el glosario estructurado y el catálogo [FX ACTIVOS]. "
    "Sin saludos, explicaciones ni resúmenes fuera ni dentro del bloque, y PROHIBIDO truncar el final del capítulo."
)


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


def _construir_paquete_prompt(
    cfg_snap: Dict[str, Any],
    texto_segmentado: str,
    db_personajes: Dict[str, Any],
    db_sitios: Dict[str, Any],
    max_vinetas_svg: int,
    max_ilustraciones: Optional[int] = None,
) -> Dict[str, Any]:
    ia_cfg = cfg_snap.get("ia", {}) if isinstance(cfg_snap, dict) else {}
    prompts = cfg_snap.get("prompts", {}) if isinstance(cfg_snap, dict) else {}
    max_notas = resolver_max_notas_editor(config=cfg_snap, ia_config=ia_cfg)
    catalogo_fx = formatear_catalogo_fx_compacto(repositorio_global.get_lexico_efectos())
    glosario_txt, glosario_meta = formatear_micro_glosario_estructurado(
        texto_segmentado, db_personajes, db_sitios
    )
    sys_instr = construir_system_instruction_traduccion(
        prompts=prompts,
        max_notas_editor=max_notas,
        catalogo_fx_texto=catalogo_fx,
        incluir_entidades_unificadas=True,
        max_vinetas_svg=max_vinetas_svg,
        max_ilustraciones=max_ilustraciones,
    )
    user_prompt = construir_prompt_usuario_traduccion(texto_segmentado, glosario_txt)
    encabezado = _DIRECTIVA_CHAT_EXTERNO.format(schema=PROMPT_SCHEMA_VERSION)
    prompt_completo = f"{encabezado}\n\n{sys_instr}\n\n{user_prompt}".strip()
    return {
        "system_instruction": sys_instr,
        "user_prompt": user_prompt,
        "prompt_completo": prompt_completo,
        "micro_glosario": glosario_meta,
    }


def preparar_prompt_web_bridge(
    engine: Any,
    slug: str,
    nombre_capitulo: str,
    texto_crudo: Optional[str] = None,
    max_vinetas_svg: int = 0,
    max_ilustraciones: Optional[int] = None,
) -> Dict[str, Any]:
    """Ensambla el paquete completo Schema v2.5 listo para copiar hacia un chat web externo ($0 COP)."""
    clean_slug = sanitizar_slug(slug)
    clean_cap = sanitizar_nombre_capitulo(nombre_capitulo)
    novel_dir = resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
    _, db_personajes, db_sitios = engine.cargar_datos_novela(clean_slug)

    if texto_crudo is None:
        raw_path = resolver_ruta_segura(novel_dir / "capitulos_crudos", f"{clean_cap}.txt")
        if not raw_path.exists():
            raise FileNotFoundError(f"No se encontró el archivo: {raw_path}")
        texto_crudo = raw_path.read_text(encoding="utf-8")

    vinetas_cfg = _clamping_vinetas(max_vinetas_svg)
    texto_limpio = SanitizadorLiterario.limpiar_ruido_scraper(texto_crudo)
    texto_segmentado = SanitizadorLiterario.segmentar_bloques_narrativos(texto_limpio)

    with engine._config_lock:
        cfg_snap = copy.deepcopy(engine.config)

    ilus_cfg = (
        max(0, min(5, int(max_ilustraciones)))
        if max_ilustraciones is not None
        else max(0, min(5, resolver_max_ilustraciones(config=cfg_snap)))
    )
    paquete = _construir_paquete_prompt(
        cfg_snap, texto_segmentado, db_personajes, db_sitios, vinetas_cfg, max_ilustraciones=ilus_cfg
    )
    chars_fuente = len(texto_segmentado)
    adv_longitud = None
    if chars_fuente > MAX_CHARS_RECOMENDADOS_WEB_BRIDGE:
        adv_longitud = (
            f"Capítulo extenso ({chars_fuente:,} caracteres en fuente). Algunos chats web podrían truncar salidas largas; "
            "revisa el cierre antes de compilar."
        )

    return {
        "novela_slug": clean_slug,
        "nombre_capitulo": clean_cap,
        "prompt_schema_version": PROMPT_SCHEMA_VERSION,
        "max_vinetas_svg": vinetas_cfg,
        "max_ilustraciones": ilus_cfg,
        "prompt_completo": paquete["prompt_completo"],
        "caracteres_prompt": len(paquete["prompt_completo"]),
        "caracteres_fuente": chars_fuente,
        "lineas_fuente": len([ln for ln in texto_segmentado.splitlines() if ln.strip()]),
        "personajes_en_glosario": len(paquete["micro_glosario"].get("personajes", {})),
        "sitios_en_glosario": len(paquete["micro_glosario"].get("sitios", {})),
        "advertencia_longitud": adv_longitud,
    }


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
) -> Tuple[str, Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Valida, ingesta entidades/SVGs, cachea bajo hash unificado y registra Audit Trace con 0 llamadas API."""
    if callback_progreso:
        callback_progreso("TRADUCCION", 20, "Pre-sanitizando fuente y validando respuesta del Puente Web ($0 COP)...")

    texto_limpio_fuente = SanitizadorLiterario.limpiar_ruido_scraper(texto_crudo)
    texto_segmentado = SanitizadorLiterario.segmentar_bloques_narrativos(texto_limpio_fuente)
    if aud_on:
        audit.registrar_etapa(
            "entrada_y_presanitizacion",
            t_s1,
            audit.elapsed_ms() - t_s1,
            resumen_texto(texto_crudo),
            resumen_texto(texto_segmentado),
            {"es_ingles": True, "bypass_traduccion_es": False, "origen_externo": "web_bridge"},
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
    paquete = _construir_paquete_prompt(
        cfg_snap,
        texto_segmentado,
        db_personajes,
        db_sitios,
        max_vinetas_svg,
        max_ilustraciones=resolver_max_ilustraciones(config=cfg_snap),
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
