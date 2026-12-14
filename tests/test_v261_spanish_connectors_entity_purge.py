"""
tests/test_v261_spanish_connectors_entity_purge.py - Pruebas herméticas ($0 COP) para v2.6.1.
Cubre:
1. Aceptación de nombres/epítetos españoles con conectores intermedios en minúscula (3-5 tokens).
2. Guardias de frontera, consecutividad de conectores y caja anómala en `es_nombre_valido`.
3. Bloqueo de frases comunes, colectivos, longitud excesiva y slugs relacionales (`master_de_wilde`).
4. Round-trip completo en pipeline unificado + `RepositorioNovela` sin degradación a `desconocido`.
5. Paridad anti-colisión Wave B en nombres compuestos con conectores reales (`y`, `de`, `de la`, `el`).
6. Fusión/purga de alias (`es_alias_polucionado`), paridad memoria/disco, Rescate Nivel A y retención de partículas extranjeras.
"""

from pathlib import Path
import pytest

from core.ia_entidades_dedup import _ARTICULOS_CONECTORES_NOMBRE, buscar_personaje_canonico
from core.ia_entidades_rescate import _PARTICULAS_NOMBRE, rescatar_entidades_desde_tags_inline
from core.ia_entidades_unificadas import aplicar_deltas_entidades_lote
from core.ia_purga_entidades import (
    CONECTORES_NOMBRE_INTERMEDIOS,
    es_alias_polucionado,
    es_nombre_valido,
    get_falsos_amigos,
    purgar_entidades_polucionadas,
)
from core.nlp_lexico_dialogo import construir_mapeo_alias_personajes
from core.repositorio_global import repositorio_global
from core.repositorio_novela import RepositorioNovela


@pytest.fixture(autouse=True)
def _init_global_db() -> None:
    repositorio_global.inicializar(Path(__file__).resolve().parent.parent / "global_db")


def _personaje(nombre: str, aliases: list[str], genero: str = "M", css: str = "base") -> dict:
    return {
        "nombre_mostrar": nombre,
        "alias": aliases,
        "genero": genero,
        "css_alias": css,
        "es_protagonista_1ra_persona": False,
        "emoji": "🗡️",
        "color_texto": "#c4b5fd",
        "color_fondo": "#1e1b4b",
        "color_borde": "#6d28d9",
        "fuente_especial": "Cinzel",
        "personalidad": "Entidad v2.6.1",
    }


def test_01_positivos_conectores_espanoles_y_con_extra_ignorar() -> None:
    """Nombres y epítetos válidos de 3-5 tokens pasan incluso si `palabras_ignorar_extra` incluye artículos."""
    positivos = [
        "Louie el Mercader",
        "Conde de Montecristo",
        "Caballero de la Rosa",
        "Señor de las Sombras",
        "Señor de los Anillos",
        "Elena de la Torre",
        "Juan del Valle",
        "Conde de la Cruz Blanca",
        "Dama de Luz y Sombra",
        "Conde De Montecristo",
    ]
    extra_ignorar = {"de", "del", "el", "la", "los", "las"}
    for nombre in positivos:
        assert es_nombre_valido(nombre) is True, f"Debió aceptar: {nombre}"
        assert es_nombre_valido(nombre, palabras_ignorar_extra=extra_ignorar) is True, f"Debió aceptar con extra: {nombre}"


def test_02_negativos_frontera_consecutividad_y_caja_anomala() -> None:
    """Rechaza conectores en fronteras, secuencias inválidas, minúsculas de contenido y caja anómala."""
    negativos = [
        "De la Torre",
        "El Mercader",
        "La Rosa",
        "Louie de",
        "Conde de",
        "Conde De",
        "Louie y",
        "de",
        "el",
        "y",
        "Louie de de Mercader",
        "Louie el la Mercader",
        "Louie del la Mercader",
        "Louie de la el Mercader",
        "Louie el mercader",
        "Juan dE Rosa",
        "Juan DE Rosa",
    ]
    for nombre in negativos:
        assert es_nombre_valido(nombre) is False, f"Debió rechazar: {nombre}"


def test_03_negativos_frases_comunes_colectivos_longitud_y_relacionales() -> None:
    """Mantiene bloqueadas frases genéricas, colectivos, exceso de tokens y slugs relacionales."""
    rechazados = [
        "El rey de la ciudad",
        "Un hombre de negro",
        "Guardia de la puerta",
        "Guardia de la Puerta",
        "Rey de la Ciudad",
        "Había de Ir",
        "Adoradores de la Luna",
        "Creyentes de la Niebla Encarcelada",
        "Caballeros de la Rosa",
        "Juan Carlos Felipe Rodriguez",
        "Conde de la Cruz del Norte del Sur",
    ]
    for cand in rechazados:
        assert es_nombre_valido(cand) is False, f"Debió rechazar frase/colectivo: {cand}"

    purgado, modificado = purgar_entidades_polucionadas({
        "master_de_wilde": _personaje("Master de Wilde", ["Master de Wilde"]),
        "louie_el_mercader": _personaje("Louie el Mercader", ["Louie el Mercader"]),
    })
    assert modificado is True
    assert "master_de_wilde" not in purgado
    assert "louie_el_mercader" in purgado


