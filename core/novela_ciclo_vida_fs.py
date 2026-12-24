"""
core/novela_ciclo_vida_fs.py - Utilidades seguras de filesystem y conteo de artefactos por novela (<= 200 LOC).
SRP: Contención contra symlinks/traversal, borrado con reintento ante bloqueo Windows e inventario de solo lectura.
"""

import json
import logging
import os
from pathlib import Path
import stat
import time
from typing import Any, Callable, Dict, List, Tuple

from core.fx_repositorio_novela import (
    ARCHIVO_FX_NOVELA,
    ARCHIVO_FX_PROPUESTAS_NOVELA,
    ARCHIVO_FX_RECHAZADOS_NOVELA,
)
from core.ia_entidades_dedup import ARCHIVO_RECHAZADOS
from core.seguridad_rutas import RutaInseguraError, _normalizar_prefijo_win

logger = logging.getLogger("NovelaViva.NovelaCicloVidaFS")

EXTENSIONES_PORTADA: Tuple[str, ...] = ("webp", "png", "jpg", "jpeg")


class NovelaBloqueadaError(OSError):
    """Lanzada cuando Windows u otro proceso mantiene bloqueado un archivo de la novela."""


def asegurar_descendiente_seguro(novel_dir_res: Path, objetivo: Path) -> Path:
    """Bloquea symlinks y rutas que resuelvan fuera de `novel_dir_res`."""
    if objetivo.is_symlink():
        raise RutaInseguraError(f"Se detectó un enlace simbólico no permitido en '{objetivo.name}'.")
    obj_res = _normalizar_prefijo_win(objetivo.resolve())
    if not obj_res.is_relative_to(novel_dir_res) or obj_res == novel_dir_res:
        raise RutaInseguraError(f"Ruta fuera del directorio de la novela: '{objetivo}'.")
    return obj_res


def validar_arbol_sin_symlinks(novel_dir_res: Path, raiz: Path) -> None:
    """Inspecciona un árbol completo antes de borrar para fallar atómicamente ante symlinks."""
    if not raiz.exists() and not raiz.is_symlink():
        return
    if raiz != novel_dir_res:
        asegurar_descendiente_seguro(novel_dir_res, raiz)
    if not raiz.is_dir():
        return
    for actual, subdirs, archivos in os.walk(raiz, topdown=True, followlinks=False):
        actual_p = Path(actual)
        for nombre in (*subdirs, *archivos):
            asegurar_descendiente_seguro(novel_dir_res, actual_p / nombre)


def _ejecutar_borrado_con_reintento(
    novel_dir_res: Path, objetivo: Path, accion: Callable[[], None], modo_chmod: int,
) -> None:
    asegurar_descendiente_seguro(novel_dir_res, objetivo)
    ultimo_err: Exception | None = None
    for intento in range(3):
        try:
            accion()
            return
        except PermissionError as err:
            ultimo_err = err
            try:
                os.chmod(objetivo, modo_chmod)
            except OSError as chmod_err:
                logger.debug("No se pudo ajustar permiso de '%s': %s", objetivo, chmod_err)
            time.sleep(0.05 * (intento + 1))
        except OSError as err:
            ultimo_err = err
            time.sleep(0.05 * (intento + 1))
    logger.warning("No se pudo eliminar '%s': %s", objetivo, ultimo_err)
    raise NovelaBloqueadaError(f"No se pudo eliminar '{objetivo.name}' porque está bloqueado por otro proceso: {ultimo_err}")


def eliminar_archivo_seguro(novel_dir_res: Path, archivo: Path) -> bool:
    """Elimina un archivo validado con reintento ante bloqueo Windows y sin except silenciosos."""
    if not archivo.exists() and not archivo.is_symlink():
        return False
    _ejecutar_borrado_con_reintento(novel_dir_res, archivo, archivo.unlink, stat.S_IWRITE)
    return True


