"""
core/parser_preprocesador.py - Compilación de patrones léxicos, reset de estado y preprocesamiento de capítulos (<= 350 LOC).
"""

import json
import logging
from pathlib import Path
import re
from typing import Any, Dict, Optional, Tuple

from core.auditoria_hooks import resumen_texto
from core.fx_bloque_climax import expandir_fx_bloques_climax
from core.fx_catalogo_data import ESTILOS_DINAMICOS_ATOMICOS
from core.ilustraciones_editorial import (
    MAX_ILUSTRACIONES_CAPITULO,
    extraer_y_resolver_ilustraciones,
)
from core.motor_traduccion import MotorTraduccionLiteraria
from core.parser_modelos import (
    PATRON_FX_DINAMICO,
    PATRON_PROPUESTA_ENTIDAD,
    PATRON_PROPUESTA_FX,
)
from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
from core.sanitizador_html_css import escapar_html, validar_identificador_css
from core.sanitizador_literario import SanitizadorLiterario
from core.sanitizador_svg import procesar_vinetas_svg_en_texto

logger = logging.getLogger("NovelaViva.ParserPreprocesador")


def compilar_patrones_lexico_parser(
    verbos_dialogo: Dict[str, Any],
) -> Tuple[re.Pattern, re.Pattern, re.Pattern, re.Pattern, Optional[re.Pattern], Optional[re.Pattern]]:
    """Compila regexes morfológicos y patrones universales de reliquias/aura tabú."""
    morf_cfg = verbos_dialogo.get("morfologia", {})
    pref_patron = r'(?:\b(?:se|le|les|me|nos|te)\s+)?'
    v_lista = morf_cfg.get("verbos_acotacion", [
        "dijo", "preguntó", "respondió", "contestó", "exclamó", "gritó",
        "murmuró", "susurró", "inquirió", "declaró", "añadió", "pensó",
    ])
    v_regex = "|".join(re.escape(v) for v in v_lista)
    re_verbos_acotacion = re.compile(rf'{pref_patron}\b(?:{v_regex})\b', re.IGNORECASE)
    re_pronombre_postpuesto = re.compile(rf'{pref_patron}\b({v_regex})\s+(él|ella)\b', re.IGNORECASE)
    re_enclitico_1ra = re.compile(r'\b(pregunt|dij|exclam|respond|murmur|susurr)ome\b', re.IGNORECASE)
    re_verbos_percepcion = re.compile(
        r'\b(?:miró|miraba|vio|veía|sintió|sentía|escuchó|escuchaba|notó|notaba|observó|observaba)\b',
        re.IGNORECASE,
    )

    patron_reliquia: Optional[re.Pattern] = None
    patron_aura_tabu: Optional[re.Pattern] = None
    try:
        ruta_lex = Path(__file__).resolve().parent.parent / "global_db" / "lexico_efectos.json"
        lex_d = json.loads(ruta_lex.read_text(encoding="utf-8")) if ruta_lex.exists() else {}
        r_cfg, t_cfg = lex_d.get("reliquias", {}), lex_d.get("aura_tabu", {})
        s_art = "|".join(re.escape(s) for s in r_cfg.get("sustantivos_artefactos", [])) or (
            r"escultura|estatuilla|estatua|anillo|amuleto|medallón|pergamino|reliquia|"
            r"llave|cáliz|sello|moneda|orbe|cristal|daga|caja|piedra"
        )
        m_nob = "|".join(re.escape(m) for m in r_cfg.get("materiales_nobles", [])) or (
            r"piedra|jade|oro|plata|bronce|hueso|obsidiana|hierro|madera|cristal|marfil|sangre"
        )
        a_rel = "|".join(re.escape(a) for a in r_cfg.get("atributos_reliquia", [])) or (
            r"azabache|antiguo|antigua|negro|negra|carmesí|dorado|dorada|plateado|plateada"
        )
        patron_reliquia = re.compile(
            rf'\b((?:una?\s+)?(?:{s_art})\s+(?:de\s+(?:{m_nob})\s*)?(?:(?:de\s+)?color\s+[a-záéíóúñ]+'
            rf'(?:\s+(?!\b(?:de|en|con|por|para|a)\b)[a-záéíóúñ]+)?|[a-záéíóúñ]+\s+(?:{a_rel})|(?:{a_rel})))\b',
            re.IGNORECASE,
        )
        c_tab = "|".join(re.escape(c) for c in t_cfg.get("sustantivos_conceptos", [])) or (
            r"aura|energía|presencia|vibra|poder|magia|rito|ritual|tribu|secta|tema|"
            r"asunto|conocimiento|maldición|consecuencia|origen"
        )
        j_tab = "|".join(re.escape(j) for j in t_cfg.get("adjetivos_prohibicion", [])) or (
            r"siniestro|siniestra|tabú|demoníaco|demoníaca|prohibido|prohibida|maldito|maldita|"
            r"inimaginable|profano|profana|abismal"
        )
        m_tab = "|".join(re.escape(m) for m in t_cfg.get("modismos_mal", [])) or r"alinead[oa]s?\s+con\s+el\s+mal"
        patron_aura_tabu = re.compile(rf'\b((?:(?:{c_tab})s?\s+(?:{j_tab})s?|(?:{m_tab})))\b', re.IGNORECASE)
    except Exception as err:
        logger.warning(f"No se pudo cargar léxico universal en ParserTexto: {err}")

    return re_verbos_acotacion, re_pronombre_postpuesto, re_enclitico_1ra, re_verbos_percepcion, patron_reliquia, patron_aura_tabu


