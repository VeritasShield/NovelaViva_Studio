"""
tests/conftest.py - Aislamiento hermético global de pytest (P0.6).
Garantiza que ninguna prueba modifique biblioteca_novelas/, config.json o logs/ reales.
"""

import os
from pathlib import Path
from typing import Iterator

import pytest

from tests.fixtures_helper import compilar_sintetica_si_falta, crear_entorno_aislado


@pytest.fixture(scope="session", autouse=True)
def entorno_hermetico_session() -> Iterator[Path]:
    """Redirige StudioEngine, logging y config.json hacia un directorio temporal de sesión."""
    base_dir = Path(__file__).resolve().parent.parent
    tmp_obj, bib_tmp, cfg_tmp, logs_tmp = crear_entorno_aislado(
        base_dir=base_dir, incluir_reales=True, incluir_sinteticas=True
    )

    prev_env = {k: os.environ.get(k) for k in ("NOVELAVIVA_TESTING", "NOVELAVIVA_BIBLIOTECA_DIR", "NOVELAVIVA_CONFIG_PATH", "NOVELAVIVA_LOG_DIR")}
    os.environ["NOVELAVIVA_TESTING"] = "1"
    os.environ["NOVELAVIVA_BIBLIOTECA_DIR"] = str(bib_tmp)
    os.environ["NOVELAVIVA_CONFIG_PATH"] = str(cfg_tmp)
    os.environ["NOVELAVIVA_LOG_DIR"] = str(logs_tmp)

    from main import StudioEngine
    from ui.server import app_state

    engine_tmp = StudioEngine(base_dir=base_dir, biblioteca_path=bib_tmp, config_path=cfg_tmp)
    compilar_sintetica_si_falta(engine_tmp, "sss_class_suicide_hunter", "capitulo_1")
    compilar_sintetica_si_falta(engine_tmp, "lord_of_the_mysteries", "capitulo_1")
    app_state.engine = engine_tmp

    try:
        yield bib_tmp
    finally:
        app_state.reset()
        for k, v in prev_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        tmp_obj.cleanup()
