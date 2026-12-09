"""
core/compilador_capitulo.py - Orquestación del pipeline de compilación y exportación multimedia (<= 350 LOC).
"""

import copy
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.auditoria_hooks import finalizar_y_persistir_auditoria, registrar_elementos_en_auditoria, resumen_texto
from core.auditoria_traza import crear_colector_auditoria
from core.compilacion_resultado import (
    ResultadoCompilacion,
    actualizar_navegacion_vecinos_atomico,
    construir_diagnostico_motor,
)
from core.gestor_ia_orquestador import resetear_estado_traduccion_hilo
from core.ia_gemini_config import MAX_VINETAS_DEFECTO, resolver_modo_descubrimiento_entidades
from core.motor_efectos import MotorEfectos
from core.motor_traduccion import MotorTraduccionLiteraria
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.sanitizador_literario import SanitizadorLiterario
from core.seguridad_rutas import resolver_directorio_novela, resolver_ruta_segura, sanitizar_nombre_capitulo, sanitizar_slug
from core.validador_doble_check import ValidadorDobleCheck


def _descubrir_y_recargar_entidades(
    engine: Any,
    slug: str,
    texto: str,
    metadata: Dict[str, Any],
    db_personajes: Dict[str, Any],
    db_sitios: Dict[str, Any],
    solo_offline: bool = False,
    forzar_recarga_si_vacio: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Escanea personajes/sitios/cajas de forma determinista y recarga metadatos si hubo cambios."""
    _, nuevas = engine.escanear_capitulo(slug, texto, auto_confirmar=True, solo_offline=solo_offline)
    nuevos_sitios, nuevas_cajas = engine.gestor_ia.descubrir_sitios_y_sistemas_offline(texto, db_sitios)
    for sid, sdata in nuevos_sitios.items():
        engine.gestor_ia.persistir_sitio_dict(slug, sid, sdata)
    for cid, cdata in nuevas_cajas.items():
        engine.gestor_ia.persistir_caja_especial(slug, cid, cdata)

    if nuevas or nuevos_sitios or nuevas_cajas or (forzar_recarga_si_vacio and not db_personajes):
        return engine.cargar_datos_novela(slug)
    return metadata, db_personajes, db_sitios


def ejecutar_compilacion_capitulo(
    engine: Any,
    slug: str,
    nombre_capitulo: str,
    texto_crudo: Optional[str] = None,
    exportar_pdf: bool = False,
    exportar_imagenes: bool = False,
    callback_progreso: Optional[Callable[[str, int, str], None]] = None,
    opciones_ui: Optional[Dict[str, Any]] = None,
    forzar_re_traduccion: bool = False,
    generar_auditoria: Optional[bool] = None,
) -> ResultadoCompilacion:
    """Pipeline editorial de compilación HTML5, efectos 3 capas, viñetas SVG, PDF y WEBP."""
    forzar_trad = forzar_re_traduccion or bool(opciones_ui and opciones_ui.get("forzar_re_traduccion"))
    if callback_progreso:
        callback_progreso("TRADUCCION", 10, "Iniciando compilación y cargando universo...")

    slug = sanitizar_slug(slug)
    nombre_capitulo = sanitizar_nombre_capitulo(nombre_capitulo)
    with engine._config_lock:
        cfg_aud = copy.deepcopy(engine.config)
    audit = crear_colector_auditoria(slug, nombre_capitulo, generar_auditoria=generar_auditoria, opciones_ui=opciones_ui, config=cfg_aud)
    aud_on = bool(audit.habilitado)
    novel_dir = resolver_directorio_novela(engine.biblioteca_path, slug, debe_existir=True)
    metadata, db_personajes, db_sitios = engine.cargar_datos_novela(slug)

    if texto_crudo is None:
        raw_path = resolver_ruta_segura(novel_dir / "capitulos_crudos", f"{nombre_capitulo}.txt")
        if not raw_path.exists():
            raise FileNotFoundError(f"No se encontró el archivo: {raw_path}")
        texto_crudo = raw_path.read_text(encoding="utf-8")

    t_s1 = audit.elapsed_ms() if aud_on else 0.0
    es_ingles = MotorTraduccionLiteraria.detectar_idioma(texto_crudo) == "en"
    resetear_estado_traduccion_hilo(engine.gestor_ia, es_ingles=es_ingles)
    audit.establecer_contexto("en" if es_ingles else "es", "bilingue" if es_ingles else "monolingue")
    es_cache_hit = False
    cache_key = ""
    texto_segmentado = ""

    if es_ingles:
        if callback_progreso:
            callback_progreso("TRADUCCION", 20, "Sanitización literaria y verificación de caché SHA-256...")
        texto_limpio = SanitizadorLiterario.limpiar_ruido_scraper(texto_crudo)
        texto_segmentado = SanitizadorLiterario.segmentar_bloques_narrativos(texto_limpio)
        if aud_on:
            audit.registrar_etapa("entrada_y_presanitizacion", t_s1, audit.elapsed_ms() - t_s1, resumen_texto(texto_crudo), resumen_texto(texto_segmentado), {"es_ingles": True, "bypass_traduccion_es": False})
        t_s2 = audit.elapsed_ms() if aud_on else 0.0
        if not forzar_trad:
            cache_key = engine.gestor_ia.calcular_hash_traduccion(texto_segmentado, db_personajes, db_sitios)
            tier_cache = "gemini" if engine.gestor_ia.proveedor_activo_traduccion == "gemini" else None
            cached_trad = engine.gestor_ia._obtener_traduccion_cache(
                cache_key, slug=slug, biblioteca_path=engine.biblioteca_path,
                tier=tier_cache, nombre_capitulo=nombre_capitulo, texto_referencia=texto_segmentado,
            )
            es_cache_hit = cached_trad is not None
    else:
        if aud_on:
            audit.registrar_etapa("entrada_y_presanitizacion", t_s1, audit.elapsed_ms() - t_s1, resumen_texto(texto_crudo), resumen_texto(texto_crudo), {"es_ingles": False, "bypass_traduccion_es": True})
        t_s2 = audit.elapsed_ms() if aud_on else 0.0

    if callback_progreso:
        callback_progreso("LEXICO", 35, "Descubriendo entidades, sitios y micro-glosarios...")

    p_pre, s_pre = len(db_personajes), len(db_sitios.get("sitios", {}))
    modo_desc = resolver_modo_descubrimiento_entidades(config=cfg_aud)
    es_gem_act = es_ingles and engine.gestor_ia.proveedor_activo_traduccion == "gemini"
    texto_scan = texto_segmentado if (es_ingles and texto_segmentado) else texto_crudo
    if not es_cache_hit:
        if es_gem_act and modo_desc == "unificado":
            _, nuevas_cajas = engine.gestor_ia.descubrir_sitios_y_sistemas_offline(texto_scan, db_sitios)
            for cid, cdata in nuevas_cajas.items():
                engine.gestor_ia.persistir_caja_especial(slug, cid, cdata)
            if nuevas_cajas:
                metadata, db_personajes, db_sitios = engine.cargar_datos_novela(slug)
        else:
            metadata, db_personajes, db_sitios = _descubrir_y_recargar_entidades(
                engine, slug, texto_scan, metadata, db_personajes, db_sitios,
                solo_offline=(modo_desc == "offline"), forzar_recarga_si_vacio=True,
            )
    if aud_on:
        cache_schema_ver = getattr(engine.gestor_ia, "ultimo_cache_schema_version", None) if es_cache_hit else None
        cache_stale = bool(getattr(engine.gestor_ia, "ultimo_cache_schema_stale", False)) if es_cache_hit else False
        audit.registrar_etapa("cache_y_roster", t_s2, audit.elapsed_ms() - t_s2, delta_stats={"cache_hit": es_cache_hit, "cache_hash": cache_key or None, "cache_prompt_schema_version": cache_schema_ver, "cache_schema_stale": cache_stale, "personajes_antes": p_pre, "personajes_despues": len(db_personajes), "sitios_antes": s_pre, "sitios_despues": len(db_sitios.get("sitios", {}))})

    t_s3 = audit.elapsed_ms() if aud_on else 0.0
    if es_ingles:
        if callback_progreso:
            callback_progreso("TRADUCCION", 45, "Traduciendo narrativa con micro-glosario blindado...")
        texto_traducido = MotorTraduccionLiteraria.traducir_capitulo(
            texto_segmentado, gestor_ia=engine.gestor_ia, db_personajes=db_personajes,
            db_sitios=db_sitios, slug=slug, biblioteca_path=engine.biblioteca_path,
            forzar_re_traduccion=forzar_trad, nombre_capitulo=nombre_capitulo, audit=audit,
        )
        rep_post = getattr(engine.gestor_ia, "ultimo_reporte_traduccion", None) or {}
        if not (es_cache_hit or rep_post.get("cache_hit")):
            if es_gem_act and rep_post.get("proveedor_usado") == "gemini":
                metadata, db_personajes, db_sitios = engine.cargar_datos_novela(slug)
            else:
                metadata, db_personajes, db_sitios = _descubrir_y_recargar_entidades(
                    engine, slug, texto_traducido, metadata, db_personajes, db_sitios, solo_offline=True,
                )
        engine.repositorio.consolidar_cache_traduccion(slug)
        texto_a_parsear = texto_traducido
        if aud_on:
            deltas_ent = dict(getattr(engine.gestor_ia, "ultimos_deltas_entidades", None) or {})
            stats_t: Dict[str, Any] = {"bypass_ia": False, "personajes_post_trad": len(db_personajes), "modo_descubrimiento": modo_desc}
            if deltas_ent:
                stats_t["deltas_entidades"] = deltas_ent
            audit.registrar_etapa("traduccion_ia", t_s3, audit.elapsed_ms() - t_s3, resumen_texto(texto_segmentado), resumen_texto(texto_traducido), stats_t)
    else:
        texto_a_parsear = texto_crudo
        if aud_on:
            audit.registrar_etapa("traduccion_ia", t_s3, 0.0, resumen_texto(texto_crudo), resumen_texto(texto_crudo), {"bypass_ia": True, "motivo": "nativo_espanol"})

    texto_a_parsear = ValidadorDobleCheck.validar_capitulo(
        texto_crudo=texto_crudo,
        texto_traducido=texto_a_parsear if es_ingles else None,
        es_ingles=es_ingles,
        db_personajes=db_personajes,
        audit=audit,
    )

    if callback_progreso:
        callback_progreso("PING_PONG", 60, "Tokenización léxica y resolución de hablantes Ping-Pong...")

    with engine._config_lock:
        cfg_snap = copy.deepcopy(engine.config)
        verbos_snap = repositorio_global.get_verbos_dialogo()
        lexico_snap = repositorio_global.get_lexico_efectos()
        vinetas_snap = repositorio_global.get_banco_vinetas()

    t_s5 = audit.elapsed_ms() if aud_on else 0.0
    parser = ParserTexto(
        db_personajes=copy.deepcopy(db_personajes),
        db_sitios_y_sistemas=copy.deepcopy(db_sitios),
        verbos_dialogo=verbos_snap,
        gestor_ia=engine.gestor_ia,
        slug=slug,
        biblioteca_path=engine.biblioteca_path,
        audit=audit,
    )
    parser._preparar_alias_personajes()
    es_gemini = es_ingles and cfg_snap.get("ia", {}).get("provider") == "gemini"
    elementos = parser.parsear_capitulo(texto_a_parsear, es_tier_gemini=es_gemini)
    segunda_pasada = False

    if not es_ingles:
        texto_proc = " ".join(e.contenido_raw for e in elementos)
        meta_esp, db_p_esp, db_s_esp = _descubrir_y_recargar_entidades(
            engine, slug, texto_proc, metadata, db_personajes, db_sitios, solo_offline=False,
        )
        if db_p_esp is not db_personajes or db_s_esp is not db_sitios:
            segunda_pasada = True
            metadata, db_personajes, db_sitios = meta_esp, db_p_esp, db_s_esp
            parser = ParserTexto(
                db_personajes=copy.deepcopy(db_personajes),
                db_sitios_y_sistemas=copy.deepcopy(db_sitios),
                verbos_dialogo=verbos_snap,
                gestor_ia=engine.gestor_ia,
                slug=slug,
                biblioteca_path=engine.biblioteca_path,
                audit=audit,
            )
            parser._preparar_alias_personajes()
            elementos = parser.parsear_capitulo(texto_a_parsear)
    if aud_on:
        audit.registrar_etapa("parseo_y_atribucion", t_s5, audit.elapsed_ms() - t_s5, delta_stats={"elementos": len(elementos), "es_gemini_tier": es_gemini, "segunda_pasada_es": segunda_pasada})

    if callback_progreso:
        callback_progreso("EFECTOS", 78, "Síntesis de efectos de voz, materia y viñetas climáticas...")

    t_s6 = audit.elapsed_ms() if aud_on else 0.0
    motor_fx = MotorEfectos(
        lexico_efectos=lexico_snap, verbos_dialogo=verbos_snap,
        banco_vinetas=vinetas_snap, db_sitios_y_sistemas=copy.deepcopy(db_sitios),
    )
    elementos_con_fx = motor_fx.procesar_elementos_capitulo(elementos, audit=audit)
    elementos_atribuidos = engine.gestor_ia.atribuir_dialogos_huerfanos(elementos_con_fx, db_personajes, audit=audit)

    tiene_notas_ia = any("editor-note" in (elem.contenido_html or "") for elem in elementos_atribuidos)
    cfg_comp, cfg_ia = cfg_snap.get("compilador", {}), cfg_snap.get("ia", {})
    if tiene_notas_ia:
        notas_editor = []
    else:
        num_notas = cfg_comp.get("max_notas_editor_por_capitulo", cfg_ia.get("max_notas_editor_por_capitulo", 2))
        permitir_notas = cfg_comp.get("permitir_notas_editor_genericas", cfg_ia.get("permitir_notas_editor_genericas", True))
        notas_editor = engine.gestor_ia.generar_notas_editor(elementos_atribuidos, num_notas=num_notas) if permitir_notas else []

    elementos_atribuidos = [
        elem for elem in elementos_atribuidos
        if not ("vineta-escena" in (elem.contenido_html or "") and "<figcaption>" not in (elem.contenido_html or ""))
    ]
    permitir_fallback = cfg_comp.get("permitir_vinetas_decorativas_genericas", cfg_ia.get("permitir_vinetas_decorativas_genericas", False))
    tiene_vinetas_est = any("vineta-escena" in (elem.contenido_html or "") and "<figcaption>" in (elem.contenido_html or "") for elem in elementos_atribuidos)
    if tiene_vinetas_est:
        vinetas = []
    else:
        max_v = cfg_comp.get("max_vinetas_por_capitulo", cfg_ia.get("max_vinetas_por_capitulo", MAX_VINETAS_DEFECTO))
        vinetas = motor_fx.seleccionar_vinetas_automaticas(
            elementos_atribuidos, max_vinetas=max_v, permitir_fallback_generico=permitir_fallback,
        )
    if aud_on:
        audit.registrar_etapa("motor_efectos", t_s6, audit.elapsed_ms() - t_s6, delta_stats={"elementos": len(elementos_atribuidos), "notas_editor": len(notas_editor), "vinetas": len(vinetas)})

    t_s7 = audit.elapsed_ms() if aud_on else 0.0
    elementos_atribuidos, notas_editor, vinetas = ValidadorDobleCheck.limpiar_elementos_finales(
        elementos=elementos_atribuidos, notas_editor=notas_editor, vinetas=vinetas,
        permitir_genericas=permitir_fallback, db_personajes=db_personajes, parser_ref=parser, audit=audit,
    )
    registrar_elementos_en_auditoria(audit, elementos_atribuidos)

    if callback_progreso:
        callback_progreso("HTML_PDF", 90, "Ensamblando HTML5 autónomo y renderizando PDF...")

    titulo_novela = metadata.get("titulo", slug)
    titulo_cap = next(
        (e.metadata["titulo"] for e in elementos_atribuidos if e.tipo == "h1" and e.metadata.get("titulo")),
        nombre_capitulo.replace("_", " ").title(),
    )
    titulo_cap = ValidadorDobleCheck.traducir_titulo_si_ingles(titulo_cap)
    ant_cap, sig_cap = engine.obtener_vecinos_capitulo(slug, nombre_capitulo)

    html_final = engine.generador_html.compilar_html(
        titulo_novela=titulo_novela, titulo_capitulo=titulo_cap, elementos=elementos_atribuidos,
        db_personajes=db_personajes, vinetas_insertar=vinetas, notas_editor=notas_editor,
        cap_actual=nombre_capitulo, cap_anterior=ant_cap, cap_siguiente=sig_cap, opciones_ui=opciones_ui,
    )

    salida_html = novel_dir / "capitulos_html" / f"{nombre_capitulo}.html"
    engine.generador_html.exportar_archivo_html(html_final, salida_html)
    actualizar_navegacion_vecinos_atomico(
        novel_dir, slug, titulo_novela, (ant_cap, sig_cap), engine.obtener_vecinos_capitulo, engine.generador_html,
    )

    salida_pdf: Optional[Path] = None
    if exportar_pdf:
        salida_pdf = engine.generador_html.exportar_a_pdf(salida_html, opciones_ui=opciones_ui)
        if exportar_imagenes and salida_pdf:
            engine.generador_html.exportar_paginas_a_imagenes(salida_pdf, opciones_ui=opciones_ui)

    markdown_block = engine.generador_html.envolver_en_markdown(html_final)
    reporte_trad = dict(getattr(engine.gestor_ia, "ultimo_reporte_traduccion", None) or {})
    parrafos_curados = getattr(engine.repositorio, "ultimos_parrafos_curados_memoria", 0)
    diag_motor = construir_diagnostico_motor(
        es_ingles=es_ingles, reporte_trad=reporte_trad, parrafos_curados=parrafos_curados,
        elementos_atribuidos=elementos_atribuidos, html_final=html_final,
        personajes_activos_ids=parser.personajes_en_escena_actual, db_personajes=db_personajes,
        obtener_clase_css_fn=parser._obtener_clase_css_personaje,
        propuestas_fx_nuevas=getattr(parser, "propuestas_fx_emitidas", []),
    )
    engine.ultimo_diagnostico_motor = diag_motor
    if aud_on:
        audit.registrar_etapa("auditorias_dom_y_html", t_s7, audit.elapsed_ms() - t_s7, salida_resumen=resumen_texto(html_final))
    ruta_aud, resumen_aud = finalizar_y_persistir_auditoria(audit, engine.biblioteca_path, slug, nombre_capitulo, cfg_snap)

    return ResultadoCompilacion(
        ruta_html=salida_html, ruta_pdf=salida_pdf, markdown_block=markdown_block,
        reporte_traduccion=reporte_trad, parrafos_curados_memoria=parrafos_curados, diagnostico_motor=diag_motor,
        ruta_auditoria=ruta_aud, resumen_auditoria=resumen_aud,
    )


def exportar_imagenes_capitulo_engine(
    engine: Any,
    slug: str,
    nombre_capitulo: str,
    formato: str = "WEBP",
    dpi: int = 150,
    opciones_ui: Optional[Dict[str, Any]] = None,
    escala: float = 1.0,
    calidad: int = 90,
) -> List[Path]:
    """Exporta las páginas del capítulo a imágenes web optimizadas (WEBP animado y por página)."""
    slug = sanitizar_slug(slug)
    nombre_capitulo = sanitizar_nombre_capitulo(nombre_capitulo)
    novel_dir = resolver_directorio_novela(engine.biblioteca_path, slug, debe_existir=True)
    pdf_path = resolver_ruta_segura(novel_dir / "capitulos_html", f"{nombre_capitulo}.pdf")
    if not pdf_path.exists():
        html_path = resolver_ruta_segura(novel_dir / "capitulos_html", f"{nombre_capitulo}.html")
        if not html_path.exists():
            crudo_path = resolver_ruta_segura(novel_dir / "capitulos_crudos", f"{nombre_capitulo}.txt")
            if crudo_path.exists():
                _, salida_pdf, _ = engine.compilar_capitulo(
                    slug, nombre_capitulo, exportar_pdf=True, opciones_ui=opciones_ui
                )
                if salida_pdf and salida_pdf.exists():
                    pdf_path = salida_pdf
            else:
                raise FileNotFoundError(f"No existe el archivo de capítulo ni HTML para {slug}/{nombre_capitulo}")
        else:
            pdf_path = engine.generador_html.exportar_a_pdf(html_path, opciones_ui=opciones_ui)
    return engine.generador_html.exportar_paginas_a_imagenes(
        pdf_path, formato=formato, dpi=dpi, opciones_ui=opciones_ui, escala=escala, calidad=calidad,
    )
