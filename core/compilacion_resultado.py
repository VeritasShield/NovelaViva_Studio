"""
core/compilacion_resultado.py - Estructura inmutable de resultado por compilación y helpers atómicos.
Evita la contaminación cruzada entre compilaciones concurrentes sobre singletons compartidos.
"""

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

from core.ia_gemini_config import MAX_VINETAS_DEFECTO
from core.repositorio_io import escribir_texto_atomico, leer_json_sin_lock
from filelock import FileLock


@dataclass(frozen=True)
class ResultadoCompilacion:
    """Resultado aislado e inmutable de una ejecución de `StudioEngine.compilar_capitulo`."""
    ruta_html: Path
    ruta_pdf: Optional[Path]
    markdown_block: str
    reporte_traduccion: Dict[str, Any]
    parrafos_curados_memoria: int
    diagnostico_motor: Dict[str, Any]
    ruta_auditoria: Optional[Path] = None
    resumen_auditoria: Optional[Dict[str, Any]] = None

    def __iter__(self) -> Iterator[Any]:
        yield self.ruta_html
        yield self.ruta_pdf
        yield self.markdown_block

    def __len__(self) -> int:
        return 3

    def __getitem__(self, idx: Any) -> Any:
        return (self.ruta_html, self.ruta_pdf, self.markdown_block)[idx]


