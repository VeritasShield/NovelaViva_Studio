"""
NovelaViva Studio - Autonomous HTML5 & Verifiable Headless PDF Generator
=======================================================================
Produces 100% standalone, self-contained HTML5 documents with inline CSS v4.0,
embedded vector SVGs, hidden viscosity filters, dynamic character styles,
and generates authentic printable PDFs using Playwright headless driver pipeline.
"""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.exportador_multimedia import (
    GeneradorHTMLError,
    PrerrequisitoHeadlessFaltanteError,
    capturar_frames_animados_live,
    exportar_a_pdf,
    exportar_paginas_a_imagenes,
)
from core.generador_estilos_css import (
    A4_VIEWPORT_HEIGHT_PX,
    A4_VIEWPORT_WIDTH_PX,
    generar_barra_navegacion,
    generar_css_efectos_activos,
    generar_css_escalas_ilustraciones,
    generar_css_opciones_ui,
    generar_css_personajes,
    generar_filtro_viscosidad_svg,
    inyectar_paginacion_a4_screen,
    preparar_dom_exportacion,
)
from core.gestor_ia import NotaEditor
from core.ilustraciones_editorial import (
    guardar_manifest_ilustraciones,
    leer_manifest_ilustraciones,
    obtener_ruta_webp,
    renderizar_figure_ilustracion,
)
from core.parser_texto import ElementoTexto
from core.repositorio_io import escribir_texto_atomico
from core.sanitizador_html_css import escapar_html
from core.seguridad_rutas import RutaInseguraError, sanitizar_nombre_capitulo

logger = logging.getLogger("NovelaViva.GeneradorHTML")


