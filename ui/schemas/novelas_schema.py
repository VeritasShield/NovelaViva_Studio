"""Pydantic schemas for novel creation, metadata editing, zero-state reset, and listing."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

from core.novela_ciclo_vida import (
    MAX_GENERO_NOVELA_LENGTH,
    MAX_SINOPSIS_NOVELA_LENGTH,
    normalizar_genero_novela,
    sanitizar_sinopsis_novela,
)
from core.sanitizador_html_css import validar_tema_caja_especial, validar_tema_novela

__all__ = [
    "MAX_GENERO_NOVELA_LENGTH",
    "MAX_SINOPSIS_NOVELA_LENGTH",
    "normalizar_genero_novela",
    "sanitizar_sinopsis_novela",
    "NovelaCrearRequest",
    "NovelaActualizarRequest",
    "NovelaReiniciarRequest",
    "NovelaReiniciarResponse",
    "NovelaResumen",
    "NovelaDetalle",
    "TemaUpdateRequest",
]


class NovelaCrearRequest(BaseModel):
    """Schema para solicitud de creación de una nueva novela con soporte bilingüe y normalización."""
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    titulo: str = Field(..., validation_alias=AliasChoices("titulo", "title", "nombre", "name"), max_length=120)
    genero: str = Field("Fantasía", validation_alias=AliasChoices("genero", "genre"), max_length=MAX_GENERO_NOVELA_LENGTH)
    autor: str = Field("Autor Desconocido", validation_alias=AliasChoices("autor", "author"), max_length=100)
    sinopsis: str = Field("", validation_alias=AliasChoices("sinopsis", "synopsis"), max_length=MAX_SINOPSIS_NOVELA_LENGTH)
    estilo: str = Field("holografico_oscuro", validation_alias=AliasChoices("estilo", "style", "estilo_visual"))
    tema_cajas: str = Field("default", validation_alias=AliasChoices("tema_cajas", "box_theme"))

    @model_validator(mode="before")
    @classmethod
    def normalizar_payload(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for key in ["genero", "genre"]:
                if key in data:
                    data[key] = normalizar_genero_novela(data[key])
            for key in ["autor", "author"]:
                if key in data and (data[key] is None or (isinstance(data[key], str) and not data[key].strip())):
                    data[key] = "Autor Desconocido"
            for key in ["sinopsis", "synopsis"]:
                if key in data and data[key] is None:
                    data[key] = ""
            for key in ["estilo", "style", "estilo_visual"]:
                if key in data and (data[key] is None or (isinstance(data[key], str) and not data[key].strip())):
                    data[key] = "holografico_oscuro"
            for key in ["tema_cajas", "box_theme"]:
                if key in data and (data[key] is None or (isinstance(data[key], str) and not data[key].strip())):
                    data[key] = "default"
        return data

    @model_validator(mode="after")
    def validar_campos(self) -> "NovelaCrearRequest":
        if not self.titulo or not self.titulo.strip():
            raise ValueError("El título de la novela es obligatorio y no puede estar vacío.")
        self.titulo = self.titulo.strip()
        self.genero = normalizar_genero_novela(self.genero)
        self.autor = self.autor.strip()
        self.sinopsis = sanitizar_sinopsis_novela(self.sinopsis, estricto=True)
        self.estilo = self.estilo.strip()
        self.tema_cajas = validar_tema_caja_especial(self.tema_cajas, estricto=True)
        return self


class NovelaActualizarRequest(BaseModel):
    """Schema PATCH no destructivo para metadatos editables; prohíbe mutar `slug`/`id`."""
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    titulo: Optional[str] = Field(default=None, validation_alias=AliasChoices("titulo", "title", "nombre", "name"), max_length=120)
    autor: Optional[str] = Field(default=None, validation_alias=AliasChoices("autor", "author"), max_length=100)
    genero: Optional[str] = Field(default=None, validation_alias=AliasChoices("genero", "genre"), max_length=MAX_GENERO_NOVELA_LENGTH)
    sinopsis: Optional[str] = Field(default=None, validation_alias=AliasChoices("sinopsis", "synopsis"), max_length=MAX_SINOPSIS_NOVELA_LENGTH)
    estilo_visual: Optional[str] = Field(default=None, validation_alias=AliasChoices("estilo_visual", "estilo", "style"), max_length=60)
    tema_cajas: Optional[str] = Field(default=None, validation_alias=AliasChoices("tema_cajas", "box_theme"), max_length=40)

    @model_validator(mode="after")
    def validar_actualizacion(self) -> "NovelaActualizarRequest":
        cambios = self.model_dump(exclude_none=True)
        if not cambios:
            raise ValueError("Debe proporcionar al menos un campo para actualizar.")
        if self.titulo is not None:
            self.titulo = self.titulo.strip()
            if not self.titulo:
                raise ValueError("El título de la novela no puede estar vacío.")
        if self.autor is not None:
            self.autor = self.autor.strip() or "Autor Desconocido"
        if self.genero is not None:
            gen = normalizar_genero_novela(self.genero)
            if len(gen) > MAX_GENERO_NOVELA_LENGTH:
                raise ValueError(f"El campo género admite como máximo {MAX_GENERO_NOVELA_LENGTH} caracteres.")
            self.genero = gen
        if self.sinopsis is not None:
            self.sinopsis = sanitizar_sinopsis_novela(self.sinopsis, estricto=True)
        if self.estilo_visual is not None:
            self.estilo_visual = validar_tema_novela(self.estilo_visual, estricto=True)
        if self.tema_cajas is not None:
            self.tema_cajas = validar_tema_caja_especial(self.tema_cajas, estricto=True)
        return self


class NovelaReiniciarRequest(BaseModel):
    """Schema de confirmación explícita para reinicio Zero-State {} en 2 niveles."""
    model_config = ConfigDict(extra="forbid")

    modo: Literal["editorial", "total"]
    confirmacion_slug: str = Field(..., min_length=1, max_length=100)


class NovelaReiniciarResponse(BaseModel):
    """Resultado estructurado con conteos exactos de preservación y limpieza."""
    status: str
    slug: str
    modo: Literal["editorial", "total"]
    preservados: List[str] = Field(default_factory=list)
    eliminados: Dict[str, int] = Field(default_factory=dict)
    mensaje: str


class NovelaResumen(BaseModel):
    """Resumen de métricas y metadatos de una novela en la biblioteca."""
    id: str
    titulo: str = "Sin título"
    autor: str = "Autor Desconocido"
    genero: str = "Fantasía"
    sinopsis: str = ""
    estilo_visual: str = "holografico_oscuro"
    tema_cajas: str = "default"
    capitulos_count: int = 0
    capitulos_crudos_count: int = 0
    capitulos_compilados_count: int = 0
    personajes_count: int = 0
    personajes_resumen: List[Dict[str, str]] = []
    portada_url: Optional[str] = None
    cache_metrics: Dict[str, Any] = {}


class NovelaDetalle(BaseModel):
    """Detalle completo de metadatos, personajes, sitios, capítulos y conteos pre-reinicio."""
    metadata: Dict[str, Any]
    personajes: Dict[str, Any]
    sitios: Dict[str, Any]
    capitulos_crudos: List[str]
    capitulos_compilados: List[str]
    conteos_artefactos: Dict[str, int] = Field(default_factory=dict)


class TemaUpdateRequest(BaseModel):
    """Schema para actualización de tema visual o estilo de cajas especiales de una novela."""
    tema: Optional[str] = Field(default=None, min_length=1, max_length=60)
    tema_cajas: Optional[str] = Field(default=None, min_length=1, max_length=40)
