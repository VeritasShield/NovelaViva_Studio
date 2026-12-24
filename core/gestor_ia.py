"""
NovelaViva Studio - Gestor IA Multi-Tier (Gemini & Fallback Gratuito)
====================================================================
Fachada thread-safe y orquestador multi-proveedor para traducción, enriquecimiento
y descubrimiento de entidades preservando el Zero-Cost Shield ($0 COP).
"""

from collections import OrderedDict
import logging
from pathlib import Path
import threading
from typing import Any, Dict, List, Optional, Set, Tuple

from core.ia_atribucion_huerfanos import (
    atribuir_dialogos_huerfanos,
    traducir_o_limpiar_transcripcion,
)
from core.ia_circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerOpenError,
    CircuitState,
    GeminiTraduccionError,
    GestorIAError,
    NotaEditor,
    NuevaEntidad,
)
from core.ia_cliente_gemini import (
    async_consultar_gemini,
    async_descubrir_entidades_gemini,
    async_traducir_lote_literario,
    esperar_pacing_clave,
    extraer_claves_api,
    obtener_modelo_gemini_valido,
)
from core.fx_repositorio_novela import obtener_catalogo_fx_prompt_novela
from core.ia_descubrimiento_offline import DescubridorOffline
from core.ia_gemini_config import MODELO_GEMINI_DEFECTO, PROMPT_SCHEMA_VERSION, resolver_modo_descubrimiento_entidades
from core.ia_gemini_diagnostico import (
    formatear_excepcion_segura,
    obtener_modelos_fallback_gemini,
    resolver_timeouts_gemini,
)
from core.ia_gemini_prompt import (
    formatear_micro_glosario_estructurado,
    resolver_max_notas_editor,
    resolver_max_vinetas_svg,
    resolver_thinking_budget,
)
from core.repositorio_global import repositorio_global
from core.ia_terminos_y_cache import GestorTerminosYCache
from core.ia_traductor_gratuito import async_traducir_lote_gratuito
from core.gestor_ia_orquestador import (
    async_traducir_capitulo_orquestado,
    ejecutar_corutina_sync,
    extraer_conocidos_entidades,
    guardar_traduccion_cache_gestor,
    obtener_traduccion_cache_gestor,
    persistir_personaje_entidad,
    persistir_sitio_entidad,
)
from core.repositorio_cache_traduccion import GestorCacheTraduccion

logger = logging.getLogger("NovelaViva.GestorIA")


