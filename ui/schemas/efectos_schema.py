"""
ui/schemas/efectos_schema.py - Esquemas Pydantic SSOT para Estudio FX aislado por novela (<= 140 LOC).
"""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

from core.sanitizador_html_css import validar_identificador_css

AlcanceEfecto = Literal["novela", "global", "legado", "base"]
AlcanceEditable = Literal["novela", "global"]
AlcanceMutacion = Literal["novela", "global", "legado"]
ModoAplicacionEfecto = Literal["etiqueta", "automatico"]


class ReglaEfectoRequest(BaseModel):
    id_efecto: str = Field(..., description="Identificador único del efecto")
    clases_aplicar: List[str] = Field(..., description="Lista de clases CSS a aplicar")
    contexto_previo_requerido: List[str] = Field(default_factory=list, description="Palabras de contexto previo necesarias")
    frases_o_palabras_dialogo: List[str] = Field(default_factory=list, description="Disparadores en diálogo o prosa")
    sumar_grito_si_exclamacion: bool = Field(default=False, description="Añade escala-grito si hay signos de exclamación")
    modo_aplicacion: ModoAplicacionEfecto = Field(default="etiqueta", description="Modo: etiqueta o automatico")
    alcance: Optional[AlcanceEditable] = Field(default=None, description="Alcance destino: novela o global")
    novela_slug: Optional[str] = Field(default=None, max_length=81, description="Novela activa opcional")

    @field_validator("id_efecto")
    @classmethod
    def _validar_id(cls, val: str) -> str:
        limpio = validar_identificador_css(val, "")
        if not limpio:
            raise ValueError(f"Identificador de efecto CSS inválido: '{val}'")
        return limpio

    @field_validator("clases_aplicar")
    @classmethod
    def _validar_clases(cls, val: List[str]) -> List[str]:
        limpias = [validar_identificador_css(c, "") for c in val]
        if not limpias or any(not c for c in limpias):
            raise ValueError("Todas las clases CSS en clases_aplicar deben ser identificadores válidos.")
        return limpias


class AprobarPropuestaRequest(BaseModel):
    modo_aplicacion: ModoAplicacionEfecto = Field(default="etiqueta")
    alcance: Optional[AlcanceEditable] = Field(default=None)


class CambiarModoEfectoRequest(BaseModel):
    modo_aplicacion: ModoAplicacionEfecto
    alcance: Optional[AlcanceMutacion] = Field(default=None)


class AsignarLegadoNovelaRequest(BaseModel):
    novela_slug: str = Field(..., min_length=1, max_length=81)


class PropuestaAprobarResponse(BaseModel):
    status: str
    mensaje: str
    id_efecto: str
    alcance: Optional[str] = None
    modo_aplicacion: Optional[str] = None


class CatalogoFXResponse(BaseModel):
    estilos_dinamicos_atomicos: List[Dict[str, Any]]
    capas_motor: Dict[str, Any]
    reglas_combinadas: List[Dict[str, Any]]
    propuestas_pendientes: List[Dict[str, Any]]
    conteo_pendientes: int
    novela_slug: Optional[str] = None
    conteos_alcance: Dict[str, int] = Field(default_factory=dict)
