"""
Synchronous Server-Side HTML Partial & Modular Studio CSS Assembler.
Zero external template dependencies; thread-safe mtime+count caching.
"""

import logging
from pathlib import Path
import re
import threading
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger("NovelaViva.WebComposer")

DEFAULT_WEB_DIR = Path(__file__).resolve().parent / "web"
INCLUDE_RE = re.compile(r"<!--\s*@include:([a-zA-Z0-9_./-]+)\s*-->")

_CACHE_LOCK = threading.Lock()
_HTML_CACHE: Dict[Path, Tuple[Tuple[float, int], str]] = {}
_CSS_CACHE: Dict[Path, Tuple[Tuple[float, int], str]] = {}


class WebComposerError(RuntimeError):
    """Error explícito al ensamblar parciales HTML o CSS modulares de Studio UI."""


def _resolver_partial_seguro(web_dir: Path, rel_path: str) -> Path:
    """Resuelve un parcial dentro de ui/web/partials impidiendo path traversal."""
    partials_root = (web_dir / "partials").resolve()
    try:
        candidato = (web_dir / rel_path).resolve()
    except OSError as exc:
        logger.error("Ruta inválida de parcial HTML %r: %s", rel_path, exc)
        raise WebComposerError(f"Ruta inválida de parcial HTML: {rel_path}") from exc

    if not candidato.is_relative_to(partials_root) or not candidato.is_file():
        logger.error("Parcial HTML faltante o fuera de ámbito: %s", rel_path)
        raise WebComposerError(f"Parcial HTML inválido o inexistente: {rel_path}")
    return candidato


def ensamblar_index_html(web_dir: Optional[Path] = None) -> str:
    """Ensambla síncronamente ui/web/index.html y sus parciales con caché por mtime."""
    raiz = Path(web_dir) if web_dir is not None else DEFAULT_WEB_DIR
    index_path = raiz / "index.html"
    if not index_path.is_file():
        logger.error("Shell HTML principal no encontrado en: %s", index_path)
        raise WebComposerError(f"Shell HTML no encontrado: {index_path}")

    try:
        plantilla = index_path.read_text(encoding="utf-8")
        marcadores = INCLUDE_RE.findall(plantilla)
        parciales: Dict[str, Path] = {
            rel: _resolver_partial_seguro(raiz, rel) for rel in marcadores
        }
        mtimes: List[float] = [index_path.stat().st_mtime] + [
            p.stat().st_mtime for p in parciales.values()
        ]
        clave_cache = (max(mtimes), 1 + len(parciales))
        raiz_res = raiz.resolve()
        with _CACHE_LOCK:
            hit = _HTML_CACHE.get(raiz_res)
            if hit is not None and hit[0] == clave_cache:
                return hit[1]

        ensamblado = INCLUDE_RE.sub(
            lambda m: parciales[m.group(1)].read_text(encoding="utf-8"),
            plantilla,
        )
        if INCLUDE_RE.search(ensamblado):
            raise WebComposerError(
                "Existen marcadores @include anidados o sin resolver tras ensamblar index.html"
            )

        with _CACHE_LOCK:
            _HTML_CACHE[raiz_res] = (clave_cache, ensamblado)
        return ensamblado
    except WebComposerError:
        raise
    except Exception as exc:
        logger.error("Fallo ensamblando Studio index.html: %s", exc)
        raise WebComposerError(f"Error ensamblando index.html: {exc}") from exc


def leer_css_studio_texto(css_parts_dir: Optional[Path] = None) -> str:
    """Lee y concatena en orden los módulos CSS de Studio bajo ui/web/css/parts/."""
    carpeta = (
        Path(css_parts_dir)
        if css_parts_dir is not None
        else DEFAULT_WEB_DIR / "css" / "parts"
    )
    if not carpeta.is_dir():
        logger.error("Directorio modular Studio CSS no encontrado: %s", carpeta)
        raise WebComposerError(f"Directorio Studio CSS no encontrado: {carpeta}")

    try:
        archivos = sorted(p for p in carpeta.glob("*.css") if p.is_file())
        if not archivos:
            raise WebComposerError(f"No hay archivos .css en: {carpeta}")

        mtimes = [carpeta.stat().st_mtime] + [p.stat().st_mtime for p in archivos]
        clave_cache = (max(mtimes), len(archivos))
        carpeta_res = carpeta.resolve()
        with _CACHE_LOCK:
            hit = _CSS_CACHE.get(carpeta_res)
            if hit is not None and hit[0] == clave_cache:
                return hit[1]

        texto = "\n\n".join(p.read_text(encoding="utf-8") for p in archivos)
        with _CACHE_LOCK:
            _CSS_CACHE[carpeta_res] = (clave_cache, texto)
        return texto
    except WebComposerError:
        raise
    except Exception as exc:
        logger.error("Error leyendo parciales Studio CSS en %s: %s", carpeta, exc)
        raise WebComposerError(f"Error leyendo Studio CSS modular: {exc}") from exc
