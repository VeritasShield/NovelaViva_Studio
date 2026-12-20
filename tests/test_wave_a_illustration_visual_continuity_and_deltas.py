"""
tests/test_wave_a_illustration_visual_continuity_and_deltas.py - Suite hermética ($0 COP) para Wave A.
Cubre los 10 escenarios de continuidad visual, anclaje espacial, filtro temporal, anti-efímeros,
idempotencia, persistencia de sitios/personajes, PUT no destructivo, refresco en vivo y Regla 14 SSOT.
"""

import json
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from core.ia_entidades_unificadas import aplicar_deltas_entidades_lote
from core.ia_entidades_visual import es_detalle_visual_efimero, resumir_visual_para_glosario
from core.ia_gemini_config import MAX_ILUSTRACIONES_DEFECTO, MAX_VINETAS_DEFECTO, PROMPT_SCHEMA_VERSION
from core.ia_gemini_prompt import (
    construir_system_instruction_traduccion,
    formatear_micro_glosario_estructurado,
)
from core.ia_gemini_reglas import REGLA_ENTIDAD_TEXTO, formatear_regla_ilustraciones
from core.ilustraciones_continuidad import (
    construir_prompt_ilustracion_con_continuidad,
    enriquecer_slots_con_continuidad,
)
from core.ilustraciones_editorial import (
    construir_prompt_nano_banana,
    guardar_manifest_ilustraciones,
)
from core.repositorio_global import repositorio_global
from core.repositorio_novela import RepositorioNovela
from core.studio_engine import StudioEngine
from core.web_bridge import preparar_prompt_web_bridge
from ui.server import app, app_state


