"""
tests/test_v24_entity_dedup_and_attribution_guards.py - Pruebas herméticas ($0 COP).
Verifica las 4 correcciones pre-release sobre 0f6ae7a:
1. Deduplicación SSOT por nombre/alias normalizado sin tildes y título legible en sitios.
2. Endurecimiento Regla 11 en BLOQUE 2 (facciones, especies/evolución -> alias, nombre_mostrar).
3. Autoridad absoluta de ⟦P:id|...⟧ sobre POV activo o incapacitación en escena.
4. Guarda contra falsos diálogos en incisos narrativos con rayas (—...—).
"""

from pathlib import Path

from core.auditoria_hooks import registrar_elementos_en_auditoria
from core.auditoria_traza import ColectorAuditoriaCapitulo, OrigenAtribucion
from core.ia_entidades_dedup import (
    buscar_personaje_canonico,
    elegir_nombre_legible_sitio,
    es_propuesta_entidad_duplicada_o_rechazada,
)
from core.ia_entidades_unificadas import aplicar_deltas_entidades_lote, procesar_deltas_entidades
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_prompt import construir_system_instruction_traduccion
from core.ia_gemini_reglas import REGLA_ENTIDAD_TEXTO
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.repositorio_novela import RepositorioNovela
from core.studio_engine import StudioEngine
from core.web_bridge import preparar_prompt_web_bridge


def _personaje_base(nombre: str, aliases: list[str], genero: str = "M") -> dict:
    return {
        "nombre_mostrar": nombre,
        "alias": aliases,
        "genero": genero,
        "es_protagonista_1ra_persona": False,
        "emoji": "⚡",
        "css_alias": "base",
        "color_texto": "#60a5fa",
        "color_fondo": "rgba(30, 58, 138, 0.45)",
        "color_borde": "rgba(96, 165, 250, 0.4)",
        "fuente_especial": "Cinzel",
        "personalidad": "Entidad de prueba",
    }


def test_01_deduplicacion_ssot_personajes_por_nombre_o_alias_y_repositorio(tmp_path: Path) -> None:
    bib = tmp_path / "biblioteca_novelas"
    repo = RepositorioNovela(bib)
    slug = "novela_dedup"
    repo.guardar_personajes(slug, {
        "civilizacion_terrana": _personaje_base(
            "Civilización Terrana", ["Civilización Terrana", "Terran Civilization"], "O"
        )
    })
    db_p = repo.leer_personajes(slug)
    db_s = {"sitios": {}, "cajas_especiales": {}}

    texto_ia = (
        "⟦H:terran⟧ —Escaneo en progreso.\n"
        "⟦P:terran|Análisis iniciado.⟧\n"
        '⟦PROPUESTA_ENTIDAD: {"id":"terran","tipo":"personaje","nombre_mostrar":"Civilizacion Terrana","alias":["Civilización Terrana","Terran"],"genero":"O","rol":"Facción"}⟧'
    )
    out, stats = aplicar_deltas_entidades_lote(
        texto_ia, db_p, db_s, slug=slug, repositorio=repo, biblioteca_path=bib
    )

    db_final = repo.leer_personajes(slug)
    assert list(db_final.keys()) == ["civilizacion_terrana"]
    aliases = db_final["civilizacion_terrana"]["alias"]
    assert "Terran" in aliases
    assert aliases.count("Civilización Terrana") == 1
    assert "Civilizacion Terrana" not in aliases
    assert "⟦H:civilizacion_terrana⟧" in out
    assert "⟦P:civilizacion_terrana|" in out
    assert "⟦H:terran⟧" not in out
    assert stats["auto_registradas"] == 0
    assert stats["alias_fusionados"] == 1

    # Persistencia directa protectora tampoco duplica aunque cambie el slug y falten tildes
    repo.actualizar_o_crear_personaje(
        slug,
        "terrana_dup",
        _personaje_base("Civilizacion Terrana", ["Terran", "Imperio Terrano"], "O"),
        proteger_existente=True,
    )
    db_tras_repo = repo.leer_personajes(slug)
    assert list(db_tras_repo.keys()) == ["civilizacion_terrana"]
    assert "Imperio Terrano" in db_tras_repo["civilizacion_terrana"]["alias"]
    assert buscar_personaje_canonico("terrana_x", "Civilizacion Terrana", [], db_tras_repo, permitir_difuso=False) == "civilizacion_terrana"

    # Cola de pendientes también detecta duplicados normalizados por nombre o alias
    dup, razon = es_propuesta_entidad_duplicada_o_rechazada(
        {"id": "otro_slug", "tipo": "personaje", "nombre_mostrar": "Imperio Terrano"},
        {},
        {},
        [{"id": "terran_alt", "tipo": "personaje", "nombre_mostrar": "Terran Alt", "alias": ["imperio terrano"]}],
        [],
    )
    assert dup is True and razon == "pendiente"