def resetear_estado_parser(ctx: Any, preservar_contexto_inicial: bool = False) -> None:
    """Restaura estado transitorio por capítulo; en reúso posterior limpia también POV y diálogo."""
    if not preservar_contexto_inicial:
        ctx.dialogo_nlp.cola_ping_pong.clear()
        ctx.dialogo_nlp.interlocutores_activos.clear()
        ctx.dialogo_nlp.ultimo_hablante = None
        ctx.dialogo_nlp.ultimo_texto_hablado = None
        ctx.pov_actual_id = None
        ctx.personajes_en_escena_actual.clear()
    ctx.ultimo_hablante_por_genero = {"M": None, "F": None}
    ctx.hablante_pendiente_intro = None
    ctx.pensador_pendiente_intro = None
    ctx.ultimo_hablante_introducido = None
    ctx.consecutivos_narracion = 0
    ctx.ultimo_elemento_narrativo = None
    ctx.ultimo_pensador_id = None
    ctx.ultimo_hablante_id = None
    ctx.personajes_incapacitados_escena.clear()
    ctx.personajes_con_accion_fisica_escena.clear()
    ctx.ultimo_parrafo_mencion.clear()
    ctx.propuestas_fx_emitidas.clear()
    ctx.propuestas_entidades_emitidas.clear()
    ctx.ultimos_tokens.clear()
    ctx.es_tier_gemini = False
    ctx.ilustraciones_slots_emitidas = []
    ctx.mapa_ilustraciones_slots = {}


_ESCALAS_FX_PERMITIDAS = frozenset({
    "escala-susurro", "escala-fuerte", "escala-grito",
    "escala-solemne", "escala-rugido", "escala-colosal",
})
_CAPA_B_FX_PERMITIDAS = frozenset({
    "fx-grito", "fx-terror", "fx-impacto",
    "fx-revelacion", "fx-locura", "fx-susurro",
})
_CAPA_C_FX_PERMITIDAS = frozenset({
    "fx-sangre", "fx-corte", "fx-fuego",
    "fx-hielo", "fx-veneno", "fx-luz", "fx-oscuridad",
}) | frozenset(
    item["clase"] for item in ESTILOS_DINAMICOS_ATOMICOS
    if isinstance(item, dict) and isinstance(item.get("clase"), str)
)


