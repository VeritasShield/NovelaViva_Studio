"""
core/ilustraciones_editorial.py - Marcadores ⟦ILUSTRACION: escena | pie⟧, manifiesto 3NF y conversión segura a .webp (<= 350 LOC).
"""

import io
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.repositorio_io import guardar_json_atomico, leer_json_sin_lock
from core.sanitizador_html_css import escapar_html
from core.seguridad_rutas import (
    RutaInseguraError, resolver_directorio_novela, resolver_ruta_segura,
    sanitizar_nombre_capitulo, sanitizar_slug,
)

logger = logging.getLogger("NovelaViva.IlustracionesEditorial")

MAX_ILUSTRACIONES_CAPITULO: int = 5
MAX_BYTES_ILUSTRACION: int = 15 * 1024 * 1024
MAX_PIXELES_ILUSTRACION: int = 36_000_000
MAX_LADO_WEBP: int = 1600
CALIDAD_WEBP: int = 86

_PATRON_SLOT_ID = re.compile(r'^ilus_(0[1-9]|[1-9]\d)$')
_RE_ILUSTRACION_LINEA = re.compile(r'^⟦ILUSTRACION\s*:\s*([\s\S]*?)⟧$', re.IGNORECASE)
_RE_ILUSTRACION_INLINE = re.compile(r'⟦ILUSTRACION\s*:[^⟧]*⟧', re.IGNORECASE)
_RE_DIV_OPEN = re.compile(r'<div\b[^>]*>', re.IGNORECASE)
_RE_DIV_CLOSE = re.compile(r'</div>', re.IGNORECASE)
_RE_FIGURE_ILUSTRACION_HTML = re.compile(r'^<figure\b[^>]*\bclass="ilustracion-editorial"[^>]*>[^\n]*</figure>$', re.IGNORECASE)
PATRON_SLOT_PENDIENTE = re.compile(r'^⟦NV_ILUS_SLOT:(ilus_(?:0[1-9]|[1-9]\d))⟧$')


def resolver_novel_dir_seguro(biblioteca_path: Optional[Path], slug: Optional[str]) -> Optional[Path]:
    """Resuelve con seguridad la carpeta de novela sin lanzar error si falta slug o ruta."""
    if not biblioteca_path or not slug:
        return None
    try:
        return resolver_directorio_novela(Path(biblioteca_path), sanitizar_slug(slug), debe_existir=False)
    except (RutaInseguraError, OSError, ValueError):
        return None


def renderizar_figure_ilustracion(slot: Dict[str, Any], cap_stem: str) -> str:
    """Genera el marcado HTML5 <figure class='ilustracion-editorial'> para un slot con .webp en disco."""
    slot_id = validar_slot_id(str(slot.get("id") or ""))
    cap_seguro = sanitizar_nombre_capitulo(cap_stem)
    alt_esc = escapar_html(str(slot.get("escena") or ""))
    pie = str(slot.get("pie") or "").strip()
    fig_cap = f"<figcaption>{escapar_html(pie)}</figcaption>" if pie else ""
    return (
        f'<figure class="ilustracion-editorial" data-slot="{slot_id}">'
        f'<img src="ilustraciones/{cap_seguro}/{slot_id}.webp" alt="{alt_esc}" loading="lazy" />'
        f'{fig_cap}</figure>'
    )


def validar_slot_id(slot_id: str) -> str:
    """Valida que el identificador de ranura cumpla el formato estricto ilus_01..ilus_99."""
    if not isinstance(slot_id, str):
        raise RutaInseguraError("El identificador de ilustración debe ser una cadena.")
    limpio = slot_id.strip()
    if not _PATRON_SLOT_ID.match(limpio):
        raise RutaInseguraError(f"Identificador de ranura de ilustración inválido: '{slot_id}'")
    return limpio


def es_linea_ilustracion_editorial(linea: str) -> bool:
    """Retorna True si la línea ya resuelta es un <figure class='ilustracion-editorial'> en una sola línea."""
    if not linea or "\n" in linea or "ilustracion-editorial" not in linea:
        return False
    return bool(_RE_FIGURE_ILUSTRACION_HTML.match(linea.strip()))


def obtener_directorio_ilustraciones_capitulo(novel_dir: Path, cap_stem: str) -> Path:
    """Resuelve con seguridad biblioteca_novelas/{slug}/capitulos_html/ilustraciones/{cap}."""
    cap_limpio = sanitizar_nombre_capitulo(cap_stem)
    raiz_cap_html = resolver_ruta_segura(novel_dir, "capitulos_html")
    raiz_ilus = resolver_ruta_segura(raiz_cap_html, "ilustraciones")
    return resolver_ruta_segura(raiz_ilus, cap_limpio)


