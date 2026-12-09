"""
core/ia_gemini_config.py - Configuración de modelos, payloads y validación de lotes Gemini (<= 350 LOC).
"""

import logging
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Union

from core.ia_gemini_diagnostico import diagnosticar_completitud_lote

logger = logging.getLogger("NovelaViva.ClienteGeminiConfig")

PROMPT_SCHEMA_VERSION: str = "2.4"
MODELO_GEMINI_DEFECTO: str = "gemini-3.8-flash"
MAX_VINETAS_DEFECTO: int = 0
MODOS_DESCUBRIMIENTO_VALIDOS = ("unificado", "dos_llamadas", "offline")


def resolver_modo_descubrimiento_entidades(
    config: Optional[Dict[str, Any]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
) -> str:
    """SSOT para el modo de descubrimiento de entidades ('unificado' | 'dos_llamadas' | 'offline')."""
    ia_sec: Dict[str, Any] = {}
    if isinstance(ia_config, dict) and ia_config:
        ia_sec = ia_config
    elif isinstance(config, dict) and isinstance(config.get("ia"), dict):
        ia_sec = config["ia"]
    modo = str(ia_sec.get("modo_descubrimiento_entidades") or "").strip().lower()
    if modo in MODOS_DESCUBRIMIENTO_VALIDOS:
        return modo
    if "descubrimiento_entidades_solo_offline" in ia_sec and ia_sec["descubrimiento_entidades_solo_offline"] is not None:
        return "offline" if bool(ia_sec["descubrimiento_entidades_solo_offline"]) else "dos_llamadas"
    return "unificado" if str(ia_sec.get("provider", "gemini")).strip().lower() == "gemini" else "offline"

CATALOGO_MODELOS_GEMINI: List[Dict[str, str]] = [
    {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash (Recomendado - Free Tier)", "tier": "flash"},
    {"id": "gemini-3.6-flash", "label": "Gemini 3.6 Flash (Fallback - Free Tier)", "tier": "flash"},
    {"id": "gemini-3-flash-preview", "label": "Gemini 3 Flash Preview", "tier": "flash"},
    {"id": "gemini-3.1-flash-lite", "label": "Gemini 3.1 Flash Lite", "tier": "lite"},
    {"id": "gemini-flash-lite-latest", "label": "Gemini Flash-Lite Latest (Lite)", "tier": "lite"},
    {"id": "gemini-2.0-flash", "label": "Gemini 2.0 Flash", "tier": "flash"},
]

MODELOS_CASCADA_DEFECTO = [item["id"] for item in CATALOGO_MODELOS_GEMINI]

MODELOS_CON_THINKING_ZERO = {
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
}

MODELOS_GEMINI_LEGACY_PERMITIDOS = {
    "gemini-2.0-flash-lite",
    "gemini-1.5-flash",
}

MODELOS_GEMINI_PERMITIDOS = set(MODELOS_CASCADA_DEFECTO) | MODELOS_GEMINI_LEGACY_PERMITIDOS

SAFETY_SETTINGS_BLOCK_NONE = [
    {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
]

REGLAS_MARCADORES_TRADUCCION = (
    "REGLAS ESTRICTAS DE DIÁLOGO, PENSAMIENTO Y SALIDA EDITORIAL (PROHIBIDO INVENTAR HABLANTES):\n"
    "0. TÍTULO DEL CAPÍTULO: Si el texto comienza con un encabezado de capítulo (ej. '# Chapter X: Title'), DEBES traducir el título completo al español literario (ej. '# Capítulo X: Título Traducido'). NUNCA dejes títulos en inglés.\n"
    "1. SOLO traduce como diálogo con raya (—) las oraciones que estén entre comillas dobles (“...”) en el original donde un personaje hable en voz alta. PROHIBIDO inventar verbos de habla o atribuir diálogos a personajes ausentes sobre superficies físicas o inanimadas (gotas húmedas, mesas o espejos formando palabras deben traducirse siempre entre comillas latinas «...» SIN raya em-dash y SIN atribuirles verbos de habla).\n"
    "2. MARCADORES DE HABLANTE ESTRICTOS (⟦H:id⟧ / ⟦H:anonimo⟧ / ⟦H:desconocido⟧): Usa exactamente el `id` del glosario estructurado mediante `⟦H:id⟧` al INICIO de la línea de diálogo hablada justo antes de `—` (`CORRECTO`: `⟦H:elena⟧ —Es hora de partir —susurró Elena.`). Si quien habla es un extra sin nombre ('A guard', 'One bystander'), usa `⟦H:anonimo⟧`; si la identidad es genuinamente ambigua, usa `⟦H:desconocido⟧` (NUNCA adivines). PROHIBIDO colocar `⟦H:...⟧` dentro de narración sin habla ni en mitad de una acotación (`INCORRECTO`: `El corazón de ⟦H:elena⟧ Elena latió fuerte.` / `—Es hora —susurró ⟦H:elena⟧ Elena.`).\n"
    "3. En oraciones como 'A looked at B and asked: “...”', quien habla es el sujeto agente (A), NUNCA la persona mirada (B).\n"
    "4. FORMATO DE DIÁLOGOS Y ACOTACIÓN (RAYA ESPAÑOLA OBLIGATORIA): Usa SIEMPRE raya de diálogo española (—) al inicio del parlamento y para abrir la acotación (ej. `⟦H:personaje_id⟧ —Texto hablado —preguntó Personaje.`). PROHIBIDO envolver parlamentos hablados en comillas latinas (`«...»`), rectas (`\"...\"`) o tipográficas (`“...”`), reservando `«...»` exclusivamente para inscripciones inanimadas, letreros o títulos de obras. PROHIBIDO poner una raya antes del nombre del personaje ('—preguntó —Personaje' o 'de —Personaje' es INCORRECTO).\n"
    "5. PENSAMIENTOS INTERNOS UNIFICADOS (⟦P:id|texto⟧ y <em>): Envuelve todo pensamiento o monólogo interior identificable con `⟦P:id|texto del pensamiento⟧`, dejando SIEMPRE fuera las acciones físicas del narrador (`CORRECTO`: `⟦P:elena|¡El sello se ha roto!⟧ En ese instante...`; `INCORRECTO`: `<em>¡El sello se ha roto!</em> En ese instante...`). Reserva `<em>...</em>` ESTRICTAMENTE para énfasis léxico breve de 1–3 palabras o énfasis sin pensador.\n"
    "6. FIDELIDAD ESTRUCTURAL Y PROHIBICIÓN DE <figure>/<svg>: Traduce únicamente el contenido presente en el original sin inventar títulos intermedios (# Capítulo...) ni eslóganes finales. PROHIBIDO EMITIR etiquetas `<figure>` o `<svg>` crudas: todas las viñetas escénicas se generan de forma determinista aguas abajo.\n"
    "7. LEYES DE ESCALA Y RITMO VIVO: Modula la intensidad con `escala-susurro`, `escala-grito`, `escala-rugido` o `escala-colosal` según el peso dramático real. En pensamientos internos de pánico, terror o conmoción genuina SÍ puedes usar `escala-grito` junto a física/materia; reserva la prohibición de `escala-colosal` o `fx-sangre` estrictamente para pensamientos cotidianos o monólogos cómicos. PROHIBIDO duplicar palabras o gritos que hagan eco del párrafo anterior.\n"
    "8. NOTAS DE EDITOR: Máximo 2 nota(s) (incluye activamente de 1 a 2) de comentario editorial cómplice o irónico (`<div class=\"editor-note\">...</div>`), abriendo con emojis variados (ej. 🍿, 💀, 🕵️‍♂️) y humor vivo sobre lo ocurrido en escena (sin spoilers ni tono enciclopédico), distancia mínima de 8 párrafos entre ellas.\n"
    "9. SEPARADORES DE ESCENA: Si el texto contiene la etiqueta `<hr class=\"scene-break\" />`, consérvala EXACTAMENTE igual en su propia línea sin omitirla.\n"
    "10. MOTOR EDITORIAL VIVO Y FX COMBINABLES (2–4 MOMENTOS): Prioriza activamente de 2 a 4 clímax clave (onomatopeyas, exclamaciones, reacciones de pánico, impactos o revelaciones) aplicando combinaciones de 3 capas con `+` sobre la frase dramática completa (`⟦FX:escala-susurro+fx-susurro+fx-oscuridad|...⟧`, `⟦FX:escala-grito+fx-terror+fx-fuego|¡Arde todo!⟧`, `⟦FX:escala-colosal+fx-revelacion+fx-luz|¡Despierta!⟧`; Capa A `escala-susurro`/`escala-grito`/`escala-rugido`/`escala-colosal`, Capa B `fx-grito`/`fx-terror`/`fx-impacto`/`fx-revelacion`/`fx-locura`/`fx-susurro`, Capa C `fx-sangre`/`fx-corte`/`fx-fuego`/`fx-hielo`/`fx-veneno`/`fx-luz`/`fx-oscuridad`). Como complemento secundario, puedes usar un estilo atómico de `[FX ACTIVOS]` con `⟦FX:estilo|texto⟧`. "
    "Solo si surge una manifestación estética recurrente genuinamente nueva no cubierta por `[FX ACTIVOS]`, emite como máximo 1 línea al final: "
    "`⟦PROPUESTA_FX: {\"id_efecto\":\"slug_unico\",\"clases_aplicar\":[\"fx-slug-unico\"],\"contexto_previo_requerido\":[\"ctx1\"],\"frases_o_palabras_dialogo\":[\"gatillo1\"]}⟧`. PROHIBIDO re-proponer estilos o reglas ya listados en `[FX ACTIVOS]`.\n"
)

REGLA_ENTIDADES_UNIFICADAS: str = (
    "11. ENTIDADES NUEVAS Y ALIAS (DELTA ESTRICTO AL FINAL): Si aparece un personaje con nombre propio o un sitio escénico relevante "
    "AUSENTE en `[GLOSARIO ESTRUCTURADO]`, úsalo con un slug snake_case consistente en `⟦H:id⟧`/`⟦P:id|...⟧` y añade al FINAL 1 línea por entidad: "
    "`⟦PROPUESTA_ENTIDAD: {\"id\":\"slug\",\"tipo\":\"personaje\",\"nombre_mostrar\":\"Nombre\",\"alias\":[\"Alias\"],\"genero\":\"M\",\"rol\":\"Rol breve\"}⟧` "
    "(o `\"tipo\":\"sitio\",\"claves\":[\"Nombre\"]`). Si descubres un alias nuevo para un personaje YA listado, usa su id existente y añade "
    "`⟦PROPUESTA_ENTIDAD: {\"id\":\"id_existente\",\"accion\":\"alias\",\"alias\":[\"Nuevo Alias\"]}⟧`. "
    "PROHIBIDO re-declarar entidades ya listadas o roles genéricos sin nombre (guardia, transeúnte, cliente). Si no hay novedades, no emitas nada."
)

PREAMBULO_EDITORIAL_DEFECTO: str = (
    "Actúa como el Motor Editorial de NovelaViva Studio. Traduce y adapta este capítulo al español literario.\n"
    "REGLAS OBLIGATORIAS DE SALIDA:\n"
    "1. FIDELIDAD TOTAL: Traduce cada párrafo íntegro con prosa literaria natural en español, "
    "corrigiendo errores evidentes de OCR/scraper sin omitir ni resumir hechos, y respetando "
    "el género y tratamiento de cada personaje según el glosario estructurado.\n"
    "2. CAJAS DE SISTEMA (.special-box): Solo usa `<div class=\"special-box\">...</div>` cuando el texto "
    "original contenga fichas, notificaciones de sistema, inscripciones destacadas o diarios literales."
)

PROMPT_DESCUBRIR_ENTIDADES_DEFECTO: str = (
    "Extrae únicamente personajes y sitios nuevos relevantes que no estén en {conocidos_json} dentro de:\n{texto}"
)


def asegurar_prompts_defecto_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Garantiza prompts base completos sin sobrescribir plantillas personalizadas."""
    prompts = cfg.setdefault("prompts", {})
    if not isinstance(prompts, dict):
        prompts = {}
        cfg["prompts"] = prompts
    if not str(prompts.get("traduccion_literaria") or "").strip():
        prompts["traduccion_literaria"] = PREAMBULO_EDITORIAL_DEFECTO
    if not str(prompts.get("descubrir_entidades") or "").strip():
        prompts["descubrir_entidades"] = PROMPT_DESCUBRIR_ENTIDADES_DEFECTO
    return cfg


def construir_config_defecto() -> Dict[str, Any]:
    """SSOT de configuración limpia para clones sin config.json."""
    tiene_clave_env = bool(extraer_claves_api())
    return {
        "paths": {"global_db": "global_db", "biblioteca_novelas": "biblioteca_novelas"},
        "ia": {
            "provider": "gemini" if tiene_clave_env else "offline",
            "fallback_to_offline": True,
            "modo_descubrimiento_entidades": "unificado",
            "descubrimiento_entidades_solo_offline": False,
            "gemini": {
                "api_key_env": "GEMINI_API_KEY",
                "model": MODELO_GEMINI_DEFECTO,
                "fallback_models": ["gemini-3.6-flash", "gemini-flash-lite-latest"],
                "api_key": "",
            },
        },
        "compilador": {
            "permitir_vinetas_decorativas_genericas": False,
            "max_vinetas_por_capitulo": MAX_VINETAS_DEFECTO,
            "max_notas_editor_por_capitulo": 2,
        },
        "prompts": {
            "descubrir_entidades": PROMPT_DESCUBRIR_ENTIDADES_DEFECTO,
            "traduccion_literaria": PREAMBULO_EDITORIAL_DEFECTO,
        },
        "pdf": {"margin": "1.5cm"},
    }


def _parsear_pool_claves(raw: Any) -> List[str]:
    """Descompone una cadena delimitada o secuencia en claves únicas preservando el orden."""
    tokens: List[str] = []
    if isinstance(raw, str):
        for part in re.split(r'[,;\r\n]+', raw.strip()):
            tok = part.strip()
            if tok:
                tokens.append(tok)
    elif isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, str):
                for part in re.split(r'[,;\r\n]+', item.strip()):
                    tok = part.strip()
                    if tok:
                        tokens.append(tok)
    return list(dict.fromkeys(tokens))


def extraer_claves_api(
    api_key_raw: Optional[Union[str, Sequence[str]]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Extrae y deduplica el pool de claves Gemini (config.json -> GEMINI_API_KEYS -> GEMINI_API_KEY)."""
    if api_key_raw is not None:
        return _parsear_pool_claves(api_key_raw)

    gemini_cfg: Dict[str, Any] = {}
    if isinstance(ia_config, dict) and isinstance(ia_config.get("gemini"), dict):
        gemini_cfg = ia_config["gemini"]
    elif isinstance(config, dict):
        if isinstance(config.get("ia"), dict) and isinstance(config["ia"].get("gemini"), dict):
            gemini_cfg = config["ia"]["gemini"]
        elif isinstance(config.get("gemini"), dict):
            gemini_cfg = config["gemini"]

    claves_cfg = list(dict.fromkeys(
        _parsear_pool_claves(gemini_cfg.get("api_keys"))
        + _parsear_pool_claves(gemini_cfg.get("api_key"))
    ))
    if claves_cfg:
        return claves_cfg

    api_key_env = str(gemini_cfg.get("api_key_env") or "GEMINI_API_KEY").strip()
    candidatos_env: List[str] = []
    if api_key_env and api_key_env != "GEMINI_API_KEY":
        candidatos_env.append(api_key_env)
    candidatos_env.extend(["GEMINI_API_KEYS", "GEMINI_API_KEY"])
    for var_env in dict.fromkeys(candidatos_env):
        claves_env = _parsear_pool_claves(os.environ.get(var_env, ""))
        if claves_env:
            return claves_env
    return []


def es_modelo_gemini_valido(modelo: Optional[str]) -> bool:
    """Indica si el identificador corresponde a un modelo Gemini soportado."""
    if not modelo or not isinstance(modelo, str):
        return False
    limpio = modelo.strip()
    return limpio.startswith("gemini-") and limpio in MODELOS_GEMINI_PERMITIDOS


def obtener_modelo_gemini_valido(
    cfg_model: Optional[str] = None,
    ia_config: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
) -> str:
    """Retorna un modelo Gemini válido, asegurando compatibilidad con modelos vigentes."""
    if not cfg_model:
        gemini_cfg: Dict[str, Any] = {}
        if isinstance(ia_config, dict):
            gemini_cfg = ia_config.get("gemini", {})
        if not gemini_cfg and isinstance(config, dict):
            gemini_cfg = config.get("gemini", {})
        cfg_model = gemini_cfg.get("model", MODELO_GEMINI_DEFECTO)

    if not cfg_model or not isinstance(cfg_model, str):
        return MODELO_GEMINI_DEFECTO

    modelo_limpio = cfg_model.strip()
    if not es_modelo_gemini_valido(modelo_limpio):
        return "gemini-flash-lite-latest"
    return modelo_limpio


def resolver_cascada_modelos_gemini(
    modelo_primario: str,
    fallback_models: Optional[List[str]] = None,
    ia_config: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Construye la cascada ordenada de modelos Gemini sin duplicados ni retirados."""
    primario = obtener_modelo_gemini_valido(cfg_model=modelo_primario, ia_config=ia_config, config=config)
    crudos = fallback_models
    if crudos is None and isinstance(ia_config, dict):
        gem_cfg = ia_config.get("gemini", {})
        if isinstance(gem_cfg, dict):
            crudos = gem_cfg.get("fallback_models")
    if crudos is None and isinstance(config, dict):
        gem_cfg = config.get("gemini", {})
        if isinstance(gem_cfg, dict):
            crudos = gem_cfg.get("fallback_models")

    if isinstance(crudos, (list, tuple)) and len(crudos) > 0:
        validos = [m.strip() for m in crudos if isinstance(m, str) and es_modelo_gemini_valido(m)]
        return list(dict.fromkeys([primario, *validos]))
    return [primario] + [m for m in MODELOS_CASCADA_DEFECTO if m != primario]


def validar_completitud_lote(texto_trad: str, texto_orig: str) -> bool:
    """Verifica que la traducción no haya sufrido truncamiento silencioso."""
    return diagnosticar_completitud_lote(texto_trad, texto_orig) is None


def construir_payload_traduccion(
    prompt: str,
    modelo: str,
    system_instruction: Optional[str] = None,
    thinking_budget: int = 0,
) -> Dict[str, Any]:
    """Construye el payload Gemini con systemInstruction nativa opcional, thinkingBudget y safetySettings."""
    gen_config: Dict[str, Any] = {
        "temperature": 0.3,
        "topP": 0.95,
        "maxOutputTokens": 32768,
    }
    if modelo in MODELOS_CON_THINKING_ZERO:
        gen_config["thinkingConfig"] = {"thinkingBudget": max(0, int(thinking_budget))}

    payload: Dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": gen_config,
        "safetySettings": SAFETY_SETTINGS_BLOCK_NONE,
    }
    if system_instruction and system_instruction.strip():
        payload["systemInstruction"] = {"parts": [{"text": system_instruction.strip()}]}
    return payload


def construir_payload_descubrimiento_json(
    prompt: str,
    modelo: Optional[str] = None,
    thinking_budget: int = 0,
) -> Dict[str, Any]:
    """Construye el payload JSON Schema estructurado para descubrimiento de entidades."""
    gen_config: Dict[str, Any] = {
        "response_mime_type": "application/json",
        "response_schema": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "tipo": {"type": "STRING", "enum": ["personaje", "sitio"]},
                    "nombre_mostrar": {"type": "STRING"},
                    "alias": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "genero": {"type": "STRING", "enum": ["M", "F", "O", "N"]},
                    "emoji": {"type": "STRING"},
                    "color_texto": {"type": "STRING"},
                    "color_fondo": {"type": "STRING"},
                    "color_borde": {"type": "STRING"},
                    "personalidad": {"type": "STRING"},
                },
                "required": [
                    "id", "tipo", "nombre_mostrar", "alias", "genero",
                    "emoji", "color_texto", "color_fondo", "color_borde",
                ],
            },
        },
    }
    if modelo and modelo in MODELOS_CON_THINKING_ZERO:
        gen_config["thinkingConfig"] = {"thinkingBudget": max(0, int(thinking_budget))}
    return {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": gen_config,
        "safetySettings": SAFETY_SETTINGS_BLOCK_NONE,
    }
