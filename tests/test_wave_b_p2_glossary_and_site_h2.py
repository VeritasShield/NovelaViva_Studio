"""
tests/test_wave_b_p2_glossary_and_site_h2.py - Pruebas de regresión herméticas ($0 COP) para Wave B (P2).
Cubre:
1. Incidente 3: Guardias anti-colisión en glosario por apellido compartido, título/prefijo compartido,
   y mismo nombre de pila con distinto apellido/epíteto.
2. Preservación de deduplicación canónica legítima sin conflicto (tildes/slugs/apodos claros).
3. Desambiguación de alias únicos en `construir_mapeo_alias_personajes` y fuzzy single-token (`ia_identidad_difusa`, `nlp_entidades_menciones`).
4. Incidente 3 hermano: Límites de palabra `\\b` en `⟦H:hint⟧` (`ana` no coincide con `anastasia`).
5. Incidente 4: `<h2>` de sitio colocado ANTES del párrafo de llegada con `:`, sin partir `intro -> diálogo`,
   y supresión de `<h2>` tardíos en escenas ya activas en ese sitio (manteniendo llegada legítima tras separador).
"""

from pathlib import Path

from core.ia_entidades_dedup import buscar_personaje_canonico
from core.ia_entidades_unificadas import aplicar_deltas_entidades_lote
from core.ia_identidad_difusa import resolver_identidad_difusa_universal as fuzzy_ia
from core.nlp_entidades_menciones import resolver_identidad_difusa_universal as fuzzy_nlp
from core.nlp_lexico_dialogo import construir_mapeo_alias_personajes
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global


def _personaje(nombre: str, aliases: list[str], genero: str, css: str) -> dict:
    return {
        "nombre_mostrar": nombre,
        "alias": aliases,
        "genero": genero,
        "css_alias": css,
        "es_protagonista_1ra_persona": False,
        "emoji": "👤",
        "color_texto": "#c4b5fd",
        "color_fondo": "#1e1b4b",
        "color_borde": "#6d28d9",
        "fuente_especial": "Cinzel",
        "personalidad": "Personaje de prueba",
    }


def _crear_parser(db_personajes: dict, db_sitios: dict | None = None) -> ParserTexto:
    repositorio_global.inicializar(Path(__file__).resolve().parent.parent / "global_db")
    verbos = repositorio_global.get_verbos_dialogo()
    return ParserTexto(
        db_personajes,
        db_sitios or {"sitios": {}, "cajas_especiales": {}},
        verbos,
    )


def test_01_inc3_shared_surname_never_merges_and_blocks_ambiguous_mappings() -> None:
    """Elena Vance (F) vs Marcus Vance (M): 0 fusión, 0 remapeo, sin contaminación en alias/fuzzy."""
    db_p = {
        "marcus_vance": _personaje("Marcus Vance", ["Marcus Vance", "Marcus", "Vance"], "M", "marcus"),
    }
    txt = (
        "⟦H:elena_vance⟧ —Llegué a tiempo —dijo Elena Vance.\n"
        '⟦PROPUESTA_ENTIDAD: {"id":"elena_vance","tipo":"personaje","nombre_mostrar":"Elena Vance","alias":["Elena","Vance"],"genero":"F","rol":"Hermana"}⟧'
    )
    out, stats = aplicar_deltas_entidades_lote(txt, db_p, {"sitios": {}, "cajas_especiales": {}})
    assert stats["auto_registradas"] == 1
    assert stats["slugs_remapeados"] == 0
    assert set(db_p.keys()) == {"marcus_vance", "elena_vance"}
    assert "Elena Vance" not in db_p["marcus_vance"]["alias"]
    assert "⟦H:elena_vance⟧" in out

    mapeo = construir_mapeo_alias_personajes(db_p)
    claves_low = [a.lower() for a, _ in mapeo]
    assert "vance" not in claves_low
    assert "marcus vance" in claves_low and "elena vance" in claves_low
    assert "marcus" in claves_low and "elena" in claves_low
    assert fuzzy_ia("Vance", db_p) is None
    assert fuzzy_nlp("Vance", db_p) is None


