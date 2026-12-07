"""Pydantic v2 data transfer schemas for NovelaViva Studio UI API."""

from ui.schemas.novelas_schema import NovelaCrearRequest, NovelaResumen, NovelaDetalle
from ui.schemas.capitulos_schema import CapituloGuardarRequest, CapituloScanRequest, CapituloScanResponse
from ui.schemas.entidades_schema import NuevaEntidadPersistirRequest, VincularAliasRequest
from ui.schemas.compilacion_schema import CompilarCapituloRequest, CompilacionResponse

__all__ = [
    "NovelaCrearRequest",
    "NovelaResumen",
    "NovelaDetalle",
    "CapituloGuardarRequest",
    "CapituloScanRequest",
    "CapituloScanResponse",
    "NuevaEntidadPersistirRequest",
    "VincularAliasRequest",
    "CompilarCapituloRequest",
    "CompilacionResponse",
]
