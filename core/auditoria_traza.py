"""
core/auditoria_traza.py - Esquema inmutable y colector aislado de Audit Trace por capítulo (<= 240 LOC).
Soporta deduplicación DRY de system_instruction en raíz y Null-Object O(1) cuando está deshabilitado.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import os
import threading
import time
from types import MappingProxyType
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple, Union
import uuid

_EMPTY_MAP: Mapping[str, Any] = MappingProxyType({})


class OrigenAtribucion(str, Enum):
    """Enumeración cerrada de proveniencia de atribución para diálogos y pensamientos."""
    GEMINI_TAG = "gemini_tag"
    ACOTACION_EXPLICITA = "acotacion_explicita"
    INTRO_DOS_PUNTOS = "intro_dos_puntos"
    AUTOPRESENTACION = "autopresentacion"
    CONTINUACION_PUENTE = "continuacion_puente"
    LOOKAHEAD = "lookahead"
    SANDWICH_INTERROGATIVO = "sandwich_interrogativo"
    MULTI_PARRAFO = "multi_parrafo"
    PING_PONG = "ping_pong"
    SOLILOQUIO_POV = "soliloquio_pov"
    HUERFANO_ALTERNANCIA = "huerfano_alternancia"
    HUERFANO_FALLBACK_DB = "huerfano_fallback_db"
    VETO_VOCATIVO = "veto_vocativo"
    DOM_AUDITORIA = "dom_auditoria"
    ROL_ANONIMO = "rol_anonimo"
    SIN_ATRIBUIR = "sin_atribuir"


def _freeze_dict(data: Optional[Mapping[str, Any]]) -> Mapping[str, Any]:
    return MappingProxyType({k: _freeze_val(v) for k, v in (data or {}).items()})


def _freeze_val(val: Any) -> Any:
    if isinstance(val, Mapping):
        return MappingProxyType({k: _freeze_val(v) for k, v in val.items()})
    if isinstance(val, (list, tuple)):
        return tuple(_freeze_val(item) for item in val)
    return val


def _to_plain(val: Any) -> Any:
    if isinstance(val, Enum):
        return val.value
    if isinstance(val, Mapping):
        return {k: _to_plain(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_to_plain(item) for item in val]
    if hasattr(val, "__dataclass_fields__"):
        return {k: _to_plain(getattr(val, k)) for k in val.__dataclass_fields__}
    return val


@dataclass(frozen=True)
class TrazaEtapa:
    nombre: str
    inicio_ms: float
    duracion_ms: float
    entrada_resumen: Mapping[str, Any] = _EMPTY_MAP
    salida_resumen: Mapping[str, Any] = _EMPTY_MAP
    delta_stats: Mapping[str, Any] = _EMPTY_MAP


@dataclass(frozen=True)
class TrazaLlamadaIA:
    operacion: str
    lote_index: int = 0
    lotes_total: int = 1
    proveedor: str = ""
    modelo_solicitado: str = ""
    modelo_efectivo: str = ""
    key_slot_index: Optional[int] = None
    cache_hit: bool = False
    cache_hash: Optional[str] = None
    cb_estado_antes: str = "CLOSED"
    cb_estado_despues: str = "CLOSED"
    es_fallback: bool = False
    motivo_fallback: Optional[str] = None
    latencia_ms: float = 0.0
    reintentos: int = 0
    finish_reason: Optional[str] = None
    safety_ratings: Tuple[Mapping[str, Any], ...] = ()
    usage_metadata: Mapping[str, Any] = _EMPTY_MAP
    prompt_schema_version: Optional[str] = None
    cache_schema_stale: bool = False
    system_instruction_ref: Optional[str] = None
    prompt_usuario: str = ""
    micro_glosario_inyectado: Mapping[str, Any] = _EMPTY_MAP
    terminos_blindados_count: int = 0
    terminos_corruptos_recuperados: int = 0
    respuesta_cruda: str = ""
    tags_detectados_raw: Mapping[str, int] = _EMPTY_MAP


@dataclass(frozen=True)
class DecisionValidador:
    capa: str
    regla_id: str
    linea_o_indice: int
    accion: str
    antes_excerpt: str = ""
    despues_excerpt: str = ""
    razon: str = ""


@dataclass(frozen=True)
class TrazaElementoNarrativo:
    indice: int
    tipo_inicial: str
    tipo_final: str
    raw_excerpt: str = ""
    gemini_tag_raw: Optional[str] = None
    gemini_tag_resuelto: Optional[str] = None
    gemini_tag_descartado_razon: Optional[str] = None
    personaje_id_final: Optional[str] = None
    pensador_id_final: Optional[str] = None
    origen_atribucion: OrigenAtribucion = OrigenAtribucion.SIN_ATRIBUIR
    es_rol_anonimo: bool = False
    pov_antes: Optional[str] = None
    pov_despues: Optional[str] = None
    interlocutores_activos: Tuple[str, ...] = ()
    efectos_capa_ab: Tuple[str, ...] = ()
    efectos_capa_c: Tuple[str, ...] = ()
    reglas_fx_disparadas: Tuple[str, ...] = ()
    onomatopeya_aplicada: Optional[str] = None
    ilustracion_meta: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class RegistroAuditoriaCapitulo:
    novela_slug: str
    nombre_capitulo: str
    trace_id: str
    timestamp_utc: str
    schema_version: str = "1.0"
    idioma_detectado: str = "es"
    modo_validacion: str = "monolingue"
    duracion_total_ms: float = 0.0
    system_instructions: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    etapas: Tuple[TrazaEtapa, ...] = ()
    llamadas_ia: Tuple[TrazaLlamadaIA, ...] = ()
    decisiones_validador: Tuple[DecisionValidador, ...] = ()
    auditorias_dom: Tuple[DecisionValidador, ...] = ()
    traza_elementos: Tuple[TrazaElementoNarrativo, ...] = ()
    metricas_calidad: Mapping[str, Any] = _EMPTY_MAP
    errores_y_advertencias: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        datos = _to_plain(self)
        if isinstance(datos.get("etapas"), list):
            datos["etapas"].sort(key=lambda e: (float(e.get("inicio_ms", 0.0)), -float(e.get("duracion_ms", 0.0))))
        return datos


def resolver_auditoria_habilitada(
    generar_auditoria: Optional[bool] = None, opciones_ui: Optional[Mapping[str, Any]] = None,
    config: Optional[Mapping[str, Any]] = None, env: Optional[Mapping[str, str]] = None,
) -> bool:
    """Resuelve precedencia de activación: arg -> UI -> env -> TESTING -> config -> True."""
    if generar_auditoria is not None:
        return bool(generar_auditoria)
    if opciones_ui is not None and opciones_ui.get("generar_auditoria") is not None:
        return bool(opciones_ui["generar_auditoria"])
    entorno = os.environ if env is None else env
    raw_env = str(entorno.get("NOVELAVIVA_AUDIT_TRACE", "")).strip().lower()
    if raw_env in {"1", "true", "yes", "on"}:
        return True
    if raw_env in {"0", "false", "no", "off"}:
        return False
    if str(entorno.get("NOVELAVIVA_TESTING", "")).strip() == "1":
        return False
    aud_cfg = config.get("auditoria") if isinstance(config, Mapping) else None
    if isinstance(aud_cfg, Mapping) and aud_cfg.get("habilitado") is not None:
        return bool(aud_cfg["habilitado"])
    return True


class ColectorAuditoriaNulo:
    """Colector Null-Object O(1) con sobrecarga cero cuando la auditoría está desactivada."""
    habilitado: bool = False

    def __init__(self, *_: Any, **__: Any) -> None: pass
    def registrar_system_instruction(self, texto: Optional[str]) -> Optional[str]: return None
    def registrar_etapa(self, *_: Any, **__: Any) -> None: return None
    def actualizar_delta_etapa(self, *_: Any, **__: Any) -> None: return None
    def registrar_llamada_ia(self, *_: Any, **__: Any) -> None: return None
    def registrar_decision_validador(self, *_: Any, **__: Any) -> None: return None
    def registrar_elemento(self, *_: Any, **__: Any) -> None: return None
    def registrar_advertencia(self, *_: Any, **__: Any) -> None: return None
    def establecer_contexto(self, *_: Any, **__: Any) -> None: return None
    def construir_registro(self, metricas_calidad: Optional[Mapping[str, Any]] = None) -> None: return None


class ColectorAuditoriaCapitulo:
    """Colector thread-safe instanciado por compilación para construir una traza inmutable."""
    habilitado: bool = True

    def __init__(self, novela_slug: str, nombre_capitulo: str, idioma_detectado: str = "es", modo_validacion: str = "monolingue") -> None:
        self._lock = threading.Lock()
        self._t0 = time.perf_counter()
        self.trace_id = uuid.uuid4().hex[:16]
        self.timestamp_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.novela_slug, self.nombre_capitulo = novela_slug, nombre_capitulo
        self.idioma_detectado, self.modo_validacion = idioma_detectado, modo_validacion
        self._system_instructions: Dict[str, str] = {}
        self._etapas: List[TrazaEtapa] = []
        self._llamadas_ia: List[TrazaLlamadaIA] = []
        self._decisiones: List[DecisionValidador] = []
        self._auditorias_dom: List[DecisionValidador] = []
        self._elementos: List[TrazaElementoNarrativo] = []
        self._advertencias: List[str] = []

    def elapsed_ms(self) -> float:
        return round((time.perf_counter() - self._t0) * 1000.0, 3)

    def establecer_contexto(self, idioma_detectado: Optional[str] = None, modo_validacion: Optional[str] = None) -> None:
        with self._lock:
            if idioma_detectado is not None: self.idioma_detectado = idioma_detectado
            if modo_validacion is not None: self.modo_validacion = modo_validacion

    def registrar_system_instruction(self, texto: Optional[str]) -> Optional[str]:
        if not texto: return None
        clave = f"sys_{hashlib.sha256(texto.encode('utf-8')).hexdigest()[:12]}"
        with self._lock: self._system_instructions.setdefault(clave, texto)
        return clave

    def registrar_etapa(
        self, nombre: str, inicio_ms: float, duracion_ms: float, entrada_resumen: Optional[Mapping[str, Any]] = None,
        salida_resumen: Optional[Mapping[str, Any]] = None, delta_stats: Optional[Mapping[str, Any]] = None,
    ) -> None:
        etapa = TrazaEtapa(nombre, round(inicio_ms, 3), round(duracion_ms, 3), _freeze_dict(entrada_resumen), _freeze_dict(salida_resumen), _freeze_dict(delta_stats))
        with self._lock: self._etapas.append(etapa)

    def actualizar_delta_etapa(self, nombre: str, **campos: Any) -> None:
        if not campos:
            return
        with self._lock:
            for idx in range(len(self._etapas) - 1, -1, -1):
                et = self._etapas[idx]
                if et.nombre == nombre:
                    merged = {**dict(et.delta_stats), **campos}
                    self._etapas[idx] = TrazaEtapa(
                        et.nombre, et.inicio_ms, et.duracion_ms,
                        et.entrada_resumen, et.salida_resumen, _freeze_dict(merged),
                    )
                    break

    def registrar_llamada_ia(
        self, operacion: str, system_instruction: Optional[str] = None, safety_ratings: Optional[Iterable[Mapping[str, Any]]] = None,
        usage_metadata: Optional[Mapping[str, Any]] = None, micro_glosario_inyectado: Optional[Mapping[str, Any]] = None,
        tags_detectados_raw: Optional[Mapping[str, int]] = None, **kwargs: Any
    ) -> None:
        sys_ref = kwargs.pop("system_instruction_ref", None) or self.registrar_system_instruction(system_instruction)
        llamada = TrazaLlamadaIA(
            operacion=operacion, system_instruction_ref=sys_ref, safety_ratings=tuple(_freeze_dict(r) for r in (safety_ratings or ())),
            usage_metadata=_freeze_dict(usage_metadata), micro_glosario_inyectado=_freeze_dict(micro_glosario_inyectado),
            tags_detectados_raw=_freeze_dict(tags_detectados_raw), **kwargs,
        )
        with self._lock: self._llamadas_ia.append(llamada)

    def registrar_decision_validador(self, capa: str, regla_id: str, linea_o_indice: int, accion: str, antes_excerpt: str = "", despues_excerpt: str = "", razon: str = "") -> None:
        dec = DecisionValidador(capa, regla_id, int(linea_o_indice), accion, antes_excerpt, despues_excerpt, razon)
        with self._lock: (self._auditorias_dom if capa == "auditorias_dom" else self._decisiones).append(dec)

    def registrar_elemento(self, elemento: TrazaElementoNarrativo) -> None:
        with self._lock: self._elementos.append(elemento)

    def registrar_advertencia(self, mensaje: str) -> None:
        if mensaje:
            with self._lock: self._advertencias.append(str(mensaje))

    def construir_registro(self, metricas_calidad: Optional[Mapping[str, Any]] = None) -> RegistroAuditoriaCapitulo:
        with self._lock:
            return RegistroAuditoriaCapitulo(
                novela_slug=self.novela_slug, nombre_capitulo=self.nombre_capitulo, trace_id=self.trace_id,
                timestamp_utc=self.timestamp_utc, idioma_detectado=self.idioma_detectado,
                modo_validacion=self.modo_validacion, duracion_total_ms=self.elapsed_ms(),
                system_instructions=MappingProxyType(dict(self._system_instructions)),
                etapas=tuple(sorted(self._etapas, key=lambda e: (e.inicio_ms, -e.duracion_ms))),
                llamadas_ia=tuple(self._llamadas_ia),
                decisiones_validador=tuple(self._decisiones), auditorias_dom=tuple(self._auditorias_dom),
                traza_elementos=tuple(self._elementos), metricas_calidad=_freeze_dict(metricas_calidad),
                errores_y_advertencias=tuple(self._advertencias),
            )


def crear_colector_auditoria(
    novela_slug: str, nombre_capitulo: str, generar_auditoria: Optional[bool] = None,
    opciones_ui: Optional[Mapping[str, Any]] = None, config: Optional[Mapping[str, Any]] = None, env: Optional[Mapping[str, str]] = None,
) -> Union[ColectorAuditoriaCapitulo, ColectorAuditoriaNulo]:
    if not resolver_auditoria_habilitada(generar_auditoria=generar_auditoria, opciones_ui=opciones_ui, config=config, env=env):
        return ColectorAuditoriaNulo()
    return ColectorAuditoriaCapitulo(novela_slug=novela_slug, nombre_capitulo=nombre_capitulo)
