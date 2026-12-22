"""
tests/test_v211_wave1_parser_pov_fx.py - Suite hermética ($0 COP) para Wave 1 de v2.11.0 (A1–A5b + descompresión).
Fixtures 100% universales y agnósticas de obra (cero tokens de novelas reales).
"""

from pathlib import Path
from typing import Any, Dict

from core.auditoria_hooks import registrar_elementos_en_auditoria
from core.auditoria_traza import ColectorAuditoriaCapitulo, OrigenAtribucion
from core.motor_efectos import MotorEfectos
from core.motor_efectos_reglas import coincide_termino_frontera, evaluar_capa_c_con_disparo
from core.parser_modelos import ElementoTexto
from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
from core.parser_preprocesador import preprocesar_texto_capitulo
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.sanitizador_comillas import (
    dividir_acotacion_con_propagacion_h as reexp_dividir_acotacion,
    dividir_turnos_raya_preservando_h as reexp_dividir_turnos,
    normalizar_raya_dos_puntos_dialogo as reexp_norm_raya_dos_puntos,
)
from core.sanitizador_dialogo_turnos import (
    dividir_acotacion_con_propagacion_h,
    dividir_turnos_raya_preservando_h,
    normalizar_raya_dos_puntos_dialogo,
)

ROOT = Path(__file__).resolve().parent.parent


def _db_personajes_demo() -> Dict[str, Any]:
    return {
        "elena": {
            "nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F",
            "emoji": "🛡️", "css_alias": "elena", "color_texto": "#93c5fd",
            "color_fondo": "rgba(30,58,138,0.45)", "color_borde": "rgba(96,165,250,0.4)",
            "fuente_especial": "Cinzel", "personalidad": "Guardiana",
        },
        "marcus": {
            "nombre_mostrar": "Marcus", "alias": ["Marcus"], "genero": "M",
            "emoji": "☕", "css_alias": "marcus", "color_texto": "#fde68a",
            "color_fondo": "rgba(180,83,9,0.45)", "color_borde": "rgba(245,158,11,0.4)",
            "fuente_especial": "Cinzel", "personalidad": "Cronista",
        },
        "dario": {
            "nombre_mostrar": "Darío", "alias": ["Darío", "Dario"], "genero": "M",
            "emoji": "🗡️", "css_alias": "dario", "color_texto": "#f87171",
            "color_fondo": "rgba(153,27,27,0.45)", "color_borde": "rgba(239,68,68,0.4)",
            "fuente_especial": "Cinzel", "personalidad": "Explorador",
        },
        "clara": {
            "nombre_mostrar": "Clara", "alias": ["Clara"], "genero": "F",
            "emoji": "🌙", "css_alias": "clara", "color_texto": "#c084fc",
            "color_fondo": "rgba(88,28,135,0.45)", "color_borde": "rgba(168,85,247,0.4)",
            "fuente_especial": "Cinzel", "personalidad": "Alquimista",
        },
    }


def _crear_parser(audit: ColectorAuditoriaCapitulo | None = None) -> ParserTexto:
    repositorio_global.inicializar(ROOT / "global_db")
    return ParserTexto(
        _db_personajes_demo(),
        {"sitios": {}, "cajas_especiales": {}},
        repositorio_global.get_lexico_efectos(),
        audit=audit,
    )


def _crear_motor() -> MotorEfectos:
    repositorio_global.inicializar(ROOT / "global_db")
    return MotorEfectos(
        repositorio_global.get_lexico_efectos(),
        repositorio_global.get_verbos_dialogo(),
        repositorio_global.get_banco_vinetas(),
        {"sitios": {}, "cajas_especiales": {}},
    )


