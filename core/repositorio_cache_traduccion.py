"""
Gestor de caché de traducciones (.cache_traduccion/) y propuestas de entidades con FileLock atómico.
"""

import logging
import os
import re
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from filelock import FileLock

from core.cache_traduccion_meta import MODELO_CACHE_LEGADO, normalizar_origen_cache_escritura, resolver_origen_cache_lectura
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_terminos_y_cache import GestorTerminosYCache
from core.repositorio_cache_curacion import (
    PATRON_CRIATURA_GENERICA_CAPITALIZADA,
    PATRON_INSTITUCION_INGLES_SIN_TRADUCIR,
    PATRON_PARRAFO_INGLES_SIN_TRADUCIR,
    PATRON_SPANGLISH_INSTITUCION_INVERTIDA,
    aplicar_curacion_memoria,
    traducir_parrafo_ingles_sync,
)
from core.repositorio_io import (
    guardar_json_atomico,
    leer_json_con_lock,
    leer_y_actualizar_json_atomico,
)
from core.sanitizador_literario import SanitizadorLiterario
from core.seguridad_rutas import resolver_directorio_novela, validar_hash_hex

logger = logging.getLogger("NovelaViva.CacheTraduccion")
_ERRORES_LONGITUD_CONSULTA = ("SE HA EXCEDIDO EL LIMITE DE LONGITUD DE CONSULTA", "EXCEDIDO EL LIMITE DE LONGITUD", "QUERY LENGTH LIMIT")

__all__ = [
    "GestorCacheTraduccion",
    "PATRON_CRIATURA_GENERICA_CAPITALIZADA",
    "PATRON_INSTITUCION_INGLES_SIN_TRADUCIR",
    "PATRON_PARRAFO_INGLES_SIN_TRADUCIR",
    "PATRON_SPANGLISH_INSTITUCION_INVERTIDA",
]


