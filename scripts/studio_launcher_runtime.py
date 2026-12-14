"""
scripts/studio_launcher_runtime.py - Utilidades compartidas de runtime para el lanzador Windows (<= 340 LOC).
Sin dependencias de tkinter: constantes, paleta Obsidian, resolución de Python, HiDPI, stderr seguro y Mutex.
"""

import ctypes
from enum import Enum
import logging
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from typing import Any, Optional

logger = logging.getLogger("NovelaViva.LauncherRuntime")

HOST_DEFECTO: str = "127.0.0.1"
PUERTO_DEFECTO: int = 8000
MUTEX_NOMBRE_DEFECTO: str = "Local\\NovelaVivaStudioLauncherMutex"
MAX_LOG_LINEAS: int = 200
_ERROR_ALREADY_EXISTS: int = 183

PALETA_OBSIDIAN = {
    "bg_base": "#070709",
    "bg_surface": "#0e0e13",
    "bg_card": "#14141d",
    "border": "#262637",
    "text_main": "#f8fafc",
    "text_muted": "#94a3b8",
    "text_disabled": "#64748b",
    "cyan": "#38bdf8",
    "emerald": "#10b981",
    "amber": "#f59e0b",
    "crimson": "#ef4444",
    "btn_primary": "#0284c7",
    "btn_bg": "#1e293b",
    "btn_hover": "#334155",
    "btn_danger": "#991b1b",
}


class EstadoServidor(str, Enum):
    """Estados observables del servidor Web Studio administrado por el lanzador."""
    DETENIDO = "detenido"
    INICIANDO = "iniciando"
    ACTIVO = "activo"
    EXTERNO = "externo"
    ERROR = "error"


def obtener_raiz_repo() -> Path:
    """Retorna la raíz del repositorio de forma relativa a este módulo."""
    return Path(__file__).resolve().parent.parent


def puerto_activo(host: str = HOST_DEFECTO, port: int = PUERTO_DEFECTO, timeout: float = 0.35) -> bool:
    """Comprueba mediante TCP si el puerto del servidor acepta conexiones."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def resolver_python_venv(repo_root: Path, *, preferir_gui: bool = False) -> Optional[Path]:
    """Localiza el intérprete Python del entorno virtual local (.venv o venv)."""
    carpetas = (repo_root / ".venv" / "Scripts", repo_root / "venv" / "Scripts")
    nombres = ("pythonw.exe", "python.exe") if preferir_gui else ("python.exe", "pythonw.exe")
    for carpeta in carpetas:
        for nombre in nombres:
            cand = carpeta / nombre
            if cand.is_file():
                return cand
    return None


def resolver_python_sistema(*, preferir_gui: bool = False) -> Optional[Path]:
    """Resuelve el intérprete Python del sistema, priorizando el ejecutable actual."""
    actual = Path(sys.executable) if sys.executable else None
    if actual is not None and actual.is_file():
        nombre = actual.name.lower()
        if not preferir_gui and nombre == "pythonw.exe":
            hermano = actual.with_name("python.exe")
            if hermano.is_file():
                return hermano
        elif preferir_gui and nombre == "python.exe":
            hermano = actual.with_name("pythonw.exe")
            if hermano.is_file():
                return hermano
        return actual

    nombres = ("pythonw", "python") if preferir_gui else ("python", "pythonw")
    for nombre in nombres:
        encontrado = shutil.which(nombre)
        if encontrado and "windowsapps" not in encontrado.lower():
            cand = Path(encontrado)
            if cand.is_file():
                return cand
    return None


def resolver_python_ejecucion(
    repo_root: Path,
    *,
    preferir_gui: bool = False,
    permitir_sistema: bool = True,
) -> Optional[Path]:
    """Prioriza .venv/venv local; si no existe y se permite, usa el Python del sistema."""
    venv_py = resolver_python_venv(repo_root, preferir_gui=preferir_gui)
    if venv_py is not None:
        return venv_py
    if not permitir_sistema:
        return None
    return resolver_python_sistema(preferir_gui=preferir_gui)


def construir_flags_creacion_windows() -> int:
    """Retorna flags sin ventana de consola y en grupo propio (sin DETACHED_PROCESS)."""
    if os.name != "nt":
        return 0
    return int(
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    )


def activar_hidpi_windows() -> None:
    """Activa conciencia HiDPI en Windows para renderizar fuentes nítidas en Tkinter."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError) as err:
        logger.debug("SetProcessDpiAwareness no disponible (%s); usando respaldo user32.", err)
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError) as err_fb:
            logger.debug("No se pudo activar conciencia HiDPI en Windows: %s", err_fb)


def escribir_stderr_seguro(mensaje: str) -> None:
    """Escribe en stderr solo si el descriptor existe (evita fallos bajo pythonw.exe)."""
    stream = sys.stderr
    if stream is not None:
        stream.write(f"[NovelaViva Studio] {mensaje}\n")


class CandadoInstanciaUnica:
    """Candado por Mutex nombrado de Windows para evitar ventanas duplicadas del lanzador."""

    def __init__(
        self,
        nombre: str = MUTEX_NOMBRE_DEFECTO,
        *,
        kernel32: Optional[Any] = None,
        is_windows: Optional[bool] = None,
    ) -> None:
        self.nombre = nombre
        self._kernel32 = kernel32
        self._is_windows = (os.name == "nt") if is_windows is None else bool(is_windows)
        self._handle: Optional[Any] = None
        self._adquirido: bool = False

    def _resolver_kernel32(self) -> Optional[Any]:
        if self._kernel32 is not None:
            return self._kernel32
        return ctypes.windll.kernel32 if self._is_windows else None

    def adquirir(self) -> bool:
        """Intenta tomar el Mutex exclusivo; retorna False si ya existe otra instancia activa."""
        if self._adquirido:
            return True
        k32 = self._resolver_kernel32()
        if k32 is None:
            self._adquirido = True
            return True
        handle = k32.CreateMutexW(None, False, self.nombre)
        if not handle:
            logger.warning("No se pudo crear el Mutex de instancia única '%s'.", self.nombre)
            self._adquirido = True
            return True
        if k32.GetLastError() == _ERROR_ALREADY_EXISTS:
            k32.CloseHandle(handle)
            return False
        self._handle = handle
        self._adquirido = True
        return True

    def liberar(self) -> None:
        """Libera el Mutex y cierra su handle nativo de forma segura."""
        if not self._adquirido:
            return
        k32 = self._resolver_kernel32()
        if k32 is not None and self._handle:
            for fn_name in ("ReleaseMutex", "CloseHandle"):
                try:
                    getattr(k32, fn_name)(self._handle)
                except OSError as err:
                    logger.debug("Aviso ejecutando %s sobre Mutex: %s", fn_name, err)
        self._handle = None
        self._adquirido = False
