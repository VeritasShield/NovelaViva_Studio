"""
core/novela_ciclo_vida.py - SSOT de edición de metadatos, reinicio Zero-State {} y locks por novela (<= 300 LOC).
"""

from contextlib import contextmanager
import logging
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import threading
import time
from typing import Any, Dict, Iterator, List, Tuple

from core.cache_traduccion_meta import evictar_cache_lru_novela
from core.fx_repositorio_novela import (
    ARCHIVO_FX_NOVELA, ARCHIVO_FX_PROPUESTAS_NOVELA,
    guardar_fx_novela, guardar_propuestas_fx_novela,
)
from core.novela_ciclo_vida_fs import (
    EXTENSIONES_PORTADA,
    NovelaBloqueadaError,
    asegurar_descendiente_seguro,
    contar_artefactos_novela,
    eliminar_archivo_seguro,
    listar_temporales_raiz,
    vaciar_directorio_seguro,
    validar_arbol_sin_symlinks,
)
from core.sanitizador_html_css import validar_tema_caja_especial, validar_tema_novela
from core.seguridad_rutas import (
    RutaInseguraError,
    _normalizar_prefijo_win,
    resolver_directorio_novela,
    sanitizar_slug,
)

logger = logging.getLogger("NovelaViva.NovelaCicloVida")

MAX_GENERO_NOVELA_LENGTH: int = 200
MAX_SINOPSIS_NOVELA_LENGTH: int = 600
MODOS_REINICIO_VALIDOS: Tuple[str, ...] = ("editorial", "total")

_RE_HTML_TAGS = re.compile(r"<[^>]*>")
_RE_CTRL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+")

_STATE_LOCK = threading.Lock()
_NOVEL_LOCKS: Dict[str, threading.RLock] = {}
_OPERACIONES_ACTIVAS: Dict[str, int] = {}

__all__ = [
    "EXTENSIONES_PORTADA",
    "MAX_GENERO_NOVELA_LENGTH",
    "MAX_SINOPSIS_NOVELA_LENGTH",
    "NovelaBloqueadaError",
    "OperacionNovelaActivaError",
    "ConfirmacionSlugInvalidaError",
    "normalizar_genero_novela",
    "sanitizar_sinopsis_novela",
    "obtener_lock_novela",
    "registrar_operacion_activa",
    "tiene_operacion_activa",
    "verificar_sin_operacion_activa",
    "contar_artefactos_novela",
    "actualizar_metadata_novela",
    "reiniciar_novela_zero_state",
    "eliminar_novela_segura",
    "eliminar_portada_novela",
]


class OperacionNovelaActivaError(RuntimeError):
    """Lanzada cuando un reinicio, borrado o cambio de portada choca con una operación activa."""


class ConfirmacionSlugInvalidaError(ValueError):
    """Lanzada cuando `confirmacion_slug` no coincide exactamente con el slug objetivo."""


def normalizar_genero_novela(valor: Any, defecto: str = "Fantasía") -> str:
    """Normaliza géneros literarios separados por coma preservando orden y sin duplicados."""
    if valor is None:
        return defecto
    bruto = ",".join(str(x) for x in valor if x is not None) if isinstance(valor, (list, tuple)) else str(valor)
    tokens: List[str] = []
    vistos: set[str] = set()
    for parte in bruto.split(","):
        limpio = " ".join(parte.split())
        if limpio and limpio.lower() not in vistos:
            vistos.add(limpio.lower())
            tokens.append(limpio)
    return ", ".join(tokens) if tokens else defecto


def sanitizar_sinopsis_novela(valor: Any, estricto: bool = False) -> str:
    """Convierte la sinopsis a texto plano seguro eliminando tags HTML y caracteres de control."""
    if valor is None:
        return ""
    limpio = re.sub(r"\s+", " ", _RE_CTRL_CHARS.sub(" ", _RE_HTML_TAGS.sub(" ", str(valor)))).strip()
    if len(limpio) > MAX_SINOPSIS_NOVELA_LENGTH:
        if estricto:
            raise ValueError(f"La sinopsis admite como máximo {MAX_SINOPSIS_NOVELA_LENGTH} caracteres.")
        return limpio[:MAX_SINOPSIS_NOVELA_LENGTH].rstrip()
    return limpio


def obtener_lock_novela(slug: str) -> threading.RLock:
    """Retorna el RLock dedicado para serializar mutaciones sobre un `slug` concreto."""
    clave = sanitizar_slug(slug)
    with _STATE_LOCK:
        lock = _NOVEL_LOCKS.get(clave)
        if lock is None:
            lock = threading.RLock()
            _NOVEL_LOCKS[clave] = lock
        return lock


@contextmanager
def registrar_operacion_activa(slug: str) -> Iterator[None]:
    """Registra una operación de escritura en curso (compilación, Web Bridge, imagen o scraper)."""
    clave = sanitizar_slug(slug)
    with _STATE_LOCK:
        _OPERACIONES_ACTIVAS[clave] = _OPERACIONES_ACTIVAS.get(clave, 0) + 1
    try:
        yield
    finally:
        with _STATE_LOCK:
            restante = _OPERACIONES_ACTIVAS.get(clave, 1) - 1
            if restante <= 0:
                _OPERACIONES_ACTIVAS.pop(clave, None)
            else:
                _OPERACIONES_ACTIVAS[clave] = restante