def test_04_pipeline_unificado_y_repositorio_roundtrip_conectores(tmp_path: Path) -> None:
    """Auto-registra los 4 personajes con conectores y los preserva sin degradar tags ni perder datos en disco."""
    bib = tmp_path / "biblioteca_novelas"
    repo = RepositorioNovela(bib)
    slug = "novela_conectores"
    db_p: dict = {}
    db_s = {"sitios": {}, "cajas_especiales": {}}

    texto = (
        "⟦H:louie_el_mercader⟧ —Tengo las especias listas.\n"
        "⟦P:conde_de_montecristo|El plan avanza según lo previsto.⟧\n"
        "⟦H:caballero_de_la_rosa⟧ —Juré proteger este puente.\n"
        "⟦H:senor_de_las_sombras⟧ —Nadie cruzará sin pagar tributo.\n"
        '⟦PROPUESTA_ENTIDAD: {"id":"louie_el_mercader","tipo":"personaje","nombre_mostrar":"Louie el Mercader","alias":["Louie el Mercader"],"genero":"M","rol":"Comerciante"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"conde_de_montecristo","tipo":"personaje","nombre_mostrar":"Conde de Montecristo","alias":["Conde de Montecristo"],"genero":"M","rol":"Noble"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"caballero_de_la_rosa","tipo":"personaje","nombre_mostrar":"Caballero de la Rosa","alias":["Caballero de la Rosa"],"genero":"M","rol":"Guardián"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"senor_de_las_sombras","tipo":"personaje","nombre_mostrar":"Señor de las Sombras","alias":["Señor de las Sombras"],"genero":"M","rol":"Antagonista"}⟧'
    )

    out, stats = aplicar_deltas_entidades_lote(
        texto, db_p, db_s, slug=slug, repositorio=repo, biblioteca_path=bib,
    )
    assert stats["auto_registradas"] == 4
    assert "⟦H:desconocido⟧" not in out
    assert "<em>" not in out
    for eid in ("louie_el_mercader", "conde_de_montecristo", "caballero_de_la_rosa", "senor_de_las_sombras"):
        assert f"⟦{eid}" in out or f":{eid}" in out

    reloaded = repo.leer_personajes(slug)
    assert set(reloaded.keys()) == {
        "louie_el_mercader",
        "conde_de_montecristo",
        "caballero_de_la_rosa",
        "senor_de_las_sombras",
    }
    assert reloaded["senor_de_las_sombras"]["nombre_mostrar"] == "Señor de las Sombras"


def test_05_paridad_anticolision_wave_b_con_conectores_reales() -> None:
    """Nombres compuestos con conectores y distinto epíteto/apellido nunca se fusionan entre sí."""
    db_p = {
        "louie_el_sabio": _personaje("Louie el Sabio", ["Louie el Sabio", "Louie"], "M", "ls"),
        "marcus_de_la_torre": _personaje("Marcus de la Torre", ["Marcus de la Torre", "Torre"], "M", "mt"),
        "senor_de_la_luz": _personaje("Señor de la Luz", ["Señor de la Luz", "Señor"], "M", "sl"),
        "dama_de_luz_y_hielo": _personaje("Dama de Luz y Hielo", ["Dama de Luz y Hielo"], "F", "dlh"),
    }
    txt = (
        "⟦H:louie_el_mercader⟧ —El oro pesa más —dijo Louie el Mercader.\n"
        "⟦H:elena_de_la_torre⟧ —Cierra el portón —ordenó Elena de la Torre.\n"
        "⟦H:senor_de_las_sombras⟧ —Apagad las antorchas —susurró el Señor de las Sombras.\n"
        "⟦H:dama_de_luz_y_sombra⟧ —El eclipse comienza —murmuró Dama de Luz y Sombra.\n"
        '⟦PROPUESTA_ENTIDAD: {"id":"louie_el_mercader","tipo":"personaje","nombre_mostrar":"Louie el Mercader","alias":["Louie"],"genero":"M","rol":"Mercader"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"elena_de_la_torre","tipo":"personaje","nombre_mostrar":"Elena de la Torre","alias":["Torre"],"genero":"F","rol":"Capitana"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"senor_de_las_sombras","tipo":"personaje","nombre_mostrar":"Señor de las Sombras","alias":["Señor"],"genero":"M","rol":"Espectro"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"dama_de_luz_y_sombra","tipo":"personaje","nombre_mostrar":"Dama de Luz y Sombra","alias":[],"genero":"F","rol":"Oráculo"}⟧'
    )
    _, stats = aplicar_deltas_entidades_lote(txt, db_p, {"sitios": {}, "cajas_especiales": {}})
    assert stats["auto_registradas"] == 4
    assert stats["slugs_remapeados"] == 0
    assert set(db_p.keys()) == {
        "louie_el_sabio", "louie_el_mercader",
        "marcus_de_la_torre", "elena_de_la_torre",
        "senor_de_la_luz", "senor_de_las_sombras",
        "dama_de_luz_y_hielo", "dama_de_luz_y_sombra",
    }

    mapeo = construir_mapeo_alias_personajes(db_p)
    claves_low = [a.lower() for a, _ in mapeo]
    assert "louie" not in claves_low
    assert "torre" not in claves_low
    assert "señor" not in claves_low
    assert "louie el mercader" in claves_low
    assert "elena de la torre" in claves_low


