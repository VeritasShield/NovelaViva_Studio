"""
tests/test_v211_wave2_emojis_tiers_glossary.py - Suite hermética ($0 COP) Wave 2 de v2.11.0.
Cubre B1 (emojis + invarianza de caché), B2 (rangos tier 1..5, enriquecimiento in-place, CSS),
B3 (glosario EN->ES ligero sin color), aprobación de propuestas, API CRUD, Zero-State {} y schema 2.6.
"""

import json
from pathlib import Path
from typing import Any, Dict

from fastapi.testclient import TestClient

from core.ia_entidades_emoji import es_emoji_valido, validar_emoji_entidad
from core.ia_entidades_unificadas import procesar_deltas_entidades
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_prompt import formatear_micro_glosario_estructurado
from core.ia_purga_entidades import purgar_sitios_polucionados
from core.ia_terminologia_glosario import normalizar_rango, normalizar_termino
from core.ia_terminos_y_cache import GestorTerminosYCache
from core.motor_efectos import MotorEfectos
from core.motor_rangos_tier import aplicar_rangos_tier_capitulo
from core.parser_modelos import ElementoTexto
from core.repositorio_global import repositorio_global
from core.repositorio_novela import RepositorioNovela
from main import StudioEngine
from ui.server import app_state, create_app

ROOT = Path(__file__).resolve().parent.parent


def _crear_novela_tmp(tmp_path: Path, slug: str = "obra_w2") -> tuple[Path, RepositorioNovela, StudioEngine]:
    bib = tmp_path / "biblioteca_novelas"
    ndir = bib / slug
    (ndir / "capitulos_crudos").mkdir(parents=True, exist_ok=True)
    (ndir / "capitulos_html").mkdir(parents=True, exist_ok=True)
    (ndir / "metadata.json").write_text(
        json.dumps({"titulo": "Obra Demo", "autor": "Autor", "idioma": "en", "estilo_visual": "oscuro"}),
        encoding="utf-8",
    )
    (ndir / "db_personajes.json").write_text("{}", encoding="utf-8")
    (ndir / "db_sitios_y_sistemas.json").write_text(
        json.dumps({"sitios": {}, "cajas_especiales": {}}), encoding="utf-8",
    )
    cfg = tmp_path / "config.json"
    cfg.write_text(
        json.dumps({"paths": {"global_db": str(ROOT / "global_db"), "biblioteca_novelas": str(bib)}, "ia": {"provider": "offline"}}),
        encoding="utf-8",
    )
    eng = StudioEngine(base_dir=ROOT, biblioteca_path=bib, config_path=cfg, ejecutar_migraciones=False)
    return ndir, eng.repositorio, eng


def test_01_b1_emoji_validation_and_cache_invariance(tmp_path: Path) -> None:
    """B1: grafema emoji único aceptado; HTML/prosa/ASCII/vacío degradan a fallback; caché invariante."""
    assert es_emoji_valido("🗡️") is True
    assert es_emoji_valido("🧙‍♀️") is True
    assert es_emoji_valido("🔥") is True
    assert es_emoji_valido("😀😎") is False
    assert es_emoji_valido("<script>") is False
    assert es_emoji_valido("knight") is False
    assert es_emoji_valido("") is False
    assert validar_emoji_entidad("  <img src=x>  ", fallback="🛡️") == "🛡️"
    assert validar_emoji_entidad("knight", fallback="⚔️") == "⚔️"
    assert validar_emoji_entidad(" 🗡️ ", fallback="👤") == "🗡️"

    texto_cap = "Chapter 1: Dawn\n\nElena stepped into the quiet harbor."
    h1 = GestorTerminosYCache.calcular_hash_capitulo(texto_cap)
    h2 = GestorTerminosYCache.calcular_hash_capitulo(texto_cap)
    assert h1 == h2

    ndir, repo, _ = _crear_novela_tmp(tmp_path)
    db_p: Dict[str, Any] = {}
    db_s: Dict[str, Any] = {"sitios": {}, "cajas_especiales": {}}
    procesar_deltas_entidades(
        [
            {"id": "elena_vance", "tipo": "personaje", "nombre_mostrar": "Elena Vance", "genero": "F", "emoji": "🗡️"},
            {"id": "marcus_cole", "tipo": "personaje", "nombre_mostrar": "Marcus Cole", "genero": "M", "emoji": "<script>"},
        ],
        "⟦H:elena_vance⟧ —Listo. ⟦H:marcus_cole⟧ —Vamos.",
        db_p, db_s, slug="obra_w2", repositorio=repo, novel_dir=ndir,
    )
    assert db_p["elena_vance"]["emoji"] == "🗡️"
    assert db_p["marcus_cole"]["emoji"] != "<script>"
    assert es_emoji_valido(db_p["marcus_cole"]["emoji"]) is True


