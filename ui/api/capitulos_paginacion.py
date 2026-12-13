"""Canonical A4 pagination asset router and PDF freshness cache helpers."""

import hashlib
import json
from pathlib import Path
import re
import threading
from typing import Any, Dict, Optional

from fastapi import APIRouter
from fastapi.responses import Response

from core.ilustraciones_editorial import leer_manifest_ilustraciones, normalizar_escala_pct_slot, obtener_ruta_manifest
from core.paginacion_hojas import (
    HOJA_A4_ALTO_PX,
    HOJA_A4_ANCHO_PX,
    HOJA_A4_PAD_SIDE_PX,
    HOJA_A4_PAD_TOP_PX,
    ILUSTRACION_ESCALA_A4_DEFECTO,
    generar_css_hojas_a4,
    obtener_script_paginacion_hojas_js,
)
from core.sanitizador_html_css import validar_fuente_css, validar_tamano_fuente_css
from main import StudioEngine

router = APIRouter(prefix="/api/capitulos", tags=["capitulos-paginacion"])

_LOCK_PDF_CACHE = threading.Lock()
_PDF_CACHE_SIGS: Dict[str, str] = {}
_PATRON_SLOT_QUERY = re.compile(r'^(ilus_(?:0[1-9]|[1-9]\d)):(\d{1,3})$')
_TEMAS_VALIDOS = frozenset({"dark", "sepia", "oled"})


@router.get("/paginacion-a4/assets")
def obtener_assets_paginacion_a4() -> Dict[str, Any]:
    """Expone el CSS y script JS canónicos `.nv-hoja-a4` usados por PDF, WEBP y Preview."""
    return {
        "status": "ok",
        "ancho_px": HOJA_A4_ANCHO_PX,
        "alto_px": HOJA_A4_ALTO_PX,
        "pad_top_px": HOJA_A4_PAD_TOP_PX,
        "pad_side_px": HOJA_A4_PAD_SIDE_PX,
        "escala_a4_defecto": ILUSTRACION_ESCALA_A4_DEFECTO,
        "css_hojas_a4": generar_css_hojas_a4(),
        "paginator_js": obtener_script_paginacion_hojas_js(),
    }


@router.get("/paginacion-a4/paginator.js")
def servir_paginator_a4_esm() -> Response:
    """Sirve el paginador canónico `.nv-hoja-a4` como módulo ES exportado sin eval."""
    js_esm = f"export const paginarHojasA4 = {obtener_script_paginacion_hojas_js()};\n"
    return Response(
        content=js_esm,
        media_type="application/javascript; charset=utf-8",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


def parsear_escalas_slots_query(raw: Optional[str]) -> Dict[str, int]:
    """Parsea pares `ilus_01:72,ilus_02:85` acotados a [40, 100] ignorando tokens inválidos."""
    salida: Dict[str, int] = {}
    if not raw or not str(raw).strip():
        return salida
    for parte in str(raw).split(","):
        m = _PATRON_SLOT_QUERY.match(parte.strip())
        if not m:
            continue
        pct = normalizar_escala_pct_slot(m.group(2))
        if pct is not None:
            salida[m.group(1)] = pct
    return salida


def construir_opciones_ui_pdf(
    font_size: Optional[str] = None,
    font_family: Optional[str] = None,
    theme: Optional[str] = None,
    ilus_escala_pct: Optional[int] = None,
    ilus_slots: Optional[str] = None,
) -> Dict[str, Any]:
    """Normaliza query params opcionales de estilo del Lector para exportación PDF 1:1."""
    opciones: Dict[str, Any] = {}
    if font_size:
        opciones["fontSize"] = validar_tamano_fuente_css(font_size, defecto="14pt")
    if font_family:
        opciones["fontFamily"] = validar_fuente_css(font_family, defecto="Lora")
    if theme and theme.strip().lower() in _TEMAS_VALIDOS:
        opciones["themeMode"] = theme.strip().lower()
    if ilus_escala_pct is not None:
        pct = normalizar_escala_pct_slot(ilus_escala_pct)
        if pct is not None:
            opciones["ilustracionEscalaPct"] = pct
    mapa_slots = parsear_escalas_slots_query(ilus_slots)
    if mapa_slots:
        opciones["escalasSlots"] = mapa_slots
    return opciones


def enriquecer_opciones_con_escalas_manifest(
    novel_dir: Path,
    clean_cap: str,
    opciones_ui: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Fusiona escalas 3NF del manifest.json con los overrides vivos enviados por la UI."""
    salida: Dict[str, Any] = dict(opciones_ui or {})
    escalas: Dict[str, int] = {}
    for slot in leer_manifest_ilustraciones(novel_dir, clean_cap):
        pct = normalizar_escala_pct_slot(slot.get("escala_pct"))
        if pct is not None:
            escalas[slot["id"]] = pct
    raw_req = salida.get("escalasSlots") if "escalasSlots" in salida else salida.get("escalas_slots")
    if isinstance(raw_req, dict):
        for k, v in raw_req.items():
            pct = normalizar_escala_pct_slot(v)
            if pct is not None:
                escalas[str(k)] = pct
    if escalas:
        salida["escalasSlots"] = escalas
    return salida


def _calcular_firma_pdf(
    archivo_html: Path,
    manifest_path: Path,
    opciones_eff: Dict[str, Any],
) -> str:
    st_html = archivo_html.stat()
    st_man = manifest_path.stat() if manifest_path.is_file() else None
    payload = {
        "html_mtime_ns": st_html.st_mtime_ns,
        "html_size": st_html.st_size,
        "manifest_mtime_ns": st_man.st_mtime_ns if st_man else 0,
        "opciones_ui": opciones_eff,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def asegurar_pdf_actualizado(
    engine: StudioEngine,
    novel_dir: Path,
    clean_cap: str,
    archivo_html: Path,
    archivo_pdf: Path,
    opciones_ui: Optional[Dict[str, Any]] = None,
) -> Path:
    """Regenera el PDF on-demand si no existe o si cambiaron HTML, manifest.json u opciones_ui."""
    opciones_eff = enriquecer_opciones_con_escalas_manifest(novel_dir, clean_cap, opciones_ui)
    manifest_path = obtener_ruta_manifest(novel_dir, clean_cap)
    firma = _calcular_firma_pdf(archivo_html, manifest_path, opciones_eff)
    clave_cache = str(archivo_pdf.resolve())

    recompilar = not archivo_pdf.exists()
    if not recompilar:
        st_pdf = archivo_pdf.stat()
        st_html = archivo_html.stat()
        st_man = manifest_path.stat() if manifest_path.is_file() else None
        if st_pdf.st_mtime_ns < st_html.st_mtime_ns or (st_man and st_pdf.st_mtime_ns < st_man.st_mtime_ns):
            recompilar = True
        else:
            with _LOCK_PDF_CACHE:
                if clave_cache in _PDF_CACHE_SIGS:
                    recompilar = _PDF_CACHE_SIGS[clave_cache] != firma
                else:
                    recompilar = bool(opciones_eff)

    if recompilar:
        engine.generador_html.exportar_a_pdf(
            archivo_html,
            ruta_pdf_salida=archivo_pdf,
            opciones_ui=opciones_eff or None,
        )
    with _LOCK_PDF_CACHE:
        _PDF_CACHE_SIGS[clave_cache] = firma
    return archivo_pdf