def _clasificar_token_fx(raw_tok: str) -> Tuple[Optional[str], Optional[str]]:
    tok = validar_identificador_css(raw_tok, "dinamico")
    if tok in _ESCALAS_FX_PERMITIDAS:
        return "AB", tok
    if not raw_tok.lower().startswith(("fx-", "escala-")):
        pref = f"fx-{tok}"
        if pref in _CAPA_B_FX_PERMITIDAS:
            return "AB", pref
        if pref in _CAPA_C_FX_PERMITIDAS:
            return "C", pref
    if tok in _CAPA_B_FX_PERMITIDAS:
        return "AB", tok
    if tok in _CAPA_C_FX_PERMITIDAS:
        return "C", tok
    return None, None


def clasificar_capas_fx(style_str: str) -> Tuple[Tuple[str, ...], Tuple[str, ...]] | Any:
    """Resuelve tokens combinables ⟦FX:...⟧ por lista blanca SSOT separando Capa A/B y Capa C."""
    raw_tokens = [t for t in re.split(r'[+\s]+', str(style_str or "").strip()) if t]
    capa_ab = []
    capa_c = []
    for raw_tok in raw_tokens:
        capa, cls_val = _clasificar_token_fx(raw_tok)
        if capa == "AB" and cls_val and cls_val not in capa_ab:
            capa_ab.append(cls_val)
        elif capa == "C" and cls_val and cls_val not in capa_c:
            capa_c.append(cls_val)
    return capa_ab, capa_c


def formatear_fx_dinamico_match(m: re.Match) -> str:
    """Valida tokens combinables ⟦FX:...⟧ por lista blanca y separa capas A/B y C en nodos anidados."""
    capa_ab, capa_c = clasificar_capas_fx(m.group("style"))
    texto_seguro = escapar_html(m.group("text"))
    if not capa_ab and not capa_c:
        return texto_seguro
    if capa_ab and capa_c:
        return (
            f'<span class="fx-dinamico {" ".join(capa_ab)}">'
            f'<span class="{" ".join(capa_c)}">{texto_seguro}</span></span>'
        )
    clases = " ".join(capa_ab or capa_c)
    return f'<span class="fx-dinamico {clases}">{texto_seguro}</span>'


_formatear_fx_dinamico_match = formatear_fx_dinamico_match


def _resolver_limite_compilador_ctx(ctx: Any, clave: str, defecto: int) -> int:
    directo = getattr(ctx, clave, None)
    if directo is not None:
        try:
            return max(0, int(directo))
        except (TypeError, ValueError):
            return defecto
    gestor = getattr(ctx, "gestor_ia", None)
    for src in (getattr(ctx, "config", None), getattr(gestor, "config", None), getattr(gestor, "ia_config", None)):
        if isinstance(src, dict):
            val = src.get("compilador", {}).get(clave)
            if val is None:
                val = src.get("ia", {}).get(clave)
            if val is None and clave in src:
                val = src.get(clave)
            if val is not None:
                try:
                    return max(0, int(val))
                except (TypeError, ValueError):
                    return defecto
    return defecto


def _resolver_max_vinetas_ctx(ctx: Any) -> int:
    return _resolver_limite_compilador_ctx(ctx, "max_vinetas_por_capitulo", 0)


def _resolver_max_ilustraciones_ctx(ctx: Any) -> int:
    return _resolver_limite_compilador_ctx(ctx, "max_ilustraciones_por_capitulo", MAX_ILUSTRACIONES_CAPITULO)


_RE_LINEA_DIALOGO_TAG = re.compile(r'^(?:⟦H:[^⟧]+⟧\s*)*(?:—|--|[«“"])')
_RE_TAG_H_NO_DIALOGO = re.compile(r'⟦H:[^⟧]+⟧(?![ \t]*(?:—|--|[«“"]))\s*')