def test_02_sitios_preservan_nombre_legible_y_actualizan_snake_crudo(tmp_path: Path) -> None:
    bib = tmp_path / "biblioteca_novelas"
    repo = RepositorioNovela(bib)
    slug = "novela_sitios"
    db_p: dict = {}
    db_s = {"sitios": {}, "cajas_especiales": {}}

    assert elegir_nombre_legible_sitio({}, "san_soliel", ["san_soliel", "San Soliel", "mundo de San Soliel"]) == "San Soliel"
    assert elegir_nombre_legible_sitio({"nombre_mostrar": "Ciudadela Norte"}, "ciudadela_norte", []) == "Ciudadela Norte"
    assert elegir_nombre_legible_sitio({}, "valle_bruma", []) == "Valle Bruma"

    deltas = [
        {"id": "san_soliel", "tipo": "sitio", "claves": ["san_soliel", "San Soliel", "mundo de San Soliel"]},
        {"id": "torre_albor", "tipo": "sitio", "claves": []},
    ]
    _, stats = procesar_deltas_entidades(
        deltas,
        "El dragón descendió sobre San Soliel cerca de Torre Albor.",
        db_p,
        db_s,
        slug=slug,
        repositorio=repo,
    )
    assert stats["auto_registradas"] == 2
    sitios = repo.leer_sitios_y_sistemas(slug)["sitios"]
    assert sitios["san_soliel"]["subtitulo_escena"] == "San Soliel"
    assert sitios["san_soliel"]["titulo_ornamental"] == "San Soliel"
    assert sitios["torre_albor"]["subtitulo_escena"] == "Torre Albor"

    # Reparación automática si un sitio previo quedó guardado con snake_case crudo
    repo.actualizar_o_crear_sitio(slug, "cueva_antigua", {
        "nombres_clave": ["cueva_antigua"],
        "subtitulo_escena": "cueva_antigua",
        "titulo_ornamental": "cueva_antigua",
        "color_atmosfera": "#1e1b4b",
        "clase_extra": "",
    })
    db_s_prev = repo.leer_sitios_y_sistemas(slug)
    procesar_deltas_entidades(
        [{"id": "cueva_antigua", "tipo": "sitio", "nombre_mostrar": "Cueva Antigua", "claves": ["Cueva Antigua"]}],
        "Entraron en la Cueva Antigua.",
        db_p,
        db_s_prev,
        slug=slug,
        repositorio=repo,
    )
    reparado = repo.leer_sitios_y_sistemas(slug)["sitios"]["cueva_antigua"]
    assert reparado["subtitulo_escena"] == "Cueva Antigua"
    assert reparado["titulo_ornamental"] == "Cueva Antigua"


def test_03_regla_11_endurecida_y_paridad_ssot_puente_web(tmp_path: Path) -> None:
    assert PROMPT_SCHEMA_VERSION == "2.5"
    assert "nombre_mostrar" in REGLA_ENTIDAD_TEXTO
    assert '"accion":"alias"' in REGLA_ENTIDAD_TEXTO
    assert "facciones/civilizaciones" in REGLA_ENTIDAD_TEXTO
    assert "formas evolutivas" in REGLA_ENTIDAD_TEXTO

    sys_unif = construir_system_instruction_traduccion({}, incluir_entidades_unificadas=True)
    assert REGLA_ENTIDAD_TEXTO in sys_unif

    base_dir = Path(__file__).resolve().parent.parent
    bib = tmp_path / "bib_wb"
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text('{"ia":{"provider":"offline"},"paths":{},"compilador":{"max_ilustraciones_por_capitulo":2}}', encoding="utf-8")
    eng = StudioEngine(base_dir=base_dir, biblioteca_path=bib, config_path=cfg_path, ejecutar_migraciones=False)
    slug = eng.crear_novela("Crónica Web Bridge", "Fantasía")
    paquete = preparar_prompt_web_bridge(eng, slug, "capitulo_1", texto_crudo="# Chapter 1\n\nA dragon roared softly.")
    assert paquete["prompt_schema_version"] == "2.5"
    assert "facciones/civilizaciones" in paquete["prompt_completo"]
    assert '"nombre_mostrar":"Nombre Legible"' in paquete["prompt_completo"]


