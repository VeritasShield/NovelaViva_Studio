"""
NovelaViva Studio - Generador de Estilos CSS y Reglas de Paginación A4
======================================================================
Módulo especializado en generación de reglas CSS dinámicas:
- Overrides de UI del lector (:root, @media print, temas, tipografía).
- Estilos de insignias y color de voz de personajes.
- Filtro SVG de viscosidad de fluidos.
- Paginación A4 screen y preparación de DOM para headless Playwright.
"""

import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from core.fx_estilos_dinamicos import CLASES_FX_INTEGRADO, generar_css_efectos_personalizados
from core.paginacion_hojas import (
    HOJA_A4_ALTO_PX,
    HOJA_A4_ANCHO_PX,
    ILUSTRACION_ESCALA_A4_DEFECTO,
    generar_css_hojas_a4,
    normalizar_escala_ilustracion_pct,
)
from core.parser_fx_tokens import MAX_PROPUESTAS_FX_CAPITULO
from core.repositorio_global import RepositorioGlobalError, repositorio_global
from core.sanitizador_html_css import (
    escapar_html,
    validar_color_css,
    validar_fuente_css,
    validar_identificador_css,
    validar_tamano_fuente_css,
)

logger = logging.getLogger("NovelaViva.GeneradorEstilosCSS")

A4_VIEWPORT_WIDTH_PX: int = HOJA_A4_ANCHO_PX
A4_VIEWPORT_HEIGHT_PX: int = HOJA_A4_ALTO_PX

_CSS_EXTRA_PAGINACION_A4: str = """
section.nv-hoja-a4 .fx-bloque {
  break-inside: avoid !important;
  page-break-inside: avoid !important;
}
body > svg {
  position: fixed !important;
  top: 0 !important;
  left: 0 !important;
  width: 0 !important;
  height: 0 !important;
  pointer-events: none !important;
  z-index: -1 !important;
}
"""


_PATRON_SLOT_ID_CSS = re.compile(r'^ilus_(0[1-9]|[1-9]\d)$')
_CLASES_FX_ESTATICAS = frozenset({
    "fx-dinamico", "fx-bloque", "fx-materia", "fx-flujo", "fx-agonia", "fx-apodo-amenaza",
    "fx-arma-maldita", "fx-aura-tabu", "fx-coro-voces", "fx-ejecucion-bestial",
    "fx-escritura-efimera", "fx-impacto-metalico", "fx-inscripcion-liquida",
    "fx-letania-dogma", "fx-palabra-poder", "fx-portada-libro", "fx-rango-poder",
    "fx-reaccion-muda", "fx-reliquia-item", "fx-sonido-ambiente", "fx-titulo-obra",
})
_RE_FX_DINAMICO_HTML = re.compile(
    r'<span\b[^>]*\bclass="([^"]*\bfx-(?:dinamico|materia)\b[^"]*)"[^>]*>'
    r'(?:\s*<span\b[^>]*\bclass="([^"]*)"[^>]*>)?',
    re.IGNORECASE,
)


