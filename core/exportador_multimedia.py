"""
NovelaViva Studio - Exportador Multimedia Headless (PDF & WEBP Animado)
========================================================================
Renderizado y exportación mediante Playwright headless y pymupdf con cierre
garantizado de descriptores (context managers / try-finally) y memoria PIL acotada.
"""

import io
import logging
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Dict, List, Optional

from core.generador_estilos_css import (
    A4_VIEWPORT_WIDTH_PX,
    A4_VIEWPORT_HEIGHT_PX,
    inyectar_paginacion_a4_screen,
    preparar_dom_exportacion,
)

logger = logging.getLogger("NovelaViva.ExportadorMultimedia")


class GeneradorHTMLError(Exception):
    """Excepción base para errores en la generación o exportación de HTML5/PDF."""
    pass


class PrerrequisitoHeadlessFaltanteError(GeneradorHTMLError):
    """Lanzada cuando falta el motor headless requerido para renderizar PDF."""
    pass


def lanzar_navegador_playwright(p: Any) -> Any:
    """Intenta inicializar un navegador Chromium estándar, Edge o Chrome."""
    for kwargs in [{}, {"channel": "msedge"}, {"channel": "chrome"}]:
        try:
            return p.chromium.launch(headless=True, **kwargs)
        except Exception as err:
            logger.debug(f"Navegador Playwright {kwargs} no disponible: {err}")
            continue
    return None


def _cerrar_frames(frames: List[Any]) -> None:
    """Cierra explícitamente objetos PIL.Image para liberar descriptores y buffers."""
    for fr in frames:
        try:
            fr.close()
        except Exception as err:
            logger.debug(f"Error al cerrar frame PIL: {err}")


def exportar_a_pdf(
    ruta_html: Path,
    ruta_pdf_salida: Optional[Path] = None,
    config: Optional[Dict[str, Any]] = None,
    opciones_ui: Optional[Dict[str, Any]] = None
) -> Path:
    """Exporta el documento HTML5 a un PDF mediante Playwright o CLI nativo."""
    if not ruta_html.exists():
        raise GeneradorHTMLError(f"Archivo HTML fuente no encontrado: {ruta_html}")

    if ruta_pdf_salida is None:
        ruta_pdf_salida = ruta_html.with_suffix(".pdf")

    ruta_pdf_salida.parent.mkdir(parents=True, exist_ok=True)
    cfg = config or {}

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = lanzar_navegador_playwright(p)
            if not browser:
                raise PrerrequisitoHeadlessFaltanteError("No se pudo inicializar ningún navegador headless de Playwright.")

            try:
                page = browser.new_page()
                page.goto(ruta_html.resolve().as_uri(), wait_until="load")
                preparar_dom_exportacion(page, opciones_ui=opciones_ui)

                cfg_pdf = cfg.get("pdf", {})
                page.pdf(
                    path=str(ruta_pdf_salida.resolve()),
                    format=cfg_pdf.get("page_size", "A4"),
                    print_background=True,
                    prefer_css_page_size=True,
                    margin={"top": "0", "right": "0", "bottom": "0", "left": "0"}
                )
            finally:
                browser.close()

        if not ruta_pdf_salida.exists() or ruta_pdf_salida.stat().st_size == 0:
            raise GeneradorHTMLError("El motor Playwright no generó bytes válidos de PDF.")

        return ruta_pdf_salida

    except ImportError as err_import:
        logger.warning(f"Playwright no está instalado ({err_import}). Probando fallback CLI.")
    except PrerrequisitoHeadlessFaltanteError:
        raise
    except Exception as err_pw:
        logger.warning(f"Error durante renderizado Playwright: {err_pw}. Probando fallback CLI.")

    navegadores = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ]
    ejecutable = next((c for c in navegadores if os.path.exists(c)), None) or next(
        (p for b in ("chromium", "chromium-browser", "google-chrome", "msedge") if (p := shutil.which(b))), None
    )
    if not ejecutable:
        raise PrerrequisitoHeadlessFaltanteError("No se encontró un motor de renderizado PDF headless válido.")

    cmd = [
        ejecutable, "--headless", "--disable-gpu", "--run-all-compositor-stages-before-draw",
        f"--print-to-pdf={ruta_pdf_salida.resolve()}", str(ruta_html.resolve())
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=30)
        if not ruta_pdf_salida.exists() or ruta_pdf_salida.stat().st_size == 0:
            raise GeneradorHTMLError("El ejecutable del navegador finalizó sin generar el archivo PDF.")
        return ruta_pdf_salida
    except Exception as err_subp:
        raise PrerrequisitoHeadlessFaltanteError(f"Fallo al ejecutar renderizador headless: {err_subp}") from err_subp


