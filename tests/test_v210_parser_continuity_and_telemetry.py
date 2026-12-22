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
