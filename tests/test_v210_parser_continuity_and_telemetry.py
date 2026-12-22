"""
tests/test_v210_parser_continuity_and_telemetry.py - Regresión hermética ($0 COP) de Wave 1 v2.10.0.
Fixtures estrictamente genéricas (elena, marco, dario_solis, ana_vega, luis_vega).
"""

import json
from pathlib import Path

from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.generador_html import GeneradorHTML
from core.nlp_pensamientos_indirectos import ProcesadorPensamientosIndirectos
from core.parser_formato_epico import FormateadorEpico
from core.parser_pensamiento_proteccion import (
    proteger_interior_marcadores,
    restaurar_marcadores_semanticos,
)
from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
from core.parser_texto import ParserTexto
from core.sanitizador_segmentacion import desempaquetar_dialogos_multiples

_BASE_DIR = Path(__file__).resolve().parent.parent


def _cargar_verbos_dialogo() -> dict:
    return json.loads((_BASE_DIR / "global_db" / "verbos_dialogo.json").read_text(encoding="utf-8"))


def _db_personajes_generica() -> dict:
    return {
        "elena": {
            "nombre": "Elena",
            "alias": ["Elena"],
            "genero": "F",
            "color": "#fbbf24",
            "icono": "✨",
        },
        "marco": {
            "nombre": "Marco",
            "alias": ["Marco"],
            "genero": "M",
            "color": "#34d399",
            "icono": "🛡️",
        },
        "dario_solis": {
            "nombre": "Darío Solis",
            "alias": ["Darío Solis", "Capitán Solis"],
            "genero": "M",
            "color": "#38bdf8",
            "icono": "⚔️",
        },
        "ana_vega": {
            "nombre": "Ana Vega",
            "alias": ["Ana Vega", "Doctora Vega"],
            "genero": "F",
            "color": "#f472b6",
            "icono": "🩺",
        },
        "luis_vega": {
            "nombre": "Luis Vega",
            "alias": ["Luis Vega", "Inspector Vega"],
            "genero": "M",
            "color": "#a78bfa",
            "icono": "🔍",
        },
    }


def _crear_parser(*, habilitar_audit: bool = False) -> ParserTexto:
    audit = ColectorAuditoriaCapitulo("novela_demo", "capitulo_1") if habilitar_audit else None
    return ParserTexto(_db_personajes_generica(), {}, _cargar_verbos_dialogo(), audit=audit)


def test_1a_proteccion_atomica_y_p_con_fx_anidado_sin_corte_de_parrafo() -> None:
    original = (
        "⟦P:marco|¿Yo? ⟦FX:susurro|No me habré pasado⟧ con mis palabras, ¿verdad? "
        "¿O es que las personas con el corazón roto son así de vulnerables?⟧ "
        "Marco parpadeó sorprendido.\n\n"
        "Elena sonrió: ⟦H:elena⟧ —No te preocupes."
    )
    protegido, locks = proteger_interior_marcadores(original, prefijos=("P:", "FX:"))
    assert len(locks) == 1
    assert "⟦P:marco|" in protegido
    assert "⟧" in protegido
    assert "⟦FX:susurro|" not in protegido
    assert restaurar_marcadores_semanticos(protegido, locks) == original

    desemp = desempaquetar_dialogos_multiples(original)
    assert "⟦P:marco|¿Yo? ⟦FX:susurro|No me habré pasado⟧ con mis palabras, ¿verdad?" in desemp
    assert "vulnerables?⟧" in desemp

    san = sanitizar_rayas_espurias_y_asteriscos(original)
    assert "⟦P:marco|¿Yo? ⟦FX:susurro|No me habré pasado⟧ con mis palabras, ¿verdad?" in san
    assert "vulnerables?⟧" in san

    parser = _crear_parser()
    elems = parser.parsear_capitulo(san)
    html_todo = "\n".join(e.contenido_html for e in elems)
    assert "⟦P:" not in html_todo
    assert "⟦FX:" not in html_todo
    assert "<em>¿Yo?" in html_todo
    assert "vulnerables?</em>" in html_todo


def test_1a_unbalanced_tag_no_pierde_contenido_y_no_lanza_error() -> None:
    texto = "⟦P:elena|Inicio sin cierre. Otra frase."
    protegido, locks = proteger_interior_marcadores(texto, prefijos=("P:", "FX:"))
    assert protegido == texto
    assert locks == []


