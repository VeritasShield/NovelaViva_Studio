"""Pydantic schemas for entity discovery, approval, editing, and alias linking."""

from typing import List, Optional
from pydantic import BaseModel, Field, field_validator

from core.ia_entidades_emoji import validar_emoji_entidad
from core.sanitizador_html_css import (
    validar_color_css,
    validar_fuente_css,
    validar_identificador_css,
    validar_lista_clases_css,
)


class RasgoEvolutivoItem(BaseModel):
    rasgo: str = Field(..., min_length=1, max_length=200)
    desde_capitulo: int = Field(0, ge=0)


class CambioVisualSitioItem(BaseModel):
    detalle: str = Field(..., min_length=1, max_length=200)
    desde_capitulo: int = Field(0, ge=0)


class NuevaEntidadPersistirRequest(BaseModel):
    novela_slug: str
    id: str
    nombre_mostrar: str
    tipo: str = "personaje"
    alias: List[str] = Field(default_factory=list)
    genero: str = Field("O", pattern="^(M|F|O|N)$")
    emoji: str = "👤"
    color_texto: str = "#93c5fd"
    color_fondo: str = "rgba(30, 58, 138, 0.45)"
    color_borde: str = "rgba(96, 165, 250, 0.4)"
    fuente_especial: str = "Cinzel"
    personalidad: str = ""

    @field_validator("emoji")
    @classmethod
    def _limpiar_emoji(cls, val: str) -> str:
        return validar_emoji_entidad(val, fallback="👤")

    @field_validator("color_texto", "color_fondo", "color_borde")
    @classmethod
    def _limpiar_colores(cls, val: str) -> str:
        return validar_color_css(val, "#93c5fd")

    @field_validator("fuente_especial")
    @classmethod
    def _limpiar_fuente(cls, val: str) -> str:
        return validar_fuente_css(val, "Cinzel")


class VincularAliasRequest(BaseModel):
    personaje_id: str = Field(..., min_length=1)
    nuevo_alias: str = Field(..., min_length=1)


class ActualizarPersonajeRequest(BaseModel):
    nombre_mostrar: str = Field(..., min_length=1)
    alias: List[str] = Field(default_factory=list)
    genero: str = Field("O", pattern="^(M|F|O|N)$")
    emoji: str = "👤"
    css_alias: Optional[str] = None
    color_texto: str = "#93c5fd"
    color_fondo: str = "rgba(30, 58, 138, 0.45)"
    color_borde: str = "rgba(96, 165, 250, 0.4)"
    fuente_especial: str = "Cinzel"
    personalidad: str = ""
    es_protagonista_1ra_persona: bool = False
    apariencia_visual: Optional[str] = None
    atuendo_habitual: Optional[str] = None
    rasgos_evolutivos: Optional[List[RasgoEvolutivoItem]] = None

    @field_validator("emoji")
    @classmethod
    def _limpiar_emoji(cls, val: str) -> str:
        return validar_emoji_entidad(val, fallback="👤")

    @field_validator("color_texto", "color_fondo", "color_borde")
    @classmethod
    def _limpiar_colores(cls, val: str) -> str:
        return validar_color_css(val, "#93c5fd")

    @field_validator("fuente_especial")
    @classmethod
    def _limpiar_fuente(cls, val: str) -> str:
        return validar_fuente_css(val, "Cinzel")

    @field_validator("css_alias")
    @classmethod
    def _limpiar_alias_css(cls, val: Optional[str]) -> Optional[str]:
        if val is None or not val.strip():
            return None
        return validar_identificador_css(val, "") or None


class ActualizarSitioRequest(BaseModel):
    nombres_clave: List[str] = Field(default_factory=list)
    subtitulo_escena: Optional[str] = None
    titulo_ornamental: Optional[str] = None
    cita_impacto: Optional[str] = None
    svg_predeterminado: str = "bosque_oscuro"
    color_atmosfera: str = "#312e81"
    clase_extra: str = ""
    descripcion_visual: Optional[str] = None
    cambios_visuales: Optional[List[CambioVisualSitioItem]] = None

    @field_validator("color_atmosfera")
    @classmethod
    def _limpiar_color(cls, val: str) -> str:
        return validar_color_css(val, "#312e81")

    @field_validator("svg_predeterminado")
    @classmethod
    def _limpiar_svg_id(cls, val: str) -> str:
        return validar_identificador_css(val, "bosque_oscuro")

    @field_validator("clase_extra")
    @classmethod
    def _limpiar_clase_extra(cls, val: str) -> str:
        return validar_lista_clases_css(val, "")


class ActualizarCajaRequest(BaseModel):
    palabras_gatillo: List[str] = Field(default_factory=list)
    clase_css: str = "special-box"
    icono: str = "📜"
    titulo_caja: str = ""
    fuente: str = "JetBrains Mono"

    @field_validator("clase_css")
    @classmethod
    def _limpiar_clase(cls, val: str) -> str:
        return validar_lista_clases_css(val, "special-box")

    @field_validator("fuente")
    @classmethod
    def _limpiar_fuente(cls, val: str) -> str:
        return validar_fuente_css(val, "JetBrains Mono")


class ActualizarRangoRequest(BaseModel):
    nombre_mostrar: str = Field(..., min_length=1, max_length=80)
    tier: int = Field(1, ge=1, le=5)
    claves: List[str] = Field(default_factory=list)


class ActualizarTerminoRequest(BaseModel):
    termino_es: str = Field(..., min_length=1, max_length=80)
    claves_origen: List[str] = Field(default_factory=list)
    categoria: str = "concepto"
