"""
RepositorioNovela - Single Source of Truth (SSOT) para persistencia atómica de datos de novelas.
Centraliza personajes, metadata y delega sitios/cajas y caché a submódulos especializados.
"""

import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
import weakref

from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_entidades_visual import fusionar_visual_personaje
from core.repositorio_cache_curacion import traducir_parrafo_ingles_sync
from core.repositorio_cache_traduccion import (
    GestorCacheTraduccion,
    PATRON_CRIATURA_GENERICA_CAPITALIZADA,
    PATRON_INSTITUCION_INGLES_SIN_TRADUCIR,
    PATRON_PARRAFO_INGLES_SIN_TRADUCIR,
    PATRON_SPANGLISH_INSTITUCION_INVERTIDA,
)
from core.repositorio_io import (
    ConcurrenciaError,
    RepositorioError,
    escribir_y_reemplazar,
    guardar_json_atomico,
    leer_json_con_lock,
    leer_y_actualizar_json_atomico,
)
from core.repositorio_sitios_cajas import (
    actualizar_o_crear_caja_atomico,
    actualizar_o_crear_rango_atomico,
    actualizar_o_crear_sitio_atomico,
    actualizar_o_crear_termino_atomico,
    eliminar_caja_atomico,
    eliminar_rango_atomico,
    eliminar_sitio_atomico,
    eliminar_termino_atomico,
    guardar_sitios_y_sistemas_atomico,
    leer_sitios_y_sistemas_atomico,
)
from core.seguridad_rutas import resolver_directorio_novela

logger = logging.getLogger("NovelaViva.Repositorio")

__all__ = [
    "RepositorioNovela", "RepositorioError", "ConcurrenciaError",
    "PATRON_INSTITUCION_INGLES_SIN_TRADUCIR", "PATRON_SPANGLISH_INSTITUCION_INVERTIDA",
    "PATRON_CRIATURA_GENERICA_CAPITALIZADA", "PATRON_PARRAFO_INGLES_SIN_TRADUCIR",
]