def capturar_frames_animados_live(
    ruta_html: Path,
    num_frames: int = 10,
    intervalo_ms: int = 80,
    opciones_ui: Optional[Dict[str, Any]] = None,
    escala: float = 1.0
) -> List[Any]:
    """Captura fotogramas del HTML en vivo mediante Playwright cerrando browser siempre en finally."""
    try:
        from playwright.sync_api import sync_playwright
        from PIL import Image

        frames: List[Image.Image] = []
        escala_val = max(1.0, min(float(escala), 4.0))

        with sync_playwright() as p:
            browser = lanzar_navegador_playwright(p)
            if not browser:
                return []

            try:
                page = browser.new_page(
                    viewport={"width": A4_VIEWPORT_WIDTH_PX, "height": A4_VIEWPORT_HEIGHT_PX},
                    device_scale_factor=escala_val
                )
                page.goto(ruta_html.resolve().as_uri(), wait_until="load")
                preparar_dom_exportacion(page, opciones_ui=opciones_ui)
                inyectar_paginacion_a4_screen(page)
                page.wait_for_timeout(100)

                for _ in range(num_frames):
                    png_bytes = page.screenshot(type="png", full_page=False)
                    with Image.open(io.BytesIO(png_bytes)) as img_png:
                        frames.append(img_png.convert("RGB"))
                    page.wait_for_timeout(intervalo_ms)
            finally:
                browser.close()
        return frames
    except Exception as e_capture:
        logger.debug(f"Captura de frames animados live omitida: {e_capture}")
        return []


