"""
core/ia_gemini_prompt.py - Ensamblaje de systemInstruction nativa, micro-glosario estructurado
y muestreo determinista multi-ventana para Gemini (<= 180 LOC).
"""

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from core.ia_gemini_config import (
    MAX_ILUSTRACIONES_DEFECTO,
    MAX_VINETAS_DEFECTO,
    PREAMBULO_EDITORIAL_DEFECTO,
    PROMPT_SCHEMA_VERSION,
    REGLA_BLOQUE_1_CONTINUACION,
    REGLA_BLOQUE_2_VOCES,
    REGLA_BLOQUE_3_DIRECCION,
    REGLA_ENTIDAD_TEXTO,
    asegurar_prompts_defecto_config,
    construir_payload_traduccion,
)

_RE_LINEA_VINETA_LEGACY = re.compile(
    r'^\s*(?:\d+\.\s*)?(?:VIÑETAS?\s+SVG\b|<figure\b|[^\n]*(?:<figure\b|<svg\b|vineta-escena))[^\n]*$',
    re.IGNORECASE,
)
_RE_LINEA_PENSAMIENTO_LEGACY = re.compile(
    r'^\s*(?:\d+\.\s*)?PENSAMIENTOS\s+INTERNOS\s*\(<em>\)[^\n]*$',
    re.IGNORECASE,
)
_RE_LINEA_LEGACY_DUPLICADA = re.compile(
    r'^\s*(?:\d+\.\s*)?(?:DI[ÁA]LOGOS\s+Y\s+ATRIBUCI[ÓO]N\b|NOTAS\s+DEL\s+EDITOR\b|FIDELIDAD\s+ESTRUCTURAL\b)[^\n]*$',
    re.IGNORECASE,
)
_RE_REGLAS_CABECERA = re.compile(r'^\s*(?:REGLAS\s+OBLIGATORIAS\s+DE\s+SALIDA|BLOQUE\s+1\s*—\s*FIDELIDAD\s+Y\s+ESTRUCTURA)\s*:\s*$', re.IGNORECASE)


def _limpiar_texto_breve(texto: Any, max_chars: int = 60) -> str:
    limpio = re.sub(r'\s+', ' ', str(texto or "")).strip()
    if not limpio:
        return "-"
    return limpio if len(limpio) <= max_chars else limpio[: max(1, max_chars - 3)].rstrip() + "..."


def sanitizar_template_prompt_traduccion(prompt_template: str) -> str:
    """Depura directivas legadas duplicadas (<figure>/<svg>, <em>, placeholders) y renumera reglas base."""
    if not prompt_template or not isinstance(prompt_template, str):
        return ""
    lineas_depuradas: List[str] = []
    num_regla = 0
    for linea in prompt_template.splitlines():
        if (
            _RE_LINEA_VINETA_LEGACY.search(linea)
            or _RE_LINEA_PENSAMIENTO_LEGACY.search(linea)
            or _RE_LINEA_LEGACY_DUPLICADA.search(linea)
        ):
            continue
        if re.search(r'^\s*Texto\s+a\s+traducir\s*:\s*$', linea, re.IGNORECASE):
            continue
        limpia = re.sub(r'\b(el\s+glosario)\s+\{glosario\}', r'\1 estructurado', linea, flags=re.IGNORECASE)
        limpia = re.sub(r'\bseg[úu]n\s*\{glosario\}', 'según el glosario estructurado', limpia, flags=re.IGNORECASE)
        limpia = re.sub(r'\{glosario\}', 'el glosario estructurado', limpia) if re.search(r'\S+\s+\{glosario\}', limpia) else re.sub(r'\{glosario\}', '', limpia)
        limpia = re.sub(r'\{texto\}', '', limpia)
        limpia = re.sub(r'\s+siguiendo\s+ESTRICTAMENTE\s+el\s+glosario\s+de\s+personajes\s+registrados\s*:\s*$', '.', limpia, flags=re.IGNORECASE)
        limpia = re.sub(r'\s{2,}(?=[.,;:])', '', limpia).rstrip()
        if not limpia.strip():
            continue
        if not _RE_REGLAS_CABECERA.match(limpia) and re.match(r'^\s*\d+\.\s+', limpia):
            num_regla += 1
            limpia = re.sub(r'^\s*\d+\.', f'{num_regla}.', limpia, count=1)
        lineas_depuradas.append(limpia)
    return re.sub(r'\n{3,}', '\n\n', "\n".join(lineas_depuradas)).strip()


