"""
Módulo de E/S atómica y gestión de concurrencia con FileLock y os.replace.
Previene lecturas fragmentadas, corrupción parcial y condiciones de carrera entre hilos y procesos.
"""

import json
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any, Callable, Dict, Optional, TypeVar
import uuid
from filelock import FileLock, Timeout

logger = logging.getLogger("NovelaViva.RepositorioIO")
T = TypeVar("T")


class RepositorioError(Exception):
    """Excepción base para errores de persistencia en el repositorio de novela."""
    pass


class ConcurrenciaError(RepositorioError):
    """Excepción cuando se agota el tiempo de espera para obtener un lock de archivo."""
    pass


def _crear_ruta_temporal_unica(target_path: Path) -> Path:
    """Genera un archivo temporal único por proceso, hilo y UUID para evitar colisiones."""
    sufijo = f"{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp"
    return target_path.with_name(f"{target_path.name}.{sufijo}")


def _reemplazar_atomico(temp_path: Path, target_path: Path) -> None:
    """Reemplaza atómicamente temp_path -> target_path con reintentos ante bloqueos transitorios en Windows."""
    for intento in range(10):
        try:
            os.replace(temp_path, target_path)
            return
        except (PermissionError, OSError) as err:
            if intento == 9:
                raise RepositorioError(
                    f"No se pudo reemplazar atómicamente {temp_path} -> {target_path}: {err}"
                ) from err
            time.sleep(0.05)


def escribir_texto_atomico(
    target_path: Path,
    contenido: str,
    lock_path: Optional[Path] = None,
    timeout: float = 10.0,
) -> None:
    """Escribe texto plano de forma atómica con flush + fsync opcionalmente protegido con FileLock."""
    def _write() -> None:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = _crear_ruta_temporal_unica(target_path)
        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                f.write(contenido)
                f.flush()
                os.fsync(f.fileno())
            _reemplazar_atomico(temp_path, target_path)
        finally:
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError as cleanup_err:
                    logger.debug(f"No se pudo limpiar temporal {temp_path}: {cleanup_err}")

    if lock_path is None:
        _write()
        return

    try:
        lock = FileLock(str(lock_path), timeout=timeout)
        with lock:
            _write()
    except Timeout as err:
        raise ConcurrenciaError(f"Timeout al obtener lock sobre {target_path}: {err}") from err


def leer_json_sin_lock(json_path: Path, default: Optional[Any] = None) -> Any:
    """Lee un archivo JSON asumiendo que el lock correspondiente ya fue adquirido por el llamador."""
    if not json_path.exists():
        return {} if default is None else default
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as err:
        logger.error(f"JSON corrupto en {json_path}: {err}")
        raise RepositorioError(f"JSON corrupto en {json_path}: {err}") from err
    except OSError as err:
        logger.error(f"Error de E/S al leer {json_path}: {err}")
        raise RepositorioError(f"Error de lectura en {json_path}: {err}") from err


def leer_json_con_lock(
    json_path: Path,
    lock_path: Path,
    timeout: float = 5.0,
    default: Optional[Any] = None,
) -> Any:
    """Lee un archivo JSON bajo FileLock exclusivo protegiéndolo de lecturas parciales."""
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock = FileLock(str(lock_path), timeout=timeout)
        with lock:
            return leer_json_sin_lock(json_path, default=default)
    except Timeout as err:
        raise ConcurrenciaError(f"Timeout al leer {json_path}: {err}") from err


def escribir_y_reemplazar(json_path: Path, datos: Any) -> None:
    """Serializa datos como JSON con escritura temporal única, flush, fsync y os.replace."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = _crear_ruta_temporal_unica(json_path)
    try:
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        _reemplazar_atomico(temp_path, json_path)
    except RepositorioError:
        raise
    except Exception as err:
        raise RepositorioError(f"Error al escribir atómicamente {json_path}: {err}") from err
    finally:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError as cleanup_err:
                logger.debug(f"No se pudo limpiar temporal {temp_path}: {cleanup_err}")


def guardar_json_atomico(
    json_path: Path, lock_path: Optional[Path], datos: Any, timeout: float = 10.0
) -> None:
    """Escritura atómica thread-safe y cross-process usando FileLock."""
    if lock_path is None:
        escribir_y_reemplazar(json_path, datos)
        return
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock = FileLock(str(lock_path), timeout=timeout)
        with lock:
            escribir_y_reemplazar(json_path, datos)
    except Timeout as err:
        raise ConcurrenciaError(f"Timeout al obtener lock sobre {json_path}: {err}") from err


def leer_y_actualizar_json_atomico(
    json_path: Path,
    lock_path: Path,
    mutador_fn: Callable[[Any], tuple[Any, bool, T]],
    default_factory: Callable[[], Any] = dict,
    timeout: float = 10.0,
) -> T:
    """
    Ejecuta lectura, mutación y escritura condicional bajo un único FileLock sin ventana TOCTOU.
    `mutador_fn(datos)` retorna `(nuevos_datos, debe_guardar, resultado)`.
    """
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock = FileLock(str(lock_path), timeout=timeout)
        with lock:
            datos = leer_json_sin_lock(json_path, default=default_factory())
            nuevos_datos, debe_guardar, resultado = mutador_fn(datos)
            if debe_guardar:
                escribir_y_reemplazar(json_path, nuevos_datos)
            return resultado
    except Timeout as err:
        raise ConcurrenciaError(f"Timeout al actualizar {json_path}: {err}") from err