def vaciar_directorio_seguro(novel_dir_res: Path, directorio: Path) -> int:
    """Elimina todo el contenido descendiente de `directorio` conservando `directorio` vacío."""
    if not directorio.exists():
        return 0
    validar_arbol_sin_symlinks(novel_dir_res, directorio)
    eliminados = 0
    chmod_dir = stat.S_IWRITE | stat.S_IEXEC | stat.S_IREAD
    for actual, subdirs, archivos in os.walk(directorio, topdown=False, followlinks=False):
        actual_p = Path(actual)
        for nombre_f in archivos:
            if eliminar_archivo_seguro(novel_dir_res, actual_p / nombre_f):
                eliminados += 1
        for nombre_d in subdirs:
            carpeta = actual_p / nombre_d
            _ejecutar_borrado_con_reintento(novel_dir_res, carpeta, carpeta.rmdir, chmod_dir)
    return eliminados


def listar_temporales_raiz(novel_dir: Path) -> List[Path]:
    """Lista tombstones de rechazo, backups `.bak` y temporales `.tmp` en la raíz de la novela."""
    return [
        p for p in novel_dir.iterdir()
        if p.name in (ARCHIVO_RECHAZADOS, ARCHIVO_FX_RECHAZADOS_NOVELA)
        or (p.name.startswith("db_") and p.name.endswith(".json.bak"))
        or p.name.endswith(".tmp")
    ]


def _contar_archivos(directorio: Path, patron: str = "*", excluir_subdir: str | None = None) -> int:
    if not directorio.exists() or directorio.is_symlink():
        return 0
    return sum(
        1 for item in directorio.rglob(patron)
        if item.is_file() and not item.is_symlink()
        and not (excluir_subdir and excluir_subdir in item.relative_to(directorio).parts)
    )


def _contar_lista_json(ruta: Path) -> int:
    if not ruta.is_file() or ruta.is_symlink():
        return 0
    try:
        raw = json.loads(ruta.read_text(encoding="utf-8"))
        return len(raw) if isinstance(raw, list) else 0
    except (OSError, ValueError) as exc:
        logger.debug("No se pudo contar '%s': %s", ruta.name, exc)
        return 0


def _contar_reglas_fx_json(ruta: Path) -> int:
    if not ruta.is_file() or ruta.is_symlink():
        return 0
    try:
        raw = json.loads(ruta.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("reglas_combinadas"), list):
            return len(raw["reglas_combinadas"])
        return len(raw) if isinstance(raw, list) else 0
    except (OSError, ValueError) as exc:
        logger.debug("No se pudo contar '%s': %s", ruta.name, exc)
        return 0


def contar_artefactos_novela(novel_dir: Path, personajes: Dict[str, Any], sitios: Dict[str, Any]) -> Dict[str, int]:
    """Inventario ligero de solo lectura para mostrar conteos antes y después del reinicio."""
    html_dir = novel_dir / "capitulos_html"
    return {
        "capitulos_crudos": _contar_archivos(novel_dir / "capitulos_crudos", "*.txt"),
        "capitulos_html": _contar_archivos(html_dir, "*.html"),
        "archivos_html_y_exports": _contar_archivos(html_dir, "*", excluir_subdir="ilustraciones"),
        "ilustraciones_archivos": _contar_archivos(html_dir / "ilustraciones"),
        "cache_archivos": _contar_archivos(novel_dir / ".cache_traduccion"),
        "auditoria_archivos": _contar_archivos(novel_dir / ".auditoria"),
        "personajes": len(personajes) if isinstance(personajes, dict) else 0,
        "sitios": len(sitios.get("sitios", {})) if isinstance(sitios, dict) else 0,
        "cajas_especiales": len(sitios.get("cajas_especiales", {})) if isinstance(sitios, dict) else 0,
        "propuestas_entidades": _contar_lista_json(novel_dir / "entidades_propuestas.json"),
        "rechazados_entidades": _contar_lista_json(novel_dir / ARCHIVO_RECHAZADOS),
        "fx_novela": _contar_reglas_fx_json(novel_dir / ARCHIVO_FX_NOVELA),
        "propuestas_fx_novela": _contar_lista_json(novel_dir / ARCHIVO_FX_PROPUESTAS_NOVELA),
        "rechazados_fx_novela": _contar_lista_json(novel_dir / ARCHIVO_FX_RECHAZADOS_NOVELA),
        "tiene_portada_personalizada": int(any((novel_dir / f"portada.{ext}").is_file() for ext in EXTENSIONES_PORTADA)),
    }
