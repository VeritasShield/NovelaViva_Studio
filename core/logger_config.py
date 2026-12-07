"""
NovelaViva Studio - Centralized Application Logging System
==========================================================
Provides standardized logging configuration with thread-safe RotatingFileHandler,
directory auto-creation, structured formatting, and zero log spam.
"""

import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
from typing import Optional

_LOGGING_INITIALIZED = False
DEFAULT_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
DEFAULT_BACKUP_COUNT = 5
DEFAULT_FORMAT = "%(asctime)s [%(levelname)s] [%(name)s]: %(message)s"


def setup_logging(
    log_level: int = logging.INFO,
    log_dir: Optional[Path] = None,
    console_output: bool = True,
    log_filename: str = "novelaviva_studio.log",
    force: bool = False
) -> logging.Logger:
    """
    Initializes application-wide structured logging attached to the 'NovelaViva' root logger.
    Avoids duplicate handlers and configures a rotating file handler with bounded disk storage.
    """
    global _LOGGING_INITIALIZED

    env_log_dir = os.environ.get("NOVELAVIVA_LOG_DIR", "").strip()
    default_log_dir = Path(env_log_dir) if env_log_dir else (Path(__file__).resolve().parent.parent / "logs")
    target_dir = (log_dir or default_log_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    log_file = target_dir / log_filename

    parent_logger = logging.getLogger("NovelaViva")
    parent_logger.setLevel(log_level)

    # Reconfigura handlers si es la primera vez o si se fuerza
    if not _LOGGING_INITIALIZED or force:
        if force:
            for h in list(parent_logger.handlers):
                parent_logger.removeHandler(h)
                h.close()
        formatter = logging.Formatter(DEFAULT_FORMAT)

        # 1. Rotating File Handler (bounded to 5MB x 5 backups)
        file_handler = RotatingFileHandler(
            filename=str(log_file),
            maxBytes=DEFAULT_MAX_BYTES,
            backupCount=DEFAULT_BACKUP_COUNT,
            encoding="utf-8"
        )
        file_handler.setLevel(log_level)
        file_handler.setFormatter(formatter)
        parent_logger.addHandler(file_handler)

        # 2. Console Handler (if requested and no StreamHandler exists)
        if console_output and not any(isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler) for h in parent_logger.handlers):
            console_handler = logging.StreamHandler()
            console_handler.setLevel(log_level)
            console_handler.setFormatter(formatter)
            parent_logger.addHandler(console_handler)

        _LOGGING_INITIALIZED = True

    return parent_logger


def get_logger(component_name: str) -> logging.Logger:
    """
    Returns a child logger scoped under the 'NovelaViva' hierarchy.
    Example: get_logger('Scraper') -> 'NovelaViva.Scraper'
    """
    clean_name = component_name.strip()
    if clean_name.startswith("NovelaViva."):
        return logging.getLogger(clean_name)
    if clean_name == "NovelaViva":
        return logging.getLogger("NovelaViva")
    return logging.getLogger(f"NovelaViva.{clean_name}")
