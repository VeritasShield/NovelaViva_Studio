"""
core/compilador_config.py - Resolución y aplicación de límites del compilador (<= 350 LOC).
Separa las reglas de configuración del compilador del ensamblador de systemInstruction.
"""

from typing import Any, Dict, Optional

from core.ia_gemini_config import (
    MAX_ILUSTRACIONES_DEFECTO,
    MAX_VINETAS_DEFECTO,
    asegurar_prompts_defecto_config,
)
from core.ia_generador_imagenes import (
    ASPECT_RATIO_ILUSTRACION_DEFECTO,
    ASPECT_RATIOS_ILUSTRACION,
    CATALOGO_MODELOS_IMAGEN,
    MODELO_IMAGEN_API_DEFECTO,
    validar_aspect_ratio_ilustracion,
    validar_modelo_imagen_api,
)


def _resolver_entero_config(
    clave: str,
    defecto: int,
    config: Optional[Dict[str, Any]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
) -> int:
    """Resuelve una clave numérica de compilador priorizando compilador sobre ia."""
    valor: Any = None
    if isinstance(config, dict) and isinstance(config.get("compilador"), dict):
        if clave in config["compilador"]:
            valor = config["compilador"][clave]
    if valor is None and isinstance(ia_config, dict) and clave in ia_config:
        valor = ia_config[clave]
    if valor is None and isinstance(config, dict) and isinstance(config.get("ia"), dict):
        if clave in config["ia"]:
            valor = config["ia"][clave]
    try:
        return max(0, int(valor)) if valor is not None else defecto
    except (TypeError, ValueError):
        return defecto


def resolver_max_notas_editor(
    config: Optional[Dict[str, Any]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
) -> int:
    """Resuelve max_notas_editor_por_capitulo priorizando compilador sobre ia (defecto 2)."""
    return _resolver_entero_config("max_notas_editor_por_capitulo", 2, config=config, ia_config=ia_config)


def resolver_max_vinetas_svg(
    config: Optional[Dict[str, Any]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
) -> int:
    """Resuelve max_vinetas_por_capitulo priorizando compilador sobre ia (defecto MAX_VINETAS_DEFECTO)."""
    return _resolver_entero_config("max_vinetas_por_capitulo", MAX_VINETAS_DEFECTO, config=config, ia_config=ia_config)


def resolver_max_ilustraciones(
    config: Optional[Dict[str, Any]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
) -> int:
    """Resuelve max_ilustraciones_por_capitulo priorizando compilador sobre ia (defecto MAX_ILUSTRACIONES_DEFECTO)."""
    return _resolver_entero_config(
        "max_ilustraciones_por_capitulo",
        MAX_ILUSTRACIONES_DEFECTO,
        config=config,
        ia_config=ia_config,
    )


def resolver_modelo_imagen_api(
    config: Optional[Dict[str, Any]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
) -> str:
    """Resuelve el modelo API de ilustración bajo demanda desde lista blanca segura."""
    raw: Any = None
    if isinstance(config, dict) and isinstance(config.get("compilador"), dict):
        raw = config["compilador"].get("modelo_imagen_api")
    if raw is None and isinstance(ia_config, dict):
        raw = ia_config.get("modelo_imagen_api")
    if raw is None and isinstance(config, dict) and isinstance(config.get("ia"), dict):
        raw = config["ia"].get("modelo_imagen_api")
    return validar_modelo_imagen_api(raw, defecto=MODELO_IMAGEN_API_DEFECTO)


def resolver_aspect_ratio_ilustraciones(
    config: Optional[Dict[str, Any]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
) -> str:
    """Resuelve la proporción (aspect ratio) de ilustraciones bajo demanda desde lista blanca segura."""
    raw: Any = None
    if isinstance(config, dict) and isinstance(config.get("compilador"), dict):
        raw = config["compilador"].get("aspect_ratio_ilustraciones")
    if raw is None and isinstance(ia_config, dict):
        raw = ia_config.get("aspect_ratio_ilustraciones")
    if raw is None and isinstance(config, dict) and isinstance(config.get("ia"), dict):
        raw = config["ia"].get("aspect_ratio_ilustraciones")
    return validar_aspect_ratio_ilustracion(raw, defecto=ASPECT_RATIO_ILUSTRACION_DEFECTO)


def resolver_config_compilador(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Extrae los límites efectivos del compilador normalizados desde config."""
    cfg = config if isinstance(config, dict) else {}
    cfg_comp = cfg.get("compilador", {}) if isinstance(cfg.get("compilador"), dict) else {}
    cfg_ia = cfg.get("ia", {}) if isinstance(cfg.get("ia"), dict) else {}
    return {
        "permitir_vinetas_decorativas_genericas": bool(
            cfg_comp.get(
                "permitir_vinetas_decorativas_genericas",
                cfg_ia.get("permitir_vinetas_decorativas_genericas", False),
            )
        ),
        "max_vinetas_por_capitulo": resolver_max_vinetas_svg(config=cfg, ia_config=cfg_ia),
        "max_notas_editor_por_capitulo": resolver_max_notas_editor(config=cfg, ia_config=cfg_ia),
        "max_ilustraciones_por_capitulo": resolver_max_ilustraciones(config=cfg, ia_config=cfg_ia),
        "modelo_imagen_api": resolver_modelo_imagen_api(config=cfg, ia_config=cfg_ia),
        "aspect_ratio_ilustraciones": resolver_aspect_ratio_ilustraciones(config=cfg, ia_config=cfg_ia),
    }


def aplicar_config_compilador(
    cfg: Dict[str, Any],
    *,
    permitir_vinetas_decorativas_genericas: bool,
    max_vinetas_por_capitulo: int,
    max_notas_editor_por_capitulo: int,
    max_ilustraciones_por_capitulo: int,
    modelo_imagen_api: Optional[str] = None,
    aspect_ratio_ilustraciones: Optional[str] = None,
) -> Dict[str, Any]:
    """Aplica la configuración del compilador asegurando prompts base completos."""
    comp = cfg.setdefault("compilador", {})
    if not isinstance(comp, dict):
        comp = {}
        cfg["compilador"] = comp
    comp["permitir_vinetas_decorativas_genericas"] = bool(permitir_vinetas_decorativas_genericas)
    comp["max_vinetas_por_capitulo"] = int(max_vinetas_por_capitulo)
    comp["max_notas_editor_por_capitulo"] = int(max_notas_editor_por_capitulo)
    comp["max_ilustraciones_por_capitulo"] = int(max_ilustraciones_por_capitulo)
    if modelo_imagen_api is not None:
        comp["modelo_imagen_api"] = validar_modelo_imagen_api(modelo_imagen_api)
    elif "modelo_imagen_api" not in comp:
        comp["modelo_imagen_api"] = MODELO_IMAGEN_API_DEFECTO
    if aspect_ratio_ilustraciones is not None:
        comp["aspect_ratio_ilustraciones"] = validar_aspect_ratio_ilustracion(aspect_ratio_ilustraciones)
    elif "aspect_ratio_ilustraciones" not in comp:
        comp["aspect_ratio_ilustraciones"] = ASPECT_RATIO_ILUSTRACION_DEFECTO
    asegurar_prompts_defecto_config(cfg)
    return cfg
