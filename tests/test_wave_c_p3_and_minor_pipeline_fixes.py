"""
tests/test_wave_c_p3_and_minor_pipeline_fixes.py - Pruebas de regresión herméticas ($0 COP) para Wave C (P3 + Obs. menores + DRY).
Cubre:
1. Incidente 5: ⟦H:desconocido⟧ bloquea `intro_dos_puntos` y `SOLILOQUIO_POV` (preservando acotación explícita si existe).
2. Incidente 6: Citas multilínea `«...»` con FX no se parten en `dialogo`, ni promueven a `div.fx-bloque` o `fx-letania-dogma`.
3. Guardia de seguridad ante `«` huérfana sin cierre (separador de escena o ventana acotada).
4. Obs. #1: Conteo separado de `propuestas_fx` aceptadas vs `propuestas_fx_duplicadas` en `parser_preprocesamiento`.
5. Obs. #2: Cero doble envoltura Capa A/B cuando el diálogo ya incluye `<span class="fx-dinamico ...">`.
6. Obs. #3: Conteo de `<div class="editor-note">` inline reflejado en `motor_efectos.delta_stats["notas_editor"]`.
7. DRY SSOT: `nlp_entidades_menciones.resolver_identidad_difusa_universal` delega en `ia_identidad_difusa` con paridad total.
"""

import json
from pathlib import Path
from unittest.mock import patch

from core.auditoria_hooks import registrar_elementos_en_auditoria
from core.auditoria_traza import ColectorAuditoriaCapitulo, OrigenAtribucion
from core.compilacion_resultado import contar_notas_editor_totales, resolver_notas_y_vinetas_capitulo
from core.fx_bloque_climax import expandir_fx_bloques_climax
from core.ia_identidad_difusa import resolver_identidad_difusa_universal as fuzzy_ssot
from core.motor_efectos import MotorEfectos
from core.nlp_entidades_menciones import resolver_identidad_difusa_universal as fuzzy_nlp
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global


def _db_personajes_base() -> dict:
    return {
        "elena": {
            "nombre_mostrar": "Elena",
            "alias": ["Elena"],
            "genero": "F",
            "css_alias": "elena",
            "es_protagonista_1ra_persona": False,
        },
        "marcus": {
            "nombre_mostrar": "Marcus",
            "alias": ["Marcus"],
            "genero": "M",
            "css_alias": "marcus",
            "es_protagonista_1ra_persona": False,
        },
    }


def _crear_parser(
    db_personajes: dict | None = None,
    audit: ColectorAuditoriaCapitulo | None = None,
    biblioteca_path: Path | None = None,
) -> ParserTexto:
    repositorio_global.inicializar(Path(__file__).resolve().parent.parent / "global_db")
    verbos = repositorio_global.get_verbos_dialogo()
    return ParserTexto(
        db_personajes if db_personajes is not None else _db_personajes_base(),
        {"sitios": {}, "cajas_especiales": {}},
        verbos,
        biblioteca_path=biblioteca_path,
        audit=audit,
    )


def test_01_inc5_h_desconocido_blocks_intro_colon_and_pov_fallback_while_keeping_explicit_beat() -> None:
    """Incidente 5: ⟦H:desconocido⟧ frena intro `:` y `SOLILOQUIO_POV`; acotación explícita sí atribuye."""
    aud = ColectorAuditoriaCapitulo("demo_p3", "cap_1", "es", "monolingue")
    parser = _crear_parser(audit=aud)
    texto = (
        "Elena miró hacia las sombras y susurró:\n\n"
        "⟦H:desconocido⟧ —¿Quién anda ahí?\n\n"
        "Elena caminaba sola por el pasillo oscuro.\n\n"
        "⟦H:desconocido⟧ —Detente ahí mismo.\n\n"
        "⟦H:desconocido⟧ —¡No te muevas! —gritó Elena."
    )
    elems = parser.parsear_capitulo(texto, es_tier_gemini=True)
    registrar_elementos_en_auditoria(aud, elems)
    trazas_d = [t for t in aud.construir_registro().traza_elementos if t.tipo_final == "dialogo"]
    dials = [e for e in elems if e.tipo == "dialogo"]

    assert len(dials) == 3
    assert dials[0].personaje_id is None
    assert "c-elena" not in dials[0].contenido_html
    assert dials[1].personaje_id is None
    assert "c-elena" not in dials[1].contenido_html
    assert dials[2].personaje_id == "elena"

    assert trazas_d[0].origen_atribucion == OrigenAtribucion.SIN_ATRIBUIR
    assert trazas_d[0].gemini_tag_resuelto == "desconocido"
    assert trazas_d[0].gemini_tag_descartado_razon is None
    assert trazas_d[1].origen_atribucion == OrigenAtribucion.SIN_ATRIBUIR
    assert trazas_d[1].gemini_tag_resuelto == "desconocido"
    assert trazas_d[1].gemini_tag_descartado_razon is None


