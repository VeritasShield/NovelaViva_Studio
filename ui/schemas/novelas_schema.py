"""Pydantic schemas for novel creation, metadata, and listing."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, AliasChoices, ConfigDict, model_validator

from core.sanitizador_html_css import validar_tema_caja_especial

MAX_GENERO_NOVELA_LENGTH: int = 200


def normalizar_genero_novela(valor: Any, defecto: str = "Fantasía") -> str:
    """Normaliza géneros literarios separados por coma preservando orden y sin duplicados."""
    if valor is None:
        return defecto
    if isinstance(valor, (list, tuple)):
        bruto = ",".join(str(item) for item in valor if item is not None)
    else:
        bruto = str(valor)
    tokens: List[str] = []
    vistos: set[str] = set()
    for parte in bruto.split(","):
        limpio = " ".join(parte.split())
        if not limpio:
            continue
        clave = limpio.lower()
        if clave not in vistos:
            vistos.add(clave)
            tokens.append(limpio)
    return ", ".join(tokens) if tokens else defecto


class NovelaCrearRequest(BaseModel):
    """Schema para solicitud de creación de una nueva novela con soporte bilingüe y normalización."""
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    titulo: str = Field(
        ...,
        validation_alias=AliasChoices("titulo", "title", "nombre", "name"),
        max_length=120,
        description="Título de la novela"
    )
    genero: str = Field(
        "Fantasía",
        validation_alias=AliasChoices("genero", "genre"),
        max_length=MAX_GENERO_NOVELA_LENGTH,
        description="Género literario (uno o varios separados por coma)"
    )
    autor: str = Field(
        "Autor Desconocido",
        validation_alias=AliasChoices("autor", "author"),
        max_length=100,
        description="Nombre del autor o traductor"
    )
    estilo: str = Field(
        "holografico_oscuro",
        validation_alias=AliasChoices("estilo", "style", "estilo_visual"),
        description="Tema visual del universo"
    )
    tema_cajas: str = Field(
        "default",
        validation_alias=AliasChoices("tema_cajas", "box_theme"),
        description="Estilo visual por defecto para cajas especiales (.special-box)"
    )

    @model_validator(mode="before")
    @classmethod
    def normalizar_payload(cls, data: Any) -> Any:
        if isinstance(data, dict):
            # Normalizar campos ausentes, vacíos o nulos a sus valores por defecto
            for key in ["genero", "genre"]:
                if key in data:
                    data[key] = normalizar_genero_novela(data[key])
            for key in ["autor", "author"]:
                if key in data and (data[key] is None or (isinstance(data[key], str) and not data[key].strip())):
                    data[key] = "Autor Desconocido"
            for key in ["estilo", "style", "estilo_visual"]:
                if key in data and (data[key] is None or (isinstance(data[key], str) and not data[key].strip())):
                    data[key] = "holografico_oscuro"
            for key in ["tema_cajas", "box_theme"]:
                if key in data and (data[key] is None or (isinstance(data[key], str) and not data[key].strip())):
                    data[key] = "default"
        return data

    @model_validator(mode="after")
    def validar_titulo(self) -> "NovelaCrearRequest":
        if not self.titulo or not self.titulo.strip():
            raise ValueError("El título de la novela es obligatorio y no puede estar vacío.")
        self.titulo = self.titulo.strip()
        self.genero = normalizar_genero_novela(self.genero)
        self.autor = self.autor.strip()
        self.estilo = self.estilo.strip()
        self.tema_cajas = validar_tema_caja_especial(self.tema_cajas, estricto=True)
        return self


class NovelaResumen(BaseModel):
    """Resumen de métricas y metadatos de una novela en la biblioteca."""
    id: str
    titulo: str = "Sin título"
    autor: str = "Autor Desconocido"
    genero: str = "Fantasía"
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
    """Detalle completo de metadatos, personajes, sitios y capítulos."""
    metadata: Dict[str, Any]
    personajes: Dict[str, Any]
    sitios: Dict[str, Any]
    capitulos_crudos: List[str]
    capitulos_compilados: List[str]


class TemaUpdateRequest(BaseModel):
    """Schema para actualización de tema visual o estilo de cajas especiales de una novela."""
    tema: Optional[str] = Field(default=None, min_length=1, max_length=60, description="Identificador del tema visual")
    tema_cajas: Optional[str] = Field(default=None, min_length=1, max_length=40, description="Estilo visual de .special-box")
