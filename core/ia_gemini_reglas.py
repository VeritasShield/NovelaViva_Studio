"""
core/ia_gemini_reglas.py - SSOT de reglas editoriales, constantes de seguridad y builders de payload Gemini (<= 350 LOC).
Módulo sin dependencias internas para garantizar 0 ciclos de importación.
"""

from typing import Any, Dict, List, Optional

MODELOS_CON_THINKING_ZERO = {
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
}

SAFETY_SETTINGS_BLOCK_NONE = [
    {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
]

REGLA_BLOQUE_1_CONTINUACION: tuple[str, ...] = (
    "TÍTULO DEL CAPÍTULO: Si el texto comienza con un encabezado de capítulo (ej. '# Chapter X: Title'), DEBES traducir el título completo al español literario (ej. '# Capítulo X: Título Traducido'). NUNCA dejes títulos en inglés.",
    "SEPARADORES DE ESCENA: Si el texto contiene la etiqueta `<hr class=\"scene-break\" />`, consérvala EXACTAMENTE igual en su propia línea sin omitirla.",
    "FIDELIDAD ESTRUCTURAL Y PROHIBICIÓN DE <figure>/<svg>: Traduce únicamente el contenido presente en el original sin inventar títulos intermedios (# Capítulo...) ni eslóganes finales. PROHIBIDO EMITIR etiquetas `<figure>` o `<svg>` crudas: todas las viñetas escénicas se generan de forma determinista aguas abajo.",
)

REGLA_BLOQUE_2_VOCES: tuple[str, ...] = (
    "DIÁLOGOS REALES VS. INSCRIPCIONES: SOLO traduce como diálogo con raya (—) las oraciones entre comillas dobles (“...”) donde un personaje hable en voz alta. Superficies físicas o inanimadas (gotas, mesas, espejos formando palabras) van siempre entre comillas latinas «...» SIN raya em-dash y SIN verbos de habla.",
    "MARCADORES DE HABLANTE ESTRICTOS (⟦H:id⟧ / ⟦H:anonimo⟧ / ⟦H:desconocido⟧): Usa exactamente el `id` del glosario estructurado mediante `⟦H:id⟧` al INICIO de la línea hablada justo antes de `—` (`CORRECTO`: `⟦H:elena⟧ —Es hora de partir —susurró Elena.`). Si habla un extra sin nombre ('A guard'), usa `⟦H:anonimo⟧`; si la identidad es ambigua, usa `⟦H:desconocido⟧` (NUNCA adivines). PROHIBIDO colocar `⟦H:...⟧` dentro de narración sin habla ni en mitad de acotación (`INCORRECTO`: `El corazón de ⟦H:elena⟧ Elena latió fuerte.` / `—Es hora —susurró ⟦H:elena⟧ Elena.`).",
    "SUJETO AGENTE DEL HABLA: En oraciones como 'A looked at B and asked: “...”', quien habla es el sujeto agente (A), NUNCA la persona mirada (B).",
    "FORMATO DE DIÁLOGOS Y ACOTACIÓN (RAYA ESPAÑOLA OBLIGATORIA): Usa SIEMPRE raya española (—) al inicio del parlamento y para abrir la acotación (ej. `⟦H:personaje_id⟧ —Texto hablado —preguntó Personaje.`). PROHIBIDO envolver parlamentos hablados en comillas latinas (`«...»`), rectas (`\"...\"`) o tipográficas (`“...”`), reservando `«...»` para inscripciones, letreros o títulos. PROHIBIDO poner raya antes del nombre del personaje ('—preguntó —Personaje' es INCORRECTO).",
    "PENSAMIENTOS INTERNOS UNIFICADOS (⟦P:id|texto⟧ y <em>): Envuelve todo pensamiento o monólogo interior identificable con `⟦P:id|texto del pensamiento⟧`, dejando SIEMPRE fuera las acciones físicas del narrador (`CORRECTO`: `⟦P:elena|¡El sello se ha roto!⟧ En ese instante...`; `INCORRECTO`: `<em>¡El sello se ha roto!</em> En ese instante...`). Reserva `<em>...</em>` ESTRICTAMENTE para énfasis léxico breve de 1–3 palabras.",
)

REGLA_ENTIDAD_TEXTO: str = (
    "ENTIDADES NUEVAS Y ALIAS (DELTA ESTRICTO AL FINAL): Si aparece un personaje con nombre propio o sitio escénico relevante "
    "AUSENTE en `[GLOSARIO ESTRUCTURADO]`, úsalo con slug snake_case consistente en `⟦H:id⟧`/`⟦P:id|...⟧` y añade al FINAL 1 línea por entidad: "
    "`⟦PROPUESTA_ENTIDAD: {\"id\":\"slug\",\"tipo\":\"personaje\",\"nombre_mostrar\":\"Nombre\",\"alias\":[\"Alias\"],\"genero\":\"M\",\"rol\":\"Rol breve\"}⟧` "
    "(o `\"tipo\":\"sitio\",\"nombre_mostrar\":\"Nombre Legible\",\"claves\":[\"Nombre Legible\",\"Término en idioma original\"]`, incluyendo el término original junto al español en `claves`). "
    "Si descubres una forma evolutiva, título, epíteto o apodo nuevo para un personaje YA listado, usa su id existente y añade "
    "`⟦PROPUESTA_ENTIDAD: {\"id\":\"id_existente\",\"accion\":\"alias\",\"alias\":[\"Nuevo Alias\"]}⟧` (NUNCA lo declares como personaje separado). "
    "Opcional: `\"emoji\"` (1 emoji único representativo), `\"apariencia_visual\"` (anatomía/rasgos físicos permanentes, backfill autónomo si `visual=` está vacío) y `\"atuendo_habitual\"` "
    "(vestimenta cotidiana del arco, `<= 140 caracteres`, backfill autónomo si `atuendo=` está vacío y el personaje viste ropa cotidiana recurrente) en personajes, y `\"descripcion_visual\"` en sitios nuevos; para un cambio "
    "PERMANENTE ya establecido (cicatriz, prótesis, objeto fijo del lugar) usa `{\"id\":\"id_existente\",\"accion\":\"rasgo_visual\",\"rasgo\":\"descripción concisa <= 120 caracteres\"}` "
    "(personaje), `{\"id\":\"id_existente\",\"accion\":\"atuendo_habitual\",\"atuendo_habitual\":\"descripción concisa <= 140 caracteres\"}` "
    "(reemplazo permanente de vestimenta del arco) o `{\"id\":\"sitio_existente\",\"tipo\":\"sitio\",\"accion\":\"cambio_visual\",\"detalle\":\"descripción concisa <= 120 caracteres\"}` (sitio); "
    "para rangos o niveles de poder usa `{\"id\":\"slug\",\"tipo\":\"rango\",\"nombre_mostrar\":\"Nombre\",\"tier\":1,\"claves\":[\"Nombre\",\"Término original\"]}` (`tier` entero `1..5`; si un capítulo posterior revela el nombre completo, abreviaturas o claves nuevas de un rango ya listado, re-emite su id con las claves/nombre nuevos para enriquecerlo sin duplicarlo; en sistemas con más de 5 niveles o subniveles —bajo/medio/alto, inicial/medio/tardío/pico, capas 1–9— registra SOLO el reino o rango principal mapeado a las 5 bandas de impacto `tier 1..5`, evitando inflación temprana: ubica rangos iniciales/mortales en `tier 1..2` y reserva `4..5` para la cúspide confirmada de la escala); "
    "para terminología recurrente (facciones, artefactos, organizaciones o conceptos clave) usa `{\"id\":\"slug\",\"tipo\":\"termino\",\"termino_es\":\"Nombre ES\",\"claves_origen\":[\"Original\"],\"categoria\":\"faccion|artefacto|organizacion|concepto\"}`; "
    "PROHIBIDO registrar detalles efímeros o vestimenta situacional/temporal (lluvia, sangrado, barro, moretones, poses pasajeras, traje de baño/playa, pijama, bata, disfraz, gala, ropa mojada/rasgada). "
    "PROHIBIDO re-declarar entidades listadas, proponer facciones/civilizaciones/imperios/organizaciones colectivas que no hablan como individuos, "
    "especies o formas evolutivas genéricas, o roles genéricos sin nombre (guardia, transeúnte). Si no hay novedades, no emitas nada."
)

def formatear_regla_notas_editor(limite: int) -> str:
    """SSOT de dirección editorial para notas del editor según límite configurado."""
    lim = max(0, int(limite))
    if lim == 0:
        return 'NOTAS DE EDITOR: (DESACTIVADAS) PROHIBIDO emitir bloques <div class="editor-note"> ni comentarios de editor en este capítulo.'
    return (
        f'NOTAS DE EDITOR: Máximo {lim} nota(s) (incluye activamente de 1 a {lim}) de comentario editorial cómplice, mordaz o divertido '
        'con formato `<div class="editor-note"><strong>[🍿] Nota del Editor:</strong> ...</div>`, variando el emoji de apertura '
        '(ej. 🍿, 💀, 🕵️‍♂️, 🔥) y reaccionando con humor vivo ante giros o momentos memorables (sin spoilers ni tono enciclopédico), '
        'con distancia mínima de 8 párrafos entre ellas.'
    )


def formatear_regla_ilustraciones(limite: int) -> str:
    """SSOT de la Regla 14 (ilustraciones editoriales) para Gemini y Puente Web."""
    lim = max(0, int(limite))
    if lim == 0:
        return 'ILUSTRACIONES EDITORIALES: (DESACTIVADAS) PROHIBIDO emitir marcadores `⟦ILUSTRACION:...⟧` en este capítulo.'
    return (
        f'ILUSTRACIONES EDITORIALES (1–{lim} MOMENTOS VISUALES): Si el capítulo ofrece escenas visuales icónicas, sugiere en su propia línea separada '
        f'(fuera de cajas y diálogos) de 1 a {lim} marcadores ligeros con formato `⟦ILUSTRACION: descripción visual cinematográfica en español | pie breve opcional⟧`. '
        'Nombra SIEMPRE por su nombre propio del glosario (nunca solo descripciones genéricas como "una mujer" o "un anciano"), junto con su género y rasgo visual clave, a cada personaje presente; '
        'incluye anclaje espacial explícito (interior vs. exterior) y escala real de objetos clave '
        '(nunca traslades al exterior objetos situados en interiores), con composición limpia de 1–2 planos. PROHIBIDO describir texto superpuesto o globos de diálogo.'
    )


REGLA_BLOQUE_3_DIRECCION: tuple[str, ...] = (
    "DIRECCIÓN DE ESCALA Y FX COMBINABLES (2–4 MOMENTOS): Prioriza activamente de 2 a 4 clímax clave (onomatopeyas, exclamaciones cortas, reacciones de pánico o revelaciones) aplicando combinaciones de 3 capas con `+` (`⟦FX:escala-susurro+fx-susurro+fx-oscuridad|...⟧`, `⟦FX:escala-grito+fx-terror+fx-fuego|¡Arde todo!⟧`, `⟦FX:escala-colosal+fx-revelacion+fx-luz|¡Despierta!⟧`; Capa A `escala-susurro`/`escala-grito`/`escala-rugido`/`escala-colosal`, Capa B `fx-grito`/`fx-terror`/`fx-impacto`/`fx-revelacion`/`fx-locura`/`fx-susurro`, Capa C `fx-sangre`/`fx-corte`/`fx-fuego`/`fx-hielo`/`fx-veneno`/`fx-luz`/`fx-oscuridad`). "
    "Aplica `escala-grito`, `escala-rugido` y `escala-colosal` SOLO a exclamaciones cortas, onomatopeyas o frases de 1–5 palabras de alto impacto (NUNCA a oraciones largas multi-cláusula); si es un estallido independiente de 1–5 palabras SIN marcadores `⟦H:...⟧` ni `⟦P:...⟧`, colócalo en su propia línea separada para activarlo como bloque clímax visual (.fx-bloque) (si lleva `⟦H:...⟧` o `⟦P:...⟧` permanece en línea). En pensamientos de pánico, terror o conmoción genuina SÍ puedes usar `escala-grito` con física/materia; prohíbe `escala-colosal` o `fx-sangre` en pensamientos cotidianos o cómicos y PROHIBIDO duplicar gritos eco. "
    "RIQUEZA EXPRESIVA (8–14 FX POR CAPÍTULO): Dosifica de 8 a 14 marcas `⟦FX:...⟧` variadas entre onomatopeyas, impactos físicos súbitos, sensaciones viscerales, susurros y remates memorables (incluso dentro de `<div class=\"special-box\" data-tema=\"sistema|pergamino|expediente\">...</div>`, eligiendo el `data-tema` exacto según la naturaleza de cada caja). "
    "Como complemento secundario usa estilos de `[FX ACTIVOS]` con `⟦FX:estilo|texto⟧`, priorizando siempre combinaciones de 3 capas y estilos ya disponibles. Solo si surge una estética, aura o fenómeno recurrente del mundo/arco NO cubierto por `[FX ACTIVOS]` ni por las 3 capas, propón opcionalmente de 0 a 1 línea al final: `⟦PROPUESTA_FX: {\"id_efecto\":\"slug_unico\",\"clases_aplicar\":[\"fx-slug-unico\"],\"contexto_previo_requerido\":[\"ctx1\"],\"frases_o_palabras_dialogo\":[\"gatillo1\"]}⟧` (PROHIBIDO proponer nombres propios de personajes/lugares, escenas de un solo uso o casi-duplicados de `[FX ACTIVOS]`; cualquier `⟦FX:slug|texto⟧` respaldado por una `PROPUESTA_FX` declarada en este capítulo se renderiza desde esta misma compilación y en recompilaciones, mientras que slugs inventados sin propuesta degradan a texto plano).",
    formatear_regla_notas_editor(2),
    formatear_regla_ilustraciones(2),
)

REGLAS_MARCADORES_TRADUCCION: str = "\n".join([
    *[f"{idx}. {r}" for idx, r in enumerate(REGLA_BLOQUE_1_CONTINUACION, start=3)],
    "BLOQUE 2 — VOCES Y PERSONAJES:",
    *[f"{idx}. {r}" for idx, r in enumerate(REGLA_BLOQUE_2_VOCES, start=6)],
    "BLOQUE 3 — DIRECCIÓN EDITORIAL VIVA:",
    *[f"{idx}. {r}" for idx, r in enumerate(REGLA_BLOQUE_3_DIRECCION, start=11)],
])

REGLA_ENTIDADES_UNIFICADAS: str = f"11. {REGLA_ENTIDAD_TEXTO}"

PREAMBULO_EDITORIAL_DEFECTO: str = (
    "Actúa como el Motor Editorial de NovelaViva Studio. Traduce y adapta este capítulo al español literario.\n"
    "BLOQUE 1 — FIDELIDAD Y ESTRUCTURA:\n"
    "1. FIDELIDAD TOTAL: Traduce cada párrafo íntegro con prosa literaria natural en español, "
    "corrigiendo errores evidentes de OCR/scraper sin omitir ni resumir hechos, y respetando "
    "el género y tratamiento de cada personaje según el glosario estructurado.\n"
    "2. CAJAS DE SISTEMA (.special-box): Solo usa `<div class=\"special-box\">...</div>` cuando el texto "
    "original contenga fichas, notificaciones de sistema, inscripciones destacadas o diarios literales; "
    "opcionalmente añade `data-tema=\"sistema|pergamino|expediente\"` según la naturaleza de esa caja."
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
