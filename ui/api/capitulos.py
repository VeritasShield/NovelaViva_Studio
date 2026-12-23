"""API routes for chapter ingestion, raw text persistence, fast scanning, and reader serving."""

import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterator, Optional
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse

from core.exportador_webp import normalizar_modo_webp
from core.repositorio_io import escribir_texto_atomico
from core.seguridad_rutas import (
    EXTENSIONES_IMAGEN_PERMITIDAS,
    MEDIA_TYPES_IMAGEN,
    RutaInseguraError,
    resolver_directorio_novela,
    resolver_ruta_segura,
    sanitizar_nombre_archivo,
    sanitizar_nombre_capitulo,
    sanitizar_slug,
)
from main import StudioEngine
from ui.api.capitulos_paginacion import (
    asegurar_pdf_actualizado,
    construir_opciones_ui_pdf,
    enriquecer_opciones_con_escalas_manifest,
)
from ui.schemas.capitulos_schema import (
    CapituloGuardarRequest,
    CapituloScanRequest,
    CapituloScanResponse
)
from ui.schemas.compilacion_schema import ExportarImagenesRequest

router = APIRouter(prefix="/api/capitulos", tags=["capitulos"])

CHAPTER_HTML_CSP = (
    "default-src 'none'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; font-src 'self' data:; "
    "frame-ancestors 'self'; form-action 'none'; base-uri 'none';"
)


def get_engine() -> StudioEngine:
    from ui.server import app_state
    return app_state.engine


def _resolver_novela_y_cap(engine: StudioEngine, slug: str, nombre: Optional[str] = None) -> tuple[Path, str, str]:
    try:
        clean_slug = sanitizar_slug(slug)
        novel_dir = resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
        clean_cap = sanitizar_nombre_capitulo(nombre) if nombre is not None else ""
        return novel_dir, clean_slug, clean_cap
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf


@router.post("/guardar")
def guardar_capitulo_crudo(datos: CapituloGuardarRequest, engine: StudioEngine = Depends(get_engine)) -> Dict[str, str]:
    """Guarda o actualiza el texto crudo de un capítulo en capitulos_crudos/."""
    novel_dir, _, clean_cap = _resolver_novela_y_cap(engine, datos.novela_slug, datos.nombre_capitulo)
    raw_dir = novel_dir / "capitulos_crudos"
    raw_dir.mkdir(parents=True, exist_ok=True)

    archivo = resolver_ruta_segura(raw_dir, f"{clean_cap}.txt")
    escribir_texto_atomico(archivo, datos.texto_crudo, lock_path=raw_dir / f"{clean_cap}.txt.lock")

    return {"mensaje": f"Capítulo guardado con éxito en {archivo.name}", "archivo": archivo.name}


@router.post("/escanear", response_model=CapituloScanResponse)
def escanear_capitulo(datos: CapituloScanRequest, engine: StudioEngine = Depends(get_engine)) -> CapituloScanResponse:
    """Ejecuta Fast Scan para detectar personajes conocidos y sugerir nuevas entidades vía IA."""
    novel_dir, clean_slug, _ = _resolver_novela_y_cap(engine, datos.novela_slug)

    texto = datos.texto_crudo
    if not texto and datos.nombre_capitulo:
        _, _, clean_cap = _resolver_novela_y_cap(engine, clean_slug, datos.nombre_capitulo)
        raw_file = resolver_ruta_segura(novel_dir / "capitulos_crudos", f"{clean_cap}.txt")
        if not raw_file.exists():
            raise HTTPException(status_code=404, detail=f"Archivo de capítulo {raw_file.name} no encontrado.")
        with open(raw_file, "r", encoding="utf-8") as f:
            texto = f.read()

    if not texto:
        raise HTTPException(status_code=400, detail="Debe proporcionar texto_crudo o nombre_capitulo existente.")

    reconocidos, nuevas = engine.escanear_capitulo(clean_slug, texto, auto_confirmar=False)

    nuevas_dict = [
        {
            "id": n.id, "tipo": n.tipo, "nombre_mostrar": n.nombre_mostrar,
            "alias": n.alias, "genero": n.genero, "emoji": n.emoji,
            "color_texto": n.color_texto, "color_fondo": n.color_fondo,
            "color_borde": n.color_borde, "personalidad": n.personalidad,
            "fuente_especial": n.fuente_especial,
        }
        for n in nuevas
    ]
    return CapituloScanResponse(novela_slug=clean_slug, reconocidos=reconocidos, nuevas_entidades=nuevas_dict)


