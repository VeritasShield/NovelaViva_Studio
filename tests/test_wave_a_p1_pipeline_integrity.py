"""
tests/test_wave_a_p1_pipeline_integrity.py - Pruebas de regresión herméticas ($0 COP) para Wave A (P1).
Cubre:
1. Incidente 1: Preservación íntegra de separadores `——` y subtítulos/texto tras bloques HTML (.editor-note / .special-box).
2. Defensa en profundidad: Reinserción de texto residual pegado tras `</div>` balanceado sin afectar `fx-impacto`.
3. Incidente 2: Propagación de `⟦H:id⟧` al dividir acotaciones `—.` y turnos múltiples, sin robar autoría por ping-pong.
4. Hermanos de Incidente 2: Cero raya espuria `—⟦H:otro⟧` en cambios de hablante y refinamiento seguro de `NARRACION_CONTINUA`.
"""

from pathlib import Path

from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.sanitizador_comillas import (
    dividir_acotacion_con_propagacion_h,
    dividir_turnos_raya_preservando_h,
)
from core.validador_doble_check import ValidadorDobleCheck


def _crear_parser_prueba() -> ParserTexto:
    repositorio_global.inicializar(Path(__file__).resolve().parent.parent / "global_db")
    verbos = repositorio_global.get_verbos_dialogo()
    db_personajes = {
        "elena": {
            "nombre_mostrar": "Elena",
            "alias": ["Elena"],
            "genero": "F",
            "css_alias": "elena",
        },
        "marcus": {
            "nombre_mostrar": "Marcus",
            "alias": ["Marcus"],
            "genero": "M",
            "css_alias": "marcus",
        },
        "narrador": {
            "nombre_mostrar": "Narrador",
            "alias": ["Narrador"],
            "genero": "M",
            "css_alias": "narrador",
            "es_protagonista_1ra_persona": True,
        },
    }
    return ParserTexto(db_personajes, {"sitios": {}, "cajas_especiales": {}}, verbos)


def test_01_inc1_editor_note_followed_by_emdash_separator_and_subtitle() -> None:
    """Incidente 1: <div class='editor-note'> + —— + subtítulo + párrafo se preservan completos."""
    parser = _crear_parser_prueba()
    texto = (
        "Párrafo narrativo previo con contexto suficiente.\n\n"
        '<div class="editor-note"><strong>[🍿] Nota del Editor:</strong> ¡Qué giro tan inesperado!</div>\n\n'
        "——\n\n"
        "La Ciudad de Cristal\n\n"
        "Un nuevo párrafo comienza aquí."
    )
    elems = parser.parsear_capitulo(texto, es_tier_gemini=True)
    tipos = [e.tipo for e in elems]
    assert tipos == ["parrafo", "html_bloque", "separador", "parrafo", "parrafo"]
    assert "editor-note" in elems[1].contenido_html
    assert "separador-escena" in elems[2].contenido_html
    assert elems[3].contenido_raw == "La Ciudad de Cristal"
    assert elems[4].contenido_raw == "Un nuevo párrafo comienza aquí."


def test_02_inc1_special_box_followed_by_emdash_preserves_theme_and_subtitle() -> None:
    """Incidente 1 hermano: <div class='special-box' data-tema='sistema'> + —— + subtítulo mantiene tema y línea."""
    parser = _crear_parser_prueba()
    texto = (
        '<div class="special-box" data-tema="sistema">\n'
        "Escaneo completado con éxito.\n\n"
        "Compatibilidad genética confirmada.\n"
        "</div>\n\n"
        "——\n\n"
        "Segunda Parte"
    )
    elems = parser.parsear_capitulo(texto, es_tier_gemini=True)
    assert [e.tipo for e in elems] == ["html_bloque", "separador", "parrafo"]
    assert "special-box--sistema" in elems[0].contenido_html
    assert "<p>Escaneo completado con éxito.</p>" in elems[0].contenido_html
    assert "separador-escena" in elems[1].contenido_html
    assert elems[2].contenido_raw == "Segunda Parte"


def test_03_inc1_defense_in_depth_trailing_text_after_closing_div_preserved() -> None:
    """Si queda texto pegado tras </div> de editor-note o special-box, se reinserta sin perder ni la última línea."""
    parser = _crear_parser_prueba()
    texto = (
        '<div class="editor-note"><strong>[🍿] Nota del Editor:</strong> Breve apunte.</div> Subtítulo pegado al cierre\n\n'
        '<div class="special-box" data-tema="sistema">Alerta activa.</div> Última línea del capítulo'
    )
    elems = parser.parsear_capitulo(texto, es_tier_gemini=True)
    raws = [e.contenido_raw for e in elems]
    assert any("Subtítulo pegado al cierre" in r for r in raws)
    assert elems[-1].contenido_raw == "Última línea del capítulo"

    # fx-impacto con acotación beat sigue funcionando sin contaminar flujo
    texto_fx = (
        '<div class="fx-impacto escala-grito"><span class="fx-fuego">¡Basta!</span></div> —rugió Elena\n\n'
        "Silencio absoluto."
    )
    elems_fx = parser.parsear_capitulo(texto_fx, es_tier_gemini=True)
    assert any("fx-impacto" in e.contenido_html for e in elems_fx)
    assert elems_fx[-1].contenido_raw == "Silencio absoluto."