def test_01_decompression_reexports_and_loc_ceilings() -> None:
    """Re-exportaciones SSOT intactas y techos estrictos de descompresión Wave 1."""
    assert reexp_dividir_acotacion is dividir_acotacion_con_propagacion_h
    assert reexp_dividir_turnos is dividir_turnos_raya_preservando_h
    assert reexp_norm_raya_dos_puntos is normalizar_raya_dos_puntos_dialogo
    limites = {
        "core/sanitizador_comillas.py": 270,
        "core/sanitizador_dialogo_turnos.py": 180,
        "core/motor_efectos.py": 295,
        "core/motor_efectos_reglas.py": 160,
        "core/parser_narrativa_pensamientos.py": 300,
        "core/parser_preprocesador.py": 315,
    }
    for rel, cap in limites.items():
        loc = len((ROOT / rel).read_text(encoding="utf-8").splitlines())
        assert loc <= cap, f"{rel} excede {cap} LOC ({loc})"


def test_02_a1_incisive_emdash_colon_stays_single_turn_while_narration_splits() -> None:
    """A1: `—:` dentro de diálogo permanece en 1 turno con su `⟦H:id⟧`; en narración no dialogal sí divide."""
    parser = _crear_parser()
    linea_dial = "⟦H:elena⟧ —… —Elena contuvo el aliento antes de soltar una palabra—: ¿Maestro?"
    assert normalizar_raya_dos_puntos_dialogo(linea_dial) == linea_dial

    doc = (
        "⟦H:marcus⟧ —Ya amaneció —dijo Marcus.\n\n"
        f"{linea_dial}"
    )
    pre = preprocesar_texto_capitulo(parser, doc)
    assert ":\n\n—¿Maestro?" not in pre
    elems = parser.parsear_capitulo(doc, es_tier_gemini=True)
    dialogos = [e for e in elems if e.tipo == "dialogo"]
    assert len(dialogos) == 2
    assert dialogos[1].personaje_id == "elena"
    assert "¿Maestro?" in dialogos[1].contenido_html
    assert "c-texto-elena" in dialogos[1].contenido_html

    # Narración no dialogal con `—:` sí debe dividirse
    narr = "Elena señaló el portón—: ¡Alto ahí!"
    assert normalizar_raya_dos_puntos_dialogo(narr) == "Elena señaló el portón:\n\n—¡Alto ahí!"


def test_03_a2_thought_closing_preserves_gemini_tag_italics_and_no_dup_badge() -> None:
    """A2: `⟦P:id|...«Título»...⟧, pensó X para sus adentros.` conserva GEMINI_TAG, `<em>` y 0 badges duplicados."""
    aud = ColectorAuditoriaCapitulo("w1_a2", "cap_1", "en", "gemini")
    parser = _crear_parser(audit=aud)
    pens_largo = (
        "⟦P:marcus|En este lugar nadie se desmaya solo por ver «Crónica del Alba», "
        "aunque lo último que hiciera fuera abrir el volumen⟧, pensó Marcus para sus adentros."
    )
    # Caso 1: primer pensamiento + Caso 2: pensamiento consecutivo del mismo autor
    doc = f"⟦P:marcus|Qué extraño suceso.⟧\n\n{pens_largo}"
    elems = parser.parsear_capitulo(doc, es_tier_gemini=True)
    registrar_elementos_en_auditoria(aud, elems)
    traza = aud.construir_registro().traza_elementos
    assert len(elems) == 2
    assert traza[1].gemini_tag_resuelto == "marcus"
    assert traza[1].gemini_tag_raw is not None
    assert traza[1].origen_atribucion == OrigenAtribucion.GEMINI_TAG
    assert "<em>" in elems[1].contenido_raw
    assert "<em>" in elems[1].contenido_html
    assert elems[1].contenido_html.count("thought-badge") == 0

    # Caso 3: primer pensamiento (con badge previo emitido por Priority 0)
    aud2 = ColectorAuditoriaCapitulo("w1_a2_b", "cap_2", "en", "gemini")
    parser2 = _crear_parser(audit=aud2)
    elems2 = parser2.parsear_capitulo(pens_largo, es_tier_gemini=True)
    registrar_elementos_en_auditoria(aud2, elems2)
    tr2 = aud2.construir_registro().traza_elementos[0]
    assert tr2.origen_atribucion == OrigenAtribucion.GEMINI_TAG
    assert tr2.gemini_tag_resuelto == "marcus"
    assert elems2[0].contenido_html.count("thought-badge") == 1
    assert "<em>" in elems2[0].contenido_raw