def test_06_actualizacion_alias_paridad_rescate_y_particulas_extranjeras(tmp_path: Path) -> None:
    """Cubre es_alias_polucionado, fusión de alias memoria/disco, Rescate Nivel A y retención de partículas."""
    falsos = get_falsos_amigos()
    for bad in ("de", "el", "de la", "de los", "Louie de", "Conde de", "Los Cazadores"):
        assert es_alias_polucionado(bad, falsos) is True, f"Debió bloquear alias: {bad}"
    for good in ("Louie el Mercader", "Conde de Montecristo", "el dragón"):
        assert es_alias_polucionado(good, falsos) is False, f"Debió permitir alias: {good}"

    bib = tmp_path / "bib_alias"
    repo = RepositorioNovela(bib)
    slug = "novela_alias"
    repo.guardar_personajes(slug, {"louie": _personaje("Louie", ["Louie"], "M", "louie")})
    db_p = repo.leer_personajes(slug)
    db_s = {"sitios": {}, "cajas_especiales": {}}

    txt_malo = '⟦PROPUESTA_ENTIDAD: {"id":"louie","accion":"alias","tipo":"personaje","nombre_mostrar":"Louie","alias":["de","el","de la","Louie de","Conde de","Los Cazadores"]}⟧'
    _, stats_mal = aplicar_deltas_entidades_lote(txt_malo, db_p, db_s, slug=slug, repositorio=repo, biblioteca_path=bib)
    assert stats_mal["alias_fusionados"] == 0
    assert db_p["louie"]["alias"] == ["Louie"]
    assert repo.leer_personajes(slug)["louie"]["alias"] == ["Louie"]

    txt_bueno = '⟦PROPUESTA_ENTIDAD: {"id":"louie","accion":"alias","tipo":"personaje","nombre_mostrar":"Louie","alias":["Louie el Mercader","el"]}⟧'
    _, stats_ok = aplicar_deltas_entidades_lote(txt_bueno, db_p, db_s, slug=slug, repositorio=repo, biblioteca_path=bib)
    assert stats_ok["alias_fusionados"] == 1
    assert db_p["louie"]["alias"] == ["Louie", "Louie el Mercader"]
    assert set(repo.leer_personajes(slug)["louie"]["alias"]) == {"Louie", "Louie el Mercader"}

    # Rescate Nivel A: rescata ⟦H:conde_de_montecristo⟧ y rechaza ⟦H:louie_de⟧
    db_rescate: dict = {}
    mapa_r: dict = {}
    rescatadas = rescatar_entidades_desde_tags_inline(
        "⟦H:conde_de_montecristo⟧ En el salón saludó a Conde de Montecristo con respeto.\n"
        "⟦H:louie_de⟧ En el patio miró a Louie de reojo.",
        mapa_r,
        db_rescate,
    )
    assert rescatadas == 1
    assert "conde_de_montecristo" in db_rescate
    assert "louie_de" not in db_rescate

    # Partículas extranjeras/inglesas previas preservadas vía SSOT
    assert CONECTORES_NOMBRE_INTERMEDIOS <= _ARTICULOS_CONECTORES_NOMBRE
    assert {"the", "of", "van", "von"} <= _ARTICULOS_CONECTORES_NOMBRE
    assert CONECTORES_NOMBRE_INTERMEDIOS <= _PARTICULAS_NOMBRE
    assert {"al", "of", "the", "von", "van"} <= _PARTICULAS_NOMBRE
    assert buscar_personaje_canonico(
        "karl_van_beethoven", "Karl van Beethoven", ["Beethoven"],
        {"ludwig_van_beethoven": _personaje("Ludwig van Beethoven", ["Ludwig van Beethoven", "Beethoven"])},
    ) is None