@router.get("/{slug}/crudos/{nombre}")
def obtener_capitulo_crudo(slug: str, nombre: str, engine: StudioEngine = Depends(get_engine)) -> Dict[str, str]:
    """Obtiene el texto sin procesar de un capítulo crudo."""
    novel_dir, _, clean_cap = _resolver_novela_y_cap(engine, slug, nombre)
    archivo = resolver_ruta_segura(novel_dir / "capitulos_crudos", f"{clean_cap}.txt")
    if not archivo.exists():
        raise HTTPException(status_code=404, detail="El capítulo crudo no existe.")
    with open(archivo, "r", encoding="utf-8") as f:
        return {"nombre": clean_cap, "texto": f.read()}


@router.get("/{slug}/html/{nombre}", response_class=HTMLResponse)
def servir_capitulo_html(slug: str, nombre: str, engine: StudioEngine = Depends(get_engine)) -> HTMLResponse:
    """Sirve el documento HTML5 standalone con CSP para el <iframe id="live-reader">."""
    novel_dir, _, clean_cap = _resolver_novela_y_cap(engine, slug, nombre)
    archivo = resolver_ruta_segura(novel_dir / "capitulos_html", f"{clean_cap}.html")
    if not archivo.exists():
        raise HTTPException(status_code=404, detail="El capítulo HTML compilado no existe. Compílelo primero.")
    with open(archivo, "r", encoding="utf-8") as f:
        html_content = f.read()
    return HTMLResponse(
        content=html_content,
        status_code=200,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Content-Security-Policy": CHAPTER_HTML_CSP,
        },
    )


