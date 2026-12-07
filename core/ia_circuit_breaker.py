"""
ia_circuit_breaker.py - Modelos de datos, excepciones y Circuit Breaker para GestorIA.
SRP: Aislamiento del control de tolerancia a fallos, estados del circuito y estructuras de datos.
"""

from dataclasses import dataclass
from enum import Enum
import logging
import threading
import time
from typing import Any, Dict, List, Optional

from core.sanitizador_html_css import escapar_html

logger = logging.getLogger("NovelaViva.CircuitBreaker")


class GestorIAError(Exception):
    """Excepción base para errores en el subsistema de IA."""
    pass


class CircuitBreakerOpenError(GestorIAError):
    """Lanzada cuando el Circuit Breaker está en estado OPEN y rechaza peticiones salientes."""
    pass


class GeminiTraduccionError(GestorIAError):
    """
    Lanzada cuando la traducción con Gemini API falla (error HTTP 404/429/500, clave ausente o
    CircuitBreaker abierto) y se prohíbe la conmutación automática a modo fallback.
    """
    def __init__(self, mensaje: str, detalle_api: Optional[str] = None) -> None:
        super().__init__(mensaje)
        self.detalle_api = detalle_api


class PersistenciaConcurrenteError(GestorIAError):
    """Lanzada ante colisiones o timeouts de bloqueo en persistencia concurrente."""
    pass


class CircuitState(str, Enum):
    """Estados del patrón Circuit Breaker."""
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreaker:
    """Control thread-safe de fallos de red con degradación elegante."""

    def __init__(
        self,
        failure_threshold: int = 3,
        recovery_time: float = 30.0,
        recovery_timeout: Optional[float] = None,
        half_open_success_threshold: int = 1
    ) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_time = recovery_timeout if recovery_timeout is not None else recovery_time
        self.recovery_timeout = self.recovery_time
        self.half_open_success_threshold = half_open_success_threshold

        self._lock = threading.Lock()
        self.state: CircuitState = CircuitState.CLOSED
        self.failure_count: int = 0
        self.success_count: int = 0
        self.last_failure_time: float = 0.0
        self.ultimo_error: Optional[str] = None

    def can_execute(self) -> bool:
        """Determina si una llamada puede proceder según el estado del circuito."""
        now = time.time()
        with self._lock:
            if self.state == CircuitState.OPEN:
                if now - self.last_failure_time >= self.recovery_time:
                    self.state = CircuitState.HALF_OPEN
                    self.success_count = 0
                    logger.info("Circuit Breaker pasó de OPEN a HALF_OPEN.")
                    return True
                return False
            return True

    def record_success(self) -> None:
        """Registra una ejecución exitosa bajo lock."""
        with self._lock:
            if self.state == CircuitState.HALF_OPEN:
                self.success_count += 1
                if self.success_count >= self.half_open_success_threshold:
                    self.state = CircuitState.CLOSED
                    self.failure_count = 0
                    logger.info("Circuit Breaker reestablecido a CLOSED.")
            else:
                self.failure_count = 0

    def record_failure(self, error: Optional[str] = None) -> None:
        """Registra un fallo en la llamada de red bajo lock."""
        with self._lock:
            self.last_failure_time = time.time()
            self.failure_count += 1
            if error:
                self.ultimo_error = str(error)
            if self.state == CircuitState.HALF_OPEN:
                self.state = CircuitState.OPEN
                logger.warning("Fallo en estado HALF_OPEN: Circuit Breaker devuelto a OPEN.")
            elif self.failure_count >= self.failure_threshold:
                self.state = CircuitState.OPEN
                logger.warning(
                    f"Límite de fallos ({self.failure_count}) alcanzado: Circuit Breaker cambiado a OPEN."
                )

    def reset(self) -> None:
        """Reinicia el circuito a CLOSED de forma inmediata y limpia contadores bajo lock."""
        with self._lock:
            self.state = CircuitState.CLOSED
            self.failure_count = 0
            self.success_count = 0
            self.last_failure_time = 0.0
            self.ultimo_error = None
            logger.info("Circuit Breaker reiniciado a CLOSED manualmente.")

    def snapshot(self) -> Dict[str, Any]:
        """Retorna una instantánea consistente de estado, fallos y último error."""
        with self._lock:
            return {
                "estado": self.state.value,
                "fallos": self.failure_count,
                "ultimo_error": self.ultimo_error,
            }


@dataclass
class NuevaEntidad:
    """Representa una entidad detectada pendiente de revisión o persistida."""
    id: str
    tipo: str  # "personaje" o "sitio"
    nombre_mostrar: str
    alias: List[str]
    genero: str = "O"
    emoji: str = "👤"
    css_alias: str = ""
    color_texto: str = "#fef08a"
    color_fondo: str = "rgba(45, 26, 14, 0.6)"
    color_borde: str = "rgba(217, 119, 6, 0.4)"
    fuente_especial: str = "Cinzel"
    personalidad: str = ""

    def __post_init__(self) -> None:
        if not self.css_alias and self.id:
            from core.ia_descubrimiento_offline import DescubridorOffline
            self.css_alias = DescubridorOffline.generar_css_alias(self.id)


class _HtmlStr(str):
    """Cadena compatible con acceso de propiedad y llamada de método."""
    def __call__(self) -> str:
        return str(self)


@dataclass
class NotaEditor:
    """Comentario mordaz o humorístico del editor inyectado en el texto."""
    indice_parrafo: int
    texto: str
    icono: str = "💀"
    titulo: str = "Nota del Editor:"

    @property
    def posicion_parrafo(self) -> int:
        return self.indice_parrafo

    @property
    def html(self) -> _HtmlStr:
        """Genera el bloque HTML semántico con diseño moderno."""
        return _HtmlStr(
            f'<div class="editor-note">\n'
            f'  <span class="editor-icon">{escapar_html(self.icono)}</span>\n'
            f'  <strong class="editor-title">{escapar_html(self.titulo)}</strong> {escapar_html(self.texto)}\n'
            f'</div>'
        )
