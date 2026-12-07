"""
core/ia_gemini_config.py - Configuración de modelos, payloads y validación de lotes Gemini (<= 350 LOC).
"""

import logging
import re
from typing import Any, Dict, Optional

logger = logging.getLogger("NovelaViva.ClienteGeminiConfig")

PROMPT_SCHEMA_VERSION: str = "2.1"

MODELOS_CASCADA_DEFECTO = [
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
]

MODELOS_CON_THINKING_ZERO = {
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
}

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
    "7. LEYES DE ESCALA: PROHIBIDO usar escala-colosal o fx-sangre en pensamientos o monólogos cómicos. PROHIBIDO duplicar palabras o gritos que hagan eco del párrafo anterior.\n"
    "8. NOTAS DE EDITOR: Máximo 2 notas de editor breves por capítulo (`<div class=\"editor-note\">...</div>`), con distancia mínima de 8 párrafos entre ellas.\n"
    "9. SEPARADORES DE ESCENA: Si el texto contiene la etiqueta `<hr class=\"scene-break\" />`, consérvala EXACTAMENTE igual en su propia línea sin omitirla.\n"
)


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
        cfg_model = gemini_cfg.get("model", "gemini-3-flash-preview")

    if not cfg_model or not isinstance(cfg_model, str):
        return "gemini-3-flash-preview"

    modelo_limpio = cfg_model.strip()
    modelos_permitidos = set(MODELOS_CASCADA_DEFECTO) | {
        "gemini-2.0-flash-lite",
        "gemini-1.5-flash",
    }
    if not modelo_limpio.startswith("gemini-") or modelo_limpio not in modelos_permitidos:
        return "gemini-flash-lite-latest"
    return modelo_limpio


def validar_completitud_lote(texto_trad: str, texto_orig: str) -> bool:
    """Verifica que la traducción no haya sufrido truncamiento silencioso."""
    if not texto_trad or not texto_trad.strip():
        return False
    t_trad, t_orig = texto_trad.strip(), texto_orig.strip()
    if len(t_orig) >= 300 and len(t_trad) < int(len(t_orig) * 0.45):
        logger.warning(f"[Completitud] Lote rechazado por longitud insuficiente: {len(t_trad)} vs {len(t_orig)} chars.")
        return False
    if len(t_orig) >= 300 and not re.search(r'(?:[:.!?»”"’\'…\-_#*\]\)\>]|⟦/[A-Z]+⟧)$', t_trad):
        logger.warning(f"[Completitud] Lote rechazado por terminar cortado sin puntuación terminal: '{t_trad[-35:]}'.")
        return False
    return True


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


def construir_payload_descubrimiento_json(prompt: str) -> Dict[str, Any]:
    """Construye el payload JSON Schema estructurado para descubrimiento de entidades."""
    return {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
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
        },
        "safetySettings": SAFETY_SETTINGS_BLOCK_NONE,
    }