def test_02_inc3_shared_title_or_prefix_entities_stay_separate() -> None:
    """Capitán Kael vs Capitán Lyra no colisionan por compartir título ni alias genérico."""
    db_p = {
        "capitan_kael": _personaje("Capitán Kael", ["Capitán Kael", "Kael", "Capitán"], "M", "kael"),
    }
    txt = (
        "⟦H:capitan_lyra⟧ —A sus puestos —ordenó la Capitán Lyra.\n"
        '⟦PROPUESTA_ENTIDAD: {"id":"capitan_lyra","tipo":"personaje","nombre_mostrar":"Capitán Lyra","alias":["Lyra","Capitán"],"genero":"F","rol":"Oficial"}⟧'
    )
    out, stats = aplicar_deltas_entidades_lote(txt, db_p, {"sitios": {}, "cajas_especiales": {}})
    assert stats["auto_registradas"] == 1
    assert stats["slugs_remapeados"] == 0
    assert set(db_p.keys()) == {"capitan_kael", "capitan_lyra"}
    assert "⟦H:capitan_lyra⟧" in out


def test_03_inc3_same_first_name_with_distinct_surname_or_epithet_never_merges() -> None:
    """Mismo nombre de pila + distinto apellido o epíteto no colisionan aunque compartan alias corto."""
    db_p = {
        "juan_perez": _personaje("Juan Pérez", ["Juan Pérez", "Juan"], "M", "juanp"),
        "louie_sabio": _personaje("Louie Dorado", ["Louie Dorado", "Louie"], "M", "louies"),
    }
    assert buscar_personaje_canonico(
        "louie_mercader", "Louie el Mercader", ["Louie"],
        {"louie_sabio": _personaje("Louie el Sabio", ["Louie el Sabio", "Louie"], "M", "louies")},
        genero="M",
    ) is None

    txt = (
        "⟦H:juan_gomez⟧ —Buenos días —saludó Juan Gómez.\n"
        "⟦H:louie_plata⟧ —El precio subió —dijo Louie Plateado.\n"
        '⟦PROPUESTA_ENTIDAD: {"id":"juan_gomez","tipo":"personaje","nombre_mostrar":"Juan Gómez","alias":["Juan"],"genero":"M","rol":"Vecino"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"louie_plata","tipo":"personaje","nombre_mostrar":"Louie Plateado","alias":["Louie"],"genero":"M","rol":"Comerciante"}⟧'
    )
    out, stats = aplicar_deltas_entidades_lote(txt, db_p, {"sitios": {}, "cajas_especiales": {}})
    assert stats["auto_registradas"] == 2
    assert stats["slugs_remapeados"] == 0
    assert set(db_p.keys()) == {"juan_perez", "juan_gomez", "louie_sabio", "louie_plata"}
    assert "⟦H:juan_gomez⟧" in out
    assert "⟦H:louie_plata⟧" in out


def test_04_inc3_legitimate_duplicate_without_conflict_still_deduplicates() -> None:
    """Duplicados canónicos reales (tildes/variante sin conflicto) y apodos únicos siguen fusionándose."""
    db_p = {
        "civilizacion_terrana": _personaje(
            "Civilización Terrana", ["Civilización Terrana", "Terran Civilization"], "O", "terrana"
        ),
        "kaiji": _personaje("Kaiji", ["Kaiji"], "M", "kaiji"),
    }
    assert buscar_personaje_canonico(
        "terran", "Civilizacion Terrana", ["Civilización Terrana", "Terran"], db_p, genero="O"
    ) == "civilizacion_terrana"
    assert buscar_personaje_canonico(
        "viejo_kaiji", "Viejo Kaiji", [], db_p, genero="M"
    ) == "kaiji"


def test_05_inc3_word_boundary_speaker_hint_blocks_short_substring_collision() -> None:
    """⟦H:anastasia⟧ no se resuelve como `ana` ni ⟦H:lilian⟧ como `li`; alias exactos/únicos >=4 sí resuelven."""
    db_p = {
        "ana": _personaje("Ana", ["Ana"], "F", "ana"),
        "li": _personaje("Li", ["Li"], "F", "li"),
        "helena_luz": _personaje("Helena de la Luz", ["Helena de la Luz", "Portadora"], "F", "helena"),
    }
    parser = _crear_parser(db_p)
    elems = parser.parsear_capitulo(
        "⟦H:anastasia⟧ —No me confundas.\n\n"
        "⟦H:lilian⟧ —Tampoco a mí.\n\n"
        "⟦H:ana⟧ —Yo sí soy Ana.\n\n"
        "⟦H:la portadora⟧ —Y yo respondo por mi alias único.",
        es_tier_gemini=True,
    )
    dials = [e for e in elems if e.tipo == "dialogo"]
    assert dials[0].personaje_id is None
    assert dials[1].personaje_id is None
    assert dials[2].personaje_id == "ana"
    assert dials[3].personaje_id == "helena_luz"


