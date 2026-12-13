"""
NovelaViva Studio - Esquemas Pydantic para Configuración del Compilador.
Define modelos validados y estrictamente tipados para parámetros del compilador y viñetas.
"""

from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from core.ia_gemini_config import MAX_ILUSTRACIONES_DEFECTO, MAX_VINETAS_DEFECTO, MODELO_GEMINI_DEFECTO
from core.ia_generador_imagenes import (
    ASPECT_RATIO_ILUSTRACION_DEFECTO,
    ASPECT_RATIOS_ILUSTRACION,
    CATALOGO_MODELOS_IMAGEN,
    MODELO_IMAGEN_API_DEFECTO,
    MODELOS_IMAGEN_GEMINI,
    es_modelo_imagen_valido,
)


class IAConfigRequest(BaseModel):
    provider: str = Field(default="gemini", description="Proveedor de IA: 'gemini' u 'offline'")
    model: Optional[str] = Field(default=MODELO_GEMINI_DEFECTO, description="Modelo de Gemini")
    fallback_models: Optional[List[str]] = Field(
        default=None,
        description="Lista ordenada opcional de modelos Gemini de respaldo",
    )
    api_key: Optional[str] = Field(default=None, description="Clave de API de Gemini")
    modo_descubrimiento_entidades: Optional[str] = Field(
        default=None,
        description="Modo de descubrimiento: 'unificado', 'dos_llamadas' u 'offline'",
    )
    descubrimiento_entidades_solo_offline: Optional[bool] = Field(
        default=None,
        description="Bandera legada para descubrimiento offline determinista",
    )


class IAConfigResponse(BaseModel):
    provider: str
    model: str
    fallback_models: List[str] = Field(default_factory=list)
    available_models: List[Dict[str, str]] = Field(default_factory=list)
    api_key_configured: bool
    has_api_key: bool = False
    api_key_masked: Optional[str]
    active: bool
    circuit_breaker_state: str
    cb_state: str = "CLOSED"
    cb_failures: int = 0
    ultimo_error: Optional[str] = None
    status_text: str
    estado_traduccion: str = ""
    proveedor_activo_traduccion: str = "gemini"
    fallback_disponible: bool = True
    modo_descubrimiento_entidades: str = "unificado"
    descubrimiento_entidades_solo_offline: bool = False


class CompiladorConfigRequest(BaseModel):
    permitir_vinetas_decorativas_genericas: bool = Field(
        default=False,
        description="Si es False, solo incluye viñetas contextuales específicas de la novela; omite fallbacks genéricos como La Taza del Destino."
    )
    max_vinetas_por_capitulo: int = Field(default=MAX_VINETAS_DEFECTO, ge=0, le=10)
    max_notas_editor_por_capitulo: int = Field(default=2, ge=0, le=5)
    max_ilustraciones_por_capitulo: int = Field(default=MAX_ILUSTRACIONES_DEFECTO, ge=0, le=5)
    modelo_imagen_api: Optional[str] = Field(default=None, description="Modelo Gemini/Imagen en lista blanca")
    aspect_ratio_ilustraciones: Optional[str] = Field(default=None, description="Proporción 3:4, 4:3, 1:1, 9:16 o 16:9")

    @field_validator("modelo_imagen_api")
    @classmethod
    def _validar_modelo_imagen(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        limpio = v.strip()
        if not es_modelo_imagen_valido(limpio):
            raise ValueError(f"Modelo de imagen no permitido: '{v}'. Opciones: {', '.join(MODELOS_IMAGEN_GEMINI)}")
        return limpio

    @field_validator("aspect_ratio_ilustraciones")
    @classmethod
    def _validar_aspect_ratio(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        limpio = v.strip()
        if limpio not in ASPECT_RATIOS_ILUSTRACION:
            raise ValueError(f"Aspect ratio no permitido: '{v}'. Opciones: {', '.join(ASPECT_RATIOS_ILUSTRACION)}")
        return limpio


class CompiladorConfigResponse(BaseModel):
    permitir_vinetas_decorativas_genericas: bool
    max_vinetas_por_capitulo: int
    max_notas_editor_por_capitulo: int
    max_ilustraciones_por_capitulo: int = MAX_ILUSTRACIONES_DEFECTO
    modelo_imagen_api: str = MODELO_IMAGEN_API_DEFECTO
    aspect_ratio_ilustraciones: str = ASPECT_RATIO_ILUSTRACION_DEFECTO
    modelos_imagen_disponibles: List[Dict[str, str]] = Field(
        default_factory=lambda: [dict(m) for m in CATALOGO_MODELOS_IMAGEN]
    )
    aspect_ratios_disponibles: List[str] = Field(
        default_factory=lambda: list(ASPECT_RATIOS_ILUSTRACION)
    )
    status: str = "ok"
