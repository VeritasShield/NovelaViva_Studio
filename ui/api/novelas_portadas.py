"""
ui/api/novelas_portadas.py - Sub-router FastAPI de portadas vectoriales y subida segura (<= 350 LOC).
"""

import asyncio
import html
import io
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from core.novela_ciclo_vida import (
    NovelaBloqueadaError,
    OperacionNovelaActivaError,
    eliminar_portada_novela,
    obtener_lock_novela,
    verificar_sin_operacion_activa,
)
from core.sanitizador_html_css import escapar_html
from core.seguridad_rutas import RutaInseguraError, sanitizar_slug
from main import StudioEngine
from ui.api.dependencies import cargar_metadata_segura, get_engine, validar_novela_dir

logger = logging.getLogger("NovelaViva.NovelasPortadasAPI")
router = APIRouter(tags=["novelas"])

MAX_COVER_UPLOAD_BYTES: int = 10 * 1024 * 1024
MAX_COVER_IMAGE_PIXELS: int = 25_000_000


def _generar_portada_svg_default(titulo: str, genero: str, autor: str) -> str:
    """Genera un SVG de portada de alta fidelidad estética para el Studio Dashboard con XML escapado."""
    tit_esc = escapar_html(titulo[:32])
    gen_esc = escapar_html(genero.upper()[:24])
    aut_esc = escapar_html(autor[:28])
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 560" width="100%" height="100%">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0f172a" />
      <stop offset="50%" stop-color="#1e1b4b" />
      <stop offset="100%" stop-color="#020617" />
    </linearGradient>
    <radialGradient id="glowGrad" cx="50%" cy="30%" r="60%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.25" />
      <stop offset="100%" stop-color="#000000" stop-opacity="0" />
    </radialGradient>
    <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="8" stdDeviation="6" flood-color="#000" flood-opacity="0.6"/>
    </filter>
  </defs>
  <rect width="100%" height="100%" fill="url(#bgGrad)"/>
  <rect width="100%" height="100%" fill="url(#glowGrad)"/>
  <rect x="20" y="20" width="360" height="520" rx="12" fill="none" stroke="rgba(254, 240, 138, 0.25)" stroke-width="2"/>
  <rect x="28" y="28" width="344" height="504" rx="8" fill="none" stroke="rgba(56, 189, 248, 0.2)" stroke-width="1"/>
  <text x="200" y="100" text-anchor="middle" font-family="'Cinzel', Georgia, serif" font-size="12" font-weight="600" fill="#38bdf8" letter-spacing="4">NOVELAVIVA STUDIO</text>
  <rect x="150" y="115" width="100" height="2" fill="#fef08a" opacity="0.6"/>
  <circle cx="200" cy="220" r="54" fill="rgba(30, 41, 59, 0.7)" stroke="#fef08a" stroke-width="2"/>
  <text x="200" y="235" text-anchor="middle" font-size="44">📖</text>
  <text x="200" y="340" text-anchor="middle" font-family="'Cinzel', Georgia, serif" font-size="22" font-weight="bold" fill="#fef08a" filter="url(#shadow)">{tit_esc}</text>
  <text x="200" y="375" text-anchor="middle" font-family="'Inter', sans-serif" font-size="13" font-weight="600" fill="#94a3b8">{gen_esc}</text>
  <line x1="80" y1="410" x2="320" y2="410" stroke="rgba(148, 163, 184, 0.3)" stroke-width="1"/>
  <text x="200" y="445" text-anchor="middle" font-family="'Lora', serif" font-style="italic" font-size="14" fill="#cbd5e1">Por {aut_esc}</text>
  <text x="200" y="500" text-anchor="middle" font-family="'Inter', sans-serif" font-size="10" fill="#64748b" letter-spacing="2">EDICIÓN DE COLECCIÓN</text>