def test_02_inc6_multiline_guillemet_with_fx_not_fragmented_to_dialogo_fx_bloque_or_dogma() -> None:
    """Incidente 6: Cita multilínea `«...»` con FX no se parte en diálogo, fx-bloque ni fx-letania-dogma."""
    parser = _crear_parser()
    texto = (
        "El pergamino antiguo rezaba así:\n\n"
        "«Cuando el cielo se parta en dos,\n"
        "las antiguas murallas caerán sin remedio,\n"
        "⟦FX:escala-colosal+fx-luz|¡Despierta!⟧\n"
        "y el silencio reinará.»"
    )
    elems = parser.parsear_capitulo(texto, es_tier_gemini=True)
    tipos = [e.tipo for e in elems]
    html_total = "\n".join(e.contenido_html for e in elems)
    assert "dialogo" not in tipos
    assert "fx-bloque" not in html_total
    assert "fx-letania-dogma" not in html_total
    assert "fx-dinamico" in html_total
    assert not elems[1].contenido_raw.startswith("—")


def test_03_inc6_orphan_guillemet_resets_safely_and_does_not_disable_fx_bloque() -> None:
    """Guardia de seguridad: `«` huérfana sin cierre cercano o ante separador no desactiva `fx-bloque`."""
    # Caso A: `«` sin cierre seguida de separador de escena `---` y luego clímax `⟦FX:...⟧`
    txt_sep = (
        "«Una errata tipográfica dejó esta comilla abierta en escena.\n\n"
        "---\n\n"
        "⟦FX:escala-colosal+fx-luz|¡ESTALLIDO!⟧"
    )
    out_sep, bloques_sep = expandir_fx_bloques_climax(txt_sep)
    assert bloques_sep == 1
    assert '<div class="fx-bloque escala-colosal" role="presentation">' in out_sep

    # Caso B: `«` huérfana sin `»` en toda la ventana de lookahead y luego `⟦FX:...⟧`
    txt_win = (
        "«Errata sin cierre en el párrafo inicial.\n"
        "La narración continúa normalmente.\n"
        "Nadie volvió a cerrar la comilla.\n\n"
        "⟦FX:escala-grito+fx-fuego|¡IMPACTO!⟧"
    )
    out_win, bloques_win = expandir_fx_bloques_climax(txt_win)
    assert bloques_win == 1
    assert '<div class="fx-bloque escala-grito" role="presentation">' in out_win


def test_04_minor_obs1_propuesta_fx_dedup_counts_accurately_isolated(tmp_path: Path) -> None:
    """Obs. #1: Propuesta FX ya activa cuenta en `propuestas_fx_duplicadas` y no en `propuestas_fx`."""
    bib_tmp = tmp_path / "biblioteca_novelas"
    gdb_tmp = tmp_path / "global_db"
    bib_tmp.mkdir(parents=True)
    gdb_tmp.mkdir(parents=True)
    (gdb_tmp / "lexico_efectos.json").write_text(
        json.dumps({"reglas_combinadas": [{"id_efecto": "sangre_letal", "clases_aplicar": ["fx-sangre"]}]}),
        encoding="utf-8",
    )

    aud = ColectorAuditoriaCapitulo("demo_p3", "cap_1", "es", "monolingue")
    parser = _crear_parser(audit=aud, biblioteca_path=bib_tmp)
    texto = (
        "Texto narrativo de prueba.\n"
        '⟦PROPUESTA_FX: {"id_efecto":"sangre_letal","clases_aplicar":["fx-sangre"],"contexto_previo_requerido":["corte"],"frases_o_palabras_dialogo":["sangre"]}⟧\n'
        '⟦PROPUESTA_FX: {"id_efecto":"eco_abismal_nuevo","clases_aplicar":["fx-eco-abismal"],"contexto_previo_requerido":["abismo"],"frases_o_palabras_dialogo":["eco"]}⟧'
    )
    parser.parsear_capitulo(texto, es_tier_gemini=True)
    reg = aud.construir_registro()
    et_pre = next(e for e in reg.etapas if e.nombre == "parser_preprocesamiento")
    assert len(parser.propuestas_fx_emitidas) == 1
    assert et_pre.delta_stats["propuestas_fx"] == 1
    assert et_pre.delta_stats["propuestas_fx_duplicadas"] == 1


