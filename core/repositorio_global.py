"""
NovelaViva Studio - Global In-Memory Repository
==============================================
Thread-safe Singleton store for global JSON databases:
- lexico_efectos.json
- verbos_dialogo.json
- banco_vinetas_svg.json
- falsos_amigos_lexicos.json
Eliminates repeated disk I/O reads while preserving thread-safe atomic reloads.
"""

import copy
import json
from pathlib import Path
import threading
from typing import Any, Dict, Optional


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
                    cls._instance._version = 0
        return cls._instance

    def inicializar(self, global_db_path: Path, force_reload: bool = False) -> None:
        """Carga las bases de datos globales en variables locales y reemplaza el estado atómicamente."""
        ruta_resuelta = Path(global_db_path).resolve()
        with self._lock:
            ruta_previa = getattr(self, "_global_db_path", None)
            misma_ruta = ruta_previa is not None and Path(ruta_previa).resolve() == ruta_resuelta
            if getattr(self, "_inicializado", False) and not force_reload and misma_ruta:
                return

            if not ruta_resuelta.exists():
                raise RepositorioGlobalError(
                    f"Ruta global_db inexistente: {ruta_resuelta}"
                )

            try:
                with open(ruta_resuelta / "lexico_efectos.json", "r", encoding="utf-8") as f:
                    nuevo_lexico = json.load(f)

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
                self._inicializado = True
                self._version = getattr(self, "_version", 0) + 1
            except Exception as err:
                raise RepositorioGlobalError(
                    f"Error al cargar las bases de datos globales en memoria: {err}"
                ) from err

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