def test_1b_pensamiento_explicito_preserva_tres_oraciones_y_sub_fin_aisla_oracion() -> None:
    parser = _crear_parser()
    linea = (
        "⟦P:elena|Todo saldrá bien si mantiene la calma. "
        "La prueba exige paciencia absoluta. "
        "Esto fue planeado específicamente para él.⟧"
    )
    elems = parser.parsear_capitulo(linea)
    assert len(elems) == 1
    html = elems[0].contenido_html
    assert "<em>Todo saldrá bien si mantiene la calma. La prueba exige paciencia absoluta. Esto fue planeado específicamente para él.</em>" in html

    nlp = ProcesadorPensamientosIndirectos()
    legado = "<em>Primera idea clara. Segunda reflexión tranquila. Esto fue planeado para él.</em>"
    resultado = nlp.desacoplar_narrador_de_em(legado)
    assert resultado == "<em>Primera idea clara. Segunda reflexión tranquila.</em> Esto fue planeado para él."

    narr_doble = "<em>Primera idea clara. Marco miró la puerta. Elena cerró la puerta.</em>"
    assert nlp.desacoplar_narrador_de_em(narr_doble) == "<em>Primera idea clara.</em> Marco miró la puerta. Elena cerró la puerta."


def test_1c_split_resetea_ultimo_pensador_y_normaliza_contenido_raw() -> None:
    parser = _crear_parser()
    capitulo = (
        "⟦P:elena|No debería confiar demasiado pronto.⟧ Elena dejó la taza sobre la mesa.\n\n"
        "⟦P:elena|Sin embargo, necesito respuestas antes del amanecer.⟧"
    )
    elems = parser.parsear_capitulo(capitulo)
    pens_elems = [e for e in elems if "<em>" in e.contenido_html]
    assert len(pens_elems) == 2
    assert pens_elems[0].contenido_html.count("thought-badge") == 1
    assert pens_elems[1].contenido_html.count("thought-badge") == 1
    assert "thought-badge" not in pens_elems[0].contenido_raw
    assert "thought-badge" not in pens_elems[1].contenido_raw


def test_2a_escala_solemne_no_secuestra_h_y_usa_clase_css_sin_inline_style() -> None:
    parser = _crear_parser(habilitar_audit=True)
    declamacion_h = (
        "⟦H:marco⟧ —Cuando las sombras cubran cada torre de la ciudad antigua y los viejos "
        "juramentos despierten de su largo letargo silencioso, todos nosotros seremos testigos "
        "del destino inevitable que aguarda detrás de la gran muralla del norte."
    )
    elems = parser.parsear_capitulo(declamacion_h)
    assert len(elems) == 1
    assert elems[0].tipo == "dialogo"
    assert elems[0].personaje_id == "marco"
    assert "⟦H:" not in elems[0].contenido_html

    audit = getattr(parser, "audit", None)
    assert audit is not None
    assert elems[0].metadata.get("personaje_id_final", elems[0].personaje_id) == "marco"

    html_epico = FormateadorEpico.renderizar_bloque_emocional_epico(
        "Cuando las sombras cubran cada torre de la ciudad antigua y los viejos juramentos "
        "despierten de su largo letargo silencioso, ningún mortal podrá ignorar la verdad eterna.",
        "revelacion",
    )
    assert "fx-impacto-bloque" in html_epico
    assert "escala-grito" in html_epico
    assert "escala-solemne" in html_epico
    assert 'style="margin:' not in html_epico

    css = GeneradorHTML.leer_css_base_texto(_BASE_DIR / "global_db" / "css")
    assert ".fx-impacto-bloque" in css


def test_2b_token_unico_apellido_no_sobrescribe_ni_colisiona_y_no_falsifica_override() -> None:
    parser = _crear_parser(habilitar_audit=True)
    # Establecer hablante previo y acciones físicas en escena para probar ambos guards
    parser.dialogo_nlp.ultimo_hablante = "elena"
    parser.personajes_con_accion_fisica_escena = {"elena"}
    parser.personajes_en_escena_actual = {"elena"}

    # 1) Apellido único "Solis" resuelve a dario_solis (sin false override)
    _, pid_solis = parser.procesar_linea_dialogo("⟦H:dario_solis⟧ —Guardad silencio en el pasillo —dijo Solis.")
    assert pid_solis == "dario_solis"
    assert parser._ultimo_audit_dialogo.get("gemini_tag_descartado_razon") is None

    # 2) Apellido compartido "Vega" NO se resuelve por token único (ambigüedad), pero ⟦H:ana_vega⟧ sobrevive sin override falso
    _, pid_vega = parser.procesar_linea_dialogo("⟦H:ana_vega⟧ —Revisad los registros ahora —dijo Vega.")
    assert pid_vega == "ana_vega"
    assert parser._ultimo_audit_dialogo.get("gemini_tag_descartado_razon") is None

    # 3) Acotación sin nombre con ⟦H:dario_solis⟧ válido no cae a hablante_previo ("elena")
    parser.dialogo_nlp.ultimo_hablante = "elena"
    _, pid_sin_nom = parser.procesar_linea_dialogo("⟦H:dario_solis⟧ —No hay tiempo que perder —dijo en voz baja.")
    assert pid_sin_nom == "dario_solis"
    assert parser._ultimo_audit_dialogo.get("gemini_tag_descartado_razon") is None

    # 4) Acotación explícita con OTRO personaje sí reporta sobrescrito_por_acotacion legítimo
    _, pid_override = parser.procesar_linea_dialogo("⟦H:dario_solis⟧ —Escuchadme todos —dijo Elena.")
    assert pid_override == "elena"
    assert parser._ultimo_audit_dialogo.get("gemini_tag_descartado_razon") == "sobrescrito_por_acotacion"