def exportar_paginas_a_imagenes(
    ruta_pdf: Path,
    dir_salida: Optional[Path] = None,
    formato: str = "WEBP",
    dpi: int = 150,
    calidad: int = 90,
    opciones_ui: Optional[Dict[str, Any]] = None,
    escala: float = 1.0
) -> List[Path]:
    """Convierte cada página del PDF en imágenes cerrando pymupdf/Playwright/PIL sin fugas."""
    ruta_pdf = Path(ruta_pdf)
    if not ruta_pdf.exists():
        raise GeneradorHTMLError(f"Archivo PDF no encontrado: {ruta_pdf}")

    if dir_salida is None:
        dir_salida = ruta_pdf.parent / f"{ruta_pdf.stem}_paginas"

    dir_salida.mkdir(parents=True, exist_ok=True)
    rutas_generadas: List[Path] = []
    formato_upper = formato.upper()
    ext = formato_upper.lower()

    if opciones_ui:
        try:
            if "escala" in opciones_ui:
                escala = float(opciones_ui["escala"])
            if "calidad" in opciones_ui:
                calidad = int(opciones_ui["calidad"])
        except (ValueError, TypeError) as err:
            logger.debug(f"Opciones UI inválidas para escala/calidad ({err}); usando valores por defecto.")

    escala_val = max(1.0, min(float(escala), 4.0))
    calidad_val = max(10, min(int(calidad), 100))

    try:
        import pymupdf
        from PIL import Image

        paginas_animadas_exito = False
        ruta_html = ruta_pdf.with_suffix(".html")

        if formato_upper == "WEBP" and ruta_html.exists():
            try:
                from playwright.sync_api import sync_playwright

                with sync_playwright() as p:
                    browser = lanzar_navegador_playwright(p)
                    if browser:
                        try:
                            page_pw = browser.new_page(
                                viewport={"width": A4_VIEWPORT_WIDTH_PX, "height": A4_VIEWPORT_HEIGHT_PX},
                                device_scale_factor=escala_val
                            )
                            page_pw.goto(ruta_html.resolve().as_uri(), wait_until="load")
                            preparar_dom_exportacion(page_pw, opciones_ui=opciones_ui)
                            inyectar_paginacion_a4_screen(page_pw)
                            page_pw.wait_for_timeout(100)

                            total_paginas = page_pw.evaluate("""() => {
                                const c = document.querySelector('.novela-container') || document.body;
                                return Math.max(1, Math.round(c.scrollWidth / 794));
                            }""")

                            num_f, dur_f = 8, 75
                            for i in range(total_paginas):
                                page_pw.evaluate(f"""() => {{
                                    const c = document.querySelector('.novela-container') || document.body;
                                    c.scrollLeft = {i * A4_VIEWPORT_WIDTH_PX};
                                }}""")
                                page_pw.wait_for_timeout(50)
                                tiene_anim = page_pw.evaluate("""() => {
                                    const W = 794, H = 1123;
                                    return document.getAnimations({ subtree: true }).some(a => {
                                        const el = a.effect && a.effect.target;
                                        if (!el || !el.getBoundingClientRect) return false;
                                        const r = el.getBoundingClientRect();
                                        return r.right > 0 && r.left < W && r.bottom > 0 && r.top < H;
                                    });
                                }""")

                                frames_p: List[Image.Image] = []
                                try:
                                    n_cap = num_f if tiene_anim else 1
                                    for f_idx in range(n_cap):
                                        if tiene_anim:
                                            page_pw.evaluate("""(prog) => {
                                                for (const a of document.getAnimations({ subtree: true })) {
                                                    a.pause();
                                                    const t = a.effect ? a.effect.getComputedTiming() : null;
                                                    const dur = (t && t.duration && t.duration > 0) ? Number(t.duration) : 800;
                                                    const ciclo = (t && t.direction && t.direction.includes('alternate')) ? dur * 2 : dur;
                                                    a.currentTime = prog * ciclo;
                                                }
                                            }""", f_idx / float(num_f))
                                        png_b = page_pw.screenshot(type="png", full_page=False)
                                        with Image.open(io.BytesIO(png_b)) as img_p:
                                            frames_p.append(img_p.convert("RGB"))

                                    salida_img = dir_salida / f"pagina_{i + 1:03d}.webp"
                                    if len(frames_p) > 1:
                                        frames_p[0].save(
                                            str(salida_img), "WEBP", save_all=True, append_images=frames_p[1:],
                                            duration=dur_f, loop=0, quality=calidad_val, method=2
                                        )
                                    else:
                                        frames_p[0].save(str(salida_img), "WEBP", quality=calidad_val, method=6)
                                    rutas_generadas.append(salida_img)
                                finally:
                                    _cerrar_frames(frames_p)

                            if rutas_generadas:
                                anim_salida = dir_salida / f"{ruta_pdf.stem}_animado.webp"
                                shutil.copy2(rutas_generadas[0], anim_salida)
                                rutas_generadas.append(anim_salida)
                            paginas_animadas_exito = True
                        finally:
                            browser.close()
            except Exception as e_pw:
                logger.warning(f"Exportación animada Playwright por página omitida: {e_pw}. Usando fallback estático.")

        if not paginas_animadas_exito:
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
                            str(anim_salida), "WEBP", save_all=True, append_images=pil_images[1:],
                            duration=2500, loop=0, quality=calidad_val
                        )
                        rutas_generadas.append(anim_salida)
                finally:
                    _cerrar_frames(pil_images)

        return rutas_generadas
    except Exception as err:
        logger.error(f"Error al exportar páginas a imágenes: {err}")
        raise GeneradorHTMLError(f"Fallo en exportación de imágenes: {err}") from err