def _purgar_tags_h_narrativos(texto: str, audit: Optional[Any] = None) -> str:
    """Elimina tags ⟦H:...⟧ incrustados en prosa no dialogal preservando intactos los diálogos (incl. mid-acotación)."""
    if not texto or "⟦H:" not in texto:
        return texto
    purgados = 0
    lineas_out = []
    for linea in texto.splitlines():
        s = linea.lstrip()
        if not s or "⟦H:" not in s or _RE_LINEA_DIALOGO_TAG.match(s):
            lineas_out.append(linea)
            continue
        nueva, n = _RE_TAG_H_NO_DIALOGO.subn("", linea)
        purgados += n
        lineas_out.append(nueva.strip() if n else linea)
    if purgados > 0 and audit and getattr(audit, "habilitado", False):
        audit.registrar_decision_validador(
            "parser_preprocesamiento",
            "purga_tag_h_narrativo",
            0,
            "eliminado",
            f"tags_h_narrativos={purgados}",
            "",
            f"{purgados} tag(s) ⟦H:...⟧ eliminados de líneas no dialogales",
        )
    return "\n".join(lineas_out)


def preprocesar_texto_capitulo(ctx: Any, texto_crudo: str) -> str:
    """Segmenta, traduce si es inglés, pre-sanitiza una vez y extrae propuestas/FX sin duplicidad."""
    audit = getattr(ctx, "audit", None)
    aud_on = bool(audit and getattr(audit, "habilitado", False))
    ini_ms = audit.elapsed_ms() if aud_on else 0.0
    texto_segmentado = SanitizadorLiterario.segmentar_bloques_narrativos(texto_crudo)
    if MotorTraduccionLiteraria.detectar_idioma(texto_segmentado) == "en":
        texto_segmentado = MotorTraduccionLiteraria.traducir_capitulo(
            texto_segmentado,
            gestor_ia=ctx.gestor_ia,
            db_personajes=ctx.db_personajes,
            db_sitios=ctx.db_sitios_y_sistemas,
            slug=ctx.slug,
            biblioteca_path=ctx.biblioteca_path,
            audit=audit,
        )
    texto_segmentado = sanitizar_rayas_espurias_y_asteriscos(texto_segmentado)
    texto_segmentado = _purgar_tags_h_narrativos(texto_segmentado, audit=audit)
    texto_segmentado = SanitizadorLiterario.convertir_introduccion_a_inciso(texto_segmentado)
    texto_segmentado = re.sub(r'—:\s*(?=[¡¿A-ZÁÉÍÓÚ])', ':\n\n—', texto_segmentado)

    def _limpiar_epico_en_dialogo(m: re.Match) -> str:
        s = m.group(0)
        m_comp = re.search(r'⟦E:(?:Revelacion|Sangre|Locura)⟧\s*«?([^»⟦]+)»?\s*⟦/E⟧\s*(?:—|--)\s*([^—\n]+)', s, re.IGNORECASE)
        if m_comp:
            return f"—{m_comp.group(1).strip()} —{m_comp.group(2).strip()}"
        if s.lstrip().startswith("—") or re.search(
            r'—\s*(?:dijo|inclinándose|continuando|preguntó|respondió|rugió|gritó|bramó|exclamó|susurró|murmuró)',
            s,
            re.IGNORECASE,
        ):
            return re.sub(r'⟦E:(?:Revelacion|Sangre|Locura)⟧\s*«?([^»⟦]+)»?\s*⟦/E⟧', r'\1', s, flags=re.IGNORECASE)
        return s

    texto_segmentado = re.sub(
        r'^.*⟦E:(?:Revelacion|Sangre|Locura)⟧.*$',
        _limpiar_epico_en_dialogo,
        texto_segmentado,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    texto_segmentado = re.sub(r'—\.\s*(?=⟦P:)', '.\n\n', texto_segmentado)
    texto_segmentado = re.sub(r'—\.\s*(?=⟦H:|[“"«])', r'.\n\n—', texto_segmentado)

    prop_fx = prop_ent = prop_err = 0
    for idx_pat, (pat, reg_fn) in enumerate(((PATRON_PROPUESTA_FX, ctx._registrar_propuesta_fx), (PATRON_PROPUESTA_ENTIDAD, ctx._registrar_propuesta_entidad))):
        for m in pat.finditer(texto_segmentado):
            try:
                raw_j = m.group("propuesta").translate(str.maketrans('«»“”‘’', '""""\'\''))
                reg_fn(json.loads(raw_j))
                if idx_pat == 0:
                    prop_fx += 1
                else:
                    prop_ent += 1
            except Exception as err:
                prop_err += 1
                logger.warning(f"Propuesta IA malformada ignorada ({pat.pattern[:24]}): {err}")
        texto_segmentado = pat.sub('', texto_segmentado)

    fx_din = len(PATRON_FX_DINAMICO.findall(texto_segmentado)) if aud_on else 0
    texto_segmentado, fx_bloques = expandir_fx_bloques_climax(
        texto_segmentado,
        resolver_clases_fn=clasificar_capas_fx,
    )
    texto_segmentado = PATRON_FX_DINAMICO.sub(formatear_fx_dinamico_match, texto_segmentado)
    texto_segmentado, svg_stats = procesar_vinetas_svg_en_texto(
        texto_segmentado, max_vinetas=_resolver_max_vinetas_ctx(ctx)
    )
    cap_actual_ctx = getattr(ctx, "cap_actual", None)
    novel_dir_ctx = ctx._resolver_novel_dir() if hasattr(ctx, "_resolver_novel_dir") else None
    texto_segmentado, slots_ilus = extraer_y_resolver_ilustraciones(
        texto_segmentado,
        cap_stem=cap_actual_ctx,
        novel_dir=novel_dir_ctx,
        max_ilustraciones=_resolver_max_ilustraciones_ctx(ctx),
        marcador_pendiente=(cap_actual_ctx is None),
    )
    ctx.ilustraciones_slots_emitidas = list(slots_ilus)
    ctx.mapa_ilustraciones_slots = {s["id"]: s for s in slots_ilus}
    patron_ep = re.compile(r'(^|[\n.!?])\s*(⟦E:(?:Revelacion|Sangre|Locura)⟧[\s\S]*?⟦/E⟧)\s*\.?\s*(?=[.!?\n]|$)', re.IGNORECASE)
    texto_segmentado = patron_ep.sub(r'\1\n\n\2\n\n', texto_segmentado)
    texto_segmentado = re.sub(
        r'([.!?]|</em>|(?<=\S)(?<!\*)\*(?!\*))\s*(?:</em>|(?<=\S)(?<!\*)\*(?!\*)|<em>)?\s*(—(?!\s*[^—\n]+—)(?:\.\.\.|[A-ZÁÉÍÓÚ¡¿«"\']))',
        r'\1\n\n\2',
        texto_segmentado,
    )
    salida = SanitizadorLiterario.desempaquetar_dialogos_multiples(texto_segmentado)
    if aud_on:
        audit.registrar_etapa(
            "parser_preprocesamiento",
            ini_ms,
            max(0.0, audit.elapsed_ms() - ini_ms),
            entrada_resumen=resumen_texto(texto_crudo),
            salida_resumen=resumen_texto(salida),
            delta_stats={
                "propuestas_fx": prop_fx,
                "propuestas_entidad": prop_ent,
                "propuestas_malformadas": prop_err,
                "fx_dinamicos": fx_din,
                "fx_bloques": fx_bloques,
                "vinetas_svg_aceptadas": svg_stats["aceptadas"],
                "vinetas_svg_rechazadas": svg_stats["rechazadas_seguridad"],
                "vinetas_svg_descartadas": svg_stats["descartadas_limite"],
                "ilustraciones_slots": len(slots_ilus),
            },
        )
    return salida
