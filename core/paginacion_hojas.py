"""
core/paginacion_hojas.py - SSOT canónico de geometría A4, paginador DOM `.nv-hoja-a4` y escalado de ilustraciones (<= 350 LOC).
Provee una única fuente compartida para exportación PDF, WEBP animado y vistas previas del navegador.
"""

from typing import Any, Dict, Tuple

from core.paginacion_hojas_js import construir_script_paginacion_hojas_js

HOJA_A4_ANCHO_PX: int = 794
HOJA_A4_ALTO_PX: int = 1123
HOJA_A4_PAD_TOP_PX: int = 76
HOJA_A4_PAD_SIDE_PX: int = 68
HOJA_A4_CONTENIDO_ANCHO_PX: int = HOJA_A4_ANCHO_PX - (HOJA_A4_PAD_SIDE_PX * 2)
HOJA_A4_CONTENIDO_ALTO_PX: int = HOJA_A4_ALTO_PX - (HOJA_A4_PAD_TOP_PX * 2)

ILUSTRACION_ESCALA_A4_DEFECTO: float = 0.80
ILUSTRACION_MAX_H_A4_BASE_PX: int = 660

SELECTORES_BLOQUE_INDIVISIBLE: Tuple[str, ...] = (
    "figure.ilustracion-editorial",
    "figure.vineta-escena",
    ".editor-note",
    ".special-box",
    ".system-box",
    ".lore-dossier-card",
    ".escala-solemne",
    ".fx-bloque",
    ".fx-impacto",
    ".fx-portada-libro",
    ".fx-letania-dogma",
    ".fx-escritura-efimera",
    ".fx-coro-voces",
    ".fx-sonido-ambiente",
)

_SCRIPT_PAGINACION_HOJAS_JS: str = construir_script_paginacion_hojas_js(
    HOJA_A4_ANCHO_PX,
    HOJA_A4_ALTO_PX,
    HOJA_A4_PAD_TOP_PX,
    SELECTORES_BLOQUE_INDIVISIBLE,
)


def normalizar_escala_ilustracion_pct(valor: Any, defecto: int = 80) -> float:
    """Convierte porcentaje (40..100) o factor (0.40..1.00) al factor CSS acotado [0.40, 1.00]."""
    try:
        num = float(valor)
    except (TypeError, ValueError):
        num = float(defecto)
    ratio = num if 0.0 < num <= 1.0 else num / 100.0
    acotado = max(0.40, min(1.00, ratio))
    return round(acotado, 4)


def generar_css_hojas_a4(escala_ilustracion_default: float = ILUSTRACION_ESCALA_A4_DEFECTO) -> str:
    """Genera las reglas CSS canónicas SSOT para hojas `.nv-hoja-a4` en pantalla, WEBP y `@media print`."""
    escala = normalizar_escala_ilustracion_pct(escala_ilustracion_default, defecto=80)
    escala_expr = f"var(--ilus-escala, var(--ilus-escala-global, {escala:.2f}))"
    return f"""
html, body {{
  margin: 0 !important;
  padding: 0 !important;
  width: {HOJA_A4_ANCHO_PX}px !important;
  min-width: {HOJA_A4_ANCHO_PX}px !important;
  max-width: {HOJA_A4_ANCHO_PX}px !important;
  height: auto !important;
  min-height: 0 !important;
  max-height: none !important;
  overflow-x: hidden !important;
  overflow-y: visible !important;
  background-color: var(--bg-deep, #070a12) !important;
  font-size: 14pt;
  line-height: 1.6;
}}
.novela-container {{
  margin: 0 !important;
  padding: 0 !important;
  width: {HOJA_A4_ANCHO_PX}px !important;
  max-width: {HOJA_A4_ANCHO_PX}px !important;
  background: transparent !important;
}}
section.nv-hoja-a4 {{
  position: relative;
  box-sizing: border-box !important;
  width: {HOJA_A4_ANCHO_PX}px !important;
  height: {HOJA_A4_ALTO_PX}px !important;
  padding: {HOJA_A4_PAD_TOP_PX}px {HOJA_A4_PAD_SIDE_PX}px !important;
  margin: 0 !important;
  overflow: hidden !important;
  background-color: var(--bg-deep, #070a12) !important;
  word-break: break-word !important;
  overflow-wrap: break-word !important;
}}
section.nv-hoja-a4 > :first-child {{
  margin-top: 0 !important;
}}
section.nv-hoja-a4 > :last-child {{
  margin-bottom: 0 !important;
}}
section.nv-hoja-a4 p {{
  break-inside: auto !important;
  page-break-inside: auto !important;
}}
section.nv-hoja-a4 figure.ilustracion-editorial {{
  margin: 1.1em auto !important;
  padding: 0.55rem !important;
  max-width: min(calc(640px * {escala_expr}), 100%) !important;
  break-inside: avoid !important;
  page-break-inside: avoid !important;
  box-sizing: border-box !important;
}}
section.nv-hoja-a4 figure.ilustracion-editorial img {{
  display: block !important;
  width: auto !important;
  max-width: 100% !important;
  height: auto !important;
  max-height: calc({ILUSTRACION_MAX_H_A4_BASE_PX}px * {escala_expr}) !important;
  object-fit: contain !important;
  margin: 0 auto !important;
}}
section.nv-hoja-a4 img, section.nv-hoja-a4 svg {{
  max-width: 100% !important;
  box-sizing: border-box !important;
}}
@media print {{
  @page {{
    size: A4;
    margin: 0mm !important;
    padding: 0 !important;
  }}
  html, body, .novela-container {{
    width: 210mm !important;
    max-width: 210mm !important;
    height: auto !important;
    min-height: 0 !important;
    max-height: none !important;
    margin: 0 !important;
    padding: 0 !important;
    overflow: visible !important;
  }}
  section.nv-hoja-a4 {{
    width: 210mm !important;
    height: 296.8mm !important;
    max-height: 296.8mm !important;
    padding: {HOJA_A4_PAD_TOP_PX}px {HOJA_A4_PAD_SIDE_PX}px !important;
    margin: 0 !important;
    box-sizing: border-box !important;
    overflow: hidden !important;
    break-after: page !important;
    page-break-after: always !important;
    break-inside: avoid !important;
    page-break-inside: avoid !important;
  }}
  section.nv-hoja-a4:last-of-type {{
    break-after: auto !important;
    page-break-after: auto !important;
  }}
  section.nv-hoja-a4 figure.ilustracion-editorial {{
    max-width: min(calc(640px * {escala_expr}), 100%) !important;
    max-height: none !important;
    margin: 1.1em auto !important;
    padding: 0.55rem !important;
  }}
  section.nv-hoja-a4 figure.ilustracion-editorial img {{
    max-height: calc(175mm * {escala_expr}) !important;
  }}
}}
"""


def obtener_script_paginacion_hojas_js() -> str:
    """Retorna el script JavaScript canónico SSOT de paginación `.nv-hoja-a4`."""
    return _SCRIPT_PAGINACION_HOJAS_JS


def ejecutar_paginacion_hojas_a4(page: Any) -> Dict[str, Any]:
    """Ejecuta el paginador canónico `.nv-hoja-a4` sobre una página Playwright activa."""
    resultado = page.evaluate(_SCRIPT_PAGINACION_HOJAS_JS)
    return resultado if isinstance(resultado, dict) else {"total_paginas": 1, "ancho_px": HOJA_A4_ANCHO_PX, "alto_px": HOJA_A4_ALTO_PX, "paginas": []}