def _resolver_entero_config(
    clave: str,
    defecto: int,
    config: Optional[Dict[str, Any]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
) -> int:
    valor: Any = None
    if isinstance(config, dict) and isinstance(config.get("compilador"), dict):
        if clave in config["compilador"]:
            valor = config["compilador"][clave]
    if valor is None and isinstance(ia_config, dict) and clave in ia_config:
        valor = ia_config[clave]
    if valor is None and isinstance(config, dict) and isinstance(config.get("ia"), dict):
        if clave in config["ia"]:
            valor = config["ia"][clave]
    try:
        return max(0, int(valor)) if valor is not None else defecto
    except (TypeError, ValueError):
        return defecto


def resolver_max_notas_editor(
    config: Optional[Dict[str, Any]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
) -> int:
    """Resuelve max_notas_editor_por_capitulo priorizando compilador sobre ia (defecto 2)."""
    return _resolver_entero_config("max_notas_editor_por_capitulo", 2, config=config, ia_config=ia_config)


def resolver_max_vinetas_svg(
    config: Optional[Dict[str, Any]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
) -> int:
    """Resuelve max_vinetas_por_capitulo priorizando compilador sobre ia (defecto MAX_VINETAS_DEFECTO)."""
    return _resolver_entero_config("max_vinetas_por_capitulo", MAX_VINETAS_DEFECTO, config=config, ia_config=ia_config)


def resolver_max_ilustraciones(
    config: Optional[Dict[str, Any]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
) -> int:
    """Resuelve max_ilustraciones_por_capitulo priorizando compilador sobre ia (defecto MAX_ILUSTRACIONES_DEFECTO)."""
    return _resolver_entero_config("max_ilustraciones_por_capitulo", MAX_ILUSTRACIONES_DEFECTO, config=config, ia_config=ia_config)


def resolver_config_compilador(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Extrae los límites efectivos del compilador normalizados desde config."""
    cfg = config if isinstance(config, dict) else {}
    cfg_comp = cfg.get("compilador", {}) if isinstance(cfg.get("compilador"), dict) else {}
    cfg_ia = cfg.get("ia", {}) if isinstance(cfg.get("ia"), dict) else {}
    return {
        "permitir_vinetas_decorativas_genericas": bool(
            cfg_comp.get(
                "permitir_vinetas_decorativas_genericas",
                cfg_ia.get("permitir_vinetas_decorativas_genericas", False),
            )
        ),
        "max_vinetas_por_capitulo": resolver_max_vinetas_svg(config=cfg, ia_config=cfg_ia),
        "max_notas_editor_por_capitulo": resolver_max_notas_editor(config=cfg, ia_config=cfg_ia),
        "max_ilustraciones_por_capitulo": resolver_max_ilustraciones(config=cfg, ia_config=cfg_ia),
    }


def aplicar_config_compilador(
    cfg: Dict[str, Any],
    *,
    permitir_vinetas_decorativas_genericas: bool,
    max_vinetas_por_capitulo: int,
    max_notas_editor_por_capitulo: int,
    max_ilustraciones_por_capitulo: int,
) -> Dict[str, Any]:
    """Aplica la configuración del compilador asegurando prompts base completos."""
    comp = cfg.setdefault("compilador", {})
    if not isinstance(comp, dict):
        comp = {}
        cfg["compilador"] = comp
    comp["permitir_vinetas_decorativas_genericas"] = bool(permitir_vinetas_decorativas_genericas)
    comp["max_vinetas_por_capitulo"] = int(max_vinetas_por_capitulo)
    comp["max_notas_editor_por_capitulo"] = int(max_notas_editor_por_capitulo)
    comp["max_ilustraciones_por_capitulo"] = int(max_ilustraciones_por_capitulo)
    asegurar_prompts_defecto_config(cfg)
    return cfg


def construir_system_instruction_traduccion(
    prompts: Optional[Dict[str, Any]] = None,
    max_notas_editor: Optional[int] = None,
    catalogo_fx_texto: str = "",
    incluir_entidades_unificadas: bool = False,
    max_vinetas_svg: Optional[int] = None,
    max_ilustraciones: Optional[int] = None,
) -> str:
    """Consolida instrucciones editoriales en 3 bloques numerados sin duplicidad ni saltos."""
    tpl = prompts.get("traduccion_literaria", "") if isinstance(prompts, dict) else ""
    base = sanitizar_template_prompt_traduccion(tpl) or PREAMBULO_EDITORIAL_DEFECTO
    base = re.sub(
        r'(?im)^\s*REGLAS\s+OBLIGATORIAS\s+DE\s+SALIDA\s*:',
        'BLOQUE 1 — FIDELIDAD Y ESTRUCTURA:',
        base,
        count=1,
    )
    if "BLOQUE 1 — FIDELIDAD Y ESTRUCTURA:" not in base:
        base = f"{base}\nBLOQUE 1 — FIDELIDAD Y ESTRUCTURA:"
    num_base = len(re.findall(r'(?m)^\s*\d+\.\s+', base))
    n = num_base

    bloque1 = list(REGLA_BLOQUE_1_CONTINUACION)
    if max_vinetas_svg is not None and int(max_vinetas_svg) > 0:
        limite_v = max(1, int(max_vinetas_svg))
        bloque1[-1] = (
            f'FIDELIDAD ESTRUCTURAL Y VIÑETAS SVG CONTEXTUALES (ACTIVAS): Traduce únicamente el contenido presente en el original sin inventar títulos intermedios (# Capítulo...) ni eslóganes finales. '
            f'Si la escena ofrece un momento visual icónico o atmósfera clave, incluye activamente de 1 a {limite_v} viñeta(s) vectorial(es) limpia(s) solo-imagen en su propia línea con '
            f'`⟦VINETA_SVG: <svg viewBox="0 0 320 180">...</svg>⟧` (SOLO geometría y gradientes `path`/`circle`/`ellipse`/`rect`/`line`/`polygon`/`defs`/`linearGradient`/`radialGradient`; PROHIBIDO `<text>`, `<script>`, `<style>`, `on*`, títulos o `<figcaption>`).'
        )

    bloque2 = list(REGLA_BLOQUE_2_VOCES)
    if incluir_entidades_unificadas:
        bloque2.append(REGLA_ENTIDAD_TEXTO)

    bloque3 = list(REGLA_BLOQUE_3_DIRECCION)
    if max_notas_editor is not None:
        limite = max(0, int(max_notas_editor))
        if limite == 0:
            bloque3[1] = 'NOTAS DE EDITOR: (DESACTIVADAS) PROHIBIDO emitir bloques <div class="editor-note"> ni comentarios de editor en este capítulo.'
        else:
            bloque3[1] = (
                f'NOTAS DE EDITOR: Máximo {limite} nota(s) (incluye activamente de 1 a {limite}) de comentario editorial cómplice o irónico '
                'con formato `<div class="editor-note"><strong>[🍿] Nota del Editor:</strong> ...</div>`, variando el emoji de apertura (ej. 🍿, 💀, 🕵️‍♂️) y tono vivo sobre la escena (sin spoilers ni tono enciclopédico), con distancia mínima de 8 párrafos entre ellas.'
            )
    if max_ilustraciones is not None:
        limite_i = max(0, int(max_ilustraciones))
        if limite_i == 0:
            bloque3[2] = 'ILUSTRACIONES EDITORIALES: (DESACTIVADAS) PROHIBIDO emitir marcadores `⟦ILUSTRACION:...⟧` en este capítulo.'
        else:
            bloque3[2] = (
                f'ILUSTRACIONES EDITORIALES (1–{limite_i} MOMENTOS VISUALES): Si el capítulo ofrece escenas visuales icónicas, sugiere en su propia línea separada '
                f'(fuera de cajas y diálogos) de 1 a {limite_i} marcadores ligeros con formato `⟦ILUSTRACION: descripción visual cinematográfica en español | pie breve opcional⟧`. '
                'PROHIBIDO describir texto superpuesto o globos de diálogo.'
            )

    lineas_reglas: List[str] = []
    for r in bloque1:
        n += 1
        lineas_reglas.append(f"{n}. {r}")
    lineas_reglas.append("BLOQUE 2 — VOCES Y PERSONAJES:")
    for r in bloque2:
        n += 1
        lineas_reglas.append(f"{n}. {r}")
    lineas_reglas.append("BLOQUE 3 — DIRECCIÓN EDITORIAL VIVA:")
    for r in bloque3:
        n += 1
        lineas_reglas.append(f"{n}. {r}")

    instruccion = f"{base.rstrip()}\n" + "\n".join(lineas_reglas)
    if catalogo_fx_texto and catalogo_fx_texto.strip():
        instruccion = f"{instruccion}\n\n[FX ACTIVOS]:\n{catalogo_fx_texto.strip()}"
    return instruccion.strip()


def proteger_separadores_escena(texto: str) -> str:
    """Preserva divisores de escena literarios como <hr class="scene-break" /> antes del envío."""
    return re.sub(r'(?m)^\s*(?:——|\*\*\*|---|\.{3,}|\.\s\.\s\.|…)\s*$', '<hr class="scene-break" />', texto or "")


def formatear_micro_glosario_estructurado(
    texto: str, db_personajes: Optional[Dict[str, Any]] = None,
    db_sitios: Optional[Dict[str, Any]] = None, max_rol_chars: int = 60,
) -> Tuple[str, Dict[str, Any]]:
    """Genera micro-glosario determinista (`id | nombre | genero | alias | rol`) y su mapa de auditoría."""
    texto_lower = texto.lower() if texto and texto.strip() else None
    lineas: List[str] = []
    meta_p: Dict[str, Dict[str, Any]] = {}
    meta_s: Dict[str, Dict[str, Any]] = {}

    db_p = db_personajes if isinstance(db_personajes, dict) else {}
    for pid in sorted(db_p.keys()):
        pdata = db_p.get(pid)
        if not isinstance(pdata, dict):
            continue
        nombre = str(pdata.get("nombre_mostrar") or pid).strip()
        aliases = list(dict.fromkeys(str(a).strip() for a in (pdata.get("alias") or []) if str(a).strip()))
        if texto_lower is not None and not any(c.lower() in texto_lower for c in (pid, nombre, *aliases) if c):
            continue
        genero = str(pdata.get("genero") or "O").strip().upper() or "O"
        rol_breve = _limpiar_texto_breve(pdata.get("personalidad") or pdata.get("rol"), max_chars=max_rol_chars)
        alias_csv = ", ".join(aliases) if aliases else "-"
        lineas.append(f"- id={pid} | nombre={nombre} | genero={genero} | alias={alias_csv} | rol={rol_breve}")
        meta_p[pid] = {"nombre": nombre, "genero": genero, "alias": aliases, "rol": rol_breve}

    sitios = db_sitios.get("sitios", {}) if isinstance(db_sitios, dict) else {}
    if isinstance(sitios, dict):
        for sid in sorted(sitios.keys()):
            sdata = sitios.get(sid)
            if not isinstance(sdata, dict):
                continue
            nombre_s = str(sdata.get("subtitulo_escena") or sdata.get("titulo_ornamental") or sid).strip()
            claves = list(dict.fromkeys(str(c).strip() for c in (sdata.get("nombres_clave") or []) if str(c).strip()))
            if texto_lower is not None and not any(c.lower() in texto_lower for c in (sid, nombre_s, *claves) if c):
                continue
            claves_csv = ", ".join(claves) if claves else "-"
            lineas.append(f"- sitio_id={sid} | nombre={nombre_s} | claves={claves_csv}")
            meta_s[sid] = {"nombre": nombre_s, "claves": claves}

    bloque = "\n".join(lineas) if lineas else "Ninguno"
    return bloque, {"schema_version": PROMPT_SCHEMA_VERSION, "personajes": meta_p, "sitios": meta_s}


def construir_prompt_usuario_traduccion(texto: str, glosario_texto: str) -> str:
    """Ensambla el turno `user` limpio con micro-glosario estructurado y capítulo protegido."""
    texto_prot = proteger_separadores_escena(texto)
    glosario_limpio = (glosario_texto or "").strip() or "Ninguno"
    return f"[GLOSARIO ESTRUCTURADO]:\n{glosario_limpio}\n\n[TEXTO A TRADUCIR]:\n{texto_prot}"


def resolver_thinking_budget(
    ia_config: Optional[Dict[str, Any]] = None, config: Optional[Dict[str, Any]] = None, thinking_budget: Optional[int] = None,
) -> int:
    """Resuelve `ia.gemini.thinking_budget` sin mutar `config.json` (por defecto 0)."""
    valor: Any = thinking_budget
    if valor is None:
        gemini_cfg: Dict[str, Any] = {}
        if isinstance(ia_config, dict) and isinstance(ia_config.get("gemini"), dict):
            gemini_cfg = ia_config["gemini"]
        elif isinstance(config, dict):
            ia_sec = config.get("ia", {})
            gemini_cfg = ia_sec.get("gemini", {}) if isinstance(ia_sec, dict) and ia_sec.get("gemini") else config.get("gemini", {})
        valor = gemini_cfg.get("thinking_budget", 0) if isinstance(gemini_cfg, dict) else 0
    try:
        return max(0, int(valor))
    except (TypeError, ValueError):
        return 0


def construir_payload_traduccion_nativo(
    prompt_usuario: str, modelo: str, system_instruction: str, thinking_budget: int = 0,
) -> Dict[str, Any]:
    """Construye el payload nativo de Gemini con `systemInstruction` separada y `thinkingBudget`."""
    return construir_payload_traduccion(prompt_usuario, modelo, system_instruction=system_instruction, thinking_budget=thinking_budget)


def filtrar_conocidos_determinista(conocidos: Iterable[str], texto: str, limite: int = 60) -> List[str]:
    """Ordena conocidos determinísticamente priorizando menciones presentes en el capítulo."""
    unicos = sorted({str(c).strip() for c in (conocidos or ()) if str(c).strip()}, key=lambda s: (s.lower(), s))
    texto_lower = (texto or "").lower()
    presentes = [c for c in unicos if c.lower() in texto_lower]
    ausentes = [c for c in unicos if c.lower() not in texto_lower]
    return (presentes + ausentes)[: max(0, int(limite))]


def muestrear_texto_multiventana(texto: str, max_chars_total: int = 6000) -> str:
    """Muestrea inicio, centro y cierre del capítulo para descubrir entidades más allá del char 5,000."""
    crudo = texto or ""
    limite = max(300, int(max_chars_total))
    if len(crudo) <= limite:
        return crudo
    ventana = max(100, limite // 3)
    medio_ini = max(0, (len(crudo) // 2) - (ventana // 2))
    return f"{crudo[:ventana].rstrip()}\n\n[...]\n\n{crudo[medio_ini : medio_ini + ventana].strip()}\n\n[...]\n\n{crudo[-ventana:].lstrip()}"


def construir_prompt_descubrimiento(
    texto: str, conocidos: Iterable[str], prompts: Optional[Dict[str, Any]] = None,
    limite_conocidos: int = 60, max_chars_texto: int = 6000,
) -> str:
    """Construye el prompt determinista multi-ventana para descubrir entidades con Gemini."""
    tpl = prompts.get("descubrir_entidades", "{conocidos_json}\n{texto}") if isinstance(prompts, dict) else "{conocidos_json}\n{texto}"
    conocidos_det = filtrar_conocidos_determinista(conocidos, texto, limite=limite_conocidos)
    texto_muestra = muestrear_texto_multiventana(texto, max_chars_total=max_chars_texto)
    return tpl.format(conocidos_json=json.dumps(conocidos_det, ensure_ascii=False), texto=texto_muestra)