class GeneradorHTML:
    """Generador autónomo de documentos HTML5 independientes y exportador a PDF."""

    def __init__(
        self,
        css_base_path: Path,
        config: Dict[str, Any]
    ) -> None:
        self.css_base_path = css_base_path
        self.config = config
        self._css_mtime: float = 0.0
        self._css_count: int = 0
        self.css_base_contenido: str = ""
        self._pendiente_manifest: Optional[Tuple[Path, str, List[Dict[str, Any]]]] = None
        self._cargar_css_base()

    @classmethod
    def _resolver_ruta_css_efectiva(cls, ruta: Path) -> Path:
        if ruta.exists():
            return ruta
        if ruta.name == "estilos_base.css" and (ruta.parent / "css").is_dir():
            return ruta.parent / "css"
        return ruta

    @classmethod
    def cargar_css_modular(cls, ruta: Path) -> Tuple[str, float, int]:
        """Lee un parcial o directorio CSS modular en orden estricto de cascada retornando (texto, max_mtime, count)."""
        objetivo = cls._resolver_ruta_css_efectiva(Path(ruta))
        if not objetivo.exists():
            raise GeneradorHTMLError(
                f"No se encontró el archivo o directorio de estilos base en: {ruta}"
            )
        try:
            if objetivo.is_dir():
                archivos = sorted(p for p in objetivo.glob("*.css") if p.is_file())
                if not archivos:
                    raise GeneradorHTMLError(f"No hay archivos .css en: {objetivo}")
                mtime = max([objetivo.stat().st_mtime] + [p.stat().st_mtime for p in archivos])
                texto = "\n\n".join(p.read_text(encoding="utf-8") for p in archivos)
                return texto, mtime, len(archivos)
            mtime = objetivo.stat().st_mtime
            return objetivo.read_text(encoding="utf-8"), mtime, 1
        except GeneradorHTMLError:
            raise
        except Exception as err:
            raise GeneradorHTMLError(f"Error al leer CSS base: {err}") from err

    @classmethod
    def leer_css_base_texto(cls, ruta: Path) -> str:
        """Retorna el CSS ensamblado completo desde archivo único o directorio modular."""
        texto, _, _ = cls.cargar_css_modular(ruta)
        return texto

    def _cargar_css_base(self, forzar: bool = False) -> None:
        """Carga el CSS maestro v4.0 desde archivo o parciales modulares usando caché (st_mtime, count)."""
        objetivo = self._resolver_ruta_css_efectiva(Path(self.css_base_path))
        if not objetivo.exists():
            raise GeneradorHTMLError(
                f"No se encontró el archivo de estilos base en: {self.css_base_path}"
            )
        try:
            if objetivo.is_dir():
                archivos = sorted(p for p in objetivo.glob("*.css") if p.is_file())
                mtime = max([objetivo.stat().st_mtime] + [p.stat().st_mtime for p in archivos])
                count = len(archivos)
            else:
                mtime = objetivo.stat().st_mtime
                count = 1
            if not forzar and self.css_base_contenido and mtime == self._css_mtime and count == self._css_count:
                return

            contenido, mtime_real, count_real = self.cargar_css_modular(objetivo)
            self.css_base_contenido = contenido
            self._css_mtime = mtime_real
            self._css_count = count_real
        except GeneradorHTMLError:
            raise
        except Exception as err:
            raise GeneradorHTMLError(f"Error al leer CSS base: {err}") from err

    def _preparar_dom_exportacion(self, page: Any, opciones_ui: Optional[Dict[str, Any]] = None) -> None:
        preparar_dom_exportacion(page, opciones_ui=opciones_ui)

    def _inyectar_paginacion_a4_screen(self, page: Any) -> None:
        inyectar_paginacion_a4_screen(page)

    def generar_css_opciones_ui(self, opciones_ui: Optional[Dict[str, Any]]) -> str:
        return generar_css_opciones_ui(opciones_ui)

    def generar_css_personajes(self, db_personajes: Dict[str, Any]) -> str:
        return generar_css_personajes(db_personajes)

    def generar_css_efectos_activos(self, lexico_efectos: Optional[Dict[str, Any]] = None, elementos: Optional[List[ElementoTexto]] = None) -> str:
        return generar_css_efectos_activos(lexico_efectos, elementos=elementos)

    def generar_filtro_viscosidad_svg(self) -> str:
        return generar_filtro_viscosidad_svg()

    def generar_barra_navegacion(
        self,
        titulo_novela: str,
        cap_actual: str,
        cap_anterior: Optional[str] = None,
        cap_siguiente: Optional[str] = None,
        es_inferior: bool = False
    ) -> str:
        return generar_barra_navegacion(
            titulo_novela, cap_actual, cap_anterior, cap_siguiente, es_inferior=es_inferior
        )

    def compilar_html(
        self,
        titulo_novela: str,
        titulo_capitulo: str,
        elementos: List[ElementoTexto],
        db_personajes: Dict[str, Any],
        vinetas_insertar: Optional[List[Tuple[int, str]]] = None,
        notas_editor: Optional[List[NotaEditor]] = None,
        cap_actual: Optional[str] = None,
        cap_anterior: Optional[str] = None,
        cap_siguiente: Optional[str] = None,
        opciones_ui: Optional[Dict[str, Any]] = None, lexico_efectos: Optional[Dict[str, Any]] = None
    ) -> str:
        """Une el texto procesado, efectos, estilos y metadatos en un HTML5 standalone."""
        self._pendiente_manifest = None
        self._cargar_css_base()
        css_fx_activos = self.generar_css_efectos_activos(lexico_efectos=lexico_efectos, elementos=elementos)
        css_personajes = self.generar_css_personajes(db_personajes)
        css_ui = self.generar_css_opciones_ui(opciones_ui)
        filtro_svg = self.generar_filtro_viscosidad_svg()

        novel_dir_str: str = ""
        slots_manifest: List[Dict[str, Any]] = []
        for elem in elementos:
            meta = getattr(elem, "metadata", None) or {}
            if not novel_dir_str and meta.get("novel_dir"):
                novel_dir_str = str(meta["novel_dir"])
            if not slots_manifest and isinstance(meta.get("ilustraciones_slots"), list):
                slots_manifest = list(meta["ilustraciones_slots"])
        if not slots_manifest:
            slots_manifest = [
                elem.metadata["ilustracion_slot"]
                for elem in elementos
                if elem.tipo == "ilustracion_slot" and isinstance((elem.metadata or {}).get("ilustracion_slot"), dict)
            ]

        mapa_vinetas: Dict[int, List[str]] = {}
        if vinetas_insertar:
            for idx, html_v in vinetas_insertar:
                mapa_vinetas.setdefault(idx, []).append(html_v)

        mapa_notas: Dict[int, List[str]] = {}
        if notas_editor:
            for nota in notas_editor:
                mapa_notas.setdefault(nota.posicion_parrafo, []).append(nota.html)

        cuerpo_html_partes: List[str] = []
        if cap_actual:
            cuerpo_html_partes.append(
                self.generar_barra_navegacion(titulo_novela, cap_actual, cap_anterior, cap_siguiente, es_inferior=False)
            )

        for idx, elem in enumerate(elementos):
            if elem.tipo == "ilustracion_slot":
                slot = (elem.metadata or {}).get("ilustracion_slot") or {}
                slot_id = str(slot.get("id") or "")
                n_dir_eff = str((elem.metadata or {}).get("novel_dir") or novel_dir_str or "")
                if slot_id and cap_actual and n_dir_eff:
                    try:
                        if obtener_ruta_webp(Path(n_dir_eff), cap_actual, slot_id).is_file():
                            cuerpo_html_partes.append(renderizar_figure_ilustracion(slot, cap_actual))
                    except (RutaInseguraError, OSError) as err:
                        logger.debug("Ilustración pendiente omitida (%s/%s): %s", cap_actual, slot_id, err)
            else:
                cuerpo_html_partes.append(elem.contenido_html)
            if idx in mapa_vinetas:
                for v_html in mapa_vinetas[idx]:
                    cuerpo_html_partes.append(v_html)
            if idx in mapa_notas:
                for n_html in mapa_notas[idx]:
                    cuerpo_html_partes.append(n_html)

        if cap_actual and novel_dir_str:
            self._pendiente_manifest = (Path(novel_dir_str), cap_actual, slots_manifest)
            escalas_eff: Dict[str, Any] = {
                s["id"]: s["escala_pct"]
                for s in leer_manifest_ilustraciones(Path(novel_dir_str), cap_actual)
                if "escala_pct" in s
            }
        else:
            escalas_eff = {}
        for s in slots_manifest:
            if isinstance(s, dict) and s.get("id") and s.get("escala_pct") is not None:
                escalas_eff[str(s["id"])] = s["escala_pct"]
        css_escalas_slots = generar_css_escalas_ilustraciones(escalas_eff)

        if cap_actual:
            cuerpo_html_partes.append(
                self.generar_barra_navegacion(titulo_novela, cap_actual, cap_anterior, cap_siguiente, es_inferior=True)
            )

        contenido_completo = "\n".join(cuerpo_html_partes)

        tit_cap_esc = escapar_html(titulo_capitulo)
        tit_nov_esc = escapar_html(titulo_novela)
        documento_html = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{tit_cap_esc} - {tit_nov_esc} | NovelaViva Studio</title>
  <style>
{self.css_base_contenido}