</svg>"""


@router.get("/{slug}/portada")
def obtener_portada_novela(slug: str, engine: StudioEngine = Depends(get_engine)) -> Any:
    """Retorna la imagen de portada de la novela, o genera un SVG de alta fidelidad si no existe."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    for ext, mtype in [("webp", "image/webp"), ("png", "image/png"), ("jpg", "image/jpeg"), ("jpeg", "image/jpeg")]:
        candidato = novel_dir / f"portada.{ext}"
        if candidato.exists() and candidato.stat().st_size > 0:
            return FileResponse(candidato, media_type=mtype)

    meta = cargar_metadata_segura(engine, clean_slug)
    titulo = meta.get("titulo", clean_slug.replace("_", " ").title())
    genero = meta.get("genero", "Fantasía")
    autor = meta.get("autor", "Autor Desconocido")
    return Response(content=_generar_portada_svg_default(titulo, genero, autor), media_type="image/svg+xml")


@router.post("/{slug}/portada")
async def subir_portada_novela(
    slug: str,
    archivo: UploadFile = File(...),
    engine: StudioEngine = Depends(get_engine),
) -> Dict[str, Any]:
    """Guarda una imagen de portada subida por el usuario validando tamaño, píxeles y formato."""
    novel_dir, clean_slug = validar_novela_dir(engine, slug)
    try:
        from PIL import Image

        partes: List[bytes] = []
        total_leido = 0
        while True:
            chunk = await archivo.read(65536)
            if not chunk:
                break
            total_leido += len(chunk)
            if total_leido > MAX_COVER_UPLOAD_BYTES:
                raise ValueError("El archivo de portada supera el límite máximo de 10 MB.")
            partes.append(chunk)

        contenido = b"".join(partes)
        if not contenido:
            raise ValueError("El archivo de portada está vacío.")

        def _guardar_webp_seguro(raw_bytes: bytes, dest: Path) -> None:
            Image.MAX_IMAGE_PIXELS = MAX_COVER_IMAGE_PIXELS
            with Image.open(io.BytesIO(raw_bytes)) as img_v:
                img_v.verify()
            with obtener_lock_novela(clean_slug):
                verificar_sin_operacion_activa(clean_slug)
                with Image.open(io.BytesIO(raw_bytes)) as img, img.convert("RGB") as img_rgb:
                    img_rgb.thumbnail((1600, 2400))
                    tmp = dest.with_name(f"{dest.name}.{os.getpid()}.tmp")
                    img_rgb.save(str(tmp), "WEBP", quality=90)
                    os.replace(tmp, dest)

        salida = novel_dir / "portada.webp"
        await asyncio.to_thread(_guardar_webp_seguro, contenido, salida)
        return {
            "status": "success",
            "success": True,
            "portada_url": f"/api/novelas/{clean_slug}/portada",
            "mensaje": f"Portada guardada exitosamente en {salida.name}",
        }
    except OperacionNovelaActivaError as err_conf:
        raise HTTPException(status_code=409, detail=str(err_conf)) from err_conf
    except Exception as err:
        raise HTTPException(status_code=400, detail=f"Error procesando la imagen de portada: {err}")


@router.delete("/{slug}/portada")
def borrar_portada_novela(slug: str, engine: StudioEngine = Depends(get_engine)) -> Dict[str, Any]:
    """Elimina la portada personalizada (`portada.*`) para restaurar el fallback SVG dinámico."""
    _, clean_slug = validar_novela_dir(engine, slug)
    try:
        return eliminar_portada_novela(engine, clean_slug)
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf)) from fnf
    except (OperacionNovelaActivaError, NovelaBloqueadaError) as err_conf:
        raise HTTPException(status_code=409, detail=str(err_conf)) from err_conf


