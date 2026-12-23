"""
tests/test_v211_prerelease_micro_patch.py - Suite hermética ($0 COP) para el micro-parche pre-v2.11.0.
100% universal y Zero-State {}:
1. Deduplicación por clave normalizada y nombre canónico en `rangos` y `glosario_terminos` con telemetría honesta.
2. Truncado limpio por frontera de oración/cláusula/palabra de `descripcion_visual` de sitios.
3. Filtrado de elementos fijos exclusivamente interiores en escenas estrictamente exteriores.
"""

import json
from pathlib import Path
from typing import Any, Dict

from core.ia_terminologia_glosario import procesar_delta_rango_o_termino
from core.ilustraciones_continuidad import construir_prompt_ilustracion_con_continuidad
from core.ilustraciones_escenario_filtro import (
    es_elemento_fijo_solo_interior,
    es_escena_estrictamente_exterior,
    truncar_descripcion_clausula,
)
from main import StudioEngine

ROOT = Path(__file__).resolve().parent.parent


def _crear_novela_tmp(tmp_path: Path, slug: str = "obra_micro") -> tuple[Path, Any]:
    bib = tmp_path / "biblioteca_novelas"
    ndir = bib / slug
    (ndir / "capitulos_crudos").mkdir(parents=True, exist_ok=True)
    (ndir / "capitulos_html").mkdir(parents=True, exist_ok=True)
    (ndir / "metadata.json").write_text(
        json.dumps({"titulo": "Obra Micro", "autor": "Autor", "idioma": "en", "estilo_visual": "oscuro"}),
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
    return ndir, eng.repositorio


def test_01_glossary_key_collision_and_name_dedup_merges_canonically_with_honest_telemetry(tmp_path: Path) -> None:
    ndir, repo = _crear_novela_tmp(tmp_path)
    db_file = ndir / "db_sitios_y_sistemas.json"
    db_s: Dict[str, Any] = {"sitios": {}, "cajas_especiales": {}}

    # Alta inicial canónica
    stats_init = {"auto_registradas": 0, "alias_fusionados": 0, "descartadas": 0}
    procesar_delta_rango_o_termino(
        {"termino_es": "Transformación Feral", "claves_origen": ["Feral transformation", "Feral shift state"], "categoria": "concepto"},
        "termino", "transformacion_feral", db_s, "obra_micro", repo, stats_init, set(), set(),
    )
    assert stats_init == {"auto_registradas": 1, "alias_fusionados": 0, "descartadas": 0}

    # Colisión por clave normalizada bajo otro slug -> fusiona en ID canónico, telemetría honesta
    stats_key = {"auto_registradas": 0, "alias_fusionados": 0, "descartadas": 0}
    procesar_delta_rango_o_termino(
        {"termino_es": "Mutación Feral", "claves_origen": ["feral transformation", "Beastly form"], "categoria": "concepto"},
        "termino", "mutacion_feral", db_s, "obra_micro", repo, stats_key, set(), set(),
    )
    assert stats_key == {"auto_registradas": 0, "alias_fusionados": 1, "descartadas": 0}
    assert list(db_s["glosario_terminos"].keys()) == ["transformacion_feral"]
    assert "Beastly form" in db_s["glosario_terminos"]["transformacion_feral"]["claves_origen"]

    # Colisión por nombre canónico normalizado bajo otro slug
    stats_nom = {"auto_registradas": 0, "alias_fusionados": 0, "descartadas": 0}
    procesar_delta_rango_o_termino(
        {"termino_es": "transformacion feral", "claves_origen": ["Wild shift"], "categoria": "concepto"},
        "termino", "alteracion_salvaje", db_s, "obra_micro", repo, stats_nom, set(), set(),
    )
    assert stats_nom == {"auto_registradas": 0, "alias_fusionados": 1, "descartadas": 0}
    assert list(db_s["glosario_terminos"].keys()) == ["transformacion_feral"]

    # Duplicado exacto sin claves nuevas -> ni crea ni infla alias_fusionados
    stats_dup = {"auto_registradas": 0, "alias_fusionados": 0, "descartadas": 0}
    procesar_delta_rango_o_termino(
        {"termino_es": "Transformación Feral", "claves_origen": ["Feral transformation"], "categoria": "concepto"},
        "termino", "otro_slug_dup", db_s, "obra_micro", repo, stats_dup, set(), set(),
    )
    assert stats_dup == {"auto_registradas": 0, "alias_fusionados": 0, "descartadas": 0}

    # Memoria desactualizada respecto a disco -> detecta y fusiona en ID canónico en disco
    db_stale: Dict[str, Any] = {"sitios": {}, "cajas_especiales": {}}
    stats_stale = {"auto_registradas": 0, "alias_fusionados": 0, "descartadas": 0}
    procesar_delta_rango_o_termino(
        {"termino_es": "Cambio Bestial", "claves_origen": ["Beastly form", "Primal shift"], "categoria": "concepto"},
        "termino", "cambio_bestial", db_stale, "obra_micro", repo, stats_stale, set(), set(),
    )
    assert stats_stale == {"auto_registradas": 0, "alias_fusionados": 1, "descartadas": 0}
    disco = json.loads(db_file.read_text(encoding="utf-8"))
    assert list(disco["glosario_terminos"].keys()) == ["transformacion_feral"]
    assert "Primal shift" in disco["glosario_terminos"]["transformacion_feral"]["claves_origen"]

    # Rangos: colisión por clave bajo otro slug fusiona claves y eleva tier sin duplicar
    stats_r1 = {"auto_registradas": 0, "alias_fusionados": 0, "descartadas": 0}
    procesar_delta_rango_o_termino(
        {"nombre_mostrar": "Círculo de Bronce", "tier": 2, "claves": ["Bronze Circle"]},
        "rango", "circulo_bronce", db_s, "obra_micro", repo, stats_r1, set(), set(),
    )
    stats_r2 = {"auto_registradas": 0, "alias_fusionados": 0, "descartadas": 0}
    procesar_delta_rango_o_termino(
        {"nombre_mostrar": "Orden del Bronce", "tier": 4, "claves": ["bronze circle", "Higher Bronze"]},
        "rango", "orden_bronce", db_s, "obra_micro", repo, stats_r2, set(), set(),
    )
    assert stats_r1["auto_registradas"] == 1
    assert stats_r2 == {"auto_registradas": 0, "alias_fusionados": 1, "descartadas": 0}
    disco = json.loads(db_file.read_text(encoding="utf-8"))
    assert list(disco["rangos"].keys()) == ["circulo_bronce"]
    assert disco["rangos"]["circulo_bronce"]["tier"] == 4
    assert "Higher Bronze" in disco["rangos"]["circulo_bronce"]["claves"]

    # CRUD manual (proteger_existente=False) sigue siendo determinista por slug exacto y limpia a Zero-State {}
    assert repo.actualizar_o_crear_termino("obra_micro", "slug_manual", {"termino_es": "Sello Manual", "claves_origen": ["Manual Seal"], "categoria": "artefacto"}, proteger_existente=False)
    assert "slug_manual" in repo.leer_sitios_y_sistemas("obra_micro")["glosario_terminos"]
    assert repo.eliminar_termino("obra_micro", "slug_manual") is True
    assert repo.eliminar_termino("obra_micro", "transformacion_feral") is True
    assert repo.eliminar_rango("obra_micro", "circulo_bronce") is True
    assert json.loads(db_file.read_text(encoding="utf-8")) == {"sitios": {}, "cajas_especiales": {}}


def test_02_site_description_clean_clause_boundary_truncation() -> None:
    desc_clausula = (
        "Sala estrecha iluminada por faroles de latón antiguo, muros revestidos de piedra oscura con arcos altos, "
        "y estanterías atestadas que obstruyen media pared principal frente al arco de acceso secundario"
    )
    out_cl = truncar_descripcion_clausula(desc_clausula, 160)
    assert len(out_cl) <= 160
    assert "obstruyen media" not in out_cl
    assert out_cl.endswith("arcos altos")

    desc_sin_pausa = (
        "Corredor monumental de mármol veteado flanqueado por columnas estriadas de granito gris que conducen "
        "directamente hacia las amplias estanterías atestadas que obstruyen media galería superior norte"
    )
    out_np = truncar_descripcion_clausula(desc_sin_pausa, 160)
    assert len(out_np) <= 160
    assert out_np.endswith("…")
    assert not out_np.rstrip("…").endswith("media")
    assert "obstruyen media" not in out_np


def test_03_exterior_scene_filters_interior_fixtures_and_keeps_exterior_and_interior_views() -> None:
    assert es_escena_estrictamente_exterior("plano exterior nocturno frente a la fachada sobre la acera") is True
    assert es_escena_estrictamente_exterior("plano interior dentro de la torre del reloj") is False
    assert es_escena_estrictamente_exterior("desde el interior de la torre mirando hacia la acera") is False
    assert es_elemento_fijo_solo_interior("estatuilla de piedra sobre el mostrador") is True
    assert es_elemento_fijo_solo_interior("letrero de hierro forjado en la fachada") is False

    db_s = {
        "sitios": {
            "torre_reloj": {
                "nombres_clave": ["Torre del Reloj"],
                "subtitulo_escena": "Torre del Reloj",
                "descripcion_visual": "Edificio de piedra gris con ventanales estrechos y techo inclinado",
                "cambios_visuales": [
                    {"detalle": "estatuilla de piedra sobre el mostrador", "desde_capitulo": 1},
                    {"detalle": "lámpara antigua en la estantería", "desde_capitulo": 1},
                    {"detalle": "letrero de hierro forjado en la fachada", "desde_capitulo": 1},
                ],
            },
        },
    }

    p_ext, _ = construir_prompt_ilustracion_con_continuidad(
        "Plano exterior nocturno frente a la fachada sobre la acera de la Torre del Reloj.", "", {}, db_s, "capitulo_5",
    )
    assert "letrero de hierro forjado en la fachada" in p_ext
    assert "mostrador" not in p_ext
    assert "estantería" not in p_ext
    assert "mesa" not in p_ext

    p_int, _ = construir_prompt_ilustracion_con_continuidad(
        "Plano interior dentro de la Torre del Reloj.", "", {}, db_s, "capitulo_5",
    )
    assert "mostrador" in p_int and "estantería" in p_int and "fachada" in p_int

    p_umbral, _ = construir_prompt_ilustracion_con_continuidad(
        "Desde el interior de la Torre del Reloj mirando hacia la acera.", "", {}, db_s, "capitulo_5",
    )
    assert "mostrador" in p_umbral

    # Sitio sin descripcion_visual cuyos elementos son solo interiores -> omitido limpiamente en exterior
    db_solo_int = {
        "sitios": {
            "taller_norte": {
                "nombres_clave": ["Taller Norte"],
                "subtitulo_escena": "Taller Norte",
                "cambios_visuales": [{"detalle": "vasija rota sobre la mesa", "desde_capitulo": 1}],
            },
        },
    }
    p_vacio, meta_vacio = construir_prompt_ilustracion_con_continuidad(
        "Plano exterior nocturno frente a la fachada del Taller Norte.", "", {}, db_solo_int, "capitulo_5",
    )
    assert meta_vacio["sitios"] == []
    assert "Continuidad del escenario:" not in p_vacio