def tiene_operacion_activa(slug: str) -> bool:
    clave = sanitizar_slug(slug)
    with _STATE_LOCK:
        return _OPERACIONES_ACTIVAS.get(clave, 0) > 0


def verificar_sin_operacion_activa(slug: str) -> None:
    clave = sanitizar_slug(slug)
    if tiene_operacion_activa(clave):
        raise OperacionNovelaActivaError(
            f"La novela '{clave}' tiene una operación en curso (compilación, puente web, imagen o scraper). Espera a que termine."
        )


def actualizar_metadata_novela(engine: Any, slug: str, cambios: Dict[str, Any]) -> Dict[str, Any]:
    """Actualiza atómicamente metadatos editables preservando claves no tocadas y `id == slug`."""
    clean_slug = sanitizar_slug(slug)
    resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
    if "slug" in cambios or "id" in cambios:
        raise ValueError("El identificador 'slug' de la novela es inmutable.")

    limpios: Dict[str, Any] = {}
    if cambios.get("titulo") is not None:
        titulo = str(cambios["titulo"]).strip()
        if not titulo:
            raise ValueError("El título de la novela no puede estar vacío.")
        limpios["titulo"] = titulo
    if cambios.get("autor") is not None:
        limpios["autor"] = str(cambios["autor"]).strip() or "Autor Desconocido"
    if cambios.get("genero") is not None:
        gen = normalizar_genero_novela(cambios["genero"])
        if len(gen) > MAX_GENERO_NOVELA_LENGTH:
            raise ValueError(f"El campo género admite como máximo {MAX_GENERO_NOVELA_LENGTH} caracteres.")
        limpios["genero"] = gen
    if cambios.get("sinopsis") is not None:
        limpios["sinopsis"] = sanitizar_sinopsis_novela(cambios["sinopsis"], estricto=True)
    if cambios.get("estilo_visual") is not None:
        limpios["estilo_visual"] = validar_tema_novela(cambios["estilo_visual"], estricto=True)
    if cambios.get("tema_cajas") is not None:
        limpios["tema_cajas"] = validar_tema_caja_especial(cambios["tema_cajas"], estricto=True)
    if not limpios:
        raise ValueError("Debe proporcionar al menos un campo de metadatos para actualizar.")

    with obtener_lock_novela(clean_slug):
        def _mutar(raw: Any) -> Tuple[Dict[str, Any], bool, Dict[str, Any]]:
            m = dict(raw) if isinstance(raw, dict) else {}
            m.update(limpios)
            m["id"] = clean_slug
            return m, True, dict(m)

        return engine.repositorio.actualizar_metadata(clean_slug, _mutar)