def construir_diagnostico_motor(
    es_ingles: bool,
    reporte_trad: Dict[str, Any],
    parrafos_curados: int,
    elementos_atribuidos: List[Any],
    html_final: str,
    personajes_activos_ids: Any,
    db_personajes: Dict[str, Any],
    obtener_clase_css_fn: Any,
    propuestas_fx_nuevas: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Construye el diccionario diagnóstico aislado de la compilación actual."""
    prov_usado = str(reporte_trad.get("proveedor_usado", "desconocido"))
    if "web_bridge" in prov_usado.lower():
        origen_traduccion = "cache_web_bridge" if "cache" in prov_usado.lower() else "web_bridge"
    elif not es_ingles:
        origen_traduccion = "nativo_espanol"
    elif "cache" in prov_usado.lower():
        origen_traduccion = "cache_gemini" if "gemini" in prov_usado.lower() else "cache_fallback"
    elif "gemini" in prov_usado.lower():
        origen_traduccion = "api_gemini"
    else:
        origen_traduccion = "api_fallback"

    conteo_dialogos = sum(1 for e in elementos_atribuidos if getattr(e, "tipo", "") == "dialogo")
    conteo_pensamientos = sum(
        1 for e in elementos_atribuidos
        if "thought-badge" in (getattr(e, "contenido_html", "") or "")
        or "<em>" in (getattr(e, "contenido_html", "") or "")
        or (getattr(e, "metadata", None) and e.metadata.get("es_pensamiento"))
    )
    conteo_fx = len(re.findall(r'\b(?:fx-[a-z0-9_-]+|escala-[a-z0-9_-]+)\b', html_final))

    personajes_activos = []
    for pid in sorted(personajes_activos_ids):
        pdata = db_personajes.get(pid, {})
        personajes_activos.append({
            "id": pid,
            "nombre": pdata.get("nombre_mostrar", pid.title()),
            "emoji": pdata.get("emoji", "👤"),
            "color": pdata.get("color_texto", "#c4b5fd"),
            "alias": obtener_clase_css_fn(pid),
        })

    return {
        "origen_traduccion": origen_traduccion,
        "proveedor_reportado": prov_usado,
        "parrafos_curados_memoria": parrafos_curados,
        "conteo_dialogos": conteo_dialogos,
        "conteo_pensamientos": conteo_pensamientos,
        "conteo_fx_aplicados": conteo_fx,
        "personajes_en_capitulo": personajes_activos,
        "propuestas_fx_nuevas": list(propuestas_fx_nuevas),
    }


def actualizar_navegacion_vecinos_atomico(
    novel_dir: Path,
    slug: str,
    titulo_novela: str,
    vecinos: Tuple[Optional[str], Optional[str]],
    obtener_vecinos_fn: Any,
    generador_html: Any,
) -> None:
    """Actualiza las barras `<nav>` de capítulos vecinos bajo lock exclusivo y escritura atómica."""
    for vecino in vecinos:
        if not vecino:
            continue
        vecino_html_path = novel_dir / "capitulos_html" / f"{vecino}.html"
        lock_path = novel_dir / "capitulos_html" / f"{vecino}.html.lock"
        with FileLock(str(lock_path), timeout=10.0):
            if not vecino_html_path.exists():
                continue
            v_ant, v_sig = obtener_vecinos_fn(slug, vecino)
            html_vecino = vecino_html_path.read_text(encoding="utf-8")
            nav_top = generador_html.generar_barra_navegacion(titulo_novela, vecino, v_ant, v_sig, False)
            nav_bot = generador_html.generar_barra_navegacion(titulo_novela, vecino, v_ant, v_sig, True)
            html_vecino = re.sub(
                r'<nav class="nav-capitulo-bar"[^>]*>.*?</nav>',
                nav_top, html_vecino, count=1, flags=re.DOTALL,
            )
            html_vecino = re.sub(
                r'<nav class="nav-capitulo-bar nav-bottom"[^>]*>.*?</nav>',
                nav_bot, html_vecino, count=1, flags=re.DOTALL,
            )
            escribir_texto_atomico(vecino_html_path, html_vecino, lock_path=None)


def contar_notas_editor_totales(
    elementos: List[Any],
    notas_editor: Optional[List[Any]] = None,
) -> int:
    """Cuenta notas de editor totales sumando notas inline (.editor-note) y notas inyectadas."""
    inline = sum(1 for e in (elementos or ()) if "editor-note" in (getattr(e, "contenido_html", "") or ""))
    return inline + len(notas_editor or ())


def resolver_notas_y_vinetas_capitulo(
    elementos_atribuidos: List[Any],
    cfg_snap: Dict[str, Any],
    gestor_ia: Any,
    motor_fx: Any,
    max_vinetas_override: Optional[int] = None,
) -> Tuple[List[Any], List[Any], List[Any], bool]:
    """Resuelve notas de editor y viñetas escénicas preservando SVG solo-imagen sin duplicación."""
    cfg_comp, cfg_ia = cfg_snap.get("compilador", {}), cfg_snap.get("ia", {})
    tiene_notas_ia = any("editor-note" in (elem.contenido_html or "") for elem in elementos_atribuidos)
    if tiene_notas_ia:
        notas_editor: List[Any] = []
    else:
        num_notas = cfg_comp.get("max_notas_editor_por_capitulo", cfg_ia.get("max_notas_editor_por_capitulo", 2))
        permitir_notas = cfg_comp.get("permitir_notas_editor_genericas", cfg_ia.get("permitir_notas_editor_genericas", True))
        notas_editor = gestor_ia.generar_notas_editor(elementos_atribuidos, num_notas=num_notas) if permitir_notas else []

    elementos_filtrados = [
        elem for elem in elementos_atribuidos
        if not (
            "vineta-escena" in (elem.contenido_html or "")
            and "<figcaption>" not in (elem.contenido_html or "")
            and "vineta-solo-imagen" not in (elem.contenido_html or "")
        )
    ]
    permitir_fallback = cfg_comp.get("permitir_vinetas_decorativas_genericas", cfg_ia.get("permitir_vinetas_decorativas_genericas", False))
    tiene_vinetas_est = any(
        "vineta-solo-imagen" in (elem.contenido_html or "")
        or ("vineta-escena" in (elem.contenido_html or "") and "<figcaption>" in (elem.contenido_html or ""))
        for elem in elementos_filtrados
    )
    if tiene_vinetas_est:
        vinetas: List[Any] = []
    else:
        max_v = (
            max(0, min(2, int(max_vinetas_override)))
            if max_vinetas_override is not None
            else cfg_comp.get("max_vinetas_por_capitulo", cfg_ia.get("max_vinetas_por_capitulo", MAX_VINETAS_DEFECTO))
        )
        vinetas = motor_fx.seleccionar_vinetas_automaticas(
            elementos_filtrados, max_vinetas=max_v, permitir_fallback_generico=permitir_fallback,
        )
    return elementos_filtrados, notas_editor, vinetas, bool(permitir_fallback)