@router.get("/{slug}/pdf/{nombre}")
def servir_capitulo_pdf(
    slug: str,
    nombre: str,
    font_size: Optional[str] = Query(default=None),
    font_family: Optional[str] = Query(default=None),
    theme: Optional[str] = Query(default=None),
    ilus_escala_pct: Optional[int] = Query(default=None, ge=40, le=100),
    ilus_slots: Optional[str] = Query(default=None),
    engine: StudioEngine = Depends(get_engine),
) -> FileResponse:
    """Sirve el PDF compilado actualizado, regenerándolo si faltaba o cambiaron HTML/manifest/UI."""
    novel_dir, clean_slug, clean_cap = _resolver_novela_y_cap(engine, slug, nombre)
    html_dir = novel_dir / "capitulos_html"
    archivo_pdf = resolver_ruta_segura(html_dir, f"{clean_cap}.pdf")
    archivo_html = resolver_ruta_segura(html_dir, f"{clean_cap}.html")
    if archivo_html.exists():
        opciones_query = construir_opciones_ui_pdf(font_size, font_family, theme, ilus_escala_pct, ilus_slots)
        try:
            asegurar_pdf_actualizado(
                engine, novel_dir, clean_cap, archivo_html, archivo_pdf, opciones_ui=opciones_query
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Fallo al generar PDF on-demand: {str(e)}")
    elif not archivo_pdf.exists():
        raise HTTPException(status_code=404, detail="El capítulo no ha sido compilado todavía.")
    if not archivo_pdf.exists():
        raise HTTPException(status_code=404, detail="El PDF no existe y no pudo ser generado.")
    return FileResponse(path=str(archivo_pdf), media_type="application/pdf", filename=f"{clean_slug}_{clean_cap}.pdf")


def _formatear_tamano(n_bytes: int) -> str:
    """Formatea bytes a una cadena legible (B, KB, MB)."""
    if n_bytes < 1024:
        return f"{n_bytes} B"
    if n_bytes < 1024 * 1024:
        return f"{n_bytes / 1024:.1f} KB"
    return f"{n_bytes / (1024 * 1024):.2f} MB"


@router.post("/{slug}/exportar-imagenes/{nombre}")
def exportar_imagenes_capitulo(
    slug: str, nombre: str, formato: str = "WEBP", dpi: int = 150,
    datos: Optional[ExportarImagenesRequest] = Body(default=None),
    engine: StudioEngine = Depends(get_engine)
) -> Dict[str, Any]:
    """Exporta las páginas del capítulo como imágenes web optimizadas (WEBP animado y por página)."""
    novel_dir, clean_slug, clean_cap = _resolver_novela_y_cap(engine, slug, nombre)
    formato_final = (datos.formato if datos and datos.formato else formato).strip().upper()
    if formato_final not in {"WEBP", "PNG", "JPG", "JPEG"}:
        raise HTTPException(status_code=400, detail=f"Formato de imagen no soportado: '{formato_final}'")
    dpi_final = max(72, min(int(datos.dpi if datos and datos.dpi else dpi), 300))
    opciones_ui = enriquecer_opciones_con_escalas_manifest(novel_dir, clean_cap, datos.opciones_ui if datos else None)
    escala_raw = float(datos.escala) if (datos and datos.escala is not None) else (float(opciones_ui.get("escala", 1.0)) if opciones_ui else 1.0)
    calidad_raw = int(datos.calidad) if (datos and datos.calidad is not None) else (int(opciones_ui.get("calidad", 90)) if opciones_ui else 90)
    escala_final = max(1.0, min(escala_raw, 4.0))
    calidad_final = max(10, min(calidad_raw, 100))
    modo_src = datos.modo_webp if (datos and "modo_webp" in datos.model_fields_set) else (datos.opciones_ui if datos else None)
    modo_webp = normalizar_modo_webp(modo_src)
    opciones_ui = {**(opciones_ui or {}), "modo_webp": modo_webp}

    try:
        html_dir = novel_dir / "capitulos_html"
        archivo_html = resolver_ruta_segura(html_dir, f"{clean_cap}.html")
        archivo_pdf = resolver_ruta_segura(html_dir, f"{clean_cap}.pdf")
        if archivo_html.exists():
            asegurar_pdf_actualizado(
                engine, novel_dir, clean_cap, archivo_html, archivo_pdf, opciones_ui=opciones_ui
            )
        imagenes = engine.exportar_imagenes_capitulo(
            clean_slug, clean_cap, formato=formato_final, dpi=dpi_final,
            opciones_ui=opciones_ui, escala=escala_final, calidad=calidad_final,
        )
        nombres = [p.name for p in imagenes]
        anim_name = next((n for n in nombres if n.endswith("_animado.webp")), None)
        animado_url = f"/api/capitulos/{clean_slug}/imagenes/{clean_cap}/{anim_name}" if anim_name else None
        archivos_info, total_bytes = [], 0
        for p in imagenes:
            sz = p.stat().st_size if p.exists() else 0
            total_bytes += sz
            archivos_info.append({"nombre": p.name, "tamano_bytes": sz, "tamano_formateado": _formatear_tamano(sz)})

        return {
            "status": "success", "slug": clean_slug, "capitulo": clean_cap,
            "mensaje": f"{len(imagenes)} imágenes generadas exitosamente en {clean_cap}_paginas/",
            "directorio": f"{clean_cap}_paginas", "imagenes": nombres, "archivos": nombres,
            "archivos_info": archivos_info, "tamano_total_bytes": total_bytes,
            "tamano_total_formateado": _formatear_tamano(total_bytes),
            "escala": escala_final, "calidad": calidad_final,
            "modo_webp": modo_webp, "animado_url": animado_url,
        }
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf))
    except Exception as err:
        raise HTTPException(status_code=500, detail=f"Fallo al exportar imágenes: {err}")


