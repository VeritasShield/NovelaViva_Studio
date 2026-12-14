"""
NovelaViva Studio - Global In-Memory Repository
==============================================
Thread-safe Singleton store for global JSON databases:
- lexico_efectos.json (+ sidecar opcional lexico_efectos_usuario.json)
- verbos_dialogo.json
- banco_vinetas_svg.json
- falsos_amigos_lexicos.json
Eliminates repeated disk I/O reads while preserving thread-safe atomic reloads.
"""

import copy
import json
import logging
import os
from pathlib import Path
import threading
from typing import Any, Dict, List, Optional

from core.repositorio_io import leer_json_con_lock, leer_y_actualizar_json_atomico

logger = logging.getLogger("NovelaViva.RepositorioGlobal")

ARCHIVO_LEXICO_BASE: str = "lexico_efectos.json"
ARCHIVO_LEXICO_USUARIO: str = "lexico_efectos_usuario.json"
_REPO_GLOBAL_DB_DIR: Path = (Path(__file__).resolve().parent.parent / "global_db").resolve()


def debe_cargar_sidecar_usuario(
    global_db_path: Path,
    incluir_usuario: Optional[bool] = None,
) -> bool:
    """Determina si debe cargarse el sidecar personal evitando contaminación en pytest sobre repo real."""
    if incluir_usuario is not None:
        return bool(incluir_usuario)
    if os.environ.get("NOVELAVIVA_TESTING") == "1":
        if Path(global_db_path).resolve() == _REPO_GLOBAL_DB_DIR:
            return False
    return True


