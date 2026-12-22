"""
tests/test_v2101_hotfixes.py - Regresión hermética ($0 COP) de NovelaViva Studio v2.10.1.
Fixtures estrictamente genéricas y universales (marco, dario, elena, valeria, jack, libreria_dario, capilla_abandonada).
"""

import json
from pathlib import Path

from core.ia_entidades_unificadas import procesar_deltas_entidades
from core.ia_gemini_prompt import filtrar_conocidos_determinista, formatear_micro_glosario_estructurado
from core.ilustraciones_continuidad import construir_continuidad_slot_detallada
from core.motor_efectos import MotorEfectos
from core.nlp_dialogo import GestorDialogoNLP
from core.nlp_lexico_dialogo import construir_mapeo_alias_personajes
from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
from core.parser_texto import ParserTexto
from core.repositorio_novela import RepositorioNovela
from core.sanitizador_comillas import dividir_turnos_raya_preservando_h

_BASE_DIR = Path(__file__).resolve().parent.parent


def _cargar_verbos_dialogo() -> dict:
    return json.loads((_BASE_DIR / "global_db" / "verbos_dialogo.json").read_text(encoding="utf-8"))


def _db_personajes_base() -> dict:
    return {
        "marco": {
            "nombre_mostrar": "Marco",
            "alias": ["Marco"],
            "genero": "M",
            "color_texto": "#34d399",
            "color_fondo": "rgba(6, 78, 59, 0.45)",
            "color_borde": "rgba(52, 211, 153, 0.4)",
            "emoji": "🛡️",
            "css_alias": "marco",
        },
        "dario": {
            "nombre_mostrar": "Darío",
            "alias": ["Darío"],
            "genero": "M",
            "color_texto": "#38bdf8",
            "color_fondo": "rgba(12, 74, 110, 0.45)",
            "color_borde": "rgba(56, 189, 248, 0.4)",
            "emoji": "📚",
            "css_alias": "dario",
            "apariencia_visual": "Cabello castaño corto",
        },
        "elena": {
            "nombre_mostrar": "Elena",
            "alias": ["Elena"],
            "genero": "F",
            "color_texto": "#fbbf24",
            "color_fondo": "rgba(120, 53, 15, 0.45)",
            "color_borde": "rgba(251, 191, 36, 0.4)",
            "emoji": "✨",
            "css_alias": "elena",
            "apariencia_visual": "Ojos grises serenos",
        },
    }


def test_01_front1_dialogue_unpacking_no_h_cloning_and_colon_title() -> None:
    verbos = _cargar_verbos_dialogo()
    db_p = _db_personajes_base()
    parser = ParserTexto(db_p, {}, verbos)

    # (a) Inciso cerrado con `—.` no debe desgarrarse ni dejar `—.` huérfano
    l_inciso = "⟦H:marco⟧ —Está bien. —Marco se rascó la cabeza y dejó el sobre sobre la mesa—. El mensajero llegó al alba."
    san_a = sanitizar_rayas_espurias_y_asteriscos(l_inciso)
    assert "—." in san_a
    assert "\n\n" not in san_a
    elems_a = parser.parsear_capitulo(l_inciso)
    assert len(elems_a) == 1
    assert elems_a[0].tipo == "dialogo"
    assert elems_a[0].personaje_id == "marco"
    assert "El mensajero llegó al alba." in elems_a[0].contenido_html

    # (b) Cola narrativa multioración / con FX narrativo: separa párrafo plano SIN clonar ⟦H:dario⟧ ni `—`
    l_multi = (
        "⟦H:dario⟧ —¡Por supuesto! Nadie lo sabe mejor. "
        "—Darío bajó la vista hacia su reloj metálico. ⟦FX:eco-metalico|Un tic-tac seco⟧ resonó en la sala."
    )
    div_b = dividir_turnos_raya_preservando_h(l_multi)
    partes_b = [p.strip() for p in div_b.split("\n\n") if p.strip()]
    assert len(partes_b) == 2
    assert partes_b[0] == "⟦H:dario⟧ —¡Por supuesto! Nadie lo sabe mejor."
    assert partes_b[1].startswith("Darío bajó la vista")
    assert "⟦H:dario⟧" not in partes_b[1]
    assert div_b.count("⟦H:dario⟧") == 1
    elems_b = parser.parsear_capitulo(l_multi)
    assert [e.tipo for e in elems_b] == ["dialogo", "parrafo"]
    assert elems_b[0].personaje_id == "dario"

    # (c) Cola narrativa de 1 oración: permanece unida como HABLA + ACOTACION y renderiza limpia sin doble `—`
    l_una = "⟦H:marco⟧ —Sí, maestro. —Marco inclinó la cabeza y abrió la puerta."
    assert dividir_turnos_raya_preservando_h(l_una) == l_una
    elems_c = parser.parsear_capitulo(l_una)
    assert len(elems_c) == 1
    assert elems_c[0].tipo == "dialogo"
    assert elems_c[0].personaje_id == "marco"
    assert "——" not in elems_c[0].contenido_html
    assert "inclinó la cabeza y abrió la puerta." in elems_c[0].contenido_html

    # (d) Multi-turno real sigue separándose y propagando ⟦H:marco⟧
    l_turnos = "⟦H:marco⟧ —Espera un momento. —¿Adónde vas?"
    div_d = dividir_turnos_raya_preservando_h(l_turnos)
    assert div_d == "⟦H:marco⟧ —Espera un momento.\n\n⟦H:marco⟧ —¿Adónde vas?"

    # (e) Sibling: título inline tras dos puntos (`libro: «Crónicas del Eclipse».`) NO se parte
    l_libro = "Ella le recomendó un libro: «Crónicas del Eclipse»."
    assert sanitizar_rayas_espurias_y_asteriscos(l_libro) == l_libro