def test_02_b2_ranks_zero_state_purge_preservation_and_selective_glossary(tmp_path: Path) -> None:
    """B2: `rangos` opcionales omitidos en Zero-State {}, sobreviven purga e inyectan selectivamente."""
    ndir, repo, _ = _crear_novela_tmp(tmp_path)
    # Zero-State exacto
    assert repo.leer_sitios_y_sistemas("obra_w2") == {"sitios": {}, "cajas_especiales": {}}

    db_p: Dict[str, Any] = {}
    db_s: Dict[str, Any] = {"sitios": {}, "cajas_especiales": {}}
    procesar_deltas_entidades(
        [
            {"id": "rango_supremo", "tipo": "rango", "nombre_mostrar": "Rango Supremo", "tier": 9, "claves": ["Supreme Rank"]},
            {"id": "acero_del_alba", "tipo": "rango", "nombre_mostrar": "Acero del Alba", "tier": 2, "claves": ["Dawn Steel"]},
            {"id": "ruido", "tipo": "rango", "nombre_mostrar": "the", "tier": 1, "claves": ["el"]},
        ],
        "Elena alcanzó el Supreme Rank.",
        db_p, db_s, slug="obra_w2", repositorio=repo, novel_dir=ndir,
    )
    disco = json.loads((ndir / "db_sitios_y_sistemas.json").read_text(encoding="utf-8"))
    assert disco["rangos"]["rango_supremo"]["tier"] == 5  # clamped 9 -> 5
    assert "ruido" not in disco["rangos"]

    # Sobrevive purgar_sitios_polucionados
    purgado, _ = purgar_sitios_polucionados(disco)
    assert "rango_supremo" in purgado["rangos"]
    assert "acero_del_alba" in purgado["rangos"]

    # Inyección selectiva solo de rangos coincidentes
    bloque, meta = formatear_micro_glosario_estructurado("The hero reached Supreme Rank.", db_p, disco)
    assert "rango_id=rango_supremo" in bloque
    assert "acero_del_alba" not in bloque
    assert "rango_supremo" in meta["rangos"]
    assert "acero_del_alba" not in meta["rangos"]

    # Eliminar todos los rangos restaura Zero-State {} exacto
    assert repo.eliminar_rango("obra_w2", "rango_supremo") is True
    assert repo.eliminar_rango("obra_w2", "acero_del_alba") is True
    assert json.loads((ndir / "db_sitios_y_sistemas.json").read_text(encoding="utf-8")) == {"sitios": {}, "cajas_especiales": {}}