def test_04_a3_incapacitacion_guards_and_conscious_recovery() -> None:
    """A3: modismos, negaciones y sujetos no humanos no incapacitan; hablar o actuar limpia incapacitación real."""
    parser = _crear_parser()
    doc_falso = (
        "Elena afirmó desde el principio ser amiga del alma de Darío.\n\n"
        "Su sonrisa se desvaneció mientras Elena estaba muerta de risa.\n\n"
        "Marcus preguntó si Elena se desmayaría ante la noticia; ella no se desmayó.\n\n"
        "<em>¿Qué hará ahora?</em>"
    )
    parser.parsear_capitulo(doc_falso, es_tier_gemini=True)
    assert "elena" not in parser.personajes_incapacitados_escena
    assert "dario" not in parser.personajes_incapacitados_escena

    # Incapacitación real seguida de recuperación por diálogo
    parser_rec = _crear_parser()
    parser_rec.parsear_capitulo(
        "Elena cayó al suelo inconsciente.\n\n"
        "Marcus observaba la sala en silencio.",
        es_tier_gemini=True,
    )
    assert "elena" in parser_rec.personajes_incapacitados_escena
    parser_rec.parsear_capitulo("⟦H:elena⟧ —Estoy bien —dijo Elena.", es_tier_gemini=True)
    assert "elena" not in parser_rec.personajes_incapacitados_escena

    # Incapacitación real seguida de recuperación por acción física consciente
    parser_act = _crear_parser()
    parser_act.parsear_capitulo("Darío cayó al suelo inconsciente.", es_tier_gemini=True)
    assert "dario" in parser_act.personajes_incapacitados_escena
    parser_act.parsear_capitulo("Darío caminó hacia la mesa y tomó una taza.", es_tier_gemini=True)
    assert "dario" not in parser_act.personajes_incapacitados_escena


def test_05_a4a_dialogue_fx_stays_inline_while_standalone_promotes() -> None:
    """A4a: `⟦FX:escala-grito+...⟧` dentro de `⟦H:...⟧` permanece inline; el aislado sí pasa a `.fx-bloque`."""
    raw = (
        "⟦H:dario⟧ —¡Maldita sea! ¡Maldita sea! ⟦FX:escala-grito+fx-terror+fx-oscuridad|¡¿Cómo?!⟧\n\n"
        "La puerta estalló. ⟦FX:escala-grito+fx-impacto|¡BOOM!⟧"
    )
    pre_san = sanitizar_rayas_espurias_y_asteriscos(raw)
    assert "—¡Maldita sea! ¡Maldita sea! ⟦FX:escala-grito+fx-terror+fx-oscuridad|¡¿Cómo?!⟧" in pre_san
    assert "La puerta estalló.\n\n⟦FX:escala-grito+fx-impacto|¡BOOM!⟧" in pre_san

    parser = _crear_parser()
    elems = parser.parsear_capitulo(raw, es_tier_gemini=True)
    dial = [e for e in elems if e.tipo == "dialogo"]
    assert len(dial) == 1
    assert "fx-dinamico escala-grito fx-terror" in dial[0].contenido_html
    assert any(e.tipo == "html_bloque" and "fx-bloque" in e.contenido_html and "¡BOOM!" in e.contenido_html for e in elems)
    assert not any("fx-bloque" in e.contenido_html and "¡¿Cómo?!" in e.contenido_html for e in elems)


