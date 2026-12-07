"""Pydantic schemas for chapter raw text, fast scanning, and previews."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class CapituloGuardarRequest(BaseModel):
    novela_slug: str
    nombre_capitulo: str = Field(..., min_length=1, max_length=100)
    texto_crudo: str = Field(..., min_length=1)


class CapituloScanRequest(BaseModel):
    novela_slug: str
    nombre_capitulo: Optional[str] = None
    texto_crudo: Optional[str] = None


class CapituloScanResponse(BaseModel):
    novela_slug: str
    reconocidos: List[str]
    nuevas_entidades: List[Dict[str, Any]]