def obtener_ruta_manifest(novel_dir: Path, cap_stem: str) -> Path:
    """Retorna la ruta segura a manifest.json para un capítulo."""
    dir_cap = obtener_directorio_ilustraciones_capitulo(novel_dir, cap_stem)
    return resolver_ruta_segura(dir_cap, "manifest.json")


def obtener_ruta_webp(novel_dir: Path, cap_stem: str, slot_id: str) -> Path:
    """Retorna la ruta segura al archivo .webp local de una ranura."""
    slot_limpio = validar_slot_id(slot_id)
    dir_cap = obtener_directorio_ilustraciones_capitulo(novel_dir, cap_stem)
    return resolver_ruta_segura(dir_cap, f"{slot_limpio}.webp")


def construir_prompt_nano_banana(escena: str, pie: str = "") -> str:
    """Construye un prompt editorial limpio listo para copiar a Nano Banana."""
    escena_limpia = re.sub(r'\s+', ' ', str(escena or "")).strip()
    pie_limpio = re.sub(r'\s+', ' ', str(pie or "")).strip()
    base = (
        f"Ilustración editorial cinematográfica en formato vertical 3:4, iluminación dramática de alto contraste, "
        f"composición pictórica detallada sin texto ni globos de diálogo superpuestos. Escena: {escena_limpia}."
    )
    if pie_limpio:
        return f"{base} Atmósfera clave: {pie_limpio}."
    return base


def normalizar_escala_pct_slot(valor: Any) -> Optional[int]:
    """Normaliza escala porcentual 3NF (40..100) o retorna None si se omite."""
    if valor is None or isinstance(valor, bool) or (isinstance(valor, str) and not valor.strip()):
        return None
    try:
        return max(40, min(100, int(round(float(valor)))))
    except (TypeError, ValueError):
        return None


