"""
core/parser_pensamiento_proteccion.py - Protección atómica de interiores en marcadores semánticos (<= 120 LOC).
Preserva los encabezados `⟦P:autor|`, `⟦FX:estilo|` y el cierre `⟧`, bloqueando su contenido interno
(incluidos `⟦FX:...⟧` anidados dentro de `⟦P:...⟧`) durante regex de segmentación y pre-sanitización.
"""

from typing import List, Sequence, Tuple

_LOCK_PREFIJO = "\ue000NVLOCK_"
_LOCK_SUFIJO = "\ue001"


def _encontrar_cierre_balanceado(texto: str, pos_apertura: int) -> int:
    """Devuelve el índice de cierre `⟧` balanceado para `⟦` en `pos_apertura`, o -1 si no existe."""
    profundidad = 0
    idx = pos_apertura
    n = len(texto)
    while idx < n:
        ch = texto[idx]
        if ch == "⟦":
            profundidad += 1
        elif ch == "⟧":
            profundidad -= 1
            if profundidad == 0:
                return idx
        idx += 1
    return -1


def proteger_interior_marcadores(
    texto: str,
    prefijos: Sequence[str] = ("P:", "FX:", "H:"),
) -> Tuple[str, List[str]]:
    """Bloquea el interior de marcadores balanceados `⟦PREF:cabecera|interior⟧` preservando su envoltorio."""
    if not texto or "⟦" not in texto or "|" not in texto:
        return texto, []

    locks: List[str] = []
    salida: List[str] = []
    idx = 0
    n = len(texto)

    while idx < n:
        pos_ini = texto.find("⟦", idx)
        if pos_ini == -1:
            salida.append(texto[idx:])
            break

        salida.append(texto[idx:pos_ini])
        sub_pref = texto[pos_ini + 1 : pos_ini + 8]
        if not any(sub_pref.startswith(p) for p in prefijos):
            salida.append("⟦")
            idx = pos_ini + 1
            continue

        pos_fin = _encontrar_cierre_balanceado(texto, pos_ini)
        if pos_fin == -1:
            salida.append("⟦")
            idx = pos_ini + 1
            continue

        pos_pipe = texto.find("|", pos_ini + 1, pos_fin)
        if pos_pipe == -1:
            salida.append(texto[pos_ini : pos_fin + 1])
            idx = pos_fin + 1
            continue

        cabecera = texto[pos_ini : pos_pipe + 1]
        interior = texto[pos_pipe + 1 : pos_fin]
        lock_id = len(locks)
        locks.append(interior)
        salida.append(f"{cabecera}{_LOCK_PREFIJO}{lock_id}{_LOCK_SUFIJO}⟧")
        idx = pos_fin + 1

    return "".join(salida), locks


def restaurar_marcadores_semanticos(texto: str, locks: Sequence[str]) -> str:
    """Restaura en orden inverso los interiores previamente bloqueados por `proteger_interior_marcadores`."""
    if not texto or not locks:
        return texto
    out = texto
    for idx in range(len(locks) - 1, -1, -1):
        out = out.replace(f"{_LOCK_PREFIJO}{idx}{_LOCK_SUFIJO}", locks[idx])
    return out
