"""
NovelaViva Studio - Exportador Multimedia Headless (PDF & WEBP Animado)
========================================================================
Renderizado y exportación mediante Playwright headless y pymupdf con paginación
canónica `.nv-hoja-a4` SSOT y liberación determinista de descriptores.
"""

import io
import logging
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Dict, List, Optional

from core.exportador_webp import (
    cerrar_frames_pil,
    exportar_paginas_estaticas_pymupdf,
    exportar_webp_animado_playwright,
    normalizar_modo_webp,
)
from core.generador_estilos_css import (
    A4_VIEWPORT_HEIGHT_PX,
    A4_VIEWPORT_WIDTH_PX,
    inyectar_paginacion_a4_screen,
    preparar_dom_exportacion,
)
from core.paginacion_hojas import ejecutar_paginacion_hojas_a4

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
    """Re-exportación compatible del cierre explícito de frames PIL."""
    cerrar_frames_pil(frames)


def scrub_web_animations_pagina(page_pw: Any, prog: float) -> None:
    """Posiciona las animaciones CSS/WAAPI de la página exactamente en la fracción `prog` del ciclo."""
    page_pw.evaluate(
        """(prog) => {
            for (const a of document.getAnimations({ subtree: true })) {
                a.pause();
                const t = a.effect ? a.effect.getComputedTiming() : null;
                const dur = (t && t.duration && t.duration > 0) ? Number(t.duration) : 800;
                const ciclo = (t && t.direction && t.direction.includes('alternate')) ? dur * 2 : dur;
                a.currentTime = prog * ciclo;
            }
        }""",
        prog,
    )


def exportar_a_pdf(
    ruta_html: Path,
    ruta_pdf_salida: Optional[Path] = None,
    config: Optional[Dict[str, Any]] = None,
    opciones_ui: Optional[Dict[str, Any]] = None,
) -> Path:
    """Exporta el documento HTML5 a un PDF A4 con paridad 1:1 `.nv-hoja-a4`."""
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
                page = browser.new_page(
                    viewport={"width": A4_VIEWPORT_WIDTH_PX, "height": A4_VIEWPORT_HEIGHT_PX}
                )
                page.goto(ruta_html.resolve().as_uri(), wait_until="load")
                inyectar_paginacion_a4_screen(page)
                preparar_dom_exportacion(page, opciones_ui=opciones_ui)
                ejecutar_paginacion_hojas_a4(page)

                cfg_pdf = cfg.get("pdf", {})
                page.pdf(
                    path=str(ruta_pdf_salida.resolve()),
                    format=cfg_pdf.get("page_size", "A4"),
                    print_background=True,
                    prefer_css_page_size=True,
                    margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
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
        f"--print-to-pdf={ruta_pdf_salida.resolve()}", str(ruta_html.resolve()),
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
    escala: float = 1.0,
) -> List[Any]:
    """Captura fotogramas del HTML en vivo mediante Playwright cerrando browser siempre en finally."""
    try:
        from PIL import Image
        from playwright.sync_api import sync_playwright

        frames: List[Image.Image] = []
        escala_val = max(1.0, min(float(escala), 4.0))

        with sync_playwright() as p:
            browser = lanzar_navegador_playwright(p)
            if not browser:
                return []

            try:
                page = browser.new_page(
                    viewport={"width": A4_VIEWPORT_WIDTH_PX, "height": A4_VIEWPORT_HEIGHT_PX},
                    device_scale_factor=escala_val,
                )
                page.goto(ruta_html.resolve().as_uri(), wait_until="load")
                inyectar_paginacion_a4_screen(page)
                preparar_dom_exportacion(page, opciones_ui=opciones_ui)
                ejecutar_paginacion_hojas_a4(page)
                page.wait_for_timeout(50)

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
    escala: float = 1.0,
) -> List[Path]:
    """Convierte cada hoja `.nv-hoja-a4` o página PDF en imágenes WEBP animadas/estáticas sin fugas."""
    ruta_pdf = Path(ruta_pdf)
    if not ruta_pdf.exists():
        raise GeneradorHTMLError(f"Archivo PDF no encontrado: {ruta_pdf}")

    if dir_salida is None:
        dir_salida = ruta_pdf.parent / f"{ruta_pdf.stem}_paginas"

    dir_salida.mkdir(parents=True, exist_ok=True)
    formato_upper = formato.upper()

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
    es_estatico = normalizar_modo_webp(opciones_ui) == "estatico"

    try:
        ruta_html = ruta_pdf.with_suffix(".html")
        if formato_upper == "WEBP" and ruta_html.exists():
            try:
                rutas_pw = exportar_webp_animado_playwright(
                    ruta_html,
                    dir_salida,
                    ruta_pdf.stem,
                    opciones_ui=opciones_ui,
                    escala_val=escala_val,
                    calidad_val=calidad_val,
                    lanzar_navegador_fn=lanzar_navegador_playwright,
                    scrub_animaciones_fn=scrub_web_animations_pagina,
                    estatico=es_estatico,
                )
                if rutas_pw is not None:
                    return rutas_pw
            except Exception as e_pw:
                logger.warning(f"Exportación animada Playwright por página omitida: {e_pw}. Usando fallback estático.")

        return exportar_paginas_estaticas_pymupdf(
            ruta_pdf,
            dir_salida,
            formato_upper=formato_upper,
            dpi=dpi,
            escala_val=escala_val,
            calidad_val=calidad_val,
            estatico=es_estatico,
        )
    except Exception as err:
        logger.error(f"Error al exportar páginas a imágenes: {err}")
        raise GeneradorHTMLError(f"Fallo en exportación de imágenes: {err}") from err