def test_02_front2_architectural_religious_site_persists_and_honest_telemetry(tmp_path: Path) -> None:
    repo = RepositorioNovela(tmp_path / "bib")
    slug = "novela_demo"
    db_p = _db_personajes_base()
    db_s: dict = {"sitios": {}, "cajas_especiales": {}}

    # Sitio religioso físico con descripcion_visual arquitectónica y cita sin verbo de movimiento
    delta_arq = [{
        "id": "capilla_abandonada",
        "tipo": "sitio",
        "nombre_mostrar": "Capilla abandonada del Norte",
        "claves": ["Capilla abandonada del Norte", "Capilla abandonada", "abandoned chapel"],
        "descripcion_visual": "Capilla abandonada con altos ventanales, vidrieras rotas, techo deteriorado y suelo húmedo.",
    }]
    texto_cap = "La capilla abandonada del Norte se alzaba bajo la tormenta. Poco después, Elena entró en el edificio."
    _, st_ok = procesar_deltas_entidades(
        delta_arq, texto_cap, db_p, db_s, slug=slug, repositorio=repo, nombre_capitulo="capitulo_9",
    )
    assert st_ok["auto_registradas"] == 1
    assert st_ok["perfiles_visuales_iniciales_ids"] == ["capilla_abandonada"]
    assert "capilla_abandonada" in db_s["sitios"]

    # Sobrevive recarga completa (leer_sitios_y_sistemas_atomico ejecuta _sanear_sitios_dict sin texto_contexto)
    recargados = repo.leer_sitios_y_sistemas(slug)
    assert "capilla_abandonada" in recargados["sitios"]

    # Visible inmediatamente en continuidad de ilustraciones del mismo capítulo
    prompt, _, _, meta_s = construir_continuidad_slot_detallada(
        "Elena espera dentro de la capilla abandonada.", "", db_personajes=db_p, db_sitios=recargados,
    )
    assert [m["id"] for m in meta_s] == ["capilla_abandonada"]
    assert "vidrieras rotas" in prompt

    # Control negativo: culto/religión abstracta sin descripcion_visual física sigue bloqueándose con telemetría honesta
    delta_abs = [{
        "id": "iglesia_abstracta",
        "tipo": "sitio",
        "nombre_mostrar": "Iglesia de la Bruma",
        "claves": ["Iglesia de la Bruma"],
        "cita_impacto": "Una doctrina antigua de la Iglesia de la Bruma.",
    }]
    _, st_bad = procesar_deltas_entidades(
        delta_abs, "Elena entró en el patio.", db_p, db_s, slug=slug, repositorio=repo, nombre_capitulo="capitulo_9",
    )
    assert st_bad["auto_registradas"] == 0
    assert st_bad["descartadas"] == 1
    assert "iglesia_abstracta" not in repo.leer_sitios_y_sistemas(slug)["sitios"]