def combinar_reglas_lexico(
    lexico_base: Dict[str, Any],
    lexico_usuario: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Fusiona reglas_combinadas del sidecar de usuario sobre el léxico base sin duplicar id_efecto."""
    combinado: Dict[str, Any] = copy.deepcopy(lexico_base) if isinstance(lexico_base, dict) else {}
    reglas_base = combinado.get("reglas_combinadas")
    lista_base: List[Dict[str, Any]] = [
        copy.deepcopy(r) for r in reglas_base if isinstance(r, dict)
    ] if isinstance(reglas_base, list) else []

    reglas_usr_raw = (lexico_usuario or {}).get("reglas_combinadas") if isinstance(lexico_usuario, dict) else None
    lista_usr: List[Dict[str, Any]] = [
        copy.deepcopy(r) for r in reglas_usr_raw if isinstance(r, dict)
    ] if isinstance(reglas_usr_raw, list) else []

    if not lista_usr:
        if "reglas_combinadas" in combinado or lista_base:
            combinado["reglas_combinadas"] = lista_base
        return combinado

    por_id_usr: Dict[str, Dict[str, Any]] = {}
    orden_usr: List[str] = []
    sin_id_usr: List[Dict[str, Any]] = []
    for r in lista_usr:
        rid = str(r.get("id_efecto") or "").strip()
        if rid:
            if rid not in por_id_usr:
                orden_usr.append(rid)
            por_id_usr[rid] = r
        else:
            sin_id_usr.append(r)

    resultado: List[Dict[str, Any]] = []
    vistos: set[str] = set()
    for r in lista_base:
        rid = str(r.get("id_efecto") or "").strip()
        if rid and rid in por_id_usr:
            if rid not in vistos:
                resultado.append(por_id_usr[rid])
                vistos.add(rid)
        else:
            if rid:
                vistos.add(rid)
            resultado.append(r)

    for rid in orden_usr:
        if rid not in vistos:
            resultado.append(por_id_usr[rid])
            vistos.add(rid)
    resultado.extend(sin_id_usr)

    if orden_usr:
        combinado["_ids_fx_usuario"] = list(orden_usr)
    combinado["reglas_combinadas"] = resultado
    return combinado


def _resolver_ruta_sidecar(
    global_db_path: Path,
    usuario_path: Optional[Path] = None,
    incluir_usuario: Optional[bool] = None,
) -> Optional[Path]:
    if usuario_path is not None:
        return Path(usuario_path)
    if not debe_cargar_sidecar_usuario(global_db_path, incluir_usuario=incluir_usuario):
        return None
    return Path(global_db_path) / ARCHIVO_LEXICO_USUARIO


def cargar_lexico_efectos_combinado(
    global_db_path: Path,
    usuario_path: Optional[Path] = None,
    incluir_usuario: Optional[bool] = None,
) -> Dict[str, Any]:
    """Carga lexico_efectos.json base y fusiona lexico_efectos_usuario.json bajo FileLock."""
    gdb = Path(global_db_path)
    ruta_base = gdb / ARCHIVO_LEXICO_BASE
    base_data: Dict[str, Any] = {}
    if ruta_base.exists():
        raw_base = leer_json_con_lock(ruta_base, ruta_base.with_name(f"{ruta_base.name}.lock"), default={})
        base_data = raw_base if isinstance(raw_base, dict) else {}

    ruta_usr = _resolver_ruta_sidecar(gdb, usuario_path=usuario_path, incluir_usuario=incluir_usuario)
    usuario_data: Dict[str, Any] = {}
    if ruta_usr is not None and ruta_usr.exists():
        try:
            raw_usr = leer_json_con_lock(ruta_usr, ruta_usr.with_name(f"{ruta_usr.name}.lock"), default={})
            usuario_data = raw_usr if isinstance(raw_usr, dict) else {}
        except Exception as err:
            logger.warning(f"No se pudo leer sidecar de efectos {ruta_usr}: {err}")
            usuario_data = {}

    return combinar_reglas_lexico(base_data, usuario_data)


def guardar_regla_fx_usuario(
    global_db_path: Path,
    regla: Dict[str, Any],
    usuario_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Inserta o actualiza atómicamente una regla FX en lexico_efectos_usuario.json sin tocar la base."""
    gdb = Path(global_db_path)
    ruta_usr = Path(usuario_path) if usuario_path is not None else (gdb / ARCHIVO_LEXICO_USUARIO)
    ruta_usr.parent.mkdir(parents=True, exist_ok=True)
    id_efecto = str(regla.get("id_efecto") or "").strip()

    def _upsert(raw: Any) -> tuple[Dict[str, Any], bool, Dict[str, Any]]:
        lex = dict(raw) if isinstance(raw, dict) else {}
        reglas = [r for r in lex.get("reglas_combinadas", []) if isinstance(r, dict) and r.get("id_efecto") != id_efecto]
        reglas.append(copy.deepcopy(regla))
        lex["reglas_combinadas"] = reglas
        return lex, True, lex

    leer_y_actualizar_json_atomico(
        ruta_usr, ruta_usr.with_name(f"{ruta_usr.name}.lock"), _upsert, default_factory=dict
    )
    return cargar_lexico_efectos_combinado(gdb, usuario_path=ruta_usr, incluir_usuario=True)


def eliminar_regla_fx_usuario(
    global_db_path: Path,
    id_efecto: str,
    usuario_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Elimina atómicamente una regla del sidecar de usuario; retorna None si no estaba ahí."""
    gdb = Path(global_db_path)
    ruta_usr = Path(usuario_path) if usuario_path is not None else (gdb / ARCHIVO_LEXICO_USUARIO)
    if not ruta_usr.exists():
        return None

    def _eliminar(raw: Any) -> tuple[Dict[str, Any], bool, bool]:
        lex = dict(raw) if isinstance(raw, dict) else {}
        reglas = lex.get("reglas_combinadas", [])
        if not isinstance(reglas, list) or not any(
            isinstance(r, dict) and r.get("id_efecto") == id_efecto for r in reglas
        ):
            return lex, False, False
        lex["reglas_combinadas"] = [
            r for r in reglas if not (isinstance(r, dict) and r.get("id_efecto") == id_efecto)
        ]
        return lex, True, True

    eliminado = leer_y_actualizar_json_atomico(
        ruta_usr, ruta_usr.with_name(f"{ruta_usr.name}.lock"), _eliminar, default_factory=dict
    )
    if not eliminado:
        return None
    return cargar_lexico_efectos_combinado(gdb, usuario_path=ruta_usr, incluir_usuario=True)


class RepositorioGlobalError(Exception):
    """Excepción para errores en la carga o acceso del repositorio global."""
    pass


class RepositorioGlobal:
    """Singleton thread-safe en memoria estática para la Gran Base de Datos Global."""
    _instance: Optional["RepositorioGlobal"] = None
    _lock = threading.RLock()

    def __new__(cls, *args: Any, **kwargs: Any) -> "RepositorioGlobal":
        if not cls._instance:
            with cls._lock:
                if not cls._instance:
                    cls._instance = super().__new__(cls)
                    cls._instance._inicializado = False
                    cls._instance._global_db_path = None
                    cls._instance._usuario_path = None
                    cls._instance._version = 0
        return cls._instance

    def inicializar(
        self,
        global_db_path: Path,
        force_reload: bool = False,
        usuario_path: Optional[Path] = None,
    ) -> None:
        """Carga las bases de datos globales en variables locales y reemplaza el estado atómicamente."""
        ruta_resuelta = Path(global_db_path).resolve()
        usuario_resuelto = Path(usuario_path).resolve() if usuario_path is not None else None
        with self._lock:
            ruta_previa = getattr(self, "_global_db_path", None)
            usuario_previo = getattr(self, "_usuario_path", None)
            misma_ruta = ruta_previa is not None and Path(ruta_previa).resolve() == ruta_resuelta
            mismo_usuario = usuario_previo == usuario_resuelto
            if getattr(self, "_inicializado", False) and not force_reload and misma_ruta and mismo_usuario:
                return

            if not ruta_resuelta.exists():
                raise RepositorioGlobalError(
                    f"Ruta global_db inexistente: {ruta_resuelta}"
                )

            try:
                ruta_base = ruta_resuelta / ARCHIVO_LEXICO_BASE
                if not ruta_base.is_file():
                    raise FileNotFoundError(f"No encontrado: {ruta_base}")
                nuevo_lexico = cargar_lexico_efectos_combinado(
                    ruta_resuelta, usuario_path=usuario_resuelto
                )

                with open(ruta_resuelta / "verbos_dialogo.json", "r", encoding="utf-8") as f:
                    nuevos_verbos = json.load(f)

                with open(ruta_resuelta / "banco_vinetas_svg.json", "r", encoding="utf-8") as f:
                    nuevo_banco = json.load(f)

                path_falsos = ruta_resuelta / "falsos_amigos_lexicos.json"
                if path_falsos.exists():
                    with open(path_falsos, "r", encoding="utf-8") as f:
                        nuevos_falsos = json.load(f)
                else:
                    nuevos_falsos = {}

                self._lexico_efectos = nuevo_lexico
                self._verbos_dialogo = nuevos_verbos
                self._banco_vinetas = nuevo_banco
                self._falsos_amigos_lexicos = nuevos_falsos
                self._global_db_path = ruta_resuelta
                self._usuario_path = usuario_resuelto
                self._inicializado = True
                self._version = getattr(self, "_version", 0) + 1
            except Exception as err:
                raise RepositorioGlobalError(
                    f"Error al cargar las bases de datos globales en memoria: {err}"
                ) from err

    def actualizar_lexico_en_memoria(
        self,
        global_db_path: Path,
        lexico_combinado: Dict[str, Any],
    ) -> None:
        """Actualiza atómicamente el caché en memoria si apunta al mismo directorio global_db."""
        ruta_resuelta = Path(global_db_path).resolve()
        with self._lock:
            ruta_previa = getattr(self, "_global_db_path", None)
            if (
                getattr(self, "_inicializado", False)
                and ruta_previa is not None
                and Path(ruta_previa).resolve() == ruta_resuelta
            ):
                self._lexico_efectos = copy.deepcopy(lexico_combinado)
                self._version = getattr(self, "_version", 0) + 1

    def _verificar_inicializado(self) -> None:
        if not getattr(self, "_inicializado", False):
            raise RepositorioGlobalError(
                "RepositorioGlobal no ha sido inicializado. Llame a inicializar() primero."
            )

    def get_lexico_efectos(self) -> Dict[str, Any]:
        """Obtiene una copia segura del léxico de efectos bajo lock."""
        with self._lock:
            self._verificar_inicializado()
            return copy.deepcopy(self._lexico_efectos)

    def get_verbos_dialogo(self) -> Dict[str, Any]:
        """Obtiene una copia segura de los verbos de diálogo bajo lock."""
        with self._lock:
            self._verificar_inicializado()
            return copy.deepcopy(self._verbos_dialogo)

    def get_banco_vinetas(self) -> Dict[str, Any]:
        """Obtiene una copia segura del banco de viñetas bajo lock."""
        with self._lock:
            self._verificar_inicializado()
            return copy.deepcopy(self._banco_vinetas)

    def get_falsos_amigos_lexicos(self) -> Dict[str, Any]:
        """Obtiene una copia segura del diccionario de falsos amigos léxicos bajo lock."""
        with self._lock:
            self._verificar_inicializado()
            return copy.deepcopy(getattr(self, "_falsos_amigos_lexicos", {}))


# Instancia única exportada
repositorio_global = RepositorioGlobal()