class RepositorioNovela:
    """Gestiona el acceso thread-safe y atómico a los universos de novela."""

    def __init__(self, biblioteca_path: Path) -> None:
        self.biblioteca_path = Path(biblioteca_path)
        repo_ref = weakref.ref(self)

        def _traducir_proxy(texto: str) -> str:
            inst = repo_ref()
            return inst._traducir_parrafo_ingles(texto) if inst is not None else traducir_parrafo_ingles_sync(texto)

        self._cache_gestor = GestorCacheTraduccion(self.biblioteca_path, traducir_parrafo_fn=_traducir_proxy)

    @property
    def ultimos_parrafos_curados_memoria(self) -> int:
        return self._cache_gestor.ultimos_parrafos_curados_memoria

    @ultimos_parrafos_curados_memoria.setter
    def ultimos_parrafos_curados_memoria(self, val: int) -> None:
        self._cache_gestor.ultimos_parrafos_curados_memoria = val

    def _get_novel_dir(self, slug: str, crear: bool = False) -> Path:
        return resolver_directorio_novela(self.biblioteca_path, slug, debe_existir=False, crear=crear)

    def _leer_json_con_lock(self, json_path: Path, lock_path: Path) -> Dict[str, Any]:
        return leer_json_con_lock(json_path, lock_path)

    def _escribir_y_reemplazar(self, json_path: Path, datos: Dict[str, Any]) -> None:
        escribir_y_reemplazar(json_path, datos)

    def _guardar_json_atomico(self, json_path: Path, lock_path: Optional[Path], datos: Dict[str, Any]) -> None:
        guardar_json_atomico(json_path, lock_path, datos)

    # =========================================================================
    # PERSONAJES (db_personajes.json)
    # =========================================================================

    def leer_personajes(self, slug: str) -> Dict[str, Any]:
        novel_dir = self._get_novel_dir(slug, crear=False)
        if not novel_dir.exists():
            return {}
        db_file, lock_file = novel_dir / "db_personajes.json", novel_dir / "db_personajes.json.lock"
        if not db_file.exists():
            return {}
        from core.ia_descubrimiento_offline import DescubridorOffline

        def _mutador(datos: Any) -> Tuple[Dict[str, Any], bool, Dict[str, Any]]:
            d = datos if isinstance(datos, dict) else {}
            datos_limpios, hubo_cambio = DescubridorOffline.purgar_entidades_polucionadas(d)
            datos_limpios, hubo_dedup = DescubridorOffline.deduplicar_paleta_colores(datos_limpios)
            return datos_limpios, (hubo_cambio or hubo_dedup), datos_limpios

        return leer_y_actualizar_json_atomico(db_file, lock_file, _mutador, default_factory=dict)

    def guardar_personajes(self, slug: str, datos: Dict[str, Any]) -> None:
        from core.ia_descubrimiento_offline import DescubridorOffline
        datos_limpios, _ = DescubridorOffline.purgar_entidades_polucionadas(datos)
        datos_limpios, _ = DescubridorOffline.deduplicar_paleta_colores(datos_limpios)
        novel_dir = self._get_novel_dir(slug, crear=True)
        self._guardar_json_atomico(novel_dir / "db_personajes.json", novel_dir / "db_personajes.json.lock", datos_limpios)

    def actualizar_o_crear_personaje(
        self, slug: str, pid: str, datos_p: Dict[str, Any], proteger_existente: bool = False
    ) -> None:
        """Crea o actualiza un personaje protegiendo concurrencia en un único lock atómico."""
        from core.ia_descubrimiento_offline import DescubridorOffline
        test_limpio, fue_purgado = DescubridorOffline.purgar_entidades_polucionadas({pid: datos_p})
        if fue_purgado and pid not in test_limpio:
            logger.info(f"Gatekeeper bloqueó persistencia de entidad no válida: {pid}")
            return

        novel_dir = self._get_novel_dir(slug, crear=True)
        db_file, lock_file = novel_dir / "db_personajes.json", novel_dir / "db_personajes.json.lock"

        def _mutador(raw: Any) -> Tuple[Dict[str, Any], bool, None]:
            datos = dict(raw) if isinstance(raw, dict) else {}
            datos_combinados = dict(datos)
            datos_combinados[pid] = datos_p
            datos_limpios, _ = DescubridorOffline.purgar_entidades_polucionadas(datos_combinados)
            if pid not in datos_limpios:
                return datos_limpios, True, None

            datos_p_limpio = datos_limpios.get(pid, datos_p)
            pid_destino = pid
            if proteger_existente:
                from core.ia_entidades_dedup import buscar_personaje_canonico, normalizar_slug_entidad
                if pid not in datos:
                    canon_pid = buscar_personaje_canonico(
                        normalizar_slug_entidad(pid),
                        str(datos_p_limpio.get("nombre_mostrar") or ""),
                        list(datos_p_limpio.get("alias") or []),
                        datos,
                        permitir_difuso=False,
                        genero=datos_p_limpio.get("genero"),
                    )
                    if canon_pid and canon_pid in datos:
                        pid_destino = canon_pid
            if pid_destino in datos and proteger_existente:
                existente = datos[pid_destino]
                alias_lista = list(existente.get("alias", []))
                vistos_low = {str(x).strip().lower() for x in alias_lista if str(x).strip()}
                vistos_norm = {normalizar_slug_entidad(x) for x in alias_lista if normalizar_slug_entidad(x)}
                for a in datos_p_limpio.get("alias", []):
                    a_str = str(a).strip()
                    a_norm = normalizar_slug_entidad(a_str)
                    if a_str and a_str.lower() not in vistos_low and (not a_norm or a_norm not in vistos_norm):
                        alias_lista.append(a_str)
                        vistos_low.add(a_str.lower())
                        if a_norm:
                            vistos_norm.add(a_norm)
                existente["alias"] = sorted(alias_lista)
                fusionar_visual_personaje(existente, datos_p_limpio, permitir_reemplazar_atuendo=True)
                if not existente.get("nombre_mostrar") and datos_p_limpio.get("nombre_mostrar"):
                    existente["nombre_mostrar"] = datos_p_limpio["nombre_mostrar"]
            else:
                datos[pid] = datos_p_limpio

            datos, _ = DescubridorOffline.purgar_entidades_polucionadas(datos)
            datos, _ = DescubridorOffline.deduplicar_paleta_colores(datos)
            return datos, True, None

        leer_y_actualizar_json_atomico(db_file, lock_file, _mutador, default_factory=dict)

    def vincular_alias_personaje(self, slug: str, pid: str, nuevo_alias: str) -> Optional[List[str]]:
        """Vincula un alias nuevo al personaje especificado de forma atómica bajo un único lock."""
        novel_dir = self._get_novel_dir(slug, crear=False)
        if not novel_dir.exists():
            return None
        db_file, lock_file = novel_dir / "db_personajes.json", novel_dir / "db_personajes.json.lock"

        def _mutador(raw: Any) -> Tuple[Dict[str, Any], bool, Optional[List[str]]]:
            datos = dict(raw) if isinstance(raw, dict) else {}
            if pid not in datos or not isinstance(datos[pid], dict):
                return datos, False, None
            alias_actuales = list(datos[pid].get("alias", []))
            if nuevo_alias.lower() not in [str(a).lower() for a in alias_actuales]:
                alias_actuales.append(nuevo_alias)
                datos[pid]["alias"] = alias_actuales
                return datos, True, alias_actuales
            return datos, False, alias_actuales

        return leer_y_actualizar_json_atomico(db_file, lock_file, _mutador, default_factory=dict)

    def eliminar_personaje(self, slug: str, pid: str) -> bool:
        novel_dir = self._get_novel_dir(slug, crear=False)
        if not novel_dir.exists():
            return False
        db_file, lock_file = novel_dir / "db_personajes.json", novel_dir / "db_personajes.json.lock"

        def _mutador(raw: Any) -> Tuple[Dict[str, Any], bool, bool]:
            datos = dict(raw) if isinstance(raw, dict) else {}
            if pid in datos:
                del datos[pid]
                return datos, True, True
            return datos, False, False

        return leer_y_actualizar_json_atomico(db_file, lock_file, _mutador, default_factory=dict)

    # =========================================================================
    # SITIOS, SISTEMAS, METADATA Y DELEGACIÓN DE CACHE
    # =========================================================================

    def leer_sitios_y_sistemas(self, slug: str) -> Dict[str, Any]:
        return leer_sitios_y_sistemas_atomico(self._get_novel_dir, self.leer_metadata, slug)

    def guardar_sitios_y_sistemas(self, slug: str, datos: Dict[str, Any]) -> None:
        guardar_sitios_y_sistemas_atomico(self._get_novel_dir, slug, datos)

    def actualizar_o_crear_sitio(
        self, slug: str, sid: str, datos_s: Dict[str, Any], proteger_existente: bool = False
    ) -> bool:
        return actualizar_o_crear_sitio_atomico(self._get_novel_dir, slug, sid, datos_s, proteger_existente=proteger_existente)

    def eliminar_sitio(self, slug: str, sid: str) -> bool:
        return eliminar_sitio_atomico(self._get_novel_dir, slug, sid)

    def actualizar_o_crear_caja(self, slug: str, cid: str, datos_c: Dict[str, Any]) -> None:
        actualizar_o_crear_caja_atomico(self._get_novel_dir, slug, cid, datos_c)

    def eliminar_caja(self, slug: str, cid: str) -> bool:
        return eliminar_caja_atomico(self._get_novel_dir, slug, cid)

    def actualizar_o_crear_rango(
        self, slug: str, rid: str, datos_r: Dict[str, Any], proteger_existente: bool = False
    ) -> bool:
        return actualizar_o_crear_rango_atomico(self._get_novel_dir, slug, rid, datos_r, proteger_existente=proteger_existente)

    def eliminar_rango(self, slug: str, rid: str) -> bool:
        return eliminar_rango_atomico(self._get_novel_dir, slug, rid)

    def actualizar_o_crear_termino(
        self, slug: str, tid: str, datos_t: Dict[str, Any], proteger_existente: bool = False
    ) -> bool:
        return actualizar_o_crear_termino_atomico(self._get_novel_dir, slug, tid, datos_t, proteger_existente=proteger_existente)

    def eliminar_termino(self, slug: str, tid: str) -> bool:
        return eliminar_termino_atomico(self._get_novel_dir, slug, tid)

    def leer_metadata(self, slug: str) -> Dict[str, Any]:
        novel_dir = self._get_novel_dir(slug, crear=False)
        if not novel_dir.exists():
            return {}
        return self._leer_json_con_lock(novel_dir / "metadata.json", novel_dir / "metadata.json.lock")

    def guardar_metadata(self, slug: str, datos: Dict[str, Any]) -> None:
        novel_dir = self._get_novel_dir(slug, crear=True)
        self._guardar_json_atomico(novel_dir / "metadata.json", novel_dir / "metadata.json.lock", datos)

    def actualizar_metadata(
        self, slug: str, mutador_fn: Callable[[Dict[str, Any]], Tuple[Dict[str, Any], bool, Any]]
    ) -> Any:
        novel_dir = self._get_novel_dir(slug, crear=True)
        return leer_y_actualizar_json_atomico(novel_dir / "metadata.json", novel_dir / "metadata.json.lock", mutador_fn, default_factory=dict)

    def obtener_entidades_cache(self, slug: str, hash_key: str) -> Optional[List[Dict[str, Any]]]:
        return self._cache_gestor.obtener_entidades_cache(slug, hash_key)

    def guardar_entidades_cache(self, slug: str, hash_key: str, entidades: List[Dict[str, Any]]) -> None:
        self._cache_gestor.guardar_entidades_cache(slug, hash_key, entidades)

    def leer_propuestas_entidades(self, slug: str) -> List[Dict[str, Any]]:
        return self._cache_gestor.leer_propuestas_entidades(slug)

    def guardar_propuestas_entidades(self, slug: str, propuestas: List[Dict[str, Any]]) -> None:
        self._cache_gestor.guardar_propuestas_entidades(slug, propuestas)

    def actualizar_propuestas_entidades(
        self, slug: str, mutador_fn: Callable[[List[Dict[str, Any]]], Tuple[List[Dict[str, Any]], bool, Any]]
    ) -> Any:
        return self._cache_gestor.actualizar_propuestas_entidades(slug, mutador_fn)

    def _traducir_parrafo_ingles(self, texto: str) -> str:
        return traducir_parrafo_ingles_sync(texto)

    @property
    def ultimo_cache_schema_version(self) -> Optional[str]:
        return self._cache_gestor.ultimo_cache_schema_version

    @property
    def ultimo_cache_schema_stale(self) -> bool:
        return self._cache_gestor.ultimo_cache_schema_stale

    @property
    def ultimo_cache_meta(self) -> Tuple[Optional[str], str]:
        return self._cache_gestor.ultimo_cache_meta

    def obtener_traduccion_cache(
        self, slug: str, hash_key: str, tier: Optional[str] = None,
        tier_requerido: Optional[str] = None, nombre_capitulo: Optional[str] = None,
        texto_referencia: Optional[str] = None, requerir_schema_actual: bool = False,
    ) -> Optional[str]:
        return self._cache_gestor.obtener_traduccion_cache(
            slug, hash_key, tier=tier, tier_requerido=tier_requerido,
            nombre_capitulo=nombre_capitulo, texto_referencia=texto_referencia,
            requerir_schema_actual=requerir_schema_actual,
        )

    def obtener_tier_traduccion_cache(self, slug: str, hash_key: str) -> Optional[str]:
        return self._cache_gestor.obtener_tier_traduccion_cache(slug, hash_key)

    def guardar_traduccion_cache(
        self, slug: str, hash_key: str, texto_traducido: str, tier: str = "fallback",
        prompt_schema_version: Optional[str] = PROMPT_SCHEMA_VERSION,
        origen_proveedor: Optional[str] = None,
        modelo_efectivo: Optional[str] = None,
    ) -> None:
        self._cache_gestor.guardar_traduccion_cache(
            slug, hash_key, texto_traducido, tier=tier, prompt_schema_version=prompt_schema_version,
            origen_proveedor=origen_proveedor, modelo_efectivo=modelo_efectivo,
        )

    def consolidar_cache_traduccion(self, slug: str, hashes_validos: Optional[Set[str]] = None) -> int:
        return self._cache_gestor.consolidar_cache_traduccion(slug, hashes_validos=hashes_validos)