def test_03_front3_absent_character_masked_inside_site_name_case_and_accent_insensitive() -> None:
    db_p = _db_personajes_base()
    db_s = {
        "sitios": {
            "libreria_dario": {
                "subtitulo_escena": "Librería de Darío",
                "nombres_clave": ["Librería de Darío"],
                "descripcion_visual": "Estantes de roble oscuro y lámparas cálidas.",
            }
        }
    }
    # Variación minúsculas/sin tilde: "libreria de dario" debe enmascararse y excluir a Darío ausente
    prompt_aus, _, mp_aus, ms_aus = construir_continuidad_slot_detallada(
        "Elena y Marco conversan dentro de la libreria de dario bajo la lluvia.", "", db_personajes=db_p, db_sitios=db_s,
    )
    assert [m["id"] for m in ms_aus] == ["libreria_dario"]
    assert [m["id"] for m in mp_aus] == ["elena", "marco"]
    assert "Cabello castaño corto" not in prompt_aus
    assert "Estantes de roble oscuro" in prompt_aus

    # Control positivo: cuando Darío SÍ está presente fuera del nombre del sitio, se incluyen ambos
    _, _, mp_pres, ms_pres = construir_continuidad_slot_detallada(
        "Darío y Elena conversan dentro de la Librería de Darío.", "", db_personajes=db_p, db_sitios=db_s,
    )
    assert [m["id"] for m in ms_pres] == ["libreria_dario"]
    assert [m["id"] for m in mp_pres] == ["dario", "elena"]


def test_04_front4_glossary_word_boundary_and_pov_compound_alias_hardening() -> None:
    # 4a: "jacket" no dispara "jack" ni en glosario ni en conocidos
    db_p = {"jack": {"nombre_mostrar": "Jack", "alias": ["Jack"], "genero": "M"}}
    _, meta_no = formatear_micro_glosario_estructurado("He was putting on a jacket before leaving.", db_p, {})
    assert "jack" not in meta_no["personajes"]
    _, meta_si = formatear_micro_glosario_estructurado("Jack put on his coat before leaving.", db_p, {})
    assert "jack" in meta_si["personajes"]
    assert filtrar_conocidos_determinista(["jack", "elena"], "putting on a jacket", limite=1)[0] == "elena"

    # 4b: Epíteto "Rosa Negra" no genera alias "Negra" ni dispara mención/POV sobre "escultura negra"
    db_valeria = {
        "valeria": {"nombre_mostrar": "Valeria", "alias": ["Valeria", "Rosa Negra"], "genero": "F"},
        "marco": {"nombre_mostrar": "Marco", "alias": ["Marco"], "genero": "M"},
    }
    mapeo = construir_mapeo_alias_personajes(db_valeria)
    claves_low = [a.lower() for a, _ in mapeo]
    assert "negra" not in claves_low
    assert "viejo neg" not in claves_low

    verbos = _cargar_verbos_dialogo()
    nlp = GestorDialogoNLP(db_valeria, verbos)
    assert nlp.buscar_menciones_personajes("La escultura negra como el azabache brillaba.") == []
    assert any(pid == "valeria" for _, _, _, pid, _ in nlp.buscar_menciones_personajes("Rosa Negra avanzó en silencio."))


def test_05_front5_ellipsis_exclamation_not_whisper_and_balanced_pero_preserved() -> None:
    lexico = json.loads((_BASE_DIR / "global_db" / "lexico_efectos.json").read_text(encoding="utf-8"))
    verbos = _cargar_verbos_dialogo()
    vinetas = json.loads((_BASE_DIR / "global_db" / "banco_vinetas_svg.json").read_text(encoding="utf-8"))
    motor = MotorEfectos(lexico, verbos, vinetas, {})

    # 5a: `…¡...!` sin verbo de susurro NO dispara escala-susurro
    clases_excl, _, _ = motor._evaluar_capas_a_b("…¡no son más que impostores!", "dijo Darío.")
    assert "escala-susurro" not in clases_excl
    # Control: susurro puro o con verbo explícito sí dispara
    clases_sus, _, _ = motor._evaluar_capas_a_b("…No puede ser.", "dijo Darío.")
    assert "escala-susurro" in clases_sus
    clases_sus_v, _, _ = motor._evaluar_capas_a_b("…¡basta!", "susurró Elena.")
    assert "escala-susurro" in clases_sus_v

    # 5b: `, ¡pero ...!` balanceado con `!` en la misma línea se preserva; huérfano sin `!` se limpia
    bal = "Sí, quizá fallé, ¡pero de esto sé! Puede parecer poco, ¡pero bastará!"
    assert sanitizar_rayas_espurias_y_asteriscos(bal) == bal
    huerfano = "Sí, ¡pero nadie respondió."
    assert sanitizar_rayas_espurias_y_asteriscos(huerfano) == "Sí, pero nadie respondió."
