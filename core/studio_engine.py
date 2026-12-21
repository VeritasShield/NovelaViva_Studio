"""
core/studio_engine.py - Fachada principal StudioEngine del motor editorial (<= 350 LOC).
"""

import copy
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.compilacion_resultado import ResultadoCompilacion
from core.compilador_capitulo import ejecutar_compilacion_capitulo, exportar_imagenes_capitulo_engine
from core.generador_html import GeneradorHTML
from core.gestor_ia import GestorIA, NuevaEntidad
from core.ia_gemini_config import construir_config_defecto, resolver_modo_descubrimiento_entidades
from core.migraciones import migrar_db_personajes
from core.navegacion_capitulos import obtener_vecinos_capitulo
from core.novela_ciclo_vida import sanitizar_sinopsis_novela
from core.repositorio_global import repositorio_global
from core.repositorio_novela import RepositorioNovela
from core.sanitizador_html_css import validar_tema_caja_especial
from core.seguridad_rutas import RutaInseguraError, generar_slug_novela, resolver_directorio_novela, sanitizar_slug


class StudioEngine:
    """Orquestador central del flujo editorial en 4 pasos."""

    def __init__(
        self,
        base_dir: Optional[Path] = None,
        biblioteca_path: Optional[Path] = None,
        config_path: Optional[Path] = None,
        ejecutar_migraciones: bool = True,
    ) -> None:
        self.base_dir = base_dir or Path(__file__).resolve().parent.parent
        env_cfg = os.environ.get("NOVELAVIVA_CONFIG_PATH", "").strip()
        self.config_path = (
            Path(config_path) if config_path else (Path(env_cfg) if env_cfg else self.base_dir / "config.json")
        )
        self._cargar_configuracion()

        self.global_db_path = self.base_dir / self.config.get("paths", {}).get("global_db", "global_db")
        env_bib = os.environ.get("NOVELAVIVA_BIBLIOTECA_DIR", "").strip()
        default_bib = self.base_dir / self.config.get("paths", {}).get("biblioteca_novelas", "biblioteca_novelas")
        self.biblioteca_path = Path(biblioteca_path) if biblioteca_path else (Path(env_bib) if env_bib else default_bib)
        self.biblioteca_path.mkdir(parents=True, exist_ok=True)
        self._config_lock = threading.RLock()
        self._estado_local = threading.local()
        if ejecutar_migraciones:
            migrar_db_personajes(self.biblioteca_path)

        self._cargar_global_db()
        self.generador_html = GeneradorHTML(
            css_base_path=self.global_db_path / "css",
            config=copy.deepcopy(self.config),
        )
        self.repositorio = RepositorioNovela(self.biblioteca_path)
        self.gestor_ia = GestorIA(
            config=copy.deepcopy(self.config),
            biblioteca_path=self.biblioteca_path,
            repositorio=self.repositorio,
        )

    @property
    def ultimo_diagnostico_motor(self) -> Dict[str, Any]:
        return dict(getattr(self._estado_local, "ultimo_diagnostico_motor", None) or {})

    @ultimo_diagnostico_motor.setter
    def ultimo_diagnostico_motor(self, valor: Dict[str, Any]) -> None:
        self._estado_local.ultimo_diagnostico_motor = dict(valor) if isinstance(valor, dict) else {}

    def recargar_configuracion(self, nueva_config: Optional[Dict[str, Any]] = None) -> None:
        """Recarga configuración, global_db y generador HTML en caliente de forma thread-safe."""
        with self._config_lock:
            if nueva_config:
                self.config = copy.deepcopy(nueva_config)
            else:
                self._cargar_configuracion()

            repositorio_global.inicializar(self.global_db_path, force_reload=True)
            self.lexico_efectos = repositorio_global.get_lexico_efectos()
            self.verbos_dialogo = repositorio_global.get_verbos_dialogo()
            self.banco_vinetas = repositorio_global.get_banco_vinetas()
            self.generador_html.config = copy.deepcopy(self.config)
            self.repositorio = RepositorioNovela(self.biblioteca_path)
            self.gestor_ia = GestorIA(
                config=copy.deepcopy(self.config),
                biblioteca_path=self.biblioteca_path,
                repositorio=self.repositorio,
            )

    def _cargar_configuracion(self) -> None:
        """Carga config.json o inicializa valores por defecto seguros."""
        if self.config_path.exists():
            with open(self.config_path, "r", encoding="utf-8") as f:
                self.config = json.load(f)
        else:
            self.config = construir_config_defecto()

    def _cargar_global_db(self) -> None:
        """Carga las bases de datos globales en memoria una sola vez vía RepositorioGlobal."""
        repositorio_global.inicializar(self.global_db_path)
        self.lexico_efectos = repositorio_global.get_lexico_efectos()
        self.verbos_dialogo = repositorio_global.get_verbos_dialogo()
        self.banco_vinetas = repositorio_global.get_banco_vinetas()

    def listar_novelas(self) -> List[str]:
        """Retorna las novelas disponibles en la biblioteca."""
        if not self.biblioteca_path.exists():
            return []
        novelas = [
            d.name for d in self.biblioteca_path.iterdir()
            if d.is_dir() and not d.name.startswith(".") and ((d / "metadata.json").exists() or (d / "capitulos_crudos").exists())
        ]
        return sorted(novelas)

    def obtener_vecinos_capitulo(self, slug: str, nombre_capitulo: str) -> Tuple[Optional[str], Optional[str]]:
        return obtener_vecinos_capitulo(self.biblioteca_path, slug, nombre_capitulo)

    def crear_novela(
        self,
        titulo: str,
        genero: str,
        autor: str = "Autor Desconocido",
        estilo: str = "holografico_oscuro",
        tema_cajas: str = "default",
        sinopsis: str = "",
    ) -> str:
        """Paso 1: Crea la estructura y base de datos para una nueva novela con slug sanitizado."""
        slug = generar_slug_novela(titulo)
        try:
            novel_dir = resolver_directorio_novela(self.biblioteca_path, slug, debe_existir=False, crear=True)
        except RutaInseguraError as err:
            logging.getLogger("NovelaViva.Studio").warning(f"Slug '{slug}' inválido ({err}); usando fallback temporal.")
            slug = f"novela_{int(time.time())}"
            novel_dir = resolver_directorio_novela(self.biblioteca_path, slug, debe_existir=False, crear=True)

        (novel_dir / "capitulos_crudos").mkdir(exist_ok=True)
        (novel_dir / "capitulos_html").mkdir(exist_ok=True)

        tema_cajas_limpio = validar_tema_caja_especial(tema_cajas, defecto="default")
        metadata = {
            "id": slug,
            "titulo": titulo,
            "autor": autor,
            "genero": genero,
            "estilo_visual": estilo,
            "tema_cajas": tema_cajas_limpio,
            "sinopsis": sanitizar_sinopsis_novela(sinopsis),
        }
        if not (novel_dir / "metadata.json").exists():
            self.repositorio.guardar_metadata(slug, metadata)
        if not (novel_dir / "db_personajes.json").exists():
            self.repositorio.guardar_personajes(slug, {})
        if not (novel_dir / "db_sitios_y_sistemas.json").exists():
            self.repositorio.guardar_sitios_y_sistemas(slug, {"sitios": {}, "cajas_especiales": {}})

        return slug

    def cargar_datos_novela(self, slug: str) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
        """Carga metadata, db_personajes y db_sitios_y_sistemas de una novela."""
        try:
            clean_slug = sanitizar_slug(slug)
            resolver_directorio_novela(self.biblioteca_path, clean_slug, debe_existir=True)
        except (RutaInseguraError, FileNotFoundError) as err:
            raise FileNotFoundError(f"La novela '{slug}' no existe en la biblioteca.") from err

        metadata = self.repositorio.leer_metadata(clean_slug)
        db_personajes = self.repositorio.leer_personajes(clean_slug)
        db_sitios = self.repositorio.leer_sitios_y_sistemas(clean_slug)
        return metadata, db_personajes, db_sitios

    def escanear_capitulo(
        self,
        slug: str,
        texto_crudo: str,
        auto_confirmar: bool = False,
        solo_offline: bool = False,
    ) -> Tuple[List[str], List[NuevaEntidad]]:
        """Paso 3: Fast Scan de personajes conocidos y descubrimiento de nuevas entidades."""
        _, db_personajes, db_sitios = self.cargar_datos_novela(slug)

        reconocidos: List[str] = []
        texto_lower = texto_crudo.lower()
        for pid, pdata in db_personajes.items():
            nombre = pdata.get("nombre_mostrar", pid)
            alias_list = pdata.get("alias", [])
            if nombre.lower() in texto_lower or any(a.lower() in texto_lower for a in alias_list):
                reconocidos.append(f"{pdata.get('emoji', '👤')} {nombre} ({pid})")

        es_solo_offline = solo_offline or (resolver_modo_descubrimiento_entidades(config=self.config) == "offline")
        if es_solo_offline:
            conocidos = self.gestor_ia._extraer_conocidos(db_personajes, db_sitios)
            nuevas = self.gestor_ia._descubrir_entidades_offline(texto_crudo, conocidos, db_personajes=db_personajes)
        else:
            nuevas = self.gestor_ia.descubrir_nuevas_entidades(texto_crudo, db_personajes, db_sitios, slug=slug)

        if auto_confirmar:
            for nueva in nuevas:
                if nueva.tipo == "sitio":
                    self.gestor_ia.persistir_sitio(slug, nueva)
                else:
                    self.gestor_ia.persistir_personaje(slug, nueva)
        else:
            propuestas_actuales = self.repositorio.leer_propuestas_entidades(slug)
            hubo_nuevas = False
            for nueva in nuevas:
                if not any(p.get("id") == nueva.id for p in propuestas_actuales):
                    propuestas_actuales.append({
                        "id": nueva.id, "tipo": nueva.tipo, "nombre_mostrar": nueva.nombre_mostrar,
                        "alias": nueva.alias, "genero": nueva.genero, "emoji": nueva.emoji,
                        "color_texto": nueva.color_texto, "color_fondo": nueva.color_fondo,
                        "color_borde": nueva.color_borde, "fuente_especial": nueva.fuente_especial,
                        "personalidad": nueva.personalidad,
                    })
                    hubo_nuevas = True
            if hubo_nuevas:
                self.repositorio.guardar_propuestas_entidades(slug, propuestas_actuales)

        return reconocidos, nuevas

    def compilar_capitulo(
        self,
        slug: str,
        nombre_capitulo: str,
        texto_crudo: Optional[str] = None,
        exportar_pdf: bool = False,
        exportar_imagenes: bool = False,
        callback_progreso: Optional[Callable[[str, int, str], None]] = None,
        opciones_ui: Optional[Dict[str, Any]] = None,
        forzar_re_traduccion: bool = False,
        generar_auditoria: Optional[bool] = None,
        traduccion_externa: Optional[Dict[str, Any]] = None,
    ) -> ResultadoCompilacion:
        return ejecutar_compilacion_capitulo(
            self, slug, nombre_capitulo, texto_crudo=texto_crudo, exportar_pdf=exportar_pdf,
            exportar_imagenes=exportar_imagenes, callback_progreso=callback_progreso,
            opciones_ui=opciones_ui, forzar_re_traduccion=forzar_re_traduccion,
            generar_auditoria=generar_auditoria, traduccion_externa=traduccion_externa,
        )

    def exportar_imagenes_capitulo(
        self,
        slug: str,
        nombre_capitulo: str,
        formato: str = "WEBP",
        dpi: int = 150,
        opciones_ui: Optional[Dict[str, Any]] = None,
        escala: float = 1.0,
        calidad: int = 90,
    ) -> List[Path]:
        return exportar_imagenes_capitulo_engine(
            self, slug, nombre_capitulo, formato=formato, dpi=dpi,
            opciones_ui=opciones_ui, escala=escala, calidad=calidad,
        )
