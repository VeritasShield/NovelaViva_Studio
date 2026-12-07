"""
NovelaViva Studio - Schema Migration System
===========================================
Safe, concurrency-proof migrations for novel databases.
Ensures schemas in biblioteca_novelas adhere to the current SSOT contract.
"""

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from filelock import FileLock, Timeout
from core.repositorio_io import escribir_y_reemplazar

logger = logging.getLogger("NovelaViva.Migraciones")


class MigracionError(Exception):
    """Excepción base para fallos durante migraciones de esquema."""
    pass


def deducir_genero_personaje(
    personaje_id: str,
    pdata: Dict[str, Any]
) -> str:
    """
    Deduce el género gramatical ('M', 'F', 'O') para un personaje existente
    si no está explícitamente definido en su registro.
    """
    genero_existente = pdata.get("genero")
    if genero_existente and isinstance(genero_existente, str) and genero_existente.strip().upper() in ("M", "F", "O", "N"):
        return genero_existente.strip().upper()

    tokens_analisis: List[str] = [personaje_id.lower()]
    nombre_mostrar = pdata.get("nombre_mostrar", "").lower()
    if nombre_mostrar:
        tokens_analisis.append(nombre_mostrar)
    for alias in pdata.get("alias", []):
        if alias and isinstance(alias, str):
            tokens_analisis.append(alias.lower())

    texto_completo = " ".join(tokens_analisis)

    palabras_femeninas = [
        "bruja", "mujer", "chica", "señorita",
        "lady", "reina", "diosa", "maga", "doncella", "princesa", "duquesa", "condesa"
    ]
    if any(p in texto_completo for p in palabras_femeninas):
        return "F"

    palabras_masculinas = [
        "emperador", "zombi", "cazador", "rey",
        "conde", "duque", "lord",
        "colgado", "loco", "caballero", "capitán", "maestro", "emisario"
    ]
    if any(p in texto_completo for p in palabras_masculinas):
        return "M"

    return "O"


def migrar_db_personajes(biblioteca_path: Path) -> Dict[str, Any]:
    """
    Itera por todas las novelas en biblioteca_novelas/ y actualiza concurrentemente
    db_personajes.json inyectando el atributo obligatorio 'genero' ('M', 'F', 'O').
    Utiliza FileLock y reemplazo atómico para evitar corrupción de datos.
    """
    if not biblioteca_path.exists():
        return {
            "novelas_procesadas": 0,
            "personajes_actualizados": 0,
            "detalles": {}
        }

    resultado: Dict[str, Any] = {
        "novelas_procesadas": 0,
        "personajes_actualizados": 0,
        "detalles": {}
    }

    for novela_dir in sorted(biblioteca_path.iterdir()):
        if not novela_dir.is_dir():
            continue

        db_path = novela_dir / "db_personajes.json"
        if not db_path.exists():
            continue

        lock_path = db_path.with_name(f"{db_path.name}.lock")

        try:
            lock = FileLock(str(lock_path), timeout=10.0)
            with lock:
                with open(db_path, "r", encoding="utf-8") as f:
                    datos: Dict[str, Any] = json.load(f)

                cambios_en_novela = 0
                for pid, pdata in datos.items():
                    if not isinstance(pdata, dict):
                        continue

                    genero_actual = pdata.get("genero")
                    if not genero_actual or str(genero_actual).strip().upper() not in ("M", "F", "O", "N"):
                        genero_asignado = deducir_genero_personaje(pid, pdata)
                        pdata["genero"] = genero_asignado
                        cambios_en_novela += 1

                if cambios_en_novela > 0:
                    escribir_y_reemplazar(db_path, datos)
                    logger.info(
                        f"Migración completada en {novela_dir.name}: {cambios_en_novela} personajes actualizados con 'genero'."
                    )

                resultado["novelas_procesadas"] += 1
                resultado["personajes_actualizados"] += cambios_en_novela
                resultado["detalles"][novela_dir.name] = {
                    "modificados": cambios_en_novela,
                    "total_personajes": len(datos)
                }

        except Timeout as err:
            logger.error(f"Timeout al obtener FileLock sobre {db_path}: {err}")
            raise MigracionError(f"Lock timeout en {db_path}") from err
        except Exception as err:
            logger.error(f"Error migrando {db_path}: {err}")
            raise MigracionError(f"Error migrando {db_path}: {err}") from err

    return resultado


def migrar_consistencia_emojis_entidades(biblioteca_path: Path) -> Dict[str, Any]:
    """
    Sincroniza y reconcilia los emojis de db_personajes.json con los descubiertos
    canónicamente en los archivos de entidades de la caché de traducción.
    """
    resultado: Dict[str, Any] = {
        "novelas_procesadas": 0,
        "personajes_actualizados": 0,
        "detalles": {}
    }

    if not biblioteca_path.exists() or not biblioteca_path.is_dir():
        logger.warning(f"Ruta de biblioteca no válida: {biblioteca_path}")
        return resultado

    for novela_dir in biblioteca_path.iterdir():
        if not novela_dir.is_dir() or novela_dir.name.startswith("."):
            continue

        db_path = novela_dir / "db_personajes.json"
        if not db_path.exists():
            continue

        lock_path = novela_dir / "db_personajes.json.lock"

        try:
            with FileLock(str(lock_path), timeout=10):
                with open(db_path, "r", encoding="utf-8") as f:
                    datos = json.load(f)

                cache_dir = novela_dir / ".cache_traduccion"
                emojis_cache: Dict[str, Dict[str, int]] = {}
                if cache_dir.exists():
                    for f_ent in cache_dir.glob("*_entidades.json"):
                        try:
                            with open(f_ent, "r", encoding="utf-8") as fe:
                                ents = json.load(fe)
                            if isinstance(ents, list):
                                for ent in ents:
                                    if isinstance(ent, dict) and "id" in ent and "emoji" in ent and ent["emoji"]:
                                        eid = ent["id"]
                                        emojis_cache.setdefault(eid, {})[ent["emoji"]] = emojis_cache.setdefault(eid, {}).get(ent["emoji"], 0) + 1
                        except Exception as e_cache:
                            logger.debug(f"Error leyendo {f_ent}: {e_cache}")

                cambios_en_novela = 0
                for pid, pdata in datos.items():
                    if not isinstance(pdata, dict):
                        continue
                    if pid in emojis_cache:
                        emoji_canonico = max(emojis_cache[pid].items(), key=lambda item: item[1])[0]
                        if pdata.get("emoji") != emoji_canonico and emoji_canonico != "🎭":
                            logger.info(f"Actualizando emoji de {pid} en {novela_dir.name}: {pdata.get('emoji')} -> {emoji_canonico}")
                            pdata["emoji"] = emoji_canonico
                            cambios_en_novela += 1

                if cambios_en_novela > 0:
                    escribir_y_reemplazar(db_path, datos)
                    logger.info(f"Migración de emojis completada en {novela_dir.name}: {cambios_en_novela} actualizados.")

                resultado["novelas_procesadas"] += 1
                resultado["personajes_actualizados"] += cambios_en_novela
                resultado["detalles"][novela_dir.name] = {
                    "modificados": cambios_en_novela,
                    "total_personajes": len(datos)
                }

        except Timeout as err:
            logger.error(f"Timeout al obtener FileLock sobre {db_path}: {err}")
            raise MigracionError(f"Lock timeout en {db_path}") from err
        except Exception as err:
            logger.error(f"Error migrando emojis en {db_path}: {err}")
            raise MigracionError(f"Error migrando emojis en {db_path}: {err}") from err

    return resultado