def test_3a_3c_bilingual_site_and_unique_surname_glossary_matching() -> None:
    from core.ia_gemini_prompt import formatear_micro_glosario_estructurado

    db_p = {
        "dario_solis": {"nombre_mostrar": "Darío Solis", "alias": ["Darío Solis"], "genero": "M", "personalidad": "Investigador"},
        "ana_smith": {"nombre_mostrar": "Ana Smith", "alias": ["Ana Smith"], "genero": "F", "personalidad": "Médica"},
        "luis_smith": {"nombre_mostrar": "Luis Smith", "alias": ["Luis Smith"], "genero": "M", "personalidad": "Inspector"},
    }
    db_s = {
        "sitios": {
            "libreria_central": {
                "subtitulo_escena": "Librería de Darío",
                "nombres_clave": ["Librería de Darío"],
                "descripcion_visual": "Estantes oscuros de madera y lámparas ámbar.",
            }
        }
    }
    _, meta_ok = formatear_micro_glosario_estructurado(
        "Solis entered the bookstore while Smith waited.", db_p, db_s,
    )
    assert "dario_solis" in meta_ok["personajes"]
    assert "ana_smith" not in meta_ok["personajes"]
    assert "luis_smith" not in meta_ok["personajes"]
    assert "libreria_central" in meta_ok["sitios"]
    assert meta_ok["sitios_descartados_sin_match"] == 0

    # Guarda anti-falso-positivo: mención indefinida sin dueño activo no debe coincidir
    _, meta_indef = formatear_micro_glosario_estructurado(
        "Someone walked past a bookstore in another district.", db_p, db_s,
    )
    assert "libreria_central" not in meta_indef["sitios"]
    assert meta_indef["sitios_descartados_sin_match"] == 1


def test_3b_illustration_continuity_site_atuendo_and_punctuation() -> None:
    from core.ilustraciones_continuidad import construir_continuidad_slot_detallada

    db_p = {
        "dario_solis": {
            "nombre_mostrar": "Darío Solis",
            "alias": ["Darío"],
            "genero": "M",
            "apariencia_visual": "Cabello oscuro y manos de dedos finos.",
            "atuendo_habitual": "Chaleco gris de lana y camisa blanca.",
        }
    }
    db_s = {
        "sitios": {
            "libreria_central": {
                "subtitulo_escena": "Librería Central",
                "nombres_clave": ["Librería Central"],
                "descripcion_visual": "Estantes altos de roble con luz cálida.",
            }
        }
    }
    prompt, _, meta_p, meta_s = construir_continuidad_slot_detallada(
        "Darío revisa los estantes dentro de la librería silenciosa", "Calma nocturna.",
        db_personajes=db_p, db_sitios=db_s, cap_stem="capitulo_2",
    )
    assert [m["id"] for m in meta_p] == ["dario_solis"]
    assert [m["id"] for m in meta_s] == ["libreria_central"]
    assert "Estantes altos de roble con luz cálida" in prompt
    assert "Chaleco gris de lana y camisa blanca" in prompt
    assert ".)." not in prompt

    # Dos librerías ambiguas sin dueño + mención indefinida no disparan falso positivo
    db_s_amb = {
        "sitios": {
            "libreria_norte": {"subtitulo_escena": "Librería Norte", "nombres_clave": ["Librería Norte"], "descripcion_visual": "Norte."},
            "libreria_sur": {"subtitulo_escena": "Librería Sur", "nombres_clave": ["Librería Sur"], "descripcion_visual": "Sur."},
        }
    }
    _, _, _, meta_s_amb = construir_continuidad_slot_detallada(
        "Alguien caminó frente a una librería cualquiera.", "", db_personajes={}, db_sitios=db_s_amb,
    )
    assert meta_s_amb == []