def _extraer_propuestas_fx_elementos(
    elementos: Optional[Iterable[Any]],
    reglas_activas: Iterable[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Extrae clases fx-* validadas de PROPUESTA_FX realmente usadas en los elementos del capítulo."""
    if not elementos:
        return []
    excluidas: Set[str] = set(CLASES_FX_INTEGRADO) | set(_CLASES_FX_ESTATICAS)
    for regla in reglas_activas or ():
        if not isinstance(regla, dict):
            continue
        raw_c = regla.get("clases_aplicar") or ()
        lista = raw_c if isinstance(raw_c, (list, tuple, set)) else [raw_c]
        for rc in lista:
            val = validar_identificador_css(str(rc or ""), "")
            if val:
                excluidas.add(val)

    propuestas: List[Dict[str, Any]] = []
    vistas: Set[str] = set()
    for elem in elementos:
        html_txt = getattr(elem, "contenido_html", None) if not isinstance(elem, dict) else elem.get("contenido_html")
        if not isinstance(html_txt, str) or "fx-" not in html_txt:
            continue
        for m in _RE_FX_DINAMICO_HTML.finditer(html_txt):
            for grp in (m.group(1), m.group(2)):
                if not grp:
                    continue
                for tok in grp.split():
                    cls_seg = validar_identificador_css(tok, "")
                    if not cls_seg or not cls_seg.startswith("fx-") or cls_seg in excluidas or cls_seg in vistas:
                        continue
                    vistas.add(cls_seg)
                    propuestas.append({"id_efecto": cls_seg[3:].replace("-", "_"), "clases_aplicar": [cls_seg]})
                    if len(propuestas) >= MAX_PROPUESTAS_FX_CAPITULO:
                        return propuestas
    return propuestas


def generar_css_escalas_ilustraciones(slots_o_mapa: Any) -> str:
    """Genera reglas CSS seguras `[data-slot="ilus_XX"] { --ilus-escala: ...; }` desde manifest o mapa."""
    pares: List[Tuple[str, float]] = []
    if isinstance(slots_o_mapa, dict):
        items = list(slots_o_mapa.items())
    elif isinstance(slots_o_mapa, list):
        items = [(it.get("id"), it.get("escala_pct")) for it in slots_o_mapa if isinstance(it, dict)]
    else:
        items = []
    vistos: Set[str] = set()
    for raw_id, raw_pct in items:
        sid = str(raw_id or "").strip()
        if not _PATRON_SLOT_ID_CSS.match(sid) or sid in vistos or raw_pct is None or isinstance(raw_pct, bool):
            continue
        escala = normalizar_escala_ilustracion_pct(raw_pct, defecto=100)
        vistos.add(sid)
        pares.append((sid, escala))
    if not pares:
        return ""
    return "\n".join(
        f'.novela-container figure.ilustracion-editorial[data-slot="{sid}"] {{ --ilus-escala: {esc:.2f}; }}'
        for sid, esc in pares
    )


def generar_css_opciones_ui(opciones_ui: Optional[Dict[str, Any]]) -> str:
    """
    Genera el bloque CSS de variables dinámicas provenientes de las preferencias del lector
    (tamaño de fuente, tipografía, paleta de color/tema) para inyectar en :root, body y @media print.
    """
    if not opciones_ui:
        return ""

    raw_size = opciones_ui.get("fontSize") or opciones_ui.get("font_size") or "18pt"
    font_size = validar_tamano_fuente_css(raw_size, defecto="18pt")
    raw_family = opciones_ui.get("fontFamily") or opciones_ui.get("font_family") or "Lora"
    font_family = validar_fuente_css(str(raw_family), defecto="Lora")
    theme = opciones_ui.get("themeMode") or opciones_ui.get("theme_mode") or "dark"

    if theme == "sepia":
        bg_color, text_color = "#1c1610", "#e6d7c3"
    elif theme == "oled":
        bg_color, text_color = "#000000", "#f8fafc"
    else:
        bg_color, text_color = "#070a12", "#e2e8f0"

    raw_ilus = (
        opciones_ui.get("ilustracionEscalaPct")
        if "ilustracionEscalaPct" in opciones_ui
        else opciones_ui.get("ilustracion_escala_pct")
    )
    linea_ilus_screen = ""
    bloque_ilus_print = ""
    if raw_ilus is not None:
        escala_ilus = normalizar_escala_ilustracion_pct(raw_ilus, defecto=100)
        linea_ilus_screen = f"\n  --ilus-escala-global: {escala_ilus:.2f};"
        bloque_ilus_print = f"\n  :root {{\n    --ilus-escala-global: {escala_ilus:.2f} !important;\n  }}"

    raw_slots = opciones_ui.get("escalasSlots") if "escalasSlots" in opciones_ui else opciones_ui.get("escalas_slots")
    css_slots = generar_css_escalas_ilustraciones(raw_slots)
    bloque_slots = f"\n{css_slots}" if css_slots else ""

    return f"""
/* OVERRIDES DINÁMICOS DE UI (SINCRONIZACIÓN LECTOR / PDF / IMÁGENES) */
:root {{
  --bg-primary: {bg_color} !important;
  --bg-deep: {bg_color} !important;
  --text-main: {text_color} !important;
  --text-bone: {text_color} !important;
  --font-serif: '{font_family}', Georgia, serif !important;{linea_ilus_screen}
}}
html, body {{
  background-color: {bg_color} !important;
  color: {text_color} !important;
  font-size: {font_size};
  font-family: '{font_family}', Georgia, serif !important;
}}
@media print {{{bloque_ilus_print}
  html, body {{
    background-color: {bg_color} !important;
    color: {text_color} !important;
    font-size: {font_size} !important;
    font-family: '{font_family}', Georgia, serif !important;
  }}
}}{bloque_slots}
"""


def generar_css_personajes(db_personajes: Dict[str, Any]) -> str:
    """
    Genera dinámicamente las clases CSS únicas para cada personaje:
    - .c-<id>, .c-<short_id>: para insignias y badges con background, border y color.
    - .linea-dialogo .dialogo-habla.c-texto-<id>: color de voz SIN !important para
      permitir que las capas viscerales (.fx-sangre, .fx-corte, .fx-oscuridad) se superpongan naturalmente.
    """
    reglas: List[str] = ["/* Clases de Estilo Específicas por Personaje */"]
    short_ids_asignados: Set[str] = set()

    for raw_pid, pdata in db_personajes.items():
        pid = validar_identificador_css(str(raw_pid), "personaje")
        color_texto = validar_color_css(pdata.get("color_texto"), "#e2e8f0")
        color_fondo = validar_color_css(pdata.get("color_fondo"), "rgba(30, 41, 59, 0.45)")
        color_borde = validar_color_css(pdata.get("color_borde"), "rgba(148, 163, 184, 0.4)")
        fuente = validar_fuente_css(pdata.get("fuente_especial"), "Cinzel")

        raw_short = pdata.get("css_alias") or (pid.split("_")[0] if "_" in pid else pid)
        short_id = validar_identificador_css(str(raw_short), pid)
        usar_short = bool(short_id and short_id != pid and short_id not in short_ids_asignados)
        if usar_short:
            short_ids_asignados.add(short_id)
            selector = f".c-{pid}, .c-{short_id}"
            selector_habla = (
                f".linea-dialogo .dialogo-habla.c-texto-{pid}, "
                f".linea-dialogo .dialogo-habla.c-texto-{short_id}"
            )
        else:
            selector = f".c-{pid}"
            selector_habla = f".linea-dialogo .dialogo-habla.c-texto-{pid}"

        regla_badge = (
            f"{selector} {{\n"
            f"  color: {color_texto} !important;\n"
            f"  background: {color_fondo} !important;\n"
            f"  border-color: {color_borde} !important;\n"
            f"  font-family: '{fuente}', var(--font-epic);\n"
            f"}}"
        )
        reglas.append(regla_badge)

        regla_habla = (
            f"{selector_habla} {{\n"
            f"  color: {color_texto};\n"
            f"}}"
        )
        reglas.append(regla_habla)

    return "\n".join(reglas)


def generar_css_efectos_activos(
    lexico_efectos: Optional[Dict[str, Any]] = None,
    elementos: Optional[Iterable[Any]] = None,
) -> str:
    """Genera CSS SSOT para efectos activos aprobados y propuestas válidas usadas en el capítulo actual."""
    lexico = lexico_efectos
    if lexico is None:
        try:
            lexico = repositorio_global.get_lexico_efectos()
        except RepositorioGlobalError:
            return ""
    if not isinstance(lexico, dict):
        return ""
    raw_reglas = lexico.get("reglas_combinadas")
    reglas = raw_reglas if isinstance(raw_reglas, list) else []
    propuestas_cap = _extraer_propuestas_fx_elementos(elementos, reglas)
    if not reglas and not propuestas_cap:
        return ""
    css_txt = generar_css_efectos_personalizados(reglas, propuestas=propuestas_cap)
    return css_txt if "{" in css_txt else ""


def generar_filtro_viscosidad_svg() -> str:
    """Genera el bloque SVG oculto para el filtro #viscosidad-sangre."""
    return (
        '  <!-- FILTRO SVG OCULTO OBLIGATORIO PARA VISCOSIDAD DE FLUIDOS -->\n'
        '  <svg style="width:0; height:0; position:absolute;" aria-hidden="true">\n'
        '    <filter id="viscosidad-sangre">\n'
        '      <feGaussianBlur in="SourceGraphic" stdDeviation="2.5" result="blur" />\n'
        '      <feColorMatrix in="blur" type="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 25 -10" result="goo" />\n'
        '      <feComposite in="SourceGraphic" in2="goo" operator="atop"/>\n'
        '    </filter>\n'
        '  </svg>'
    )


def generar_barra_navegacion(
    titulo_novela: str,
    cap_actual: str,
    cap_anterior: Optional[str] = None,
    cap_siguiente: Optional[str] = None,
    es_inferior: bool = False
) -> str:
    """Genera la barra de navegación entre capítulos (.nav-capitulo-bar) con valores escapados."""
    clase_pos = " nav-bottom" if es_inferior else ""
    if cap_anterior:
        ant_attr = escapar_html(cap_anterior)
        ant_lbl = escapar_html(cap_anterior.replace("_", " ").title())
        btn_ant = (
            f'<a href="{ant_attr}.html" data-nav-capitulo="{ant_attr}" '
            f'class="nav-capitulo-btn">← {ant_lbl}</a>'
        )
    else:
        btn_ant = '<span class="nav-capitulo-btn disabled" aria-disabled="true">← Inicio</span>'

    if cap_siguiente:
        sig_attr = escapar_html(cap_siguiente)
        sig_lbl = escapar_html(cap_siguiente.replace("_", " ").title())
        btn_sig = (
            f'<a href="{sig_attr}.html" data-nav-capitulo="{sig_attr}" '
            f'class="nav-capitulo-btn">{sig_lbl} →</a>'
        )
    else:
        btn_sig = '<span class="nav-capitulo-btn disabled" aria-disabled="true">Último →</span>'

    tit_esc = escapar_html(titulo_novela)
    act_lbl = escapar_html(cap_actual.replace("_", " ").title())
    return (
        f'<nav class="nav-capitulo-bar{clase_pos}" aria-label="Navegación de capítulo">\n'
        f'  {btn_ant}\n'
        f'  <span class="nav-capitulo-actual">{tit_esc} · {act_lbl}</span>\n'
        f'  {btn_sig}\n'
        f'</nav>'
    )


def inyectar_paginacion_a4_screen(
    page: Any,
    escala_ilustracion_default: float = ILUSTRACION_ESCALA_A4_DEFECTO,
) -> None:
    """Inyecta las reglas CSS canónicas `.nv-hoja-a4` y svg oculto para Playwright."""
    css_hojas = generar_css_hojas_a4(escala_ilustracion_default=escala_ilustracion_default)
    page.add_style_tag(content=f"{css_hojas}\n{_CSS_EXTRA_PAGINACION_A4}")


def preparar_dom_exportacion(page: Any, opciones_ui: Optional[Dict[str, Any]] = None) -> None:
    """Prepara el DOM del navegador headless para exportaciones a medios impresos o imágenes."""
    try:
        page.add_style_tag(content=".nav-capitulo-bar { display: none !important; }")
        if opciones_ui:
            css_ui = generar_css_opciones_ui(opciones_ui)
            if css_ui:
                page.add_style_tag(content=css_ui)
    except Exception as e_prep:
        logger.debug(f"Aviso al preparar DOM para exportación: {e_prep}")

