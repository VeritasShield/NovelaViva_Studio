"""
core/exportador_webp.py - Exportador Playwright/PyMuPDF de páginas `.nv-hoja-a4` a WEBP animado e imágenes (<= 350 LOC).
Garantiza paridad 1:1 con PDF, limpieza previa de páginas obsoletas y liberación estricta de memoria PIL.
"""

import io
import logging
from pathlib import Path
import shutil
from typing import Any, Callable, Dict, List, Optional

from core.generador_estilos_css import (
    inyectar_paginacion_a4_screen,
    preparar_dom_exportacion,
)
from core.paginacion_hojas import (
    HOJA_A4_ALTO_PX,
    HOJA_A4_ANCHO_PX,
    ejecutar_paginacion_hojas_a4,
)

logger = logging.getLogger("NovelaViva.ExportadorWEBP")

_EXTS_PAGINAS_OBSOLETAS = frozenset({".webp", ".png", ".jpg", ".jpeg"})


def cerrar_frames_pil(frames: List[Any]) -> None:
    """Cierra explícitamente objetos PIL.Image para liberar descriptores y buffers."""
    for fr in frames:
        try:
            fr.close()
        except Exception as err:
            logger.debug(f"Error al cerrar frame PIL: {err}")


def limpiar_paginas_webp_obsoletas(dir_salida: Path, stem_capitulo: str) -> int:
    """Purga archivos `pagina_*.*` y `{stem}_animado.webp` previos antes de re-exportar."""
    eliminados = 0
    if not dir_salida.exists():
        return 0
    for archivo in dir_salida.glob("pagina_*.*"):
        if archivo.is_file() and archivo.suffix.lower() in _EXTS_PAGINAS_OBSOLETAS:
            try:
                archivo.unlink()
                eliminados += 1
            except OSError as err:
                logger.warning("No se pudo purgar página obsoleta %s: %s", archivo.name, err)
    anim_prev = dir_salida / f"{stem_capitulo}_animado.webp"
    if anim_prev.is_file():
        try:
            anim_prev.unlink()
            eliminados += 1
        except OSError as err:
            logger.warning("No se pudo purgar animación previa %s: %s", anim_prev.name, err)
    return eliminados


def exportar_webp_animado_playwright(
    ruta_html: Path,
    dir_salida: Path,
    stem_capitulo: str,
    *,
    opciones_ui: Optional[Dict[str, Any]] = None,
    escala_val: float = 1.0,
    calidad_val: int = 90,
    lanzar_navegador_fn: Callable[[Any], Any],
    scrub_animaciones_fn: Callable[[Any, float], None],
) -> Optional[List[Path]]:
    """Pagina el capítulo en hojas `.nv-hoja-a4` y captura cada hoja como WEBP estático o animado."""
    from PIL import Image
    from playwright.sync_api import sync_playwright

    rutas_generadas: List[Path] = []
    primera_animada_path: Optional[Path] = None

    with sync_playwright() as p:
        browser = lanzar_navegador_fn(p)
        if not browser:
            return None
        try:
            page_pw = browser.new_page(
                viewport={"width": HOJA_A4_ANCHO_PX, "height": HOJA_A4_ALTO_PX},
                device_scale_factor=escala_val,
            )
            page_pw.goto(ruta_html.resolve().as_uri(), wait_until="load")
            inyectar_paginacion_a4_screen(page_pw)
            preparar_dom_exportacion(page_pw, opciones_ui=opciones_ui)
            meta = ejecutar_paginacion_hojas_a4(page_pw)

            total_paginas = max(1, int(meta.get("total_paginas") or 1))
            paginas_info = meta.get("paginas") or []
            limpiar_paginas_webp_obsoletas(dir_salida, stem_capitulo)

            num_f, dur_f = 8, 75
            for idx in range(1, total_paginas + 1):
                loc = page_pw.locator(f'section.nv-hoja-a4[data-pagina="{idx}"]')
                loc.scroll_into_view_if_needed()
                page_pw.wait_for_timeout(30)

                info_p = paginas_info[idx - 1] if (idx - 1) < len(paginas_info) and isinstance(paginas_info[idx - 1], dict) else {}
                tiene_anim = bool(info_p.get("animada", False))

                frames_p: List[Image.Image] = []
                try:
                    n_cap = num_f if tiene_anim else 1
                    for f_idx in range(n_cap):
                        if tiene_anim:
                            scrub_animaciones_fn(page_pw, f_idx / float(num_f))
                        png_b = loc.screenshot(type="png")
                        with Image.open(io.BytesIO(png_b)) as img_p:
                            frames_p.append(img_p.convert("RGB"))

                    salida_img = dir_salida / f"pagina_{idx:03d}.webp"
                    if len(frames_p) > 1:
                        frames_p[0].save(
                            str(salida_img),
                            "WEBP",
                            save_all=True,
                            append_images=frames_p[1:],
                            duration=dur_f,
                            loop=0,
                            quality=calidad_val,
                            method=2,
                        )
                        if primera_animada_path is None:
                            primera_animada_path = salida_img
                    else:
                        frames_p[0].save(str(salida_img), "WEBP", quality=calidad_val, method=6)
                    rutas_generadas.append(salida_img)
                finally:
                    cerrar_frames_pil(frames_p)

            if rutas_generadas:
                anim_salida = dir_salida / f"{stem_capitulo}_animado.webp"
                shutil.copy2(primera_animada_path or rutas_generadas[0], anim_salida)
                rutas_generadas.append(anim_salida)
        finally:
            browser.close()

    return rutas_generadas


def exportar_paginas_estaticas_pymupdf(
    ruta_pdf: Path,
    dir_salida: Path,
    *,
    formato_upper: str,
    dpi: int,
    escala_val: float,
    calidad_val: int,
) -> List[Path]:
    """Renderiza páginas estáticas desde el PDF compilado como fallback sin Playwright animado."""
    import pymupdf
    from PIL import Image

    ext = formato_upper.lower()
    rutas_generadas: List[Path] = []
    limpiar_paginas_webp_obsoletas(dir_salida, ruta_pdf.stem)
    dpi_ef = max(72, int(dpi * escala_val))

    with pymupdf.open(str(ruta_pdf)) as doc:
        pil_images: List[Image.Image] = []
        try:
            for i, page in enumerate(doc):
                pix = page.get_pixmap(dpi=dpi_ef)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                salida_img = dir_salida / f"pagina_{i + 1:03d}.{ext}"
                if formato_upper == "WEBP":
                    img.save(str(salida_img), "WEBP", quality=calidad_val, method=6)
                    pil_images.append(img)
                elif formato_upper in ("JPG", "JPEG"):
                    img.save(str(salida_img), "JPEG", quality=calidad_val, optimize=True)
                    img.close()
                else:
                    img.save(str(salida_img), "PNG", optimize=True)
                    img.close()
                rutas_generadas.append(salida_img)

            if formato_upper == "WEBP" and pil_images:
                anim_salida = dir_salida / f"{ruta_pdf.stem}_animado.webp"
                pil_images[0].save(
                    str(anim_salida),
                    "WEBP",
                    save_all=True,
                    append_images=pil_images[1:],
                    duration=2500,
                    loop=0,
                    quality=calidad_val,
                )
                rutas_generadas.append(anim_salida)
        finally:
            cerrar_frames_pil(pil_images)

    return rutas_generadas