def test_06_inc4_site_h2_inserted_before_colon_arrival_intro_without_splitting_dialogue() -> None:
    """Incidente 4: El <h2> del sitio se inserta ANTES del párrafo de llegada que termina en `:`."""
    db_p = {"elena": _personaje("Elena", ["Elena"], "F", "elena")}
    db_s = {
        "sitios": {
            "taberna_cuervo": {
                "nombres_clave": ["Taberna del Cuervo", "la taberna"],
                "subtitulo_escena": "La Taberna del Cuervo",
            }
        },
        "cajas_especiales": {},
    }
    parser = _crear_parser(db_p, db_s)
    elems = parser.parsear_capitulo(
        "Elena entró en la Taberna del Cuervo y dijo:\n\n"
        "⟦H:elena⟧ —Una jarra de hidromiel, por favor.",
        es_tier_gemini=True,
    )
    assert [e.tipo for e in elems] == ["h2", "parrafo", "dialogo"]
    assert elems[0].contenido_html == "<h2>La Taberna del Cuervo</h2>"
    assert elems[1].contenido_raw.endswith(":")
    assert elems[2].personaje_id == "elena"


def test_07_inc4_suppresses_late_h2_in_active_scene_and_allows_post_separator_arrival() -> None:
    """No inyecta <h2> tardío si la escena ya transcurre en el sitio; tras separador sí permite nuevo sitio."""
    db_p = {"elena": _personaje("Elena", ["Elena"], "F", "elena")}
    db_s = {
        "sitios": {
            "taberna_cuervo": {
                "nombres_clave": ["Taberna del Cuervo", "la taberna"],
                "subtitulo_escena": "La Taberna del Cuervo",
            },
            "torre_plata": {
                "nombres_clave": ["Torre de Plata", "la torre"],
                "subtitulo_escena": "La Torre de Plata",
            },
        },
        "cajas_especiales": {},
    }
    parser = _crear_parser(db_p, db_s)
    elems = parser.parsear_capitulo(
        "Las velas iluminaban las mesas de la Taberna del Cuervo.\n\n"
        "Elena entró en la Taberna del Cuervo con paso firme.\n\n"
        "***\n\n"
        "La noche cayó sobre el camino empedrado.\n\n"
        "El viento frío soplaba entre los árboles.\n\n"
        "Horas más tarde, Elena llegó a la Torre de Plata.",
        es_tier_gemini=True,
    )
    tipos = [e.tipo for e in elems]
    h2s = [e.contenido_raw for e in elems if e.tipo == "h2"]
    assert h2s == ["La Torre de Plata"]
    idx_h2 = tipos.index("h2")
    assert tipos[idx_h2 : idx_h2 + 2] == ["h2", "parrafo"]
    assert "Torre de Plata" in elems[idx_h2 + 1].contenido_raw


def test_08_inc4_site_transition_clears_prior_scene_and_allows_rearrival() -> None:
    """Al entrar a un sitio B distinto, se limpia el rastro previo y una llegada física posterior a A emite su <h2>."""
    db_p = {"elena": _personaje("Elena", ["Elena"], "F", "elena")}
    db_s = {
        "sitios": {
            "refugio_tormenta": {
                "nombres_clave": ["librería", "puerta de madera de la librería"],
                "subtitulo_escena": "El Refugio en la Tormenta",
            },
            "callejon_oscuro": {
                "nombres_clave": ["el callejón oscuro"],
                "subtitulo_escena": "El Callejón Oscuro",
            },
        },
        "cajas_especiales": {},
    }
    parser = _crear_parser(db_p, db_s)
    elems = parser.parsear_capitulo(
        "Las gotas caían sobre la puerta de madera de la librería como de costumbre.\n\n"
        "Mientras tanto, Elena se adentró en el callejón oscuro bajo la lluvia.\n\n"
        "A lo lejos divisó la silueta de una librería iluminada.\n\n"
        "Finalmente, Elena caminó hacia la librería y empujó la puerta para entrar.",
        es_tier_gemini=True,
    )
    h2s = [e.contenido_raw for e in elems if e.tipo == "h2"]
    assert h2s == ["El Callejón Oscuro", "El Refugio en la Tormenta"]
