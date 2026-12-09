"""
tests/test_q3e_live_audit_regressions.py - Pruebas herméticas $0 COP de Sprint Q3-E.
Valida:
1. Ausencia de separador *** fantasma y duplicación contenido_raw en <em>...</em> + objeto somático transitivo.
2. Presión anti-split tras ':' no dialogal, preservación de ⟦H:id⟧ mid-acotación en diálogos,
   purga auditada de ⟦H:id⟧ narrativos y desbloqueo de LOOKAHEAD sobre línea siguiente con ⟦H:id⟧.
3. Limpieza de systemInstruction ("según ." eliminado, reglas sin duplicar/saltar, contraste CORRECTO/INCORRECTO, v2.1).
4. Bloqueo de .fx-escritura-efimera en «...» aislado sin contexto de superficie efímera.
"""

from core.auditoria_hooks import registrar_elementos_en_auditoria
from core.auditoria_traza import ColectorAuditoriaCapitulo, OrigenAtribucion
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_prompt import construir_system_instruction_traduccion
from core.parser_preprocesador import preprocesar_texto_capitulo
from tests.fixtures_golden_cases import crear_parser_golden


def _db_q3e() -> dict:
    return {
        "aria": {
            "nombre_mostrar": "Aria",
            "alias": ["Aria"],
            "genero": "F",
            "emoji": "🗡️",
            "css_alias": "aria",
            "personalidad": "Exploradora en primera persona",
            "es_protagonista": True,
        },
        "koren": {
            "nombre_mostrar": "Koren",
            "alias": ["Koren"],
            "genero": "M",
            "emoji": "🪨",
            "css_alias": "koren",
            "personalidad": "Centinela atrapado",
        },
        "marcus": {
            "nombre_mostrar": "Marcus",
            "alias": ["Marcus"],
            "genero": "M",
            "emoji": "🛡️",
            "css_alias": "marcus",
            "personalidad": "Mercader veterano",
        },
    }


def test_01_inline_thought_trailing_narrative_no_phantom_separator_or_raw_dup() -> None:
    aud = ColectorAuditoriaCapitulo("q3e_somatic", "cap_1", "en", "bilingue")
    parser = crear_parser_golden(db_personajes=_db_q3e(), audit=aud)
    doc = (
        "Aria observó la bóveda en silencio.\n\n"
        "<em>¡El sello de Marcus realmente se disipó!</em> En el momento en que esta noción brotó, "
        "aquellos tentáculos ya estaban constriñendo el alma de Koren, asimilada con la piedra."
    )
    elems = parser.parsear_capitulo(doc, es_tier_gemini=True)
    assert parser.dialogo_nlp.es_objeto_preposicional("aquellos tentáculos estaban constriñendo el alma de Koren", 51, 56) is True
    assert parser.dialogo_nlp.es_objeto_preposicional("La voz de Aria tembló en la sala", 10, 14) is False

    seps = [e for e in elems if e.tipo == "separador"]
    assert seps == []
    parrs = [e for e in elems if e.tipo == "parrafo"]
    assert len(parrs) == 3
    assert "constriñendo" not in parrs[1].contenido_raw
    assert "constriñendo" in parrs[2].contenido_raw
    assert parser.pov_actual_id == "aria"

    # Cambio explícito de escena tras pensamiento SÍ conserva separador
    parser_t = crear_parser_golden(db_personajes=_db_q3e())
    elems_t = parser_t.parsear_capitulo(
        "Aria frunció el ceño. <em>¡Increíble!</em> Al mismo tiempo, Marcus observó el patio con cautela.",
        es_tier_gemini=True,
    )
    assert any(e.tipo == "separador" for e in elems_t)


def test_02_colon_narrative_no_split_mid_acotacion_preserved_and_lookahead_unblocked() -> None:
    aud = ColectorAuditoriaCapitulo("q3e_colon", "cap_1", "en", "bilingue")
    parser = crear_parser_golden(db_personajes=_db_q3e(), audit=aud)
    doc = (
        "Aria apretó el puño.\n\n"
        "Los tentáculos se enroscaban alrededor de un alma aterrorizada: ⟦H:koren⟧ Koren.\n\n"
        "Sus ojos temblaron en la penumbra.\n\n"
        "—Puedo ser considerada una guardiana de alto rango...\n\n"
        "⟦H:aria⟧ Aria murmuró para sí misma mientras se limpiaba la frente.\n\n"
        "—¿Qué ocurrió en este salón? —preguntó ⟦H:aria⟧ la voz."
    )
    # 1. Preprocesamiento purga ⟦H:koren⟧ en narración y PRESERVA ⟦H:aria⟧ mid-acotación en diálogo
    pre = preprocesar_texto_capitulo(parser, doc)
    assert "aterrorizada: Koren." in pre
    assert "⟦H:koren⟧" not in pre
    assert "—preguntó ⟦H:aria⟧ la voz." in pre

    reg_pre = aud.construir_registro()
    assert any(d.regla_id == "purga_tag_h_narrativo" for d in reg_pre.decisiones_validador)

    # 2. Parseo completo: no split tras ':', no secuestro de POV a koren, diálogos atribuidos a aria
    aud_full = ColectorAuditoriaCapitulo("q3e_colon_full", "cap_1", "en", "bilingue")
    parser_full = crear_parser_golden(db_personajes=_db_q3e(), audit=aud_full)
    elems = parser_full.parsear_capitulo(doc, es_tier_gemini=True)
    registrar_elementos_en_auditoria(aud_full, elems)
    trazas = aud_full.construir_registro().traza_elementos

    assert any("aterrorizada: Koren." in e.contenido_raw for e in elems if e.tipo == "parrafo")
    dials = [e for e in elems if e.tipo == "dialogo"]
    assert len(dials) == 2
    assert dials[0].personaje_id == "aria"
    assert dials[1].personaje_id == "aria"

    t_dials = [t for t in trazas if t.tipo_final == "dialogo"]
    assert t_dials[0].origen_atribucion == OrigenAtribucion.LOOKAHEAD
    assert t_dials[1].gemini_tag_resuelto == "aria"

    # 3. Lookahead directo cuando linea_siguiente llega sin pre-purga con ⟦H:aria⟧
    parser_dir = crear_parser_golden(db_personajes=_db_q3e())
    parser_dir.pov_actual_id = "koren"
    _, pid_dir = parser_dir.procesar_linea_dialogo(
        "—Puedo sostener esta línea...",
        linea_siguiente="⟦H:aria⟧ Aria murmuró para sí misma antes de avanzar.",
    )
    assert pid_dir == "aria"


