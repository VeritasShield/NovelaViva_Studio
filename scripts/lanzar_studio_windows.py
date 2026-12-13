"""
scripts/lanzar_studio_windows.py - Lanzador silencioso de 1 clic para NovelaViva Studio en Windows.
Evita ventanas de consola y procesos duplicados comprobando si el puerto 8000 ya está escuchando.
"""

import argparse
import ctypes
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from typing import Optional
import webbrowser

HOST_DEFECTO: str = "127.0.0.1"
PUERTO_DEFECTO: int = 8000


def obtener_raiz_repo() -> Path:
    """Retorna la raíz del repositorio relativa a este script."""
    return Path(__file__).resolve().parent.parent


def puerto_activo(host: str = HOST_DEFECTO, port: int = PUERTO_DEFECTO, timeout: float = 0.4) -> bool:
    """Comprueba mediante socket TCP si Web Studio ya está escuchando sin lanzar servidor extra."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def resolver_python_silencioso(repo_root: Path) -> Optional[Path]:
    """Resuelve el ejecutable Python prioritario (.venv pythonw -> system pythonw -> python)."""
    candidatos = [
        repo_root / ".venv" / "Scripts" / "pythonw.exe",
        repo_root / "venv" / "Scripts" / "pythonw.exe",
        repo_root / ".venv" / "Scripts" / "python.exe",
        repo_root / "venv" / "Scripts" / "python.exe",
        Path(sys.executable).with_name("pythonw.exe"),
    ]
    for cand in candidatos:
        if cand.is_file():
            return cand
    which_pyw = shutil.which("pythonw")
    if which_pyw:
        return Path(which_pyw)
    if sys.executable and Path(sys.executable).is_file():
        return Path(sys.executable)
    which_py = shutil.which("python")
    return Path(which_py) if which_py else None


def esperar_servidor(
    host: str,
    port: int,
    proc: subprocess.Popen[bytes],
    timeout_seg: float = 20.0,
    intervalo_seg: float = 0.25,
) -> bool:
    """Espera activamente hasta que el servidor acepte conexiones TCP o termine prematuramente."""
    limite = time.monotonic() + max(1.0, float(timeout_seg))
    while time.monotonic() < limite:
        if puerto_activo(host, port, timeout=0.3):
            return True
        if proc.poll() is not None:
            return False
        time.sleep(intervalo_seg)
    return puerto_activo(host, port, timeout=0.3)


def mostrar_error_usuario(mensaje: str) -> None:
    """Muestra un aviso gráfico nativo en Windows o fallback limpio por stderr."""
    sys.stderr.write(f"[NovelaViva Studio] {mensaje}\n")
    if os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(0, mensaje, "NovelaViva Studio - Error de inicio", 0x10)
        except OSError as err:
            sys.stderr.write(f"[NovelaViva Studio] No se pudo mostrar cuadro de diálogo: {err}\n")


def lanzar_studio(
    host: str = HOST_DEFECTO,
    port: int = PUERTO_DEFECTO,
    *,
    abrir_navegador: bool = True,
    timeout_seg: float = 20.0,
) -> int:
    """Inicia NovelaViva Studio silenciosamente si hace falta y abre una sola pestaña del navegador."""
    url = f"http://{host}:{int(port)}"
    if puerto_activo(host, port):
        if abrir_navegador:
            webbrowser.open(url, new=2)
        return 0

    repo_root = obtener_raiz_repo()
    main_py = repo_root / "main.py"
    if not main_py.is_file():
        mostrar_error_usuario(f"No se encontró main.py en '{repo_root}'.")
        return 1

    py_exec = resolver_python_silencioso(repo_root)
    if py_exec is None:
        mostrar_error_usuario("No se encontró ningún intérprete Python (.venv ni sistema).")
        return 1

    flags = 0
    if os.name == "nt":
        flags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )

    env = {**os.environ, "PYTHONUTF8": "1"}
    try:
        proc = subprocess.Popen(
            [str(py_exec), str(main_py), "--ui", "--host", host, "--port", str(int(port))],
            cwd=str(repo_root),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            creationflags=flags,
            close_fds=True,
        )
    except OSError as err:
        mostrar_error_usuario(f"No se pudo iniciar Web Studio: {err}")
        return 1

    if not esperar_servidor(host, port, proc, timeout_seg=timeout_seg):
        mostrar_error_usuario(
            f"Web Studio no respondió en {url} dentro de {int(timeout_seg)}s. Revisa logs/novelaviva_studio.log."
        )
        return 1

    if abrir_navegador:
        webbrowser.open(url, new=2)
    return 0


def main() -> int:
    """Punto de entrada CLI del lanzador silencioso Windows."""
    parser = argparse.ArgumentParser(description="Lanzador silencioso de NovelaViva Studio Web UI.")
    parser.add_argument("--host", default=HOST_DEFECTO, help="Host de escucha (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=PUERTO_DEFECTO, help="Puerto de escucha (default: 8000)")
    parser.add_argument("--no-browser", action="store_true", help="No abrir pestaña del navegador")
    parser.add_argument("--check-only", action="store_true", help="Solo comprobar si el puerto ya está activo")
    args = parser.parse_args()

    if args.check_only:
        activo = puerto_activo(args.host, args.port)
        print(f"PUERTO_ACTIVO:{args.host}:{args.port}={activo}")
        return 0

    return lanzar_studio(
        host=args.host,
        port=args.port,
        abrir_navegador=not args.no_browser,
    )


if __name__ == "__main__":
    raise SystemExit(main())