def test_4a_4b_no_multi_ellipses_and_initial_visual_telemetry_separation() -> None:
    from core.ia_entidades_unificadas import procesar_deltas_entidades
    from core.ia_gemini_prompt import formatear_micro_glosario_estructurado

    db_p_vis = {
        "elena": {
            "nombre_mostrar": "Elena",
            "alias": ["Elena"],
            "genero": "F",
            "apariencia_visual": "Ojos ámbar de mirada serena, cabello plateado recogido con precisión habitual...",
            "atuendo_habitual": "Abrigo largo azul marino con botones de latón pulido.",
            "personalidad": "Estratega observadora y metódica en misiones diplomáticas complejas...",
        }
    }
    bloque, _ = formatear_micro_glosario_estructurado("Elena sonrió.", db_p_vis, {})
    assert "...." not in bloque
    assert "……" not in bloque

    db_p: dict = {}
    db_s: dict = {"sitios": {}}
    _, stats_new = procesar_deltas_entidades(
        [{
            "id": "nuevo_id",
            "tipo": "personaje",
            "nombre_mostrar": "Ciro Valdés",
            "alias": ["Ciro Valdés"],
            "genero": "M",
            "apariencia_visual": "Alto, ojos grises y barba corta",
            "atuendo_habitual": "Abrigo negro de viaje",
        }],
        "⟦H:nuevo_id⟧ —Hola —dijo Ciro Valdés.",
        db_p,
        db_s,
        nombre_capitulo="capitulo_1",
    )
    assert stats_new["cambios_visuales"] == 0
    assert stats_new["cambios_visuales_ids"] == []
    assert stats_new["perfiles_visuales_iniciales_ids"] == ["nuevo_id"]

    _, stats_upd = procesar_deltas_entidades(
        [{"id": "nuevo_id", "accion": "rasgo_visual", "rasgo": "Cicatriz fina en la ceja derecha"}],
        "Ciro Valdés asintió.",
        db_p,
        db_s,
        nombre_capitulo="capitulo_2",
    )
    assert stats_upd["cambios_visuales"] == 1
    assert stats_upd["cambios_visuales_ids"] == ["nuevo_id"]
    assert stats_upd["perfiles_visuales_iniciales_ids"] == []


def test_4c_4d_dialogue_fx_caps_guillemet_comma_and_no_fallback_override() -> None:
    import json as _json
    from core.motor_efectos import MotorEfectos
    from core.sanitizador_comillas import convertir_comillas_a_rayas

    lexico = _json.loads((_BASE_DIR / "global_db" / "lexico_efectos.json").read_text(encoding="utf-8"))
    verbos = _cargar_verbos_dialogo()
    vinetas = _json.loads((_BASE_DIR / "global_db" / "banco_vinetas_svg.json").read_text(encoding="utf-8"))
    motor = MotorEfectos(lexico, verbos, vinetas, {})

    largo_sus = "… " + " ".join(["palabra"] * 34) + ". Segunda oración. Tercera oración."
    clases_largo_sus, _, _ = motor._evaluar_capas_a_b(largo_sus, "dijo Elena.")
    assert "escala-susurro" not in clases_largo_sus

    largo_fuerte = " ".join(["nota"] * 28) + ". ¡Basta ya! Tercera frase larga."
    clases_largo_fuerte, _, _ = motor._evaluar_capas_a_b(largo_fuerte, "dijo Marco.")
    assert "escala-fuerte" not in clases_largo_fuerte

    clases_corto_sus, _, _ = motor._evaluar_capas_a_b("…No puede ser.", "dijo Elena.")
    assert "escala-susurro" in clases_corto_sus

    clases_corto_fuerte, _, _ = motor._evaluar_capas_a_b("Espera un segundo. ¡Cuidado!", "dijo Marco.")
    assert "escala-fuerte" in clases_corto_fuerte

    clases_verbo_sus, _, _ = motor._evaluar_capas_a_b(largo_sus, "susurró Elena.")
    assert "escala-susurro" in clases_verbo_sus

    clases_verbo_grito, _, _ = motor._evaluar_capas_a_b(largo_fuerte, "gritó Marco.")
    assert "escala-fuerte" in clases_verbo_grito

    assert convertir_comillas_a_rayas("«Título de Prueba», Darío Solis, un mago.") == "«Título de Prueba», Darío Solis, un mago."

    # Fallback (sin acotación explícita) nunca emite sobrescrito_por_acotacion
    parser = _crear_parser(habilitar_audit=True)
    parser.procesar_linea_dialogo("⟦H:no_existe⟧ —Hola —dijo en voz baja.")
    assert parser._ultimo_audit_dialogo.get("gemini_tag_descartado_razon") == "no_resuelto"
    parser.procesar_linea_dialogo("⟦H:dario_solis⟧ —Hola, Elena.")
    assert parser._ultimo_audit_dialogo.get("gemini_tag_descartado_razon") != "sobrescrito_por_acotacion"