def _crear_engine(tmp_path: Path, titulo: str = "Novela Wave A") -> tuple[StudioEngine, str, Path]:
    base_dir = Path(__file__).resolve().parent.parent
    global_tmp = tmp_path / "global_db"
    shutil.copytree(base_dir / "global_db", global_tmp)
    repositorio_global.inicializar(global_tmp)

    bib_dir = tmp_path / "biblioteca_novelas"
    cfg_path = tmp_path / "config.json"
    cfg = {
        "paths": {"global_db": str(global_tmp), "biblioteca_novelas": str(bib_dir)},
        "ia": {"provider": "offline", "fallback_to_offline": False, "modo_descubrimiento_entidades": "offline"},
        "compilador": {
            "permitir_vinetas_decorativas_genericas": False,
            "max_vinetas_por_capitulo": 0,
            "max_notas_editor_por_capitulo": 2,
            "max_ilustraciones_por_capitulo": 2,
        },
        "prompts": {},
        "auditoria": {"habilitado": False},
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    eng = StudioEngine(base_dir=base_dir, biblioteca_path=bib_dir, config_path=cfg_path, ejecutar_migraciones=False)
    slug = eng.crear_novela(titulo, "Fantasía")
    return eng, slug, bib_dir / slug


def _personaje(nombre: str, genero: str = "F", aliases: list[str] | None = None, **extra) -> dict:
    return {
        "nombre_mostrar": nombre,
        "alias": aliases or [nombre],
        "genero": genero,
        "es_protagonista_1ra_persona": False,
        "emoji": "🩸",
        "css_alias": "p",
        "color_texto": "#f87171",
        "color_fondo": "rgba(153, 27, 27, 0.45)",
        "color_borde": "rgba(239, 68, 68, 0.4)",
        "fuente_especial": "Cinzel",
        "personalidad": "Personaje detectado en contexto narrativo",
        **extra,
    }


def test_01_gender_injection_and_zero_personalidad_lore_leak() -> None:
    """QA Hardener 1: Ji Zhixiu (F) inyecta 'mujer' y NUNCA filtra lore/placeholder de `personalidad`."""
    db_p = {
        "ji_zhixiu": _personaje(
            "Ji Zhixiu",
            genero="F",
            aliases=["Ji Zhixiu", "Zhixiu"],
            personalidad="Exsubordinado de Heris que oculta un pasado oscuro y trauma militar",
            apariencia_visual="",
        ),
        "lin_jie": _personaje("Lin Jie", genero="M", personalidad="Dueño sereno de la librería nocturna"),
    }
    escena = "Bajo la lluvia nocturna, Ji Zhixiu observa la entrada mientras Lin Jie ordena estantes al fondo."
    prompt, meta = construir_prompt_ilustracion_con_continuidad(escena, "Encuentro nocturno", db_p, {}, "capitulo_14")
    assert "Continuidad de personajes: Ji Zhixiu (mujer); Lin Jie (hombre)." in prompt
    assert "Heris" not in prompt
    assert "trauma" not in prompt
    assert "Dueño sereno" not in prompt
    assert "Personaje detectado" not in prompt
    assert len(meta["personajes"]) == 2


def test_02_site_spatial_anchoring_prefilter_and_generic_word_exclusion() -> None:
    """QA Hardener 2: Pre-filtra sitios con contenido visual y excluye sustantivos genéricos sueltos."""
    db_s = {
        "sitios": {
            "calle_sin_desc": {"nombres_clave": ["calle", "calle empedrada"], "subtitulo_escena": "Calle"},
            "puerta_sin_desc": {"nombres_clave": ["puerta"], "subtitulo_escena": "Puerta"},
            "libreria_nocturna": {
                "nombres_clave": ["la librería", "librería de Lin Jie"],
                "subtitulo_escena": "Librería",
                "descripcion_visual": "interior acogedor con estanterías de madera oscura y luz cálida tras el montante",
                "cambios_visuales": [{"detalle": "estatuilla pequeña de gárgola de piedra sobre el mostrador interior", "desde_capitulo": 3}],
            },
            "patio_lunar": {
                "nombres_clave": ["Patio Lunar"],
                "subtitulo_escena": "Patio Lunar",
                "descripcion_visual": "patio exterior empedrado con faroles de hierro",
            },
        }
    }
    escena = "Desde la calle mira hacia la librería y luego hacia el Patio Lunar junto a la puerta."
    prompt, meta = construir_prompt_ilustracion_con_continuidad(escena, "", {}, db_s, "capitulo_14")
    assert "Continuidad del escenario:" in prompt
    assert "mostrador interior" in prompt
    assert "Patio Lunar" in prompt
    assert "calle_sin_desc" not in prompt.lower()
    assert len(meta["sitios"]) == 2

    # Palabra genérica sola ("calle", "puerta", "casa") NO dispara sitio aunque tenga descripción
    db_gen = {
        "sitios": {
            "calle": {"nombres_clave": ["calle"], "subtitulo_escena": "Calle", "descripcion_visual": "adoquines húmedos"},
        }
    }
    prompt_gen, meta_gen = construir_prompt_ilustracion_con_continuidad("Camina por la calle sola.", "", {}, db_gen, "capitulo_14")
    assert meta_gen["sitios"] == []
    assert "Continuidad del escenario:" not in prompt_gen


def test_03_double_enrichment_idempotency_and_zero_match_fallback() -> None:
    """QA Hardener 2: Doble enriquecimiento es idempotente; sin coincidencias conserva el prompt base exacto."""
    db_p = {"ji_zhixiu": _personaje("Ji Zhixiu", genero="F", apariencia_visual="cabello negro corto y abrigo oscuro")}
    slots = [{"id": "ilus_01", "escena": "Ji Zhixiu camina sola.", "pie": "Paso firme"}]
    p1 = enriquecer_slots_con_continuidad(slots, "capitulo_14", db_p, {})
    p2 = enriquecer_slots_con_continuidad(p1, "capitulo_14", db_p, {})
    assert p1[0]["prompt_nano_banana"] == p2[0]["prompt_nano_banana"]
    assert p2[0]["prompt_nano_banana"].count("Continuidad de personajes:") == 1

    slots_vacios = [{"id": "ilus_01", "escena": "Paisaje desierto bajo nubes rojas.", "pie": "Horizonte"}]
    out_v = enriquecer_slots_con_continuidad(slots_vacios, "capitulo_14", db_p, {})
    assert out_v[0]["prompt_nano_banana"] == construir_prompt_nano_banana("Paisaje desierto bajo nubes rojas.", "Horizonte")


def test_04_temporal_filtering_across_chapter_slug_types() -> None:
    """QA Hardener 3: Filtro `desde_capitulo` en prólogo (0), capitulo_14_parte_2 (14), extra_especial (0) y epílogo (inf)."""
    db_p = {
        "ji_zhixiu": _personaje(
            "Ji Zhixiu",
            genero="F",
            apariencia_visual="ojos gris acero",
            rasgos_evolutivos=[
                {"rasgo": "brazalete de plata desde el inicio", "desde_capitulo": 0},
                {"rasgo": "cicatriz de quemadura en la mejilla izquierda", "desde_capitulo": 18},
            ],
        )
    }
    db_s = {
        "sitios": {
            "libreria": {
                "nombres_clave": ["librería"],
                "subtitulo_escena": "Librería",
                "cambios_visuales": [{"detalle": "estatuilla de gárgola sobre el mostrador interior", "desde_capitulo": 20}],
            }
        }
    }
    escena = "Ji Zhixiu entra en la librería."
    for cap_prev in ("prologo", "extra_especial", "capitulo_14", "capitulo_14_parte_2"):
        p, _ = construir_prompt_ilustracion_con_continuidad(escena, "", db_p, db_s, cap_prev)
        assert "brazalete de plata" in p
        assert "cicatriz de quemadura" not in p
        assert "estatuilla de gárgola" not in p

    for cap_post in ("capitulo_18",):
        p, _ = construir_prompt_ilustracion_con_continuidad(escena, "", db_p, db_s, cap_post)
        assert "cicatriz de quemadura" in p
        assert "estatuilla de gárgola" not in p

    for cap_final in ("capitulo_22", "epilogo"):
        p, _ = construir_prompt_ilustracion_con_continuidad(escena, "", db_p, db_s, cap_final)
        assert "cicatriz de quemadura" in p
        assert "estatuilla de gárgola" in p


def test_05_anti_ephemeral_permanence_filter() -> None:
    """Rechaza detalles transitorios de un solo capítulo y acepta rasgos/objetos permanentes."""
    for efimero in ("sangrado nasal", "empapada bajo la lluvia", "ropa sucia de barro", "moretón leve en el brazo"):
        assert es_detalle_visual_efimero(efimero) is True
    for perm in ("cicatriz de quemadura en la mejilla izquierda", "estatuilla de gárgola sobre el mostrador interior"):
        assert es_detalle_visual_efimero(perm) is False

    db_p = {"ji_zhixiu": _personaje("Ji Zhixiu", genero="F")}
    txt = (
        '⟦PROPUESTA_ENTIDAD: {"id":"ji_zhixiu","accion":"rasgo_visual","rasgo":"empapada bajo la lluvia"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"ji_zhixiu","accion":"rasgo_visual","rasgo":"sangrado nasal"}⟧'
    )
    aplicar_deltas_entidades_lote(txt, db_p, {"sitios": {}, "cajas_especiales": {}}, nombre_capitulo="capitulo_14")
    assert not db_p["ji_zhixiu"].get("rasgos_evolutivos")


def test_06_recompile_idempotency_backfill_and_nonexistent_id_rejection(tmp_path: Path) -> None:
    """QA Hardener 3: Idempotente al recompilar, no sobrescribe edición manual y rechaza IDs inexistentes."""
    bib = tmp_path / "bib"
    repo = RepositorioNovela(bib)
    slug = "novela_idem"
    repo.guardar_personajes(slug, {
        "ji_zhixiu": _personaje("Ji Zhixiu", genero="F", apariencia_visual="apariencia editada manualmente"),
    })
    db_p = repo.leer_personajes(slug)
    db_s = {"sitios": {}, "cajas_especiales": {}}

    txt = (
        '⟦PROPUESTA_ENTIDAD: {"id":"ji_zhixiu","accion":"rasgo_visual","apariencia_visual":"otro texto","rasgo":"cicatriz en el hombro derecho"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"fantasma_inexistente","accion":"rasgo_visual","rasgo":"cicatriz falsa"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"sitio_inexistente","tipo":"sitio","accion":"cambio_visual","detalle":"muro roto"}⟧'
    )
    _, st1 = aplicar_deltas_entidades_lote(
        txt, db_p, db_s, slug=slug, repositorio=repo, biblioteca_path=bib, nombre_capitulo="capitulo_14",
    )
    assert st1["cambios_visuales"] == 1
    assert st1["descartadas"] == 2
    _, st2 = aplicar_deltas_entidades_lote(
        txt, db_p, db_s, slug=slug, repositorio=repo, biblioteca_path=bib, nombre_capitulo="capitulo_14",
    )
    assert st2["cambios_visuales"] == 0
    persisted = repo.leer_personajes(slug)
    assert set(persisted.keys()) == {"ji_zhixiu"}
    assert persisted["ji_zhixiu"]["apariencia_visual"] == "apariencia editada manualmente"
    assert persisted["ji_zhixiu"]["rasgos_evolutivos"] == [
        {"rasgo": "cicatriz en el hombro derecho", "desde_capitulo": 14}
    ]


def test_07_real_site_persistence_and_delta_merge(tmp_path: Path) -> None:
    """Creación de sitio con `descripcion_visual` y delta `cambio_visual` protegiendo edición manual."""
    bib = tmp_path / "bib_sitios"
    repo = RepositorioNovela(bib)
    slug = "novela_sitios"
    db_p: dict = {}
    db_s = {"sitios": {}, "cajas_especiales": {}}

    txt_1 = (
        '⟦PROPUESTA_ENTIDAD: {"id":"libreria_azabache","tipo":"sitio","nombre_mostrar":"Librería Azabache",'
        '"claves":["Librería Azabache","la librería"],"descripcion_visual":"interior de madera oscura con mostrador central"}⟧'
    )
    aplicar_deltas_entidades_lote(txt_1, db_p, db_s, slug=slug, repositorio=repo, biblioteca_path=bib, nombre_capitulo="capitulo_1")
    txt_2 = (
        '⟦PROPUESTA_ENTIDAD: {"id":"libreria_azabache","tipo":"sitio","accion":"cambio_visual",'
        '"detalle":"estatuilla pequeña de gárgola de piedra sobre el mostrador interior"}⟧'
    )
    aplicar_deltas_entidades_lote(txt_2, db_p, db_s, slug=slug, repositorio=repo, biblioteca_path=bib, nombre_capitulo="capitulo_4")
    sitio = repo.leer_sitios_y_sistemas(slug)["sitios"]["libreria_azabache"]
    assert sitio["descripcion_visual"] == "interior de madera oscura con mostrador central"
    assert sitio["cambios_visuales"] == [{"detalle": "estatuilla pequeña de gárgola de piedra sobre el mostrador interior", "desde_capitulo": 4}]
    assert "libreria_azabache" not in sitio["nombres_clave"]


def test_08_legacy_compatibility_and_non_destructive_put(tmp_path: Path, monkeypatch) -> None:
    """PUT sin campos visuales (`None`) preserva en disco la apariencia/cambios ya guardados."""
    eng, slug, _ = _crear_engine(tmp_path, "Legacy Non Destructive")
    eng.repositorio.guardar_personajes(slug, {
        "ji_zhixiu": _personaje(
            "Ji Zhixiu",
            genero="F",
            apariencia_visual="cabello negro y ojos gris acero",
            rasgos_evolutivos=[{"rasgo": "cicatriz en la mejilla", "desde_capitulo": 18}],
        )
    })
    eng.repositorio.actualizar_o_crear_sitio(slug, "libreria", {
        "nombres_clave": ["Librería"],
        "subtitulo_escena": "Librería",
        "descripcion_visual": "interior con mostrador de roble",
        "cambios_visuales": [{"detalle": "gárgola de piedra sobre el mostrador", "desde_capitulo": 4}],
        "color_atmosfera": "#1e1b4b",
        "clase_extra": "",
    })

    monkeypatch.setattr(app_state, "_engine", eng)
    client = TestClient(app)

    r_p = client.put(f"/api/entidades/{slug}/personajes/ji_zhixiu", json={"nombre_mostrar": "Ji Zhixiu", "genero": "F", "alias": ["Zhixiu"]})
    assert r_p.status_code == 200
    p_disk = eng.repositorio.leer_personajes(slug)["ji_zhixiu"]
    assert p_disk["apariencia_visual"] == "cabello negro y ojos gris acero"
    assert p_disk["rasgos_evolutivos"] == [{"rasgo": "cicatriz en la mejilla", "desde_capitulo": 18}]

    r_s = client.put(f"/api/entidades/{slug}/sitios/libreria", json={"nombres_clave": ["Librería"], "subtitulo_escena": "Librería"})
    assert r_s.status_code == 200
    s_disk = eng.repositorio.leer_sitios_y_sistemas(slug)["sitios"]["libreria"]
    assert s_disk["descripcion_visual"] == "interior con mostrador de roble"
    assert s_disk["cambios_visuales"] == [{"detalle": "gárgola de piedra sobre el mostrador", "desde_capitulo": 4}]


def test_09_live_api_refresh_without_recompilation(tmp_path: Path, monkeypatch) -> None:
    """Editar ficha actualiza al instante GET ilustraciones y el prompt enviado a POST generar ($0 COP)."""
    eng, slug, novel_dir = _crear_engine(tmp_path, "Live Refresh API")
    eng.repositorio.guardar_personajes(slug, {"ji_zhixiu": _personaje("Ji Zhixiu", genero="O")})
    guardar_manifest_ilustraciones(novel_dir, "capitulo_14", [
        {"id": "ilus_01", "escena": "Ji Zhixiu bajo la lluvia nocturna.", "pie": "Tensión"},
    ])
    eng.config["ia"]["gemini"] = {"api_key": "dummy-test-key"}

    capturado = {}

    async def _fake_generar(n_dir, cap, slot_id, prompt, **_kwargs):
        capturado["prompt"] = prompt
        return {"ruta_relativa": f"ilustraciones/{cap}/{slot_id}.webp", "ancho": 768, "alto": 1024, "tamano_bytes": 1234}

    monkeypatch.setattr(app_state, "_engine", eng)
    monkeypatch.setattr("ui.api.ilustraciones.generar_y_guardar_ilustracion_api", _fake_generar)
    client = TestClient(app)

    r_update = client.put(
        f"/api/entidades/{slug}/personajes/ji_zhixiu",
        json={
            "nombre_mostrar": "Ji Zhixiu",
            "genero": "F",
            "alias": ["Ji Zhixiu"],
            "apariencia_visual": "cabello negro recogido y abrigo largo oscuro",
        },
    )
    assert r_update.status_code == 200

    r_get = client.get(f"/api/capitulos/{slug}/ilustraciones/capitulo_14")
    assert r_get.status_code == 200
    prompt_get = r_get.json()["slots"][0]["prompt_nano_banana"]
    assert "Ji Zhixiu (mujer; cabello negro recogido y abrigo largo oscuro)" in prompt_get

    r_gen = client.post(f"/api/capitulos/{slug}/ilustraciones/capitulo_14/ilus_01/generar", json={})
    assert r_gen.status_code == 200
    assert capturado["prompt"] == prompt_get


def test_10_rule_14_ssot_micro_glossary_and_schema_v25(tmp_path: Path) -> None:
    """Paridad Regla 14 Gemini/Web Bridge, 0 tokens extra en legado y PROMPT_SCHEMA_VERSION == '2.5'."""
    assert PROMPT_SCHEMA_VERSION == "2.5"
    assert MAX_ILUSTRACIONES_DEFECTO == 2
    assert MAX_VINETAS_DEFECTO == 0
    assert "anclaje espacial explícito (interior vs. exterior)" in formatear_regla_ilustraciones(2)
    assert "rasgo_visual" in REGLA_ENTIDAD_TEXTO and "cambio_visual" in REGLA_ENTIDAD_TEXTO

    sys_instr = construir_system_instruction_traduccion({}, max_ilustraciones=2)
    assert formatear_regla_ilustraciones(2) in sys_instr

    # Legado sin campos visuales -> 0 tokens extra (`| visual=` ausente)
    db_p_leg = {"ji_zhixiu": _personaje("Ji Zhixiu", genero="F")}
    glos_leg, _ = formatear_micro_glosario_estructurado("Ji Zhixiu habló.", db_p_leg, {}, nombre_capitulo="capitulo_14")
    assert "| visual=" not in glos_leg

    # Con campos visuales + filtro por capítulo
    db_p_vis = {
        "ji_zhixiu": _personaje(
            "Ji Zhixiu",
            genero="F",
            apariencia_visual="ojos gris acero",
            rasgos_evolutivos=[{"rasgo": "cicatriz futura", "desde_capitulo": 18}],
        )
    }
    assert "cicatriz futura" not in resumir_visual_para_glosario(db_p_vis["ji_zhixiu"], "personaje", "capitulo_14")
    glos_14, _ = formatear_micro_glosario_estructurado("Ji Zhixiu habló.", db_p_vis, {}, nombre_capitulo="capitulo_14")
    assert "| visual=ojos gris acero" in glos_14
    assert "cicatriz futura" not in glos_14

    eng, slug, novel_dir = _crear_engine(tmp_path, "Web Bridge Rule 14")
    eng.repositorio.guardar_personajes(slug, db_p_vis)
    (novel_dir / "capitulos_crudos" / "capitulo_14.txt").write_text("Ji Zhixiu entered quietly.", encoding="utf-8")
    paquete = preparar_prompt_web_bridge(eng, slug, "capitulo_14")
    assert formatear_regla_ilustraciones(2) in paquete["prompt_completo"]
    assert "| visual=ojos gris acero" in paquete["prompt_completo"]
    assert eng.gestor_ia.calcular_hash_traduccion("texto fijo", db_p_leg, {}) == eng.gestor_ia.calcular_hash_traduccion("texto fijo", db_p_vis, {})
