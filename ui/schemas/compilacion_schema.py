"""Pydantic schemas for chapter compilation requests and telemetry responses."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


class CompilarCapituloRequest(BaseModel):
    novela_slug: str = Field(..., min_length=1, max_length=81)
    nombre_capitulo: str = Field(..., min_length=1, max_length=101)
    texto_crudo: Optional[str] = None
    exportar_pdf: bool = False
    forzar_re_traduccion: Optional[bool] = False
    opciones_ui: Optional[Dict[str, Any]] = None
    generar_auditoria: Optional[bool] = None
    preservar_manifest_si_vacio: bool = False


class ExportarImagenesRequest(BaseModel):
    formato: str = Field("WEBP", pattern=r"^(?i)(WEBP|PNG|JPG|JPEG)$")
    dpi: int = Field(150, ge=72, le=300)
    opciones_ui: Optional[Dict[str, Any]] = None
    escala: float = Field(1.0, ge=1.0, le=4.0)
    calidad: int = Field(90, ge=10, le=100)
    modo_webp: Literal["animado", "estatico"] = Field("animado", description="Modo WEBP: animado (FX) o estatico (1-frame ManhwaWeb)")

    @field_validator("formato")
    @classmethod
    def normalizar_formato(cls, val: str) -> str:
        return val.strip().upper()


class CompilacionResponse(BaseModel):
    job_id: str
    novela_slug: str
    nombre_capitulo: str
    html_url: str
    pdf_url: Optional[str] = None
    mensaje: str
    calidad_ia: Optional[str] = "100% Procesado"
    proveedor_traduccion: Optional[str] = "gemini"
    es_fallback: Optional[bool] = False
    porcentaje_procesado: Optional[int] = 100
    lotes_totales: Optional[int] = 1
    lotes_completados: Optional[int] = 1
    advertencias: Optional[List[str]] = Field(default_factory=list)
    diagnostico_motor: Optional[Dict[str, Any]] = None
    audit_trace_id: Optional[str] = None
    audit_summary: Optional[Dict[str, Any]] = None