def test_03_b2_tier_highlighting_inplace_enrichment_cap_and_skip_zones() -> None:
    """B2: enriquece `<span class='fx-rango-poder'>` sin anidar, tope 2/párrafo y omite zonas protegidas."""
    db_s = {
        "rangos": {
            "rango_supremo": {"nombre_mostrar": "rango Supremo", "tier": 5, "claves": ["Rango Supremo"]},
            "rango_hierro": {"nombre_mostrar": "Guardia de Hierro", "tier": 2, "claves": ["Guardia de Hierro"]},
            "rango_arco": {"nombre_mostrar": "Mago del Alba", "tier": 3, "claves": ["Mago del Alba"]},
        },
        "glosario_terminos": {
            "orden_norte": {"termino_es": "Orden del Norte", "claves_origen": ["Northern Order"], "categoria": "faccion"},
        },
    }
    elems = [
        # 1. Enriquecimiento in-place sin anidar <span> + orden de término sin color
        ElementoTexto(
            tipo="parrafo",
            contenido_raw="Alcanzó el rango Supremo de la Orden del Norte.",
            contenido_html='<p>Alcanzó el <span class="fx-rango-poder">rango Supremo</span> de la Orden del Norte.</p>',
        ),
        # 2. Tope de 2 rangos y máximo 1 por rango_id
        ElementoTexto(
            tipo="parrafo",
            contenido_raw="Guardia de Hierro, Guardia de Hierro, Mago del Alba y rango Supremo.",
            contenido_html="<p>Guardia de Hierro, Guardia de Hierro, Mago del Alba y rango Supremo.</p>",
        ),
        # 3. Zonas protegidas intactas
        ElementoTexto(tipo="h2", contenido_raw="rango Supremo", contenido_html="<h2>rango Supremo</h2>"),
        ElementoTexto(
            tipo="parrafo",
            contenido_raw="note",
            contenido_html='<div class="editor-note">rango Supremo</div>',
        ),
        ElementoTexto(
            tipo="dialogo",
            contenido_raw="badge",
            contenido_html='<p class="linea-dialogo"><span class="c-tag c-a">[ 🛡️ rango Supremo ]</span> <span class="fx-dinamico fx-luz">Mago del Alba</span> <span class="fx-rango-poder tier-1">Guardia de Hierro</span></p>',
        ),
    ]
    res = aplicar_rangos_tier_capitulo(elems, db_s)
    assert '<span class="fx-rango-poder tier-5">rango Supremo</span>' in res[0].contenido_html
    assert res[0].contenido_html.count("fx-rango-poder") == 1
    assert '<span class="fx-rango-poder' not in res[0].contenido_html.split("Orden del Norte")[0][-30:]
    assert "tier-" not in res[0].contenido_html.split("Orden del Norte")[1]

    assert res[1].contenido_html.count("fx-rango-poder tier-") == 2
    assert res[2].contenido_html == "<h2>rango Supremo</h2>"
    assert res[3].contenido_html == '<div class="editor-note">rango Supremo</div>'
    assert '<span class="fx-rango-poder tier-1">Guardia de Hierro</span>' in res[4].contenido_html
    assert res[4].contenido_html.count("tier-") == 1  # sin re-envolver c-tag, fx-dinamico ni tier-1

    # MotorEfectos delega el paso de tiers
    repositorio_global.inicializar(ROOT / "global_db")
    motor = MotorEfectos(
        repositorio_global.get_lexico_efectos(),
        repositorio_global.get_verbos_dialogo(),
        repositorio_global.get_banco_vinetas(),
        db_s,
    )
    out_m = motor.procesar_elementos_capitulo([
        ElementoTexto(tipo="parrafo", contenido_raw="Un Mago del Alba.", contenido_html="<p>Un Mago del Alba.</p>")
    ])
    assert '<span class="fx-rango-poder tier-3">Mago del Alba</span>' in out_m[0].contenido_html


def test_04_b2_css_tiers_and_seven_files_without_important() -> None:
    """B2: 02_badges_escalas.css define tier-1..tier-5 + @media print, 0 !important y 7 archivos exactos."""
    css_dir = ROOT / "global_db" / "css"
    assert sorted(p.name for p in css_dir.glob("*.css")) == [
        "01_tokens_base.css", "02_badges_escalas.css", "03_efectos_capas_bc.css",
        "04_efectos_dinamicos.css", "04b_cajas_y_bloques.css",
        "05_contenedores_vinetas.css", "06_navegacion_print.css",
    ]
    txt_02 = (css_dir / "02_badges_escalas.css").read_text(encoding="utf-8")
    assert len(txt_02.splitlines()) <= 250
    for k in range(1, 6):
        assert f".fx-rango-poder.tier-{k}" in txt_02
    assert "@media print" in txt_02
    bloque_tiers = txt_02[txt_02.index(".fx-rango-poder.tier-1"):]
    assert "!important" not in bloque_tiers