def test_04_pensamiento_explicito_no_es_sobrescrito_por_pov_o_incapacitacion() -> None:
    repositorio_global.inicializar(Path(__file__).resolve().parent.parent / "global_db")
    db_p = {
        "kieran": _personaje_base("Kieran", ["Kieran", "el joven"], "M"),
        "draco": _personaje_base("Draco", ["Draco", "el dragón"], "M"),
    }
    aud = ColectorAuditoriaCapitulo("t_p_tag", "cap_2", "en", "gemini")
    parser = ParserTexto(db_p, {"sitios": {}, "cajas_especiales": {}}, repositorio_global.get_lexico_efectos(), audit=aud)

    lineas = [
        "El alma de Kieran perdió el conocimiento tras un suplicio intolerable.",
        "Poco después, Draco rugió ante el horizonte con escamas doradas.",
        "⟦P:kieran|¿Cuán majestuoso y espectacular llegaría a ser?⟧",
    ]
    elems = parser.parsear_capitulo("\n\n".join(lineas), es_tier_gemini=True)
    registrar_elementos_en_auditoria(aud, elems)
    pens = elems[-1]
    assert pens.tipo == "parrafo"
    assert '<span class="thought-badge c-' in pens.contenido_html
    assert "Kieran" in pens.contenido_html
    assert "Draco" not in pens.contenido_html
    assert "c-draco" not in pens.contenido_html

    traza_ult = aud.construir_registro().traza_elementos[-1]
    assert traza_ult.gemini_tag_resuelto == "kieran"
    assert traza_ult.pensador_id_final == "kieran"
    assert traza_ult.origen_atribucion == OrigenAtribucion.GEMINI_TAG

    # Control positivo: pensamiento SIN etiqueta explícita ⟦P:...⟧ con personaje inconsciente sigue protegiéndose
    parser_ctl = ParserTexto(db_p, {"sitios": {}, "cajas_especiales": {}}, repositorio_global.get_lexico_efectos())
    elems_ctl = parser_ctl.parsear_capitulo(
        "⟦H:draco⟧ —Resiste —murmuró Draco.\n\n"
        "Kieran cayó al suelo inconsciente. Draco observaba en silencio.\n\n"
        "<em>¿Qué clase de criatura acaba de despertar aquí?</em>",
        es_tier_gemini=True,
    )
    assert "Draco" in elems_ctl[-1].contenido_html
    assert "Kieran" not in elems_ctl[-1].contenido_html


def test_05_inciso_narrativo_entre_rayas_no_se_clasifica_como_dialogo() -> None:
    repositorio_global.inicializar(Path(__file__).resolve().parent.parent / "global_db")
    db_p = {"kieran": _personaje_base("Kieran", ["Kieran"], "M")}
    aud = ColectorAuditoriaCapitulo("t_emdash", "cap_2", "en", "gemini")
    parser = ParserTexto(db_p, {"sitios": {}, "cajas_especiales": {}}, repositorio_global.get_lexico_efectos(), audit=aud)

    texto_cap = "\n\n".join([
        (
            "Poco a poco, en medio de aquella agonía descomunal, Kieran advirtió que su conciencia "
            "se había sublimado y comenzaba a abandonar su cuerpo. En aquel estado paradójico "
            "—soportando un suplicio intolerable sin perder la vigilia—, sintió como si ascendiera "
            "a los cielos o se convirtiera en un inmortal mientras inexplicables transformaciones ocurrían en su alma."
        ),
        "El viento helado cruzó el valle —soportando el silencio absoluto de la noche—.",
        "Las llamas se alzaron sobre el altar —rugieron como bestias ancestrales— Kieran contuvo el aliento.",
        "—Hola, viajero —dijo Kieran.",
        "⟦H:kieran⟧ —¡Resiste un poco más! —exclamó Kieran.",
        "Detente ahí —gritó el centinela.",
    ])

    elems = parser.parsear_capitulo(texto_cap, es_tier_gemini=True)
    registrar_elementos_en_auditoria(aud, elems)
    tipos = [e.tipo for e in elems]
    assert tipos == ["parrafo", "parrafo", "parrafo", "dialogo", "dialogo", "dialogo"]
    for narr in elems[:3]:
        assert not narr.contenido_html.startswith('<p class="linea-dialogo">')
        assert not narr.contenido_raw.lstrip().startswith("—")

    reg = aud.construir_registro()
    for traza in reg.traza_elementos[:3]:
        assert traza.tipo_inicial == "parrafo"
        assert traza.origen_atribucion != OrigenAtribucion.HUERFANO_FALLBACK_DB
