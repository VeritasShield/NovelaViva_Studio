"""Pydantic schemas for Manual Web Bridge prompt export and $0 COP ingestion compilation."""

from typing import Any, Dict, Optional
from pydantic import BaseModel, Field, field_validator


class WebBridgePromptRequest(BaseModel):
    novela_slug: str = Field(..., min_length=1, max_length=81)
    nombre_capitulo: str = Field(..., min_length=1, max_length=101)
    texto_crudo: Optional[str] = None
    max_vinetas_svg: int = Field(0, ge=0, le=2)
    max_ilustraciones: Optional[int] = Field(default=None, ge=0, le=5)


class WebBridgePromptResponse(BaseModel):
    novela_slug: str
    nombre_capitulo: str
    prompt_schema_version: str
    max_vinetas_svg: int
    max_ilustraciones: int = 2
    prompt_completo: str
    caracteres_prompt: int
    caracteres_fuente: int
    lineas_fuente: int
    personajes_en_glosario: int
    sitios_en_glosario: int
    advertencia_longitud: Optional[str] = None


class WebBridgeCompilarRequest(BaseModel):
    novela_slug: str = Field(..., min_length=1, max_length=81)
    nombre_capitulo: str = Field(..., min_length=1, max_length=101)
    texto_crudo: Optional[str] = None
    texto_respuesta: str = Field(..., min_length=1)
    max_vinetas_svg: int = Field(0, ge=0, le=2)
    forzar_incompleto: bool = False
    exportar_pdf: bool = False
    opciones_ui: Optional[Dict[str, Any]] = None
    generar_auditoria: Optional[bool] = None

    @field_validator("texto_respuesta")
    @classmethod
    def validar_no_blanco(cls, val: str) -> str:
        if not val or not val.strip():
            raise ValueError("La respuesta pegada no puede estar vacía.")
        return val