@router.get("/{slug}/portada.svg")
def obtener_portada_novela_svg(
    slug: str,
    tema: Optional[str] = None,
    engine: StudioEngine = Depends(get_engine),
) -> Response:
    """Genera una portada vectorial SVG dinámica con paletas temáticas y metadatos reales."""
    try:
        clean_slug = sanitizar_slug(slug)
    except RutaInseguraError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    metadata = cargar_metadata_segura(engine, clean_slug)
    titulo = metadata.get("titulo", clean_slug.replace("_", " ").title())
    autor = metadata.get("autor", "Autor Desconocido")
    genero = metadata.get("genero", "Fantasía")
    estilo = tema or metadata.get("estilo_visual") or metadata.get("estilo", "holografico_oscuro")

    paletas = {
        "grimdark_sangriento": ("#2a0408", "#070a12", "#ef4444", "#fca5a5"),
        "victoriano_arcano": ("#1f160d", "#090a0f", "#f59e0b", "#fde68a"),
        "victoriano_oscuro": ("#18120c", "#06070a", "#d97706", "#fde68a"),
        "celestial_arcano": ("#1e1b4b", "#070a12", "#a855f7", "#e9d5ff"),
        "holografico_oscuro": ("#0c243c", "#070a12", "#38bdf8", "#bae6fd"),
        "cyberpunk": ("#091e2a", "#05070e", "#06b6d4", "#a5f3fc"),
        "fantasia_epica": ("#23153c", "#090712", "#c084fc", "#f3e8ff"),
        "pergamino_antiguo": ("#292014", "#120e09", "#eab308", "#fef08a"),
        "minimalista_tinta": ("#1e293b", "#0f172a", "#94a3b8", "#f1f5f9"),
    }
    bg_top, bg_bot, accent, text_col = paletas.get(estilo, paletas["holografico_oscuro"])

    palabras = titulo.split()
    mitad = max(1, len(palabras) // 2) if len(palabras) > 1 else 1
    linea1_esc = html.escape(" ".join(palabras[:mitad])[:22], quote=True)
    linea2_esc = html.escape(" ".join(palabras[mitad:])[:24], quote=True)
    genero_esc = html.escape(genero.upper()[:24], quote=True)
    autor_esc = html.escape(autor[:28], quote=True)

    svg_portada = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 460" width="100%" height="100%">
  <defs>
    <linearGradient id="bgGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{bg_top}"/>
      <stop offset="100%" stop-color="{bg_bot}"/>
    </linearGradient>
  </defs>
  <rect width="320" height="460" rx="12" fill="url(#bgGrad)"/>
  <rect x="14" y="14" width="292" height="432" rx="8" fill="none" stroke="{accent}" stroke-opacity="0.45" stroke-width="1.5"/>
  <rect x="20" y="20" width="280" height="420" rx="6" fill="none" stroke="{accent}" stroke-opacity="0.2" stroke-dasharray="4 4"/>
  <circle cx="160" cy="175" r="58" fill="none" stroke="{accent}" stroke-opacity="0.35" stroke-width="2"/>
  <path d="M160 105 L180 175 L160 245 L140 175 Z" fill="{accent}" fill-opacity="0.18" stroke="{accent}" stroke-width="1.5"/>
  <circle cx="160" cy="175" r="10" fill="{text_col}"/>
  <text x="160" y="60" text-anchor="middle" fill="{accent}" font-family="Cinzel, serif" font-size="11" letter-spacing="3">{genero_esc}</text>
  <text x="160" y="310" text-anchor="middle" fill="#ffffff" font-family="Cinzel, serif" font-weight="bold" font-size="19">{linea1_esc}</text>
  <text x="160" y="336" text-anchor="middle" fill="{text_col}" font-family="Cinzel, serif" font-weight="bold" font-size="17">{linea2_esc}</text>
  <line x1="90" y1="362" x2="230" y2="362" stroke="{accent}" stroke-opacity="0.5"/>
  <text x="160" y="405" text-anchor="middle" fill="#94a3b8" font-family="Lora, serif" font-size="13">Por {autor_esc}</text>
</svg>'''
    return Response(content=svg_portada, media_type="image/svg+xml")