@router.get("/{slug}/imagenes/{nombre}")
def listar_imagenes_capitulo(
    slug: str, nombre: str, engine: StudioEngine = Depends(get_engine)
) -> Dict[str, Any]:
    """Lista las imágenes de páginas generadas para un capítulo con información de tamaño."""
    novel_dir, clean_slug, clean_cap = _resolver_novela_y_cap(engine, slug, nombre)
    dir_paginas = resolver_ruta_segura(novel_dir / "capitulos_html", f"{clean_cap}_paginas")
    if not dir_paginas.exists():
        return {
            "existe": False, "slug": clean_slug, "capitulo": clean_cap,
            "imagenes": [], "archivos": [], "archivos_info": [],
            "tamano_total_bytes": 0, "tamano_total_formateado": "0 B",
            "modo_webp": None, "animado_url": None,
        }

    archivos_path = sorted([f for f in dir_paginas.glob("*.*") if f.suffix.lower() in EXTENSIONES_IMAGEN_PERMITIDAS and f.is_file()])
    archivos_info, total_bytes = [], 0
    for f in archivos_path:
        sz = f.stat().st_size
        total_bytes += sz
        archivos_info.append({"nombre": f.name, "tamano_bytes": sz, "tamano_formateado": _formatear_tamano(sz)})

    imgs = [f.name for f in archivos_path]
    anim_name = next((n for n in imgs if n.endswith("_animado.webp")), None)
    animado_url = f"/api/capitulos/{clean_slug}/imagenes/{clean_cap}/{anim_name}" if anim_name else None
    return {
        "existe": len(imgs) > 0, "slug": clean_slug, "capitulo": clean_cap,
        "directorio": f"{clean_cap}_paginas", "imagenes": imgs, "archivos": imgs,
        "archivos_info": archivos_info, "tamano_total_bytes": total_bytes,
        "tamano_total_formateado": _formatear_tamano(total_bytes),
        "modo_webp": ("animado" if anim_name else ("estatico" if imgs else None)),
        "animado_url": animado_url,
    }


@router.get("/{slug}/imagenes/{nombre}/{archivo_img}")
def servir_imagen_pagina(
    slug: str,
    nombre: str,
    archivo_img: str,
    engine: StudioEngine = Depends(get_engine)
) -> FileResponse:
    """Sirve una imagen de página o animación WEBP individual validando ruta y extensión."""
    novel_dir, _, clean_cap = _resolver_novela_y_cap(engine, slug, nombre)
    try:
        clean_img = sanitizar_nombre_archivo(archivo_img, EXTENSIONES_IMAGEN_PERMITIDAS)
        dir_paginas = resolver_ruta_segura(novel_dir / "capitulos_html", f"{clean_cap}_paginas")
        img_path = resolver_ruta_segura(dir_paginas, clean_img)
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    if not img_path.exists() or not img_path.is_file():
        raise HTTPException(status_code=404, detail=f"Imagen {clean_img} no encontrada.")

    media_type = MEDIA_TYPES_IMAGEN.get(img_path.suffix.lower(), "image/png")
    return FileResponse(path=str(img_path), media_type=media_type)


@router.get("/{slug}/imagenes-zip/{nombre}")
def descargar_imagenes_zip(
    slug: str,
    nombre: str,
    engine: StudioEngine = Depends(get_engine)
) -> StreamingResponse:
    """Empaqueta las imágenes del capítulo en un SpooledTemporaryFile acotado y las transmite."""
    novel_dir, clean_slug, clean_nombre = _resolver_novela_y_cap(engine, slug, nombre)
    dir_paginas = resolver_ruta_segura(novel_dir / "capitulos_html", f"{clean_nombre}_paginas")

    if not dir_paginas.exists() or not dir_paginas.is_dir():
        raise HTTPException(status_code=404, detail="El directorio de imágenes del capítulo no existe.")

    imgs = sorted([f for f in dir_paginas.glob("*.webp") if f.is_file()])
    if not imgs:
        imgs = sorted([f for f in dir_paginas.glob("*.*") if f.suffix.lower() in {".png", ".jpg", ".jpeg"} and f.is_file()])

    if not imgs:
        raise HTTPException(status_code=404, detail="No se encontraron imágenes para empaquetar en ZIP.")

    spooled = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)
    with zipfile.ZipFile(spooled, mode="w", compression=zipfile.ZIP_DEFLATED) as zip_file:
        for img_path in imgs:
            zip_file.write(img_path, arcname=img_path.name)

    spooled.seek(0)
    zip_filename = f"{clean_slug}_{clean_nombre}_webp.zip"

    def _iter_spooled() -> Iterator[bytes]:
        try:
            while True:
                chunk = spooled.read(65536)
                if not chunk:
                    break
                yield chunk
        finally:
            spooled.close()

    return StreamingResponse(
        _iter_spooled(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_filename}"'}
    )