def test_05_b3_terminology_anti_pollution_selective_injection_and_crud_api(tmp_path: Path) -> None:
    """B3: anti-polución, inyección selectiva sin color, aprobación de propuestas y API CRUD."""
    assert normalizar_termino({"termino_es": "the", "claves_origen": ["el"]}) is None
    assert normalizar_termino({"termino_es": "dijo", "claves_origen": ["said"]}) is None
    assert normalizar_termino({"termino_es": "casa", "claves_origen": ["casa"]}) is None
    assert normalizar_rango({"nombre_mostrar": "para", "tier": 3}) is None

    ndir, repo, eng = _crear_novela_tmp(tmp_path)
    prev_eng = app_state.engine
    app_state.engine = eng
    try:
        client = TestClient(create_app())
        # CRUD rangos
        r_put = client.put("/api/entidades/obra_w2/rangos/rango_oro", json={"nombre_mostrar": "Rango Oro", "tier": 4, "claves": ["Gold Rank"]})
        assert r_put.status_code == 200 and r_put.json()["rango"]["tier"] == 4
        # CRUD términos
        t_put = client.put("/api/entidades/obra_w2/terminos/gremio_plata", json={"termino_es": "Gremio de Plata", "claves_origen": ["Silver Guild"], "categoria": "faccion"})
        assert t_put.status_code == 200 and t_put.json()["termino"]["termino_es"] == "Gremio de Plata"
        # GET incluye rangos y glosario_terminos
        g = client.get("/api/entidades/obra_w2")
        assert g.status_code == 200
        assert "rango_oro" in g.json()["rangos"]
        assert "gremio_plata" in g.json()["glosario_terminos"]

        # Propuestas tipo rango y termino
        repo.guardar_propuestas_entidades("obra_w2", [
            {"id": "rango_plata", "tipo": "rango", "nombre_mostrar": "Rango Plata", "tier": 2, "claves": ["Silver Rank"]},
            {"id": "sello_astral", "tipo": "termino", "termino_es": "Sello Astral", "claves_origen": ["Astral Seal"], "categoria": "artefacto"},
            {"id": "clara_m", "tipo": "personaje", "nombre_mostrar": "Clara Mora", "alias": ["Clara"], "genero": "F", "emoji": "not_emoji"},
        ])
        assert client.post("/api/entidades/propuestas/obra_w2/rango_plata/aprobar").status_code == 200
        assert client.post("/api/entidades/propuestas/obra_w2/sello_astral/aprobar").status_code == 200
        assert client.post("/api/entidades/propuestas/obra_w2/clara_m/aprobar").status_code == 200
        assert es_emoji_valido(repo.leer_personajes("obra_w2")["clara_m"]["emoji"]) is True

        # Inyección selectiva
        glos, meta = formatear_micro_glosario_estructurado("She inspected the Silver Guild seal.", {}, repo.leer_sitios_y_sistemas("obra_w2"))
        assert "termino_id=gremio_plata" in glos
        assert "sello_astral" not in glos
        assert "gremio_plata" in meta["glosario_terminos"]

        # DELETE
        assert client.delete("/api/entidades/obra_w2/rangos/rango_oro").status_code == 200
        assert client.delete("/api/entidades/obra_w2/rangos/inexistente").status_code == 404
        assert client.delete("/api/entidades/obra_w2/terminos/gremio_plata").status_code == 200
        assert client.delete("/api/entidades/obra_w2/terminos/inexistente").status_code == 404
    finally:
        app_state.engine = prev_eng


def test_06_prompt_schema_2_6_and_legacy_2_5_cache_served_zero_cost(tmp_path: Path) -> None:
    """Schema v2.6 activo; caché legada v2.5 sigue sirviendo a $0 COP con cache_schema_stale=True."""
    assert PROMPT_SCHEMA_VERSION == "2.6"
    _, repo, _ = _crear_novela_tmp(tmp_path)
    h_key = "a" * 64
    repo.guardar_traduccion_cache(
        "obra_w2", h_key, "# Capítulo 1: Prueba\n\nTexto legado válido.",
        tier="gemini", prompt_schema_version="2.5",
    )
    txt = repo.obtener_traduccion_cache("obra_w2", h_key, tier="gemini", requerir_schema_actual=False)
    assert txt is not None and "Texto legado válido" in txt
    assert repo.ultimo_cache_schema_version == "2.5"
    assert repo.ultimo_cache_schema_stale is True