{css_fx_activos}

{css_personajes}

{css_ui}
  </style>
  <style id="nv-ilustraciones-escalas">{css_escalas_slots}</style>
</head>
<body>
{filtro_svg}

  <main class="novela-container">
{contenido_completo}
  </main>
</body>
</html>"""
        return documento_html

    def exportar_archivo_html(
        self,
        html_contenido: str,
        ruta_salida: Path
    ) -> Path:
        """Guarda el HTML5 compilado en disco de forma atómica bajo lock por capítulo."""
        pendiente = self._pendiente_manifest
        self._pendiente_manifest = None
        try:
            escribir_texto_atomico(ruta_salida, html_contenido, lock_path=ruta_salida.with_name(f"{ruta_salida.name}.lock"))
            if pendiente is not None:
                n_dir, cap_p, slots_p = pendiente
                try:
                    if sanitizar_nombre_capitulo(ruta_salida.stem) == sanitizar_nombre_capitulo(cap_p):
                        guardar_manifest_ilustraciones(n_dir, cap_p, slots_p)
                except (RutaInseguraError, OSError) as err_m:
                    logger.warning("No se pudo persistir manifest de ilustraciones (%s): %s", cap_p, err_m)
            return ruta_salida
        except Exception as err:
            raise GeneradorHTMLError(
                f"No se pudo guardar el archivo HTML en {ruta_salida}: {err}"
            ) from err

    def envolver_en_markdown(self, html_contenido: str) -> str:
        """Envuelve el HTML compilado en un bloque de código Markdown sin formato."""
        return f"```text\n{html_contenido}\n```"

    def exportar_a_pdf(
        self,
        ruta_html: Path,
        ruta_pdf_salida: Optional[Path] = None,
        opciones_ui: Optional[Dict[str, Any]] = None
    ) -> Path:
        """Exporta el documento HTML5 a un PDF mediante Playwright o CLI."""
        return exportar_a_pdf(
            ruta_html, ruta_pdf_salida=ruta_pdf_salida, config=self.config, opciones_ui=opciones_ui
        )

    def _capturar_frames_animados_live(
        self,
        ruta_html: Path,
        num_frames: int = 10,
        intervalo_ms: int = 80,
        opciones_ui: Optional[Dict[str, Any]] = None,
        escala: float = 1.0
    ) -> List[Any]:
        return capturar_frames_animados_live(
            ruta_html, num_frames=num_frames, intervalo_ms=intervalo_ms,
            opciones_ui=opciones_ui, escala=escala
        )

    def exportar_paginas_a_imagenes(
        self,
        ruta_pdf: Path,
        dir_salida: Optional[Path] = None,
        formato: str = "WEBP",
        dpi: int = 150,
        calidad: int = 90,
        opciones_ui: Optional[Dict[str, Any]] = None,
        escala: float = 1.0
    ) -> List[Path]:
        return exportar_paginas_a_imagenes(
            ruta_pdf, dir_salida=dir_salida, formato=formato, dpi=dpi,
            calidad=calidad, opciones_ui=opciones_ui, escala=escala
        )