def test_04_inc2_beat_split_propagates_speaker_tag_preventing_ping_pong_theft() -> None:
    """Incidente 2 + A4b: `—. ¿B?` mantiene 1 turno RAE; `—. —¿B?` divide y propaga `⟦H:elena⟧`."""
    parser = _crear_parser_prueba()
    texto_rae = (
        "⟦H:marcus⟧ —Entendido.\n\n"
        "⟦H:elena⟧ —No puedo creerlo —susurró Elena—. ¿De verdad lo hiciste?"
    )
    val_rae = ValidadorDobleCheck.validar_capitulo(texto_rae, texto_rae, es_ingles=False, db_personajes=parser.db_personajes)
    elems_rae = parser.parsear_capitulo(val_rae, es_tier_gemini=True)
    dial_rae = [e for e in elems_rae if e.tipo == "dialogo"]
    assert len(dial_rae) == 2
    assert dial_rae[0].personaje_id == "marcus"
    assert dial_rae[1].personaje_id == "elena"
    assert "¿De verdad lo hiciste?" in dial_rae[1].contenido_html
    assert dial_rae[1].contenido_html.count("c-texto-elena") == 2

    parser_split = _crear_parser_prueba()
    texto_split = (
        "⟦H:marcus⟧ —Entendido.\n\n"
        "⟦H:elena⟧ —No puedo creerlo —susurró Elena—. —¿De verdad lo hiciste?"
    )
    val_split = ValidadorDobleCheck.validar_capitulo(texto_split, texto_split, es_ingles=False, db_personajes=parser_split.db_personajes)
    elems_split = parser_split.parsear_capitulo(val_split, es_tier_gemini=True)
    dial_split = [e for e in elems_split if e.tipo == "dialogo"]
    assert len(dial_split) == 3
    assert [d.personaje_id for d in dial_split] == ["marcus", "elena", "elena"]
    assert "c-texto-elena" in dial_split[2].contenido_html


def test_05_inc2_same_turn_and_distinct_turn_no_spurious_emdash_before_h_tag() -> None:
    """Incidente 2 hermano: Mismo turno propaga ⟦H:elena⟧; cambio explícito a ⟦H:marcus⟧ no antepone raya espuria."""
    parser = _crear_parser_prueba()

    # Mismo turno multi-oración
    mismo_turno = "⟦H:marcus⟧ —Listo.\n\n⟦H:elena⟧ —Primera frase. —Segunda frase del mismo turno."
    pre_mismo = dividir_turnos_raya_preservando_h(mismo_turno)
    assert "⟦H:elena⟧ —Segunda frase del mismo turno." in pre_mismo
    elems_mismo = parser.parsear_capitulo(mismo_turno, es_tier_gemini=True)
    assert [e.personaje_id for e in elems_mismo if e.tipo == "dialogo"] == ["marcus", "elena", "elena"]

    # Turno dividido hacia otro hablante explícito ⟦H:marcus⟧ sin crear `—⟦H:marcus⟧`
    distinto = "⟦H:elena⟧ —Uno —dijo Elena—. ⟦H:marcus⟧ —Dos."
    pre_distinto = dividir_acotacion_con_propagacion_h(distinto)
    assert pre_distinto == "⟦H:elena⟧ —Uno —dijo Elena.\n\n⟦H:marcus⟧ —Dos."
    assert "—⟦H:marcus⟧" not in pre_distinto
    elems_distinto = parser.parsear_capitulo(distinto, es_tier_gemini=True)
    assert [e.personaje_id for e in elems_distinto if e.tipo == "dialogo"] == ["elena", "marcus"]


def test_06_inc2_first_person_narration_after_beat_vs_direct_speech_continuation() -> None:
    """NARRACION_CONTINUA preserva narración en 1ra persona tras acotación y mantiene habla directa interrogativa."""
    parser = _crear_parser_prueba()

    # 1) Narración en 1ra persona en pasado tras beat sin cierre -> debe seguir separándose como párrafo narrativo
    texto_pov_1ra = "—No hay salida —susurré. Miré alrededor buscando una grieta en la roca."
    elems_pov = parser.parsear_capitulo(texto_pov_1ra, es_tier_gemini=True)
    assert [e.tipo for e in elems_pov] == ["dialogo", "parrafo"]
    assert elems_pov[1].contenido_raw == "Miré alrededor buscando una grieta en la roca."

    # 2) Continuación de habla directa interrogativa larga tras beat sin raya de cierre -> debe quedar en diálogo
    texto_habla_cont = (
        "⟦H:elena⟧ —No puedo creerlo —susurró Elena. "
        "¿De verdad crees que podemos escapar de este lugar ahora?"
    )
    elems_habla = parser.parsear_capitulo(texto_habla_cont, es_tier_gemini=True)
    assert [e.tipo for e in elems_habla] == ["dialogo"]
    assert elems_habla[0].personaje_id == "elena"
    assert "¿De verdad crees que podemos escapar de este lugar ahora?" in elems_habla[0].contenido_html
    assert elems_habla[0].contenido_html.count('class="dialogo-habla') == 2
