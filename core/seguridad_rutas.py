"""
core/seguridad_rutas.py - Validación centralizada de rutas, slugs, nombres de archivo y hashes.
Previene ataques de Path Traversal, creación espuria de directorios y lecturas fuera de biblioteca.
"""

from pathlib import Path
import re
import time
from typing import Dict, FrozenSet, Optional
import unicodedata

EXTENSIONES_IMAGEN_PERMITIDAS: FrozenSet[str] = frozenset({".webp", ".png", ".jpg", ".jpeg"})

MEDIA_TYPES_IMAGEN: Dict[str, str] = {
    ".webp": "image/webp",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

_PATRON_SLUG = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,80}$")
_PATRON_CAPITULO = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_\-]{0,100}$")
_PATRON_HASH_CACHE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{1,80}$")
_CARACTERES_PELIGROSOS = frozenset({"/", "\\", "\x00", ":"})


class RutaInseguraError(ValueError):
    """Lanzada cuando un identificador o ruta intenta escapar del directorio permitido."""


def sanitizar_slug(slug: str) -> str:
    """Valida que un slug de novela sea un identificador seguro sin traversal."""
    if not isinstance(slug, str):
        raise RutaInseguraError("El slug de novela debe ser una cadena válida.")
    limpio = slug.strip()
    if not limpio or ".." in limpio or any(c in limpio for c in _CARACTERES_PELIGROSOS):
        raise RutaInseguraError(f"Slug de novela inseguro o inválido: '{slug}'")
    if not _PATRON_SLUG.match(limpio):
        raise RutaInseguraError(f"Formato de slug de novela inválido: '{slug}'")
    return limpio


def generar_slug_novela(titulo: str) -> str:
    """Genera un slug ASCII seguro transliterando diacríticos (ñ->n, ó->o) dentro de _PATRON_SLUG."""
    normalizado = unicodedata.normalize("NFKD", (titulo or "").strip().lower())
    solo_ascii = normalizado.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[\s-]+", "_", solo_ascii)
    slug = re.sub(r"[^a-z0-9_]", "", slug)
    slug = re.sub(r"_+", "_", slug).strip("_")
    if len(slug) > 80:
        slug = slug[:80].rstrip("_")
    if not slug or not _PATRON_SLUG.match(slug):
        return f"novela_{int(time.time())}"
    return slug


def sanitizar_identificador_entidad(entity_id: str) -> str:
    """Valida y normaliza a minúsculas un identificador de entidad (personaje, sitio, caja, efecto)."""
    if not isinstance(entity_id, str):
        raise RutaInseguraError("El identificador de entidad debe ser una cadena.")
    limpio = entity_id.strip().lower()
    if not limpio or ".." in limpio or any(c in limpio for c in _CARACTERES_PELIGROSOS):
        raise RutaInseguraError(f"Identificador de entidad inseguro: '{entity_id}'")
    if not _PATRON_SLUG.match(limpio):
        raise RutaInseguraError(f"Identificador de entidad inválido: '{entity_id}'")
    return limpio


def sanitizar_nombre_capitulo(nombre: str) -> str:
    """Valida que el nombre de capítulo sea un identificador de archivo seguro sin separadores."""
    if not isinstance(nombre, str):
        raise RutaInseguraError("El nombre de capítulo debe ser una cadena.")
    limpio = nombre.strip()
    for sufijo in (".txt", ".html", ".pdf"):
        if limpio.lower().endswith(sufijo) and len(limpio) > len(sufijo):
            limpio = limpio[: -len(sufijo)]
            break
    if not limpio or ".." in limpio or any(c in limpio for c in _CARACTERES_PELIGROSOS):
        raise RutaInseguraError(f"Nombre de capítulo inseguro: '{nombre}'")
    if not _PATRON_CAPITULO.match(limpio):
        raise RutaInseguraError(f"Formato de nombre de capítulo inválido: '{nombre}'")
    return limpio


def sanitizar_nombre_archivo(
    nombre: str,
    extensiones_permitidas: Optional[FrozenSet[str]] = None
) -> str:
    """Valida un nombre de archivo simple (basename) y comprueba su extensión contra la lista blanca."""
    if not isinstance(nombre, str):
        raise RutaInseguraError("El nombre de archivo debe ser una cadena.")
    limpio = nombre.strip()
    if (
        not limpio
        or limpio in {".", ".."}
        or ".." in limpio
        or any(c in limpio for c in _CARACTERES_PELIGROSOS)
        or Path(limpio).name != limpio
    ):
        raise RutaInseguraError(f"Nombre de archivo inseguro: '{nombre}'")

    ext = Path(limpio).suffix.lower()
    if extensiones_permitidas is not None and ext not in extensiones_permitidas:
        raise RutaInseguraError(f"Extensión de archivo no permitida en '{nombre}'.")
    return limpio


def validar_hash_hex(hash_key: str) -> str:
    """Valida que una clave de caché sea un identificador alfanumérico/hexadecimal seguro."""
    if not isinstance(hash_key, str):
        raise RutaInseguraError("La clave de hash debe ser una cadena.")
    limpio = hash_key.strip()
    if not limpio or ".." in limpio or any(c in limpio for c in _CARACTERES_PELIGROSOS):
        raise RutaInseguraError(f"Clave de caché insegura: '{hash_key}'")
    if not _PATRON_HASH_CACHE.match(limpio):
        raise RutaInseguraError(f"Formato de clave de caché inválido: '{hash_key}'")
    return limpio


def _normalizar_prefijo_win(ruta: Path) -> Path:
    """Normaliza el prefijo extendido de Windows '\\\\?\\' en rutas locales para is_relative_to()."""
    texto = str(ruta)
    if texto.startswith("\\\\?\\") and not texto.upper().startswith("\\\\?\\UNC\\"):
        return Path(texto[4:])
    return ruta


def resolver_ruta_segura(base_dir: Path, *partes: str) -> Path:
    """Resuelve canónicamente una ruta descendiente verificando que permanezca dentro de base_dir."""
    if not partes:
        raise RutaInseguraError("Se requiere al menos un segmento de ruta.")
    base_res = _normalizar_prefijo_win(Path(base_dir).resolve())
    for p in partes:
        if not isinstance(p, str) or not p.strip() or p.strip() in {".", ".."}:
            raise RutaInseguraError(f"Segmento de ruta inválido: '{p}'")
        if ".." in p or any(c in p for c in _CARACTERES_PELIGROSOS):
            raise RutaInseguraError(f"Intento de traversal detectado en segmento: '{p}'")

    objetivo = _normalizar_prefijo_win(base_res.joinpath(*partes).resolve())
    if not objetivo.is_relative_to(base_res) or objetivo == base_res:
        raise RutaInseguraError(f"Ruta fuera del directorio base permitido: '{objetivo}'")
    return objetivo


def resolver_directorio_novela(
    biblioteca_path: Path,
    slug: str,
    debe_existir: bool = True,
    crear: bool = False
) -> Path:
    """Valida el slug y resuelve de forma segura el directorio de la novela dentro de biblioteca_path."""
    clean_slug = sanitizar_slug(slug)
    novel_dir = resolver_ruta_segura(biblioteca_path, clean_slug)
    if debe_existir and not novel_dir.exists():
        raise FileNotFoundError(f"La novela '{clean_slug}' no existe.")
    if crear:
        novel_dir.mkdir(parents=True, exist_ok=True)
    return novel_dir
