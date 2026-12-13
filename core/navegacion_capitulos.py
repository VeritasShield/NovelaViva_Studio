"""
core/navegacion_capitulos.py - Ordenamiento natural y cálculo de vecinos de capítulo (<= 350 LOC).
"""

from pathlib import Path
import re
from typing import Optional, Tuple

from core.compilacion_resultado import actualizar_navegacion_vecinos_atomico

__all__ = ["obtener_vecinos_capitulo", "actualizar_navegacion_vecinos_atomico"]


def obtener_vecinos_capitulo(
    biblioteca_path: Path, slug: str, nombre_capitulo: str
) -> Tuple[Optional[str], Optional[str]]:
    """Determina los nombres de los capítulos anterior y siguiente ordenados numéricamente."""
    novel_dir = biblioteca_path / slug
    crudos = (
        {p.stem for p in (novel_dir / "capitulos_crudos").glob("*.txt") if p.is_file()}
        if (novel_dir / "capitulos_crudos").exists()
        else set()
    )
    htmls = (
        {p.stem for p in (novel_dir / "capitulos_html").glob("*.html") if p.is_file()}
        if (novel_dir / "capitulos_html").exists()
        else set()
    )
    todos = crudos | htmls | {nombre_capitulo}

    def _clave_orden(nombre: str) -> Tuple[int, str]:
        m = re.search(r'(\d+)$', nombre)
        return (int(m.group(1)) if m else 999999, nombre)

    ordenados = sorted(todos, key=_clave_orden)
    try:
        idx = ordenados.index(nombre_capitulo)
        ant = ordenados[idx - 1] if idx > 0 else None
        sig = ordenados[idx + 1] if idx < len(ordenados) - 1 else None
        return ant, sig
    except ValueError:
        return None, None
