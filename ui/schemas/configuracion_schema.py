"""
NovelaViva Studio - Esquemas Pydantic para Configuración del Compilador.
Define modelos validados y estrictamente tipados para parámetros del compilador y viñetas.
"""

from pydantic import BaseModel, Field


class CompiladorConfigRequest(BaseModel):
    permitir_vinetas_decorativas_genericas: bool = Field(
        default=False,
        description="Si es False, solo incluye viñetas contextuales específicas de la novela; omite fallbacks genéricos como La Taza del Destino."
    )
    max_vinetas_por_capitulo: int = Field(default=3, ge=0, le=10)
    max_notas_editor_por_capitulo: int = Field(default=2, ge=0, le=5)


class CompiladorConfigResponse(BaseModel):
    permitir_vinetas_decorativas_genericas: bool
    max_vinetas_por_capitulo: int
    max_notas_editor_por_capitulo: int
    status: str = "ok"
