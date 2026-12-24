"""
core/web_bridge.py - Servicio de Puente Web Manual ($0 COP, 0 llamadas API Gemini) <= 350 LOC.
Permite exportar el paquete completo Schema v2.5 para chats externos y delega la ingesta a web_bridge_ingesta.py.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from core.compilador_config import (
    resolver_max_ilustraciones,
    resolver_max_notas_editor,
)
from core.fx_repositorio_novela import obtener_catalogo_fx_prompt_novela
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_prompt import (
    construir_prompt_usuario_traduccion,
    construir_system_instruction_traduccion,
    formatear_micro_glosario_estructurado,
)
from core.repositorio_global import repositorio_global
from core.sanitizador_literario import SanitizadorLiterario
from core.seguridad_rutas import (
    resolver_directorio_novela,
    resolver_ruta_segura,
    sanitizar_nombre_capitulo,
    sanitizar_slug,
)
from core.web_bridge_ingesta import (
    WebBridgeIncompletoError,
    _clamping_vinetas,
    _formatear_mensaje_incompleto,
    ejecutar_ingesta_web_bridge as _ejecutar_ingesta_web_bridge,
    limpiar_respuesta_pegada_web_bridge,
)

MAX_CHARS_RECOMENDADOS_WEB_BRIDGE: int = 18000

_DIRECTIVA_CHAT_EXTERNO = (
    "INSTRUCCIONES PARA CHAT EXTERNO (MODO PUENTE WEB — SCHEMA v{schema}):\n"
    "OBLIGATORIO: Envuelve TODA tu respuesta íntegramente dentro de un ÚNICO bloque de código delimitado por "
    "```text al inicio y ``` al final (así la interfaz web no ocultará ni eliminará etiquetas `<svg>`, "
    "`<div class=\"special-box\">` ni `<div class=\"editor-note\">` al copiar).\n"
    "Dentro de ese único bloque ```text, devuelve ÚNICAMENTE la traducción completa aplicando al pie de la letra "
    "las reglas editoriales, el glosario estructurado y el catálogo [FX ACTIVOS]. "
    "Sin saludos, explicaciones ni resúmenes fuera ni dentro del bloque, y PROHIBIDO truncar el final del capítulo."
)


def _construir_paquete_prompt(
    cfg_snap: Dict[str, Any],
    texto_segmentado: str,
    db_personajes: Dict[str, Any],
    db_sitios: Dict[str, Any],
    max_vinetas_svg: int,
    max_ilustraciones: Optional[int] = None,
    nombre_capitulo: Optional[str] = None,
    slug: Optional[str] = None,
    biblioteca_path: Optional[Path] = None,
) -> Dict[str, Any]:
    ia_cfg = cfg_snap.get("ia", {}) if isinstance(cfg_snap, dict) else {}
    prompts = cfg_snap.get("prompts", {}) if isinstance(cfg_snap, dict) else {}
    max_notas = resolver_max_notas_editor(config=cfg_snap, ia_config=ia_cfg)
    catalogo_fx = obtener_catalogo_fx_prompt_novela(repositorio_global.get_lexico_efectos(), biblioteca_path, slug)
    glosario_txt, glosario_meta = formatear_micro_glosario_estructurado(
        texto_segmentado, db_personajes, db_sitios, nombre_capitulo=nombre_capitulo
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
        cfg_snap, texto_segmentado, db_personajes, db_sitios, vinetas_cfg, max_ilustraciones=ilus_cfg,
        nombre_capitulo=clean_cap, slug=clean_slug, biblioteca_path=engine.biblioteca_path,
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
    return _ejecutar_ingesta_web_bridge(
        engine, slug, nombre_capitulo, texto_crudo, traduccion_externa,
        metadata, db_personajes, db_sitios, audit, aud_on, t_s1,
        callback_progreso=callback_progreso,
        construir_paquete_fn=_construir_paquete_prompt,
    )