class GestorCacheTraduccion:
    """Gestiona almacenamiento thread-safe y recuperación de traducciones y propuestas en caché."""

    def __init__(
        self,
        biblioteca_path: Path,
        traducir_parrafo_fn: Optional[Callable[[str], str]] = None,
    ) -> None:
        self.biblioteca_path = Path(biblioteca_path)
        self._traducir_parrafo_fn = traducir_parrafo_fn
        self._estado_local = threading.local()

    @property
    def ultimos_parrafos_curados_memoria(self) -> int:
        return int(getattr(self._estado_local, "ultimos_parrafos_curados_memoria", 0))

    @ultimos_parrafos_curados_memoria.setter
    def ultimos_parrafos_curados_memoria(self, val: int) -> None:
        self._estado_local.ultimos_parrafos_curados_memoria = int(val)

    @property
    def ultimo_cache_schema_version(self) -> Optional[str]:
        return getattr(self._estado_local, "ultimo_cache_schema_version", None)

    @ultimo_cache_schema_version.setter
    def ultimo_cache_schema_version(self, val: Optional[str]) -> None:
        self._estado_local.ultimo_cache_schema_version = val

    @property
    def ultimo_cache_schema_stale(self) -> bool:
        return bool(getattr(self._estado_local, "ultimo_cache_schema_stale", False))

    @ultimo_cache_schema_stale.setter
    def ultimo_cache_schema_stale(self, val: bool) -> None:
        self._estado_local.ultimo_cache_schema_stale = bool(val)

    @property
    def ultimo_cache_meta(self) -> Tuple[Optional[str], str]:
        return getattr(self._estado_local, "ultimo_cache_meta", (None, MODELO_CACHE_LEGADO))

    @ultimo_cache_meta.setter
    def ultimo_cache_meta(self, val: Tuple[Optional[str], str]) -> None:
        self._estado_local.ultimo_cache_meta = val

    def _get_novel_dir(self, slug: str, crear: bool = False) -> Path:
        return resolver_directorio_novela(self.biblioteca_path, slug, debe_existir=False, crear=crear)

    def _traducir_parrafo_ingles(self, texto: str) -> str:
        if self._traducir_parrafo_fn is not None:
            return self._traducir_parrafo_fn(texto)
        return traducir_parrafo_ingles_sync(texto)

    def _aplicar_curacion_memoria(self, texto: str, es_slot_gemini: bool, cache_dir: Path, hash_key: str) -> str:
        """Aplica curación en memoria retornando el texto y actualizando el contador thread-local."""
        curado, conteo = aplicar_curacion_memoria(
            texto, es_slot_gemini, cache_dir, hash_key, traducir_parrafo_fn=self._traducir_parrafo_ingles
        )
        self.ultimos_parrafos_curados_memoria = conteo
        return curado

    def _aplicar_curacion_memoria_con_conteo(
        self, texto: str, es_slot_gemini: bool, cache_dir: Path, hash_key: str
    ) -> Tuple[str, int]:
        return aplicar_curacion_memoria(
            texto, es_slot_gemini, cache_dir, hash_key, traducir_parrafo_fn=self._traducir_parrafo_ingles
        )

    def obtener_entidades_cache(self, slug: str, hash_key: str) -> Optional[List[Dict[str, Any]]]:
        hash_key = validar_hash_hex(hash_key)
        cache_dir = self._get_novel_dir(slug, crear=False) / ".cache_traduccion"
        for cf in (cache_dir / f"{hash_key}_entidades.json", cache_dir / f"{hash_key}_entidades_fallback.json"):
            if cf.exists():
                try:
                    datos = leer_json_con_lock(cf, cf.with_suffix(".json.lock"), timeout=5.0, default=None)
                    if isinstance(datos, list):
                        return datos
                except Exception as err:
                    logger.warning(f"Error al leer caché de entidades {cf}: {err}")
        return None

    def guardar_entidades_cache(self, slug: str, hash_key: str, entidades: List[Dict[str, Any]]) -> None:
        hash_key = validar_hash_hex(hash_key)
        cache_dir = self._get_novel_dir(slug, crear=True) / ".cache_traduccion"
        cache_dir.mkdir(parents=True, exist_ok=True)
        guardar_json_atomico(cache_dir / f"{hash_key}_entidades.json", cache_dir / f"{hash_key}_entidades.json.lock", entidades)

    def leer_propuestas_entidades(self, slug: str) -> List[Dict[str, Any]]:
        novel_dir = self._get_novel_dir(slug, crear=False)
        prop_file = novel_dir / "entidades_propuestas.json"
        if not prop_file.exists():
            return []
        try:
            data = leer_json_con_lock(prop_file, novel_dir / "entidades_propuestas.json.lock", timeout=5.0, default=[])
            return data if isinstance(data, list) else []
        except Exception as err:
            logger.warning(f"Error al leer propuestas de entidades en {slug}: {err}")
            return []

    def guardar_propuestas_entidades(self, slug: str, propuestas: List[Dict[str, Any]]) -> None:
        novel_dir = self._get_novel_dir(slug, crear=True)
        guardar_json_atomico(novel_dir / "entidades_propuestas.json", novel_dir / "entidades_propuestas.json.lock", propuestas)

    def actualizar_propuestas_entidades(
        self,
        slug: str,
        mutador_fn: Callable[[List[Dict[str, Any]]], Tuple[List[Dict[str, Any]], bool, Any]],
    ) -> Any:
        novel_dir = self._get_novel_dir(slug, crear=True)
        prop_file = novel_dir / "entidades_propuestas.json"
        lock_file = novel_dir / "entidades_propuestas.json.lock"

        def _adapt(raw: Any) -> Tuple[List[Dict[str, Any]], bool, Any]:
            lista = list(raw) if isinstance(raw, list) else []
            return mutador_fn(lista)

        return leer_y_actualizar_json_atomico(prop_file, lock_file, _adapt, default_factory=list)

    def _buscar_candidato_por_capitulo(self, cache_dir: Path, num_cap: str) -> Optional[Path]:
        for g_file in sorted(cache_dir.glob("*_gemini.json"), key=lambda f: f.stat().st_size, reverse=True):
            try:
                datos = leer_json_con_lock(g_file, g_file.with_suffix(".json.lock"), timeout=3.0, default={})
                g_txt = datos.get("texto_traducido", "") if isinstance(datos, dict) else ""
                if re.match(rf'^(?:#+\s*)?(?:Cap[íi]tulo|Chapter)\s+{re.escape(num_cap)}\b', g_txt.strip(), re.IGNORECASE):
                    return g_file
            except Exception as err:
                logger.warning(f"Error inspeccionando candidato de caché {g_file.name}: {err}")
        return None

    def obtener_traduccion_cache(
        self, slug: str, hash_key: str, tier: Optional[str] = None,
        tier_requerido: Optional[str] = None, nombre_capitulo: Optional[str] = None,
        texto_referencia: Optional[str] = None, requerir_schema_actual: bool = False,
    ) -> Optional[str]:
        """Recupera una traducción en caché según el tier con curación atómica e inmunidad de hash."""
        self.ultimo_cache_schema_version = None
        self.ultimo_cache_schema_stale = False
        self.ultimo_cache_meta = (None, MODELO_CACHE_LEGADO)
        hash_key = validar_hash_hex(hash_key)
        tier_efectivo = tier_requerido if tier_requerido is not None else tier
        cache_dir = self._get_novel_dir(slug, crear=False) / ".cache_traduccion"
        if not cache_dir.exists():
            return None

        candidatos: List[Path] = []
        if tier_efectivo == "gemini":
            candidatos.append(cache_dir / f"{hash_key}_gemini.json")
        elif tier_efectivo == "fallback":
            candidatos.append(cache_dir / f"{hash_key}_fallback.json")
        else:
            candidatos.extend([cache_dir / f"{hash_key}_gemini.json", cache_dir / f"{hash_key}_fallback.json", cache_dir / f"{hash_key}.json"])

        num_cap: Optional[str] = None
        if nombre_capitulo:
            m_nom = re.search(r'\d+', str(nombre_capitulo))
            num_cap = m_nom.group(0) if m_nom else None
        if not num_cap and texto_referencia:
            m_ref = re.search(r'(?:#{1,6}\s*)?(?:Cap[íi]tulo|Chapter)\s*(\d+)\b', str(texto_referencia)[:300], re.IGNORECASE)
            num_cap = m_ref.group(1) if m_ref else None

        if not any(c.exists() for c in candidatos) and tier_efectivo != "fallback" and num_cap:
            g_match = self._buscar_candidato_por_capitulo(cache_dir, num_cap)
            if g_match:
                candidatos.append(g_match)
                logger.info(f"[Zero-Cost Shield] Cache Hash Immunity: Capítulo {num_cap} recuperado desde {g_match.name}")

        for cache_file in candidatos:
            if not cache_file.exists():
                continue
            try:
                datos = leer_json_con_lock(cache_file, cache_file.with_suffix(".json.lock"), timeout=5.0, default={})
                texto = datos.get("texto_traducido") if isinstance(datos, dict) else None
                if not texto or not texto.strip():
                    continue
                texto_norm = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode('ascii').upper()
                es_corrupta = any(k in texto_norm for k in _ERRORES_LONGITUD_CONSULTA)
                es_truncada = bool(texto_referencia and len(str(texto_referencia).strip()) >= 300 and len(texto.strip()) < int(len(str(texto_referencia).strip()) * 0.45))
                if es_corrupta or es_truncada:
                    logger.warning(f"[Zero-Cost Shield] Purgando caché inválida: {cache_file.name}")
                    with FileLock(str(cache_file.with_suffix(".json.lock")), timeout=5.0):
                        cache_file.unlink(missing_ok=True)
                    continue

                if nombre_capitulo and num_cap and not re.match(rf'^(?:#+\s*)?(?:Cap[íi]tulo|Chapter)\s+{re.escape(num_cap)}\b', texto.strip(), re.IGNORECASE):
                    g_match = self._buscar_candidato_por_capitulo(cache_dir, num_cap)
                    if g_match:
                        g_datos = leer_json_con_lock(g_match, g_match.with_suffix(".json.lock"), timeout=5.0, default={})
                        if isinstance(g_datos, dict):
                            datos = g_datos
                            cache_file, texto = g_match, g_datos.get("texto_traducido", texto)

                schema_ver_raw = datos.get("prompt_schema_version") if isinstance(datos, dict) else None
                schema_ver = str(schema_ver_raw) if schema_ver_raw is not None else None
                es_stale = schema_ver != PROMPT_SCHEMA_VERSION
                if requerir_schema_actual and es_stale:
                    logger.info(f"[CacheSchema] Caché obsoleta ({schema_ver or 'legacy'} != {PROMPT_SCHEMA_VERSION}) omitida: {cache_file.name}")
                    continue

                self.ultimo_cache_schema_version = schema_ver
                self.ultimo_cache_schema_stale = es_stale
                orig, es_gemini = texto, cache_file.name.endswith("_gemini.json")
                self.ultimo_cache_meta = resolver_origen_cache_lectura(datos, es_gemini)
                texto, conteo = self._aplicar_curacion_memoria_con_conteo(texto, es_gemini, cache_dir, hash_key)
                self.ultimos_parrafos_curados_memoria = conteo
                target_hash = re.sub(r'_(?:gemini|fallback)\.json$', '', cache_file.name)
                if texto != orig and slug:
                    try:
                        orig_prov, mod_ef = self.ultimo_cache_meta
                        self.guardar_traduccion_cache(
                            slug, target_hash, texto, tier="gemini" if es_gemini else "fallback",
                            prompt_schema_version=schema_ver, origen_proveedor=orig_prov,
                            modelo_efectivo=None if mod_ef == MODELO_CACHE_LEGADO else mod_ef,
                        )
                    except Exception as err:
                        logger.warning(f"No se pudo persistir caché curada ({target_hash}): {err}")
                return texto
            except Exception as err:
                logger.warning(f"Error al leer caché {cache_file}: {err}")
        return None

    def obtener_tier_traduccion_cache(self, slug: str, hash_key: str) -> Optional[str]:
        hash_key = validar_hash_hex(hash_key)
        cache_dir = self._get_novel_dir(slug, crear=False) / ".cache_traduccion"
        if (cache_dir / f"{hash_key}_gemini.json").exists():
            return "gemini"
        if (cache_dir / f"{hash_key}_fallback.json").exists() or (cache_dir / f"{hash_key}.json").exists():
            return "fallback"
        return None

    def guardar_traduccion_cache(
        self, slug: str, hash_key: str, texto_traducido: str, tier: str = "fallback",
        prompt_schema_version: Optional[str] = PROMPT_SCHEMA_VERSION,
        origen_proveedor: Optional[str] = None, modelo_efectivo: Optional[str] = None,
    ) -> None:
        """Almacena la traducción bajo FileLock con versión de esquema sin sobreescribir Gemini con Fallback."""
        hash_key = validar_hash_hex(hash_key)
        cache_dir = self._get_novel_dir(slug, crear=True) / ".cache_traduccion"
        cache_dir.mkdir(parents=True, exist_ok=True)

        norm = unicodedata.normalize('NFKD', texto_traducido).encode('ascii', 'ignore').decode('ascii').upper() if texto_traducido else ""
        if any(k in norm for k in _ERRORES_LONGITUD_CONSULTA):
            logger.warning(f"[Zero-Cost Shield] Bloqueado guardado de caché corrupta ({hash_key}).")
            return

        tier_canonico = "gemini" if tier == "gemini" else "fallback"
        if tier_canonico == "fallback" and (cache_dir / f"{hash_key}_gemini.json").exists():
            return

        cache_file = cache_dir / f"{hash_key}_{tier_canonico}.json"
        lock_file = cache_dir / f"{hash_key}_{tier_canonico}.json.lock"
        datos: Dict[str, Any] = {
            "tier": tier_canonico,
            "hash": hash_key,
            "texto_traducido": texto_traducido,
            "timestamp": time.time(),
        }
        if prompt_schema_version is not None:
            datos["prompt_schema_version"] = str(prompt_schema_version)
        datos.update(normalizar_origen_cache_escritura(origen_proveedor, modelo_efectivo))
        try:
            guardar_json_atomico(cache_file, lock_file, datos, timeout=10.0)
        except Exception as err:
            logger.warning(f"Error al guardar caché {cache_file}: {err}")

    def consolidar_cache_traduccion(self, slug: str, hashes_validos: Optional[Set[str]] = None) -> int:
        """Consolida la caché en .cache_traduccion/ bajo lock de directorio."""
        novel_dir = self._get_novel_dir(slug, crear=False)
        cache_dir = novel_dir / ".cache_traduccion"
        if not cache_dir.exists():
            return 0

        if hashes_validos is None:
            hashes_validos = set()
            raw_dir = novel_dir / "capitulos_crudos"
            if raw_dir.exists():
                for raw_f in raw_dir.glob("*.txt"):
                    try:
                        t_raw = raw_f.read_text(encoding="utf-8")
                        t_seg = SanitizadorLiterario.segmentar_bloques_narrativos(SanitizadorLiterario.limpiar_ruido_scraper(t_raw))
                        hashes_validos.add(GestorTerminosYCache.calcular_hash_capitulo(t_seg))
                        hashes_validos.add(GestorTerminosYCache.calcular_hash_capitulo(t_seg, nombre_capitulo=raw_f.stem))
                    except OSError as err:
                        logger.debug(f"No se pudo leer capítulo crudo '{raw_f.name}' en consolidación de caché: {err}")

        archivos_eliminados = 0
        try:
            with FileLock(str(cache_dir / ".consolidacion.lock"), timeout=10.0):
                for f in list(cache_dir.glob("*.json")):
                    stem = f.stem
                    if not (stem.endswith("_gemini") or stem.endswith("_fallback") or stem.endswith("_entidades")):
                        fb_slot, gem_slot = cache_dir / f"{stem}_fallback.json", cache_dir / f"{stem}_gemini.json"
                        if not fb_slot.exists() and not gem_slot.exists():
                            os.replace(f, fb_slot)
                        else:
                            f.unlink()
                            archivos_eliminados += 1
                    elif hashes_validos and not (stem.endswith("_gemini") or stem.endswith("_entidades") or stem.endswith("_entidades_fallback")):
                        if stem.rsplit("_", 1)[0] not in hashes_validos:
                            f.unlink()
                            archivos_eliminados += 1
        except Exception as err:
            logger.warning(f"Error durante consolidación de caché en {slug}: {err}")
        return archivos_eliminados