def test_06_a4b_rae_same_speaker_continuation_does_not_clone_h_tag() -> None:
    """A4b: `—. ¡...` del mismo hablante queda en 1 turno; `—. ⟦H:otro⟧` sí divide en 2."""
    mismo = "⟦H:elena⟧ —Pesaba demasiado… —murmuró Elena, tras fallar tres veces—. ¡Parece una roca!"
    assert dividir_acotacion_con_propagacion_h(mismo) == mismo
    parser = _crear_parser()
    elems = parser.parsear_capitulo(mismo, es_tier_gemini=True)
    dial = [e for e in elems if e.tipo == "dialogo"]
    assert len(dial) == 1
    assert dial[0].personaje_id == "elena"
    assert "¡Parece una roca!" in dial[0].contenido_html

    distinto = "⟦H:elena⟧ —Uno —dijo Elena—. ⟦H:marcus⟧ —Dos."
    assert dividir_acotacion_con_propagacion_h(distinto) == "⟦H:elena⟧ —Uno —dijo Elena.\n\n⟦H:marcus⟧ —Dos."


def test_07_a5a_word_boundaries_thought_isolation_and_calm_veto() -> None:
    """A5a: sin coincidencia parcial ('ayuda' vs 'ayudarte'), sin fuga entre pensadores y veto de calma."""
    assert coincide_termino_frontera("ayuda", "haré todo lo posible por ayudarte") is False
    assert coincide_termino_frontera("ayuda", "¡ayuda, por favor!") is True

    motor = _crear_motor()
    reglas = motor.reglas_combinadas

    # 1. Subcadena 'ayudarte' no dispara fx-terror
    c_sub, _ = evaluar_capa_c_con_disparo(reglas, "Haré todo lo posible por ayudarte.", "Qué terror y horror.")
    assert "fx-terror" not in c_sub

    # 2. Pensamiento privado de Clara no contamina diálogo de Marcus
    c_iso, _ = evaluar_capa_c_con_disparo(
        reglas, "¡Ayuda!", "Qué terror y horror.",
        contexto_pensador_id="clara", hablante_id="marcus",
    )
    assert "fx-terror" not in c_iso

    # 3. Acotación amable veta fx-terror involuntario
    c_calma, _ = evaluar_capa_c_con_disparo(
        reglas, "¡Ayuda cuando quieras!", "Qué terror y horror.",
        acotacion_texto="dijo Marcus con una sonrisa amable",
    )
    assert "fx-terror" not in c_calma

    # 4. Control positivo: '¡Ayuda!' real con contexto de terror sí dispara fx-terror
    c_real, _ = evaluar_capa_c_con_disparo(
        reglas, "¡Ayuda! ¡No me mires!", "Sintió terror y pánico.",
        acotacion_texto="gritó Clara temblando",
        contexto_pensador_id="clara", hablante_id="clara",
    )
    assert "fx-terror" in c_real


def test_08_a5b_onomatopoeia_dialogue_with_acotacion_preserves_badge_and_prose() -> None:
    """A5b: diálogo con onomatopeya + acotación preserva badge y prosa; aislado sin acotación sigue siendo bloque."""
    parser = _crear_parser()
    motor = _crear_motor()
    doc = (
        "⟦H:clara⟧ —Ugh… —gimió Clara, recobrando el equilibrio tras dar medio paso atrás.\n\n"
        "—Ugh…"
    )
    elems = parser.parsear_capitulo(doc, es_tier_gemini=True)
    procesados = motor.procesar_elementos_capitulo(elems)

    assert procesados[0].tipo == "dialogo"
    assert procesados[0].personaje_id == "clara"
    assert "recobrando el equilibrio" in procesados[0].contenido_html
    assert "Clara" in procesados[0].contenido_html
    assert "fx-agonia" in procesados[0].contenido_html

    assert procesados[1].tipo == "html_bloque"
    assert "fx-terror escala-grito" in procesados[1].contenido_html