class GestorIA:
    """Orquestador thread-safe de traducción, descubrimiento y persistencia literaria."""

    def __init__(
        self, config: Dict[str, Any], prompts: Optional[Dict[str, Any]] = None,
        repositorio: Optional[Any] = None, biblioteca_path: Optional[Path] = None
    ) -> None:
        self.config = config
        self.ia_config: Dict[str, Any] = self.config.get("ia", {})
        self.prompts = prompts or self.config.get("prompts", {})
        self.repositorio = repositorio
        self._biblioteca_path: Optional[Path] = biblioteca_path
        if not self.repositorio and self._biblioteca_path:
            from core.repositorio_novela import RepositorioNovela
            self.repositorio = RepositorioNovela(self._biblioteca_path)

        self.provider: str = self.ia_config.get("provider", "gemini")
        gemini_cfg = self.ia_config.get("gemini", {}) if isinstance(self.ia_config.get("gemini"), dict) else {}
        self.modelo_gemini: str = gemini_cfg.get("model") or self.ia_config.get("model", MODELO_GEMINI_DEFECTO)
        self.fallback_offline: bool = bool(self.ia_config.get("fallback_to_offline", self.ia_config.get("fallback_offline", True)))
        self.circuit_breaker = CircuitBreaker(failure_threshold=self.ia_config.get("circuit_breaker_threshold", 3), recovery_timeout=self.ia_config.get("circuit_breaker_timeout", 60.0))
        self._lock = threading.RLock()
        self._estado_local = threading.local()
        self._pacing_claves: Dict[str, float] = {}
        self._indice_clave_actual: int = 0
        self.timeout_traduccion, self.timeout_fast_scan = resolver_timeouts_gemini(self.ia_config, self.config)
        self.prompt_descubrir_entidades_template: str = self.prompts.get("descubrir_entidades", "{conocidos_json}\n{texto}")
        self._cache_traduccion: OrderedDict[str, str] = OrderedDict()
        self._cache_schema_versions: Dict[str, Optional[str]] = {}
        self._terminos_cache_mgr = GestorTerminosYCache()

    @property
    def ultimo_error_gemini(self) -> Optional[str]:
        return getattr(self._estado_local, "ultimo_error_gemini", None)

    @ultimo_error_gemini.setter
    def ultimo_error_gemini(self, valor: Optional[str]) -> None:
        self._estado_local.ultimo_error_gemini = valor

    @property
    def ultimo_reporte_traduccion(self) -> Dict[str, Any]:
        rep = getattr(self._estado_local, "ultimo_reporte_traduccion", None)
        if rep is None:
            return {}
        return rep

    @ultimo_reporte_traduccion.setter
    def ultimo_reporte_traduccion(self, valor: Dict[str, Any]) -> None:
        self._estado_local.ultimo_reporte_traduccion = valor

    @property
    def ultimo_cache_schema_version(self) -> Optional[str]:
        return getattr(self._estado_local, "ultimo_cache_schema_version", None)

    @ultimo_cache_schema_version.setter
    def ultimo_cache_schema_version(self, valor: Optional[str]) -> None:
        self._estado_local.ultimo_cache_schema_version = valor

    @property
    def ultimo_cache_schema_stale(self) -> bool:
        return bool(getattr(self._estado_local, "ultimo_cache_schema_stale", False))

    @ultimo_cache_schema_stale.setter
    def ultimo_cache_schema_stale(self, valor: bool) -> None:
        self._estado_local.ultimo_cache_schema_stale = bool(valor)

    @property
    def ultimos_deltas_entidades(self) -> Dict[str, int]:
        return dict(getattr(self._estado_local, "ultimos_deltas_entidades", None) or {})

    @ultimos_deltas_entidades.setter
    def ultimos_deltas_entidades(self, valor: Dict[str, int]) -> None:
        self._estado_local.ultimos_deltas_entidades = dict(valor or {})

    @property
    def modo_descubrimiento_entidades(self) -> str:
        return resolver_modo_descubrimiento_entidades(config=self.config, ia_config=self.ia_config)

    @property
    def biblioteca_path(self) -> Optional[Path]:
        return self._biblioteca_path

    @biblioteca_path.setter
    def biblioteca_path(self, valor: Path) -> None:
        self._biblioteca_path = valor
        if valor:
            from core.repositorio_novela import RepositorioNovela
            self.repositorio = RepositorioNovela(valor)

    @property
    def proveedor_activo_traduccion(self) -> str:
        prov = self.ia_config.get("provider", self.provider)
        claves = self._extraer_claves_api()
        return "gemini" if (prov == "gemini" and bool(claves)) else "free_httpx"

    def _extraer_claves_api(self: Any = None, api_key_raw: Optional[str] = None) -> List[str]:
        if isinstance(self, str) or not hasattr(self, "ia_config"):
            return extraer_claves_api(api_key_raw=self if isinstance(self, str) else api_key_raw)
        return extraer_claves_api(api_key_raw=api_key_raw, ia_config=self.ia_config, config=self.config)

    def _obtener_modelo_gemini_valido(self) -> str:
        return obtener_modelo_gemini_valido(cfg_model=self.modelo_gemini, ia_config=self.ia_config, config=self.config)

    def _obtener_modelos_fallback_gemini(self) -> Optional[List[str]]:
        return obtener_modelos_fallback_gemini(self.ia_config)

    async def _esperar_pacing_clave(self, clave: str, segundos: float = 4.0) -> None:
        with self._lock:
            pacing_copia = self._pacing_claves
        await esperar_pacing_clave(clave, pacing_copia, segundos=segundos)

    def _generar_css_alias(self, pid: str) -> str:
        return DescubridorOffline.generar_css_alias(pid)

    def blindar_terminos(self, texto: str, terminos_protegidos: List[str]) -> Tuple[str, Dict[str, str]]:
        return self._terminos_cache_mgr.blindar_terminos(texto, terminos_protegidos)

    def restaurar_terminos(self, texto_traducido: str, token_a_termino: Dict[str, str]) -> str:
        return self._terminos_cache_mgr.restaurar_terminos(texto_traducido, token_a_termino)

    def calcular_hash_traduccion(self, texto_crudo: str, db_personajes: Optional[Dict[str, Any]] = None, db_sitios: Optional[Dict[str, Any]] = None) -> str:
        return self._terminos_cache_mgr.calcular_hash_traduccion(texto_crudo, db_personajes, db_sitios)

    def dividir_en_lotes(self, texto: str, max_chars: int = 30000) -> List[str]:
        return self._terminos_cache_mgr.dividir_en_lotes(texto, max_chars)

    def extraer_micro_glosario(self, texto_o_dbp: Any, db_personajes_o_dbs: Any = None, db_sitios: Optional[Dict[str, Any]] = None) -> Any:
        if isinstance(texto_o_dbp, dict) and db_sitios is None:
            return self._terminos_cache_mgr.extraer_micro_glosario("", texto_o_dbp, db_personajes_o_dbs)
        return self._terminos_cache_mgr.extraer_micro_glosario(texto_o_dbp, db_personajes_o_dbs, db_sitios)

    def formatear_micro_glosario_estructurado(
        self, texto: str, db_personajes: Optional[Dict[str, Any]] = None, db_sitios: Optional[Dict[str, Any]] = None
    ) -> Tuple[str, Dict[str, Any]]:
        return formatear_micro_glosario_estructurado(texto, db_personajes, db_sitios)

    def _obtener_traduccion_cache(self, cache_key: str, slug: Optional[str] = None, biblioteca_path: Optional[Path] = None, tier: Optional[str] = "gemini", texto_referencia: str = "", nombre_capitulo: Optional[str] = None, requerir_schema_actual: bool = False) -> Optional[str]:
        return obtener_traduccion_cache_gestor(self, cache_key, slug=slug, biblioteca_path=biblioteca_path, tier=tier, texto_referencia=texto_referencia, nombre_capitulo=nombre_capitulo, requerir_schema_actual=requerir_schema_actual)

    def _guardar_traduccion_cache(self, cache_key: str, texto_traducido: str, slug: Optional[str] = None, biblioteca_path: Optional[Path] = None, tier: str = "gemini", nombre_capitulo: Optional[str] = None, prompt_schema_version: Optional[str] = PROMPT_SCHEMA_VERSION) -> None:
        guardar_traduccion_cache_gestor(self, cache_key, texto_traducido, slug=slug, biblioteca_path=biblioteca_path, tier=tier, nombre_capitulo=nombre_capitulo, prompt_schema_version=prompt_schema_version)

    def _asignar_arquetipo_personaje(self, nombre: str, contexto: str = "") -> Dict[str, str]:
        return DescubridorOffline.asignar_arquetipo_unico(nombre, contexto, set(), set())

    def _descubrir_entidades_offline(self, texto: str, conocidos: Set[str], db_personajes: Optional[Dict[str, Any]] = None) -> List[NuevaEntidad]:
        return DescubridorOffline.descubrir_entidades_offline(texto, conocidos, db_personajes=db_personajes)

    def descubrir_sitios_y_sistemas_offline(self, texto: str, db_sitios: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        return DescubridorOffline.descubrir_sitios_y_sistemas_offline(texto, db_sitios)

    def generar_notas_editor(self, texto_o_elementos: Any, num_notas: int = 2) -> List[NotaEditor]:
        return DescubridorOffline.generar_notas_editor(texto_o_elementos, num_notas=num_notas)

    def _extraer_conocidos(self, db_personajes: Dict[str, Any], db_sitios: Dict[str, Any]) -> Set[str]:
        return extraer_conocidos_entidades(db_personajes, db_sitios)

    async def async_consultar_gemini(self, prompt: str, api_key: Optional[str] = None) -> Optional[List[Dict[str, Any]]]:
        claves = self._extraer_claves_api(api_key)
        model = self._obtener_modelo_gemini_valido()
        return await async_consultar_gemini(
            prompt, self.circuit_breaker, claves, model, self._pacing_claves,
            fallback_models=self._obtener_modelos_fallback_gemini(),
            timeout_seg=self.timeout_fast_scan,
        )

    async def async_descubrir_nuevas_entidades(
        self, texto: str, db_personajes: Dict[str, Any], db_sitios: Dict[str, Any], slug: Optional[str] = None
    ) -> List[NuevaEntidad]:
        conocidos = self._extraer_conocidos(db_personajes, db_sitios)
        if self.modo_descubrimiento_entidades == "offline":
            return self._descubrir_entidades_offline(texto, conocidos, db_personajes=db_personajes)

        hash_ent = GestorTerminosYCache.calcular_hash_capitulo(texto)
        if slug and self.repositorio:
            cached_raw = self.repositorio.obtener_entidades_cache(slug, hash_ent)
            if cached_raw is not None:
                return [NuevaEntidad(**it) for it in cached_raw]

        if self.provider == "gemini" and self.circuit_breaker.can_execute():
            claves = self._extraer_claves_api()
            if claves:
                try:
                    res = await async_descubrir_entidades_gemini(
                        texto, conocidos, db_personajes, self.circuit_breaker, claves,
                        self._obtener_modelo_gemini_valido(), self._pacing_claves, self.prompts,
                        fallback_models=self._obtener_modelos_fallback_gemini(),
                        timeout_seg=self.timeout_fast_scan,
                    )
                    if res and slug and self.repositorio:
                        self.repositorio.guardar_entidades_cache(slug, hash_ent, [e.__dict__ for e in res])
                    if res:
                        return res
                except Exception as err:
                    err_seg = formatear_excepcion_segura(err)
                    if not self.fallback_offline:
                        raise GestorIAError(f"Fallo en llamada asíncrona de IA: {err_seg}") from err
                    logger.warning(f"Fallo en Gemini ({err_seg}). Conmutando a offline.")

        return self._descubrir_entidades_offline(texto, conocidos, db_personajes=db_personajes)

    def _ejecutar_corutina_sync(self, coro: Any) -> Any:
        return ejecutar_corutina_sync(coro)

    def descubrir_nuevas_entidades(self, texto: str, db_personajes: Dict[str, Any], db_sitios: Dict[str, Any], slug: Optional[str] = None) -> List[NuevaEntidad]:
        return self._ejecutar_corutina_sync(self.async_descubrir_nuevas_entidades(texto, db_personajes, db_sitios, slug=slug))

    async def async_traducir_lote_literario(
        self, texto: str, glosario: str = "", api_key: Optional[str] = None,
        audit: Optional[Any] = None, lote_index: int = 0, lotes_total: int = 1, micro_glosario: Optional[Dict[str, Any]] = None,
        incluir_entidades_unificadas: Optional[bool] = None, slug: Optional[str] = None,
    ) -> Optional[str]:
        claves = self._extraer_claves_api(api_key)
        model = self._obtener_modelo_gemini_valido()
        thinking_budget = resolver_thinking_budget(ia_config=self.ia_config, config=self.config)
        max_notas = resolver_max_notas_editor(config=self.config, ia_config=self.ia_config)
        max_vinetas = resolver_max_vinetas_svg(config=self.config, ia_config=self.ia_config)
        catalogo_fx = obtener_catalogo_fx_prompt_novela(repositorio_global.get_lexico_efectos(), self._biblioteca_path, slug)
        inc_ent = (self.modo_descubrimiento_entidades == "unificado") if incluir_entidades_unificadas is None else bool(incluir_entidades_unificadas)
        with self._lock:
            indice_ini = self._indice_clave_actual
        txt, nuevo_idx, err = await async_traducir_lote_literario(
            texto, glosario, self.circuit_breaker, claves, model, self._pacing_claves,
            self.prompts, indice_clave_actual=indice_ini, audit=audit, lote_index=lote_index,
            lotes_total=lotes_total, micro_glosario=micro_glosario, thinking_budget=thinking_budget,
            fallback_models=self._obtener_modelos_fallback_gemini(),
            timeout_seg=self.timeout_traduccion,
            max_notas_editor=max_notas,
            catalogo_fx_texto=catalogo_fx,
            incluir_entidades_unificadas=inc_ent,
            max_vinetas_svg=max_vinetas,
        )
        with self._lock:
            self._indice_clave_actual = nuevo_idx
        if err:
            self.ultimo_error_gemini = err
        return txt

    async def async_traducir_lote_gratuito(self, texto: str, terminos_protegidos: Optional[List[str]] = None) -> str:
        return await async_traducir_lote_gratuito(texto, terminos_protegidos=terminos_protegidos, blindar_fn=self.blindar_terminos, restaurar_fn=self.restaurar_terminos)

    async def async_traducir_capitulo(
        self, texto: str, db_personajes: Optional[Dict[str, Any]] = None,
        db_sitios: Optional[Dict[str, Any]] = None, slug: Optional[str] = None,
        biblioteca_path: Optional[Path] = None, forzar_re_traduccion: bool = False,
        nombre_capitulo: Optional[str] = None, audit: Optional[Any] = None,
    ) -> str:
        return await async_traducir_capitulo_orquestado(
            self, texto, db_personajes=db_personajes, db_sitios=db_sitios, slug=slug,
            biblioteca_path=biblioteca_path, forzar_re_traduccion=forzar_re_traduccion,
            nombre_capitulo=nombre_capitulo, audit=audit,
        )

    def traducir_capitulo_literario(self, texto: str, db_personajes: Optional[Dict[str, Any]] = None, db_sitios: Optional[Dict[str, Any]] = None, slug: Optional[str] = None, biblioteca_path: Optional[Path] = None, forzar_re_traduccion: bool = False, nombre_capitulo: Optional[str] = None, audit: Optional[Any] = None) -> str:
        return self._ejecutar_corutina_sync(self.async_traducir_capitulo(texto, db_personajes, db_sitios, slug, biblioteca_path, forzar_re_traduccion=forzar_re_traduccion, nombre_capitulo=nombre_capitulo, audit=audit))

    def atribuir_dialogos_huerfanos(self, elementos: Any, db_personajes: Dict[str, Any], audit: Optional[Any] = None) -> Any:
        return atribuir_dialogos_huerfanos(elementos, db_personajes, audit=audit)

    def traducir_o_limpiar_transcripcion(self, texto_crudo: str) -> str:
        return traducir_o_limpiar_transcripcion(texto_crudo)

    def persistir_personaje(self, novel_slug: str, entidad: NuevaEntidad) -> bool:
        return persistir_personaje_entidad(self.repositorio, novel_slug, entidad)

    def persistir_sitio(self, novel_slug: str, entidad: NuevaEntidad) -> bool:
        return persistir_sitio_entidad(self.repositorio, novel_slug, entidad)

    def persistir_sitio_dict(self, novel_slug: str, sitio_id: str, datos_sitio: Dict[str, Any]) -> bool:
        return bool(self.repositorio.actualizar_o_crear_sitio(novel_slug, sitio_id, datos_sitio) or True)

    def persistir_caja_especial(self, novel_slug: str, caja_id: str, datos_caja: Dict[str, Any]) -> bool:
        return bool(self.repositorio.actualizar_o_crear_caja(novel_slug, caja_id, datos_caja) or True)