def _sanitizar_slots_3nf(slots: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Normaliza la lista de ranuras preservando atributos 3NF sin booleanos redundantes."""
    limpios: List[Dict[str, Any]] = []
    vistos = set()
    for item in slots or []:
        if not isinstance(item, dict):
            continue
        try:
            slot_id = validar_slot_id(str(item.get("id") or ""))
        except RutaInseguraError as err:
            logger.debug("Ranura de ilustración omitida por ID inválido: %s", err)
            continue
        if slot_id in vistos:
            continue
        escena = re.sub(r'\s+', ' ', str(item.get("escena") or "")).strip()
        if not escena:
            continue
        pie = re.sub(r'\s+', ' ', str(item.get("pie") or "")).strip()
        prompt_nb = str(item.get("prompt_nano_banana") or "").strip() or construir_prompt_nano_banana(escena, pie)
        vistos.add(slot_id)
        slot_limpio: Dict[str, Any] = {"id": slot_id, "escena": escena, "pie": pie, "prompt_nano_banana": prompt_nb}
        escala = normalizar_escala_pct_slot(item.get("escala_pct"))
        if escala is not None:
            slot_limpio["escala_pct"] = escala
        limpios.append(slot_limpio)
    return limpios


def extraer_y_resolver_ilustraciones(
    texto: str,
    cap_stem: Optional[str] = None,
    novel_dir: Optional[Path] = None,
    max_ilustraciones: int = MAX_ILUSTRACIONES_CAPITULO,
    marcador_pendiente: bool = False,
) -> Tuple[str, List[Dict[str, str]]]:
    """
    Función 100% pura (cero escritura en disco): extrae líneas ⟦ILUSTRACION: escena | pie⟧
    fuera de <div>, asigna IDs deterministas ilus_01..ilus_NN y emite <figure class='ilustracion-editorial'>
    solo cuando el archivo .webp existe físicamente en disco (o marcador_pendiente si cap_stem se resuelve luego).
    """
    if not texto or "⟦ILUSTRACION" not in texto.upper():
        return texto, []

    cap_seguro: Optional[str] = None
    if cap_stem:
        try:
            cap_seguro = sanitizar_nombre_capitulo(cap_stem)
        except RutaInseguraError as err:
            logger.debug("cap_stem inválido al resolver ilustraciones (%s): %s", cap_stem, err)
            cap_seguro = None

    limite = max(0, min(MAX_ILUSTRACIONES_CAPITULO, int(max_ilustraciones)))
    div_depth, indice_slot = 0, 0
    slots, lineas_out = [], []

    for linea in texto.splitlines():
        s = linea.strip()
        opens = len(_RE_DIV_OPEN.findall(s))
        closes = len(_RE_DIV_CLOSE.findall(s))

        if div_depth == 0 and opens == 0 and closes == 0:
            m = _RE_ILUSTRACION_LINEA.match(s)
            if m:
                cuerpo = m.group(1).strip()
                partes = cuerpo.split("|", 1)
                escena = re.sub(r'\s+', ' ', partes[0]).strip()
                pie = re.sub(r'\s+', ' ', partes[1]).strip() if len(partes) > 1 else ""
                if escena and indice_slot < limite:
                    indice_slot += 1
                    slot_id = f"ilus_{indice_slot:02d}"
                    slot_dict = {
                        "id": slot_id,
                        "escena": escena,
                        "pie": pie,
                        "prompt_nano_banana": construir_prompt_nano_banana(escena, pie),
                    }
                    slots.append(slot_dict)
                    webp_existe = False
                    if novel_dir is not None and cap_seguro is not None:
                        try:
                            webp_existe = obtener_ruta_webp(novel_dir, cap_seguro, slot_id).is_file()
                        except (RutaInseguraError, OSError) as err:
                            logger.debug("No se pudo verificar .webp de %s/%s: %s", cap_seguro, slot_id, err)
                    if webp_existe and cap_seguro is not None:
                        lineas_out.append(renderizar_figure_ilustracion(slot_dict, cap_seguro))
                        continue
                    if marcador_pendiente and cap_seguro is None:
                        lineas_out.append(f"⟦NV_ILUS_SLOT:{slot_id}⟧")
                        continue
                # Sin .webp adjunto aún o excede límite: omitir silenciosamente sin romper flujo ni dejar residuos
                lineas_out.append("")
                continue

        if "⟦ILUSTRACION" in linea.upper():
            linea = _RE_ILUSTRACION_INLINE.sub("", linea)
        lineas_out.append(linea)
        div_depth = max(0, div_depth + opens - closes)

    resultado = "\n".join(lineas_out)
    if texto.endswith("\n") and not resultado.endswith("\n"):
        resultado += "\n"
    return resultado, slots


def guardar_manifest_ilustraciones(
    novel_dir: Path, cap_stem: str, slots: List[Dict[str, Any]], preservar_escalas: bool = True
) -> Optional[Path]:
    """Persiste atómicamente el manifest.json 3NF preservando escalas previas si aplica."""
    cap_seguro = sanitizar_nombre_capitulo(cap_stem)
    slots_3nf = _sanitizar_slots_3nf(slots)
    manifest_path = obtener_ruta_manifest(novel_dir, cap_seguro)
    if preservar_escalas and slots_3nf and manifest_path.is_file():
        prev = {s["id"]: s["escala_pct"] for s in leer_manifest_ilustraciones(novel_dir, cap_seguro) if "escala_pct" in s}
        for s in slots_3nf:
            if "escala_pct" not in s and s["id"] in prev:
                s["escala_pct"] = prev[s["id"]]
    if not slots_3nf and not manifest_path.exists():
        return None
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    guardar_json_atomico(manifest_path, manifest_path.with_name(f"{manifest_path.name}.lock"), {"capitulo": cap_seguro, "slots": slots_3nf})
    return manifest_path


def leer_manifest_ilustraciones(novel_dir: Path, cap_stem: str) -> List[Dict[str, Any]]:
    """Lee el manifest.json de ilustraciones retornando ranuras 3NF limpias."""
    cap_seguro = sanitizar_nombre_capitulo(cap_stem)
    manifest_path = obtener_ruta_manifest(novel_dir, cap_seguro)
    raw = leer_json_sin_lock(manifest_path, default={}) if manifest_path.is_file() else {}
    return _sanitizar_slots_3nf(raw.get("slots", [])) if isinstance(raw, dict) else []


def listar_slots_ilustraciones(novel_dir: Path, cap_stem: str, slug: Optional[str] = None) -> List[Dict[str, Any]]:
    """Combina el manifest 3NF con la existencia dinámica en disco de cada .webp."""
    cap_seguro = sanitizar_nombre_capitulo(cap_stem)
    salida: List[Dict[str, Any]] = []
    for slot in leer_manifest_ilustraciones(novel_dir, cap_seguro):
        slot_id = slot["id"]
        ruta_webp = obtener_ruta_webp(novel_dir, cap_seguro, slot_id)
        existe_webp = ruta_webp.is_file()
        url_img = f"/api/capitulos/{slug}/html/ilustraciones/{cap_seguro}/{slot_id}.webp" if (existe_webp and slug) else None
        salida.append({
            "id": slot_id, "escena": slot["escena"], "pie": slot["pie"],
            "prompt_nano_banana": slot["prompt_nano_banana"], "existe_webp": existe_webp,
            "ruta_relativa": f"ilustraciones/{cap_seguro}/{slot_id}.webp", "url_imagen": url_img,
            "tamano_bytes": ruta_webp.stat().st_size if existe_webp else 0, "escala_pct": slot.get("escala_pct"),
        })
    return salida


def actualizar_escala_slot(novel_dir: Path, cap_stem: str, slot_id: str, escala_pct: Optional[int]) -> Dict[str, Any]:
    """Actualiza o limpia la escala porcentual 3NF de una ranura existente en manifest.json."""
    cap_seguro = sanitizar_nombre_capitulo(cap_stem)
    slot_limpio = validar_slot_id(slot_id)
    slots = leer_manifest_ilustraciones(novel_dir, cap_seguro)
    objetivo = next((s for s in slots if s.get("id") == slot_limpio), None)
    if objetivo is None:
        raise FileNotFoundError(f"Ranura '{slot_limpio}' no encontrada en el capítulo '{cap_seguro}'.")
    escala_norm = normalizar_escala_pct_slot(escala_pct)
    if escala_pct is not None and escala_norm is None:
        raise ValueError("El porcentaje de escala de ilustración es inválido.")
    if escala_norm is None:
        objetivo.pop("escala_pct", None)
    else:
        objetivo["escala_pct"] = escala_norm
    guardar_manifest_ilustraciones(novel_dir, cap_seguro, slots, preservar_escalas=False)
    return {"id": slot_limpio, "capitulo": cap_seguro, "escala_pct": escala_norm, "slots": slots}


def guardar_ilustracion_webp(novel_dir: Path, cap_stem: str, slot_id: str, contenido_bytes: bytes) -> Dict[str, Any]:
    """Valida una imagen subida, la convierte a .webp optimizado y la guarda atómicamente."""
    if not contenido_bytes:
        raise ValueError("El archivo de imagen está vacío.")
    if len(contenido_bytes) > MAX_BYTES_ILUSTRACION:
        raise ValueError(f"La imagen supera el límite máximo permitido de {MAX_BYTES_ILUSTRACION // (1024 * 1024)} MB.")

    cap_seguro = sanitizar_nombre_capitulo(cap_stem)
    slot_limpio = validar_slot_id(slot_id)
    dest_path = obtener_ruta_webp(novel_dir, cap_seguro, slot_limpio)
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        from PIL import Image, ImageOps, UnidentifiedImageError
    except ImportError as err:
        raise RuntimeError("Pillow no está disponible para convertir imágenes a .webp.") from err

    Image.MAX_IMAGE_PIXELS = MAX_PIXELES_ILUSTRACION
    try:
        with Image.open(io.BytesIO(contenido_bytes)) as img_check:
            ancho, alto = img_check.size
            if ancho <= 0 or alto <= 0 or (ancho * alto) > MAX_PIXELES_ILUSTRACION:
                raise ValueError("Las dimensiones de la imagen exceden el límite seguro permitido.")
            img_check.verify()
    except ValueError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as err:
        raise ValueError(f"Imagen inválida o corrupta: {err}") from err

    tmp_path = dest_path.with_name(f".tmp_{slot_limpio}_{os.getpid()}.webp")
    try:
        with Image.open(io.BytesIO(contenido_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            tiene_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
            img = img.convert("RGBA" if tiene_alpha else "RGB")
            img.thumbnail((MAX_LADO_WEBP, MAX_LADO_WEBP), Image.Resampling.LANCZOS)
            ancho_final, alto_final = img.size
            img.save(tmp_path, format="WEBP", quality=CALIDAD_WEBP, method=4)
        os.replace(tmp_path, dest_path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError as err_clean:
                logger.warning("No se pudo limpiar temporal %s: %s", tmp_path, err_clean)
        raise

    return {
        "slot_id": slot_limpio, "capitulo": cap_seguro, "ruta": str(dest_path),
        "ruta_relativa": f"ilustraciones/{cap_seguro}/{slot_limpio}.webp",
        "ancho": ancho_final, "alto": alto_final, "tamano_bytes": dest_path.stat().st_size,
    }


def eliminar_ilustracion_webp(novel_dir: Path, cap_stem: str, slot_id: str) -> bool:
    """Elimina de forma segura el archivo .webp asociado a una ranura si existe en disco."""
    ruta_webp = obtener_ruta_webp(novel_dir, cap_stem, slot_id)
    if not ruta_webp.is_file():
        return False
    ruta_webp.unlink()
    return True