def test_05_minor_obs2_no_double_layer_ab_wrapping_on_existing_fx_dinamico() -> None:
    """Obs. #2: Diálogo con `⟦FX:escala-grito+fx-fuego|...⟧` + `—gritó` no recibe doble wrapper Capa A/B."""
    repositorio_global.inicializar(Path(__file__).resolve().parent.parent / "global_db")
    verbos = repositorio_global.get_verbos_dialogo()
    lexico = repositorio_global.get_lexico_efectos()
    vinetas = repositorio_global.get_banco_vinetas()

    parser = _crear_parser()
    elems = parser.parsear_capitulo(
        "⟦H:elena⟧ —⟦FX:escala-grito+fx-fuego|¡Fuera de aquí!⟧ —gritó Elena.",
        es_tier_gemini=True,
    )
    motor = MotorEfectos(lexico, verbos, vinetas, {"sitios": {}, "cajas_especiales": {}})
    res = motor.procesar_elementos_capitulo(elems)
    html = res[0].contenido_html
    assert html.count("escala-grito") == 1
    assert "escala-fuerte" not in html
    assert '<span class="fx-dinamico escala-grito"><span class="fx-fuego">¡Fuera de aquí!</span></span>' in html


def test_06_minor_obs3_inline_editor_note_reflected_in_motor_efectos_audit_metric() -> None:
    """Obs. #3: `<div class='editor-note'>` inline se refleja en `motor_efectos.delta_stats['notas_editor']`."""
    repositorio_global.inicializar(Path(__file__).resolve().parent.parent / "global_db")
    verbos = repositorio_global.get_verbos_dialogo()
    lexico = repositorio_global.get_lexico_efectos()
    vinetas = repositorio_global.get_banco_vinetas()

    aud = ColectorAuditoriaCapitulo("demo_p3", "cap_1", "es", "monolingue")
    parser = _crear_parser(audit=aud)
    elems = parser.parsear_capitulo(
        'Párrafo normal.\n\n<div class="editor-note"><strong>[🍿] Nota del Editor:</strong> ¡Brillante!</div>',
        es_tier_gemini=True,
    )
    motor = MotorEfectos(lexico, verbos, vinetas, {"sitios": {}, "cajas_especiales": {}})

    class _DummyIA:
        def generar_notas_editor(self, *args, **kwargs):
            return []

    elems_fx = motor.procesar_elementos_capitulo(elems, audit=aud)
    elems_out, notas_ed, vinetas_out, _ = resolver_notas_y_vinetas_capitulo(
        elems_fx, {"compilador": {}, "ia": {}}, _DummyIA(), motor
    )
    assert contar_notas_editor_totales(elems_out, notas_ed) == 1
    aud.registrar_etapa(
        "motor_efectos",
        0.0,
        1.0,
        delta_stats={"elementos": len(elems_out), "notas_editor": len(notas_ed), "vinetas": len(vinetas_out)},
    )
    registrar_elementos_en_auditoria(aud, elems_out)
    reg = aud.construir_registro()
    et_mfx = next(e for e in reg.etapas if e.nombre == "motor_efectos")
    assert et_mfx.delta_stats["notas_editor"] == 1
    assert et_mfx.delta_stats["notas_editor_inline"] == 1


def test_07_dry_ssot_fuzzy_identity_delegation_and_ambiguity_parity() -> None:
    """DRY SSOT: `nlp_entidades_menciones` delega en `ia_identidad_difusa` con paridad ante ambigüedad."""
    db_ambigua = {
        "marcus_vance": {"nombre_mostrar": "Marcus Vance", "alias": ["Marcus", "Vance"]},
        "elena_vance": {"nombre_mostrar": "Elena Vance", "alias": ["Elena", "Vance"]},
        "leonardo": {"nombre_mostrar": "Leonardo", "alias": ["Leonardo"]},
    }
    assert fuzzy_nlp("Vance", db_ambigua) is None
    assert fuzzy_ssot("Vance", db_ambigua, min_longitud_uni=5) is None
    assert fuzzy_nlp("Leonardp", db_ambigua) == "leonardo"

    with patch("core.nlp_entidades_menciones._resolver_identidad_difusa_ssot", wraps=fuzzy_ssot) as spy_ssot:
        assert fuzzy_nlp("Leonardp", db_ambigua) == "leonardo"
        spy_ssot.assert_called_once_with("Leonardp", db_ambigua, min_longitud_uni=5)