def test_03_system_instruction_clean_no_segun_dot_no_dups_and_schema_2_1() -> None:
    tpl_7_reglas = (
        "Actúa como el Motor Editorial de NovelaViva Studio. Traduce y adapta este capítulo al español literario siguiendo ESTRICTAMENTE el glosario de personajes registrados:\n"
        "{glosario}\n\n"
        "REGLAS OBLIGATORIAS DE SALIDA:\n"
        "1. FIDELIDAD TOTAL: Traduce cada párrafo íntegro respetando el género de cada personaje según {glosario}.\n"
        "2. DIÁLOGOS Y ATRIBUCIÓN EXHAUSTIVA: Usa raya (—) en diálogos.\n"
        "3. PENSAMIENTOS INTERNOS (<em>): Envuelve en <em>...</em> todo pensamiento.\n"
        "4. CAJAS DE SISTEMA (.special-box): Solo usa <div class=\"special-box\"> en fichas literales.\n"
        "5. NOTAS DEL EDITOR (.editor-note): Máximo 2 notas breves.\n"
        "6. VIÑETAS SVG Y CLÍMAX EN 3 CAPAS: Inserta <figure class=\"vineta-escena\"><svg viewBox=\"0 0 100 100\"></svg></figure>.\n"
        "7. FIDELIDAD ESTRUCTURAL 1:1: Traduce únicamente el contenido presente.\n\n"
        "Texto a traducir:\n"
        "{texto}"
    )
    sys_txt = construir_system_instruction_traduccion({"traduccion_literaria": tpl_7_reglas})
    assert PROMPT_SCHEMA_VERSION == "2.4"
    assert "según ." not in sys_txt
    assert "según el glosario estructurado." in sys_txt
    assert "VIÑETAS SVG" not in sys_txt
    assert "<svg viewBox=" not in sys_txt
    assert "DIÁLOGOS Y ATRIBUCIÓN EXHAUSTIVA" not in sys_txt
    assert sys_txt.count("NOTAS DE EDITOR:") == 1
    assert "1. FIDELIDAD TOTAL:" in sys_txt
    assert "2. CAJAS DE SISTEMA (.special-box):" in sys_txt
    assert sys_txt.count("\n1. ") == 1 and sys_txt.count("\n2. ") == 1
    assert "3." not in sys_txt.split("3. TÍTULO DEL CAPÍTULO:")[0]
    assert "`CORRECTO`: `⟦H:elena⟧ —Es hora de partir —susurró Elena.`" in sys_txt
    assert "`INCORRECTO`: `El corazón de ⟦H:elena⟧ Elena latió fuerte." in sys_txt
    assert "`CORRECTO`: `⟦P:elena|¡El sello se ha roto!⟧" in sys_txt


def test_04_standalone_guillemet_ellipsis_requires_ephemeral_surface_context() -> None:
    parser_no_ctx = crear_parser_golden(db_personajes=_db_q3e())
    elems_sin = parser_no_ctx.parsear_capitulo(
        "«...» ⟦H:marcus⟧ Marcus se quedó atónito y preguntó: «¿Maestro?»\n\n«...»",
        es_tier_gemini=True,
    )
    assert not any(
        "fx-escritura-efimera" in (e.contenido_html or "")
        for e in elems_sin
    )

    parser_ctx = crear_parser_golden(db_personajes=_db_q3e())
    elems_con = parser_ctx.parsear_capitulo(
        "Las manchas húmedas sobre la mesa formaban: «Hola».\n\n«...»",
        es_tier_gemini=False,
    )
    efimeras = [e for e in elems_con if "fx-escritura-efimera" in (e.contenido_html or "")]
    assert len(efimeras) == 2
