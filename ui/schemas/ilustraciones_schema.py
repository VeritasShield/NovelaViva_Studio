"""Pydantic schemas and serializers for editorial illustrations (.webp)."""

from contextlib import contextmanager
from pathlib import Path
import re
import threading
from typing import Any, Dict, Iterator, List, Optional, Sequence

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from core.generador_estilos_css import generar_css_escalas_ilustraciones
from core.ia_generador_imagenes import (
    ASPECT_RATIOS_ILUSTRACION,
    es_modelo_imagen_valido,
)
from core.repositorio_io import escribir_texto_atomico
from core.seguridad_rutas import RutaInseguraError, resolver_ruta_segura


class _GeneracionBaseRequest(BaseModel):
    modelo_imagen_api: Optional[str] = Field(default=None)
    aspect_ratio: Optional[str] = Field(default=None)

    @field_validator("modelo_imagen_api")
    @classmethod
    def _val_modelo(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        limpio = v.strip()
        if not es_modelo_imagen_valido(limpio):
            raise ValueError(f"Modelo de imagen no permitido: '{v}'.")
        return limpio

    @field_validator("aspect_ratio")
    @classmethod
    def _val_ratio(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        limpio = v.strip()
        if limpio not in ASPECT_RATIOS_ILUSTRACION:
            raise ValueError(f"Aspect ratio no permitido: '{v}'.")
        return limpio


class GenerarIlustracionRequest(_GeneracionBaseRequest):
    prompt_override: Optional[str] = Field(default=None, max_length=2000)


class GenerarFaltantesRequest(_GeneracionBaseRequest):
    pass


class ActualizarEscalaSlotRequest(BaseModel):
    escala_pct: Optional[int] = Field(default=None, ge=40, le=100)


def serializar_resultado_webp(
    clean_slug: str,
    clean_cap: str,
    slot_id: str,
    res: Dict[str, Any],
    *,
    con_status: bool = False,
) -> Dict[str, Any]:
    """Construye la respuesta canónica SSOT para una ilustración .webp persistida."""
    salida: Dict[str, Any] = {
        "slot_id": slot_id,
        "ruta_relativa": res["ruta_relativa"],
        "url_imagen": f"/api/capitulos/{clean_slug}/html/ilustraciones/{clean_cap}/{slot_id}.webp",
        "ancho": res["ancho"],
        "alto": res["alto"],
        "tamano_bytes": res["tamano_bytes"],
    }
    if "modelo_usado" in res:
        salida["modelo_usado"] = res["modelo_usado"]
    if "aspect_ratio" in res:
        salida["aspect_ratio"] = res["aspect_ratio"]
    if con_status:
        salida["status"] = "success"
        salida["slug"] = clean_slug
        salida["capitulo"] = clean_cap
    return salida


def serializar_diagnostico_api_imagenes(
    *,
    num_claves: int,
    modelo_activo: str,
    aspect_ratio: str,
    cb_modelo: Dict[str, Any],
    estado_cbs: Dict[str, Dict[str, Any]],
    probe_info: Dict[str, Any],
    catalogo_modelos: Sequence[Dict[str, str]],
) -> Dict[str, Any]:
    """Construye respuesta de diagnóstico $0 COP sin exponer credenciales ni prefijos."""
    modelos_visibles = list(probe_info.get("modelos_imagen") or [])
    modelo_visible = bool(probe_info.get("ok")) and (modelo_activo in modelos_visibles)
    return {
        "status": "ok",
        "claves_configuradas": int(num_claves),
        "tiene_claves": bool(num_claves > 0),
        "modelo_imagen_api": modelo_activo,
        "aspect_ratio_ilustraciones": aspect_ratio,
        "modelos_catalogo": [dict(m) for m in catalogo_modelos],
        "circuit_breaker_modelo": dict(cb_modelo),
        "circuit_breakers": estado_cbs,
        "probe": {
            **probe_info,
            "modelos_imagen": modelos_visibles,
            "modelo_activo_visible": modelo_visible,
        },
    }


_LOCK_SLOTS_GENERACION = threading.Lock()
_SLOTS_EN_GENERACION: set[tuple[str, str, str]] = set()
_RE_STYLE_ESCALAS = re.compile(r'<style\s+id=["\']nv-ilustraciones-escalas["\'][^>]*>[\s\S]*?</style>', re.IGNORECASE)


@contextmanager
def adquirir_slot_generacion(slug: str, cap: str, slot_id: str) -> Iterator[None]:
    """Garantiza exclusión mutua en memoria por (slug, cap, slot_id) durante generación API."""
    clave = (slug, cap, slot_id)
    with _LOCK_SLOTS_GENERACION:
        if clave in _SLOTS_EN_GENERACION:
            raise HTTPException(
                status_code=409,
                detail=f"La ilustración '{slot_id}' de este capítulo ya se está generando en este momento.",
            )
        _SLOTS_EN_GENERACION.add(clave)
    try:
        yield
    finally:
        with _LOCK_SLOTS_GENERACION:
            _SLOTS_EN_GENERACION.discard(clave)


def refrescar_style_escalas_html(novel_dir: Path, clean_cap: str, slots: List[Dict[str, Any]]) -> None:
    """Actualiza `<style id="nv-ilustraciones-escalas">` en HTML compilado existente."""
    try:
        ruta_html = resolver_ruta_segura(novel_dir / "capitulos_html", f"{clean_cap}.html")
    except RutaInseguraError:
        return
    if not ruta_html.is_file():
        return
    html_act = ruta_html.read_text(encoding="utf-8")
    bloque = f'<style id="nv-ilustraciones-escalas">{generar_css_escalas_ilustraciones(slots)}</style>'
    if _RE_STYLE_ESCALAS.search(html_act):
        html_nuevo = _RE_STYLE_ESCALAS.sub(lambda _: bloque, html_act, count=1)
    elif "</head>" in html_act:
        html_nuevo = html_act.replace("</head>", f"  {bloque}\n</head>", 1)
    else:
        return
    escribir_texto_atomico(ruta_html, html_nuevo, lock_path=ruta_html.with_name(f"{ruta_html.name}.lock"))