def reiniciar_novela_zero_state(engine: Any, slug: str, modo: str, confirmacion_slug: str) -> Dict[str, Any]:
    """Reinicia la novela a estado cero (`editorial` preserva crudos `.txt`; `total` los elimina)."""
    clean_slug = sanitizar_slug(slug)
    if modo not in MODOS_REINICIO_VALIDOS:
        raise ValueError(f"Modo de reinicio inválido: '{modo}'.")
    if str(confirmacion_slug or "").strip() != clean_slug:
        raise ConfirmacionSlugInvalidaError(f"La confirmación debe coincidir exactamente con el slug '{clean_slug}'.")
    novel_dir = resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
    if novel_dir.is_symlink():
        raise RutaInseguraError("No se permite reiniciar una novela cuyo directorio es un enlace simbólico.")
    novel_dir_res = _normalizar_prefijo_win(novel_dir.resolve())

    with obtener_lock_novela(clean_slug):
        verificar_sin_operacion_activa(clean_slug)
        _, personajes_pre, sitios_pre = engine.cargar_datos_novela(clean_slug)
        conteos_pre = contar_artefactos_novela(novel_dir, personajes_pre, sitios_pre)

        crudos_dir, html_dir = novel_dir / "capitulos_crudos", novel_dir / "capitulos_html"
        ilus_dir, cache_dir, audit_dir = html_dir / "ilustraciones", novel_dir / ".cache_traduccion", novel_dir / ".auditoria"
        for arbol in ([html_dir, cache_dir, audit_dir] + ([crudos_dir] if modo == "total" else [])):
            validar_arbol_sin_symlinks(novel_dir_res, arbol)
        temporales_raiz = listar_temporales_raiz(novel_dir)
        for cand in temporales_raiz:
            asegurar_descendiente_seguro(novel_dir_res, cand)

        ilus_borradas = vaciar_directorio_seguro(novel_dir_res, ilus_dir)
        html_borrados = vaciar_directorio_seguro(novel_dir_res, html_dir)
        html_dir.mkdir(parents=True, exist_ok=True)
        cache_borrados = vaciar_directorio_seguro(novel_dir_res, cache_dir)
        audit_borrados = vaciar_directorio_seguro(novel_dir_res, audit_dir)
        crudos_borrados = vaciar_directorio_seguro(novel_dir_res, crudos_dir) if modo == "total" else 0
        if modo == "total":
            crudos_dir.mkdir(parents=True, exist_ok=True)

        engine.repositorio.guardar_personajes(clean_slug, {})
        engine.repositorio.guardar_sitios_y_sistemas(clean_slug, {"sitios": {}, "cajas_especiales": {}})
        if (novel_dir / "entidades_propuestas.json").exists():
            engine.repositorio.guardar_propuestas_entidades(clean_slug, [])
        if (novel_dir / ARCHIVO_FX_NOVELA).exists():
            guardar_fx_novela(novel_dir, [])
        if (novel_dir / ARCHIVO_FX_PROPUESTAS_NOVELA).exists():
            guardar_propuestas_fx_novela(novel_dir, [])
        for cand in temporales_raiz:
            eliminar_archivo_seguro(novel_dir_res, cand)

        lru_evictados = evictar_cache_lru_novela(getattr(engine, "gestor_ia", None), clean_slug)
        preservados = ["metadata.json"] + (["portada"] if conteos_pre["tiene_portada_personalizada"] else []) + (["capitulos_crudos"] if modo == "editorial" else [])
        return {
            "status": "success",
            "slug": clean_slug,
            "modo": modo,
            "preservados": preservados,
            "eliminados": {
                "capitulos_crudos": crudos_borrados,
                "archivos_html_y_exports": html_borrados,
                "ilustraciones_archivos": ilus_borradas,
                "cache_archivos": cache_borrados,
                "auditoria_archivos": audit_borrados,
                "personajes_reiniciados": conteos_pre["personajes"],
                "sitios_reiniciados": conteos_pre["sitios"],
                "propuestas_limpiadas": conteos_pre["propuestas_entidades"],
                "rechazados_eliminados": conteos_pre["rechazados_entidades"],
                "fx_novela_reiniciados": conteos_pre["fx_novela"],
                "propuestas_fx_limpiadas": conteos_pre["propuestas_fx_novela"],
                "rechazados_fx_eliminados": conteos_pre["rechazados_fx_novela"],
                "cache_memoria_evictados": lru_evictados,
            },
            "mensaje": f"Reinicio '{modo}' completado para '{clean_slug}' en estado cero.",
        }


def eliminar_novela_segura(engine: Any, slug: str) -> Dict[str, Any]:
    """Elimina una novela serializando por `slug`, bloqueando symlinks, operaciones activas y locks."""
    clean_slug = sanitizar_slug(slug)
    novel_dir = resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
    if novel_dir.is_symlink():
        raise RutaInseguraError("No se permite eliminar un enlace simbólico como novela.")
    novel_dir_res = _normalizar_prefijo_win(novel_dir.resolve())

    with obtener_lock_novela(clean_slug):
        verificar_sin_operacion_activa(clean_slug)
        validar_arbol_sin_symlinks(novel_dir_res, novel_dir)
        rm_key = "onexc" if sys.version_info >= (3, 12) else "onerror"
        ultimo_err: Exception | None = None
        for intento in range(4):
            try:
                def _on_rm_exc(func: Any, path: str, _exc: Any) -> None:
                    os.chmod(path, stat.S_IWRITE)
                    func(path)
                shutil.rmtree(novel_dir, **{rm_key: _on_rm_exc})
                ultimo_err = None
                break
            except (PermissionError, OSError) as err:
                ultimo_err = err
                logger.debug("Reintentando borrado de '%s' (intento %d): %s", novel_dir, intento + 1, err)
                time.sleep(0.08 * (intento + 1))
        if novel_dir.exists():
            raise NovelaBloqueadaError(f"No se pudo eliminar la novela '{clean_slug}': {ultimo_err}")
        lru_evictados = evictar_cache_lru_novela(getattr(engine, "gestor_ia", None), clean_slug)
        return {"eliminado": True, "slug": clean_slug, "cache_memoria_evictados": lru_evictados, "mensaje": f"Novela '{clean_slug}' eliminada correctamente."}


def eliminar_portada_novela(engine: Any, slug: str) -> Dict[str, Any]:
    """Elimina portadas personalizadas (`portada.*`) para restaurar el fallback SVG dinámico."""
    clean_slug = sanitizar_slug(slug)
    novel_dir = resolver_directorio_novela(engine.biblioteca_path, clean_slug, debe_existir=True)
    novel_dir_res = _normalizar_prefijo_win(novel_dir.resolve())
    with obtener_lock_novela(clean_slug):
        verificar_sin_operacion_activa(clean_slug)
        borradas = [cand.name for ext in EXTENSIONES_PORTADA if eliminar_archivo_seguro(novel_dir_res, cand := novel_dir / f"portada.{ext}")]
        return {"status": "success", "slug": clean_slug, "eliminada": bool(borradas), "archivos_eliminados": borradas, "portada_url": f"/api/novelas/{clean_slug}/portada"}
