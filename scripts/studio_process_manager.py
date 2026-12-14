"""
scripts/studio_process_manager.py - Gestor sin GUI del ciclo de vida de NovelaViva Studio (<= 350 LOC).
Administra el subproceso Uvicorn (--ui), bloqueo por Mutex en Windows, detección de instancias externas,
captura thread-safe de logs en ring buffer y terminación limpia del árbol de procesos sin huérfanos.
"""

import atexit
from collections import deque
import ctypes
import logging
import os
from enum import Enum
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Deque, List, Optional, Tuple

logger = logging.getLogger("NovelaViva.LauncherManager")

HOST_DEFECTO: str = "127.0.0.1"
PUERTO_DEFECTO: int = 8000
MUTEX_NOMBRE_DEFECTO: str = "Local\\NovelaVivaStudioLauncherMutex"
MAX_LOG_LINEAS: int = 200
_ERROR_ALREADY_EXISTS: int = 183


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


class StudioProcessManager:
    """Administra el proceso hijo de Web Studio con registro acotado y cierre sin huérfanos."""

    def __init__(
        self,
        host: str = HOST_DEFECTO,
        port: int = PUERTO_DEFECTO,
        *,
        repo_root: Optional[Path] = None,
        popen_factory: Optional[Callable[..., Any]] = None,
        run_factory: Optional[Callable[..., Any]] = None,
        port_checker: Optional[Callable[[str, int], bool]] = None,
        is_windows: Optional[bool] = None,
        registrar_atexit: bool = True,
        permitir_python_sistema: bool = True,
    ) -> None:
        self.host, self.port = host, int(port)
        self.repo_root = Path(repo_root) if repo_root is not None else obtener_raiz_repo()
        self._popen = popen_factory or subprocess.Popen
        self._run = run_factory or subprocess.run
        self._port_checker = port_checker or puerto_activo
        self._is_windows = (os.name == "nt") if is_windows is None else bool(is_windows)
        self._permitir_python_sistema = bool(permitir_python_sistema)
        self._lock = threading.RLock()
        self._logs: Deque[str] = deque(maxlen=MAX_LOG_LINEAS)
        self._proc: Optional[Any] = None
        self._managed_by_us: bool = False
        self._estado: EstadoServidor = EstadoServidor.DETENIDO
        self._ultimo_error: str = ""
        self._reader_thread: Optional[threading.Thread] = None
        if registrar_atexit:
            atexit.register(self.detener)

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def estado(self) -> EstadoServidor:
        with self._lock:
            return self._estado

    @property
    def ultimo_error(self) -> str:
        with self._lock:
            return self._ultimo_error

    @property
    def gestionado_por_nosotros(self) -> bool:
        with self._lock:
            return self._managed_by_us

    def _agregar_log(self, linea: str) -> None:
        limpia = str(linea).rstrip("\r\n")
        if limpia:
            with self._lock:
                self._logs.append(limpia)

    def obtener_logs(self) -> List[str]:
        with self._lock:
            return list(self._logs)

    def _leer_salida_proceso(self, proc: Any) -> None:
        pipe = getattr(proc, "stdout", None)
        if pipe is None:
            return
        try:
            for linea in iter(pipe.readline, ""):
                if not linea:
                    break
                self._agregar_log(linea)
        except (OSError, ValueError) as err:
            logger.debug("Lector de salida cerrado: %s", err)

    def _marcar_error(self, msg: str) -> Tuple[bool, str]:
        self._estado = EstadoServidor.ERROR
        self._ultimo_error = msg
        return False, msg

    def iniciar_asincrono(self) -> Tuple[bool, str]:
        """Inicia Uvicorn sin consola y con captura de salida, o detecta instancia externa."""
        with self._lock:
            if self._managed_by_us and self._proc is not None and self._proc.poll() is None:
                return True, f"Servidor ya iniciado en {self.url}."
            if self._port_checker(self.host, self.port):
                self._managed_by_us, self._proc, self._ultimo_error = False, None, ""
                self._estado = EstadoServidor.EXTERNO
                self._agregar_log(f"[Control] Servidor externo detectado escuchando en {self.url}.")
                return True, f"Servidor externo ya activo en {self.url}."

            main_py = self.repo_root / "main.py"
            if not main_py.is_file():
                return self._marcar_error(f"No se encontró main.py en '{self.repo_root}'.")
            py_venv = resolver_python_venv(self.repo_root, preferir_gui=False)
            py_exec = py_venv or (
                resolver_python_sistema(preferir_gui=False) if self._permitir_python_sistema else None
            )
            if py_exec is None:
                return self._marcar_error(
                    "No se encontró Python en .venv\\Scripts\\python.exe ni en el sistema.\n\n"
                    "Ejecuta en la carpeta del proyecto:\n  python -m venv .venv\n  .\\.venv\\Scripts\\pip install -r requirements.txt"
                )
            origen_py = "entorno virtual" if py_venv is not None else "Python del sistema"

            flags = construir_flags_creacion_windows() if self._is_windows else 0
            env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
            cmd = [str(py_exec), str(main_py), "--ui", "--host", self.host, "--port", str(self.port)]
            try:
                proc = self._popen(
                    cmd, cwd=str(self.repo_root), stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    encoding="utf-8", errors="replace", bufsize=1, env=env, creationflags=flags,
                )
            except OSError as err:
                return self._marcar_error(f"No se pudo lanzar el servidor Web Studio: {err}")

            self._proc, self._managed_by_us, self._ultimo_error = proc, True, ""
            self._estado = EstadoServidor.INICIANDO
            self._agregar_log(
                f"[Control] Iniciando Web Studio ({origen_py}, PID {getattr(proc, 'pid', '?')}) en {self.url}..."
            )
            self._reader_thread = threading.Thread(target=self._leer_salida_proceso, args=(proc,), daemon=True)
            self._reader_thread.start()
            return True, f"Iniciando Web Studio en {self.url}..."

    def sincronizar_estado(self) -> EstadoServidor:
        """Actualiza y retorna el estado actual sin bloquear el hilo de interfaz gráfica."""
        with self._lock:
            if self._managed_by_us and self._proc is not None:
                rc = self._proc.poll()
                if rc is not None:
                    self._managed_by_us, self._proc = False, None
                    if rc == 0:
                        self._estado = EstadoServidor.DETENIDO
                    else:
                        self._ultimo_error = f"El servidor finalizó inesperadamente (código {rc}). Revisa logs/novelaviva_studio.log."
                        self._estado = EstadoServidor.ERROR
                        self._agregar_log(f"[Control] {self._ultimo_error}")
                    return self._estado
                self._estado = EstadoServidor.ACTIVO if self._port_checker(self.host, self.port) else EstadoServidor.INICIANDO
                return self._estado
            if self._estado == EstadoServidor.EXTERNO and not self._port_checker(self.host, self.port):
                self._estado = EstadoServidor.DETENIDO
            return self._estado

    def esperar_listo(self, timeout_seg: float = 20.0, intervalo_seg: float = 0.2) -> bool:
        """Espera activamente hasta que el servidor esté ACTIVO/EXTERNO o aborte por ERROR."""
        limite = time.monotonic() + max(0.5, float(timeout_seg))
        while time.monotonic() < limite:
            st = self.sincronizar_estado()
            if st in (EstadoServidor.ACTIVO, EstadoServidor.EXTERNO):
                return True
            if st in (EstadoServidor.ERROR, EstadoServidor.DETENIDO):
                return False
            time.sleep(intervalo_seg)
        return self.sincronizar_estado() in (EstadoServidor.ACTIVO, EstadoServidor.EXTERNO)

    def detener(self, timeout_seg: float = 4.0) -> bool:
        """Detiene limpiamente el proceso administrado y su árbol hijo sin tocar procesos externos."""
        with self._lock:
            if not self._managed_by_us or self._proc is None:
                if self._estado == EstadoServidor.ACTIVO:
                    self._estado = EstadoServidor.DETENIDO
                return False
            proc, pid = self._proc, getattr(self._proc, "pid", None)

        self._agregar_log(f"[Control] Deteniendo servidor Web Studio (PID {pid or '?'})...")
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=timeout_seg)
                except subprocess.TimeoutExpired:
                    if self._is_windows and pid is not None:
                        self._run(
                            ["taskkill", "/F", "/T", "/PID", str(pid)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0)), check=False,
                        )
                    else:
                        proc.kill()
                    try:
                        proc.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        logger.warning("Tiempo agotado esperando salida final de PID %s.", pid)
        except OSError as err:
            logger.warning("Error deteniendo proceso PID %s: %s", pid, err)
        finally:
            pipe = getattr(proc, "stdout", None)
            if pipe is not None:
                try:
                    pipe.close()
                except OSError as err:
                    logger.debug("Aviso cerrando stdout de PID %s: %s", pid, err)
            with self._lock:
                self._proc, self._managed_by_us, self._estado = None, False, EstadoServidor.DETENIDO
        return True

    def reiniciar(self, pausa_puerto_seg: float = 1.5) -> Tuple[bool, str]:
        """Reinicia únicamente el servidor administrado por este panel."""
        with self._lock:
            if self._estado == EstadoServidor.EXTERNO and not self._managed_by_us:
                return False, "El servidor en el puerto 8000 es externo y no puede reiniciarse desde aquí."
        self.detener()
        limite = time.monotonic() + max(0.2, float(pausa_puerto_seg))
        while time.monotonic() < limite and self._port_checker(self.host, self.port):
            time.sleep(0.1)
        return self.iniciar_asincrono()