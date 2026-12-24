"""
tests/test_v212_propuesta_fx_containment_wave1.py - Suite hermética ($0 COP) para Wave 1:
Aislamiento por novela, filtros de casi-duplicados semánticos y nombres propios, modo etiqueta por defecto,
whitelist 100% independiente del tope de prompt, tombstones, CSS acotado al capítulo y base universal limpia.
"""

import json
from pathlib import Path
from typing import Any, Dict

from core.fx_calidad_filtro import buscar_casi_duplicado_fx, sanitizar_propuesta_fx_entidades
from core.fx_deduplicador import (
    MAX_ESTILOS_CUSTOM_PROMPT,
    MAX_REGLAS_AUTO_PROMPT,
    es_propuesta_fx_duplicada_o_rechazada,
    formatear_catalogo_fx_compacto,
)
from core.fx_repositorio_novela import (
    ARCHIVO_FX_NOVELA,
    ARCHIVO_FX_PROPUESTAS_NOVELA,
    ARCHIVO_FX_RECHAZADOS_NOVELA,
    guardar_propuestas_fx_novela,
    guardar_regla_fx_novela,
    leer_fx_novela,
    leer_propuestas_fx_novela,
    leer_rechazados_fx_novela,
    obtener_catalogo_fx_prompt_novela,
    registrar_rechazado_fx_novela,
    resolver_lexico_efectos_novela,
)
from core.generador_html import GeneradorHTML
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_reglas import REGLA_BLOQUE_3_DIRECCION
from core.ia_terminos_y_cache import GestorTerminosYCache
from core.motor_efectos import MotorEfectos
from core.motor_efectos_reglas import evaluar_capa_c_detallado
from core.novela_ciclo_vida import reiniciar_novela_zero_state
from core.novela_ciclo_vida_fs import contar_artefactos_novela
from core.parser_fx_tokens import clasificar_capas_fx
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.studio_engine import StudioEngine

BASE_DIR = Path(__file__).resolve().parent.parent
REAL_GLOBAL_DB = BASE_DIR / "global_db"


def _preparar_entorno(tmp_path: Path) -> tuple[Path, Path]:
    gdb = tmp_path / "global_db"
    bib = tmp_path / "biblioteca_novelas"
    gdb.mkdir(parents=True, exist_ok=True)
    bib.mkdir(parents=True, exist_ok=True)
    (gdb / "lexico_efectos.json").write_bytes((REAL_GLOBAL_DB / "lexico_efectos.json").read_bytes())
    (gdb / "verbos_dialogo.json").write_bytes((REAL_GLOBAL_DB / "verbos_dialogo.json").read_bytes())
    (gdb / "banco_vinetas_svg.json").write_bytes((REAL_GLOBAL_DB / "banco_vinetas_svg.json").read_bytes())
    (gdb / "falsos_amigos_lexicos.json").write_text("{}", encoding="utf-8")
    return gdb, bib


def test_01_aislamiento_por_novela_y_reinicio_zero_state(tmp_path: Path) -> None:
    gdb, bib = _preparar_entorno(tmp_path)
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"ia": {"provider": "offline"}}), encoding="utf-8")
    engine = StudioEngine(base_dir=BASE_DIR, biblioteca_path=bib, config_path=cfg, ejecutar_migraciones=False)
    slug_a = engine.crear_novela(titulo="Novela Alfa", genero="Fantasia", autor="Test")
    slug_b = engine.crear_novela(titulo="Novela Beta", genero="Ciencia Ficcion", autor="Test")
    dir_a = bib / slug_a
    dir_b = bib / slug_b

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        guardar_regla_fx_novela(dir_a, {
            "id_efecto": "marea_celeste",
            "clases_aplicar": ["fx-marea-celeste"],
            "contexto_previo_requerido": ["marea"],
            "frases_o_palabras_dialogo": ["oleaje"],
            "modo_aplicacion": "automatico",
        })
        verbos = json.loads((gdb / "verbos_dialogo.json").read_text(encoding="utf-8"))
        parser_a = ParserTexto({}, {"sitios": {}, "cajas_especiales": {}}, verbos, slug=slug_a, biblioteca_path=bib)
        parser_a.parsear_capitulo(
            'Un destello ⟦FX:eco-runico|antiguo⟧.\n\n'
            '⟦PROPUESTA_FX: {"id_efecto":"eco_runico","clases_aplicar":["fx-eco-runico"],'
            '"contexto_previo_requerido":["runa"],"frases_o_palabras_dialogo":["eco antiguo"]}⟧'
        )
        assert [p["id_efecto"] for p in leer_propuestas_fx_novela(dir_a)] == ["eco_runico"]
        assert leer_propuestas_fx_novela(dir_a)[0]["modo_aplicacion"] == "etiqueta"
        assert leer_propuestas_fx_novela(dir_b) == []
        assert not (gdb / "lexico_efectos_propuestas.json").exists()

        lex_g = repositorio_global.get_lexico_efectos()
        cat_a = obtener_catalogo_fx_prompt_novela(lex_g, bib, slug_a)
        cat_b = obtener_catalogo_fx_prompt_novela(lex_g, bib, slug_b)
        assert "marea-celeste" in cat_a and "marea_celeste" in cat_a
        assert "marea-celeste" not in cat_b and "marea_celeste" not in cat_b

        assert clasificar_capas_fx("marea-celeste", novel_dir=dir_a) == ([], ["fx-marea-celeste"])
        assert clasificar_capas_fx("marea-celeste", novel_dir=dir_b) == ([], [])

        # Zero-State reset limpia archivos FX de la novela A sin tocar novela B
        guardar_propuestas_fx_novela(dir_a, [{"id_efecto": "eco_runico", "clases_aplicar": ["fx-eco-runico"]}])
        registrar_rechazado_fx_novela(dir_a, "ruido_descartado")
        conteos = contar_artefactos_novela(dir_a, {}, {"sitios": {}, "cajas_especiales": {}})
        assert conteos["fx_novela"] == 1
        assert conteos["propuestas_fx_novela"] == 1
        assert conteos["rechazados_fx_novela"] == 1

        res_reset = reiniciar_novela_zero_state(engine, slug_a, "editorial", slug_a)
        assert res_reset["eliminados"]["fx_novela_reiniciados"] == 1
        assert res_reset["eliminados"]["propuestas_fx_limpiadas"] == 1
        assert res_reset["eliminados"]["rechazados_fx_eliminados"] == 1
        assert leer_fx_novela(dir_a) == []
        assert leer_propuestas_fx_novela(dir_a) == []
        assert leer_rechazados_fx_novela(dir_a) == []
        assert not (dir_a / ARCHIVO_FX_RECHAZADOS_NOVELA).exists()
        assert (dir_a / ARCHIVO_FX_NOVELA).is_file()
        assert (dir_a / ARCHIVO_FX_PROPUESTAS_NOVELA).is_file()
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_02_sidecar_blind_spot_casi_duplicados_y_no_colision_contrastiva(tmp_path: Path) -> None:
    gdb, bib = _preparar_entorno(tmp_path)
    slug = "novela_dedup"
    ndir = bib / slug
    ndir.mkdir(parents=True, exist_ok=True)

    # Sello lunar vs sello solar NO deben colisionar
    existentes_sel = [{"id_efecto": "sello_lunar", "clases_aplicar": ["fx-sello-lunar"], "contexto_previo_requerido": ["luna"], "frases_o_palabras_dialogo": ["sello lunar"]}]
    prop_solar = {"id_efecto": "sello_solar", "clases_aplicar": ["fx-sello-solar"], "contexto_previo_requerido": ["sol"], "frases_o_palabras_dialogo": ["sello solar"]}
    assert buscar_casi_duplicado_fx(prop_solar, existentes_sel) is None

    # presion-leonina vs presencia-leonina SI debe detectarse y redirigir
    dup_info = buscar_casi_duplicado_fx(
        {"id_efecto": "presencia-leonina", "clases_aplicar": ["fx-presencia-leonina"], "contexto_previo_requerido": ["aura"], "frases_o_palabras_dialogo": ["rugido bajo"]},
        [{"id_efecto": "presion-leonina", "clases_aplicar": ["fx-presion-leonina"], "contexto_previo_requerido": ["mirada"], "frases_o_palabras_dialogo": ["fiera"]}],
    )
    assert dup_info is not None
    assert dup_info[0] == "casi_duplicado_slug"
    assert dup_info[2] == "fx-presion-leonina"

    # Sidecar blind-spot fix: regla aprobada en fx_novela.json detecta casi-duplicado y redirige tag inline
    guardar_regla_fx_novela(ndir, {
        "id_efecto": "presion-leonina",
        "clases_aplicar": ["fx-presion-leonina"],
        "contexto_previo_requerido": ["mirada"],
        "frases_o_palabras_dialogo": ["fiera"],
    })
    # También verificar detección contra sidecar global explícitamente marcado alcance="global"
    (gdb / "lexico_efectos_usuario.json").write_text(json.dumps({
        "reglas_combinadas": [
            {
                "id_efecto": "aura_global_test",
                "alcance": "global",
                "clases_aplicar": ["fx-aura-global-test"],
                "contexto_previo_requerido": ["aurora"],
                "frases_o_palabras_dialogo": ["destello global"],
            },
            {
                "id_efecto": "legado_sin_alcance",
                "clases_aplicar": ["fx-legado-sin-alcance"],
                "contexto_previo_requerido": ["viejo"],
                "frases_o_palabras_dialogo": ["antiguo"],
            },
        ]
    }), encoding="utf-8")

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        verbos = json.loads((gdb / "verbos_dialogo.json").read_text(encoding="utf-8"))
        parser = ParserTexto({}, {"sitios": {}, "cajas_especiales": {}}, verbos, slug=slug, biblioteca_path=bib)
        elems = parser.parsear_capitulo(
            'Su ⟦FX:presencia-leonina|peso silencioso⟧ dominó la sala.\n\n'
            '⟦PROPUESTA_FX: {"id_efecto":"presencia-leonina","clases_aplicar":["fx-presencia-leonina"],'
            '"contexto_previo_requerido":["aura"],"frases_o_palabras_dialogo":["peso"]}⟧'
        )
        html = "".join(e.contenido_html for e in elems)
        assert "fx-presion-leonina" in html
        assert "fx-presencia-leonina" not in html
        assert leer_propuestas_fx_novela(ndir) == []

        # Decisión 3-A: legado sin alcance no se filtra a la novela; alcance="global" sí se incluye
        lex_scoped = resolver_lexico_efectos_novela(repositorio_global.get_lexico_efectos(), ndir)
        ids_scoped = {r["id_efecto"] for r in lex_scoped["reglas_combinadas"]}
        assert "aura_global_test" in ids_scoped
        assert "presion-leonina" in ids_scoped
        assert "legado_sin_alcance" not in ids_scoped

        # Blind spot contra global sidecar con alcance="global"
        dup_glob, razon_glob = es_propuesta_fx_duplicada_o_rechazada(
            {"id_efecto": "aura_global_test", "clases_aplicar": ["fx-otra"]},
            lex_scoped, [], [],
        )
        assert dup_glob and razon_glob == "activo_id"
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_03_sanitizacion_nombres_propios_preserva_sustantivos_comunes() -> None:
    db_p = {
        "valeria": {"nombre_mostrar": "Valeria", "alias": ["Lady Valeria", "Cazadora"]},
        "torre_id": {"nombre_mostrar": "Torre", "alias": ["Sombra"]},
    }
    db_s = {
        "sitios": {
            "s1": {"subtitulo_escena": "Ciudadela de Ceniza", "nombres_clave": ["Ciudadela de Ceniza", "Llama"]},
        }
    }
    prop = {
        "id_efecto": "presagio_oscuro",
        "modo_aplicacion": "automatico",
        "contexto_previo_requerido": ["Valeria", "torre", "Ciudadela de Ceniza", "sombra"],
        "frases_o_palabras_dialogo": ["llama", "Lady Valeria", "una frase demasiado larga para un gatillo"],
    }
    limpia = sanitizar_propuesta_fx_entidades(prop, db_p, db_s)
    assert "torre" in limpia["contexto_previo_requerido"]
    assert "sombra" in limpia["contexto_previo_requerido"]
    assert "Valeria" not in limpia["contexto_previo_requerido"]
    assert "Ciudadela de Ceniza" not in limpia["contexto_previo_requerido"]
    assert "llama" in limpia["frases_o_palabras_dialogo"]
    assert "Lady Valeria" not in limpia["frases_o_palabras_dialogo"]
    assert "una frase demasiado larga para un gatillo" not in limpia["frases_o_palabras_dialogo"]

    # Si al limpiar un automático queda vacío, degrada limpiamente a modo "etiqueta"
    solo_propio = sanitizar_propuesta_fx_entidades(
        {"id_efecto": "x", "modo_aplicacion": "automatico", "contexto_previo_requerido": ["Valeria"], "frases_o_palabras_dialogo": ["Valeria"]},
        db_p, db_s,
    )
    assert solo_propio["modo_aplicacion"] == "etiqueta"


def test_04_modo_etiqueta_vs_automatico_y_telemetria_real_ids(tmp_path: Path) -> None:
    reglas = [
        {
            "id_efecto": "solo_etiqueta",
            "modo_aplicacion": "etiqueta",
            "clases_aplicar": ["fx-solo-etiqueta"],
            "contexto_previo_requerido": ["bruma"],
            "frases_o_palabras_dialogo": ["silencio"],
        },
        {
            "id_efecto": "regla_auto_real",
            "modo_aplicacion": "automatico",
            "clases_aplicar": ["fx-auto-real"],
            "contexto_previo_requerido": ["bruma"],
            "frases_o_palabras_dialogo": ["silencio"],
            "sumar_grito_si_exclamacion": False,
        },
    ]
    clases, grito, ids = evaluar_capa_c_detallado(reglas, "Guarda silencio ahora.", "La bruma cubría el patio.")
    assert "fx-solo-etiqueta" not in clases
    assert "fx-auto-real" in clases
    assert grito is False
    assert ids == ["regla_auto_real"]

    # Auditoría en MotorEfectos registra el id_efecto real (no solo "grito_regla")
    registrados: list[Dict[str, Any]] = []

    class _AuditFake:
        habilitado = True

        def registrar_elemento_auditoria(self, *args: Any, **kwargs: Any) -> None:
            registrados.append(kwargs)

    from core.parser_modelos import ElementoTexto
    motor = MotorEfectos({"reglas_combinadas": reglas}, {}, {}, {})
    elems = [
        ElementoTexto(tipo="parrafo", contenido_raw="La bruma cubría el patio.", contenido_html="<p>La bruma cubría el patio.</p>"),
        ElementoTexto(tipo="dialogo", contenido_raw="—Guarda silencio.", contenido_html='<p class="linea-dialogo">—Guarda silencio.</p>'),
    ]
    salida = motor.procesar_elementos_capitulo(elems, audit=_AuditFake())
    assert "fx-auto-real" in salida[1].contenido_html
    assert "fx-solo-etiqueta" not in salida[1].contenido_html
    assert salida[1].metadata.get("_audit", {}).get("reglas_fx_disparadas") == ("regla_auto_real",)


def test_05_topes_simetricos_prompt_whitelist_100pct_y_tombstones(tmp_path: Path) -> None:
    gdb, bib = _preparar_entorno(tmp_path)
    slug = "novela_escala"
    ndir = bib / slug
    ndir.mkdir(parents=True, exist_ok=True)

    assert MAX_ESTILOS_CUSTOM_PROMPT == 12
    assert MAX_REGLAS_AUTO_PROMPT == 20

    reglas_muchas = []
    for i in range(1, 26):
        r = {
            "id_efecto": f"estilo_n_{i:02d}",
            "clases_aplicar": [f"fx-estilo-n-{i:02d}"],
            "modo_aplicacion": "automatico" if i <= 24 else "etiqueta",
            "alcance": "novela",
        }
        reglas_muchas.append(r)
        guardar_regla_fx_novela(ndir, r)

    registrar_rechazado_fx_novela(ndir, "estilo_rechazado")

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        cat = obtener_catalogo_fx_prompt_novela(repositorio_global.get_lexico_efectos(), bib, slug)
        lineas = cat.splitlines()
        ids_est_linea = lineas[0].split(":", 1)[1].strip().rstrip(".").split(", ")
        ids_reg_linea = lineas[1].split(":", 1)[1].strip().rstrip(".").split(", ")
        assert len(ids_est_linea) == 14 + MAX_ESTILOS_CUSTOM_PROMPT
        assert len(ids_reg_linea) == MAX_REGLAS_AUTO_PROMPT

        # El estilo 01 (fuera del top-12 más reciente del prompt) SIGUE en la whitelist 100%
        assert clasificar_capas_fx("estilo-n-01", novel_dir=ndir) == ([], ["fx-estilo-n-01"])

        # Tombstone bloquea re-encolado y degrada tag inline en recompilación
        verbos = json.loads((gdb / "verbos_dialogo.json").read_text(encoding="utf-8"))
        parser = ParserTexto({}, {"sitios": {}, "cajas_especiales": {}}, verbos, slug=slug, biblioteca_path=bib)
        elems = parser.parsear_capitulo(
            'Un ⟦FX:estilo-rechazado|eco vetado⟧ y un ⟦FX:estilo-n-01|eco vigente⟧.\n\n'
            '⟦PROPUESTA_FX: {"id_efecto":"estilo_rechazado","clases_aplicar":["fx-estilo-rechazado"]}⟧'
        )
        html = "".join(e.contenido_html for e in elems)
        assert "fx-estilo-rechazado" not in html and "eco vetado" in html
        assert '<span class="fx-dinamico fx-estilo-n-01">eco vigente</span>' in html
        assert leer_propuestas_fx_novela(ndir) == []
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_06_css_acotado_al_capitulo_base_universal_y_schema_invariante(tmp_path: Path) -> None:
    gdb, bib = _preparar_entorno(tmp_path)
    base_data = json.loads((REAL_GLOBAL_DB / "lexico_efectos.json").read_text(encoding="utf-8"))
    ids_base = {r["id_efecto"] for r in base_data["reglas_combinadas"]}
    removidos = {
        "vibracion_vacio", "escaneo_genetico", "metamorfosis_organica",
        "alerta_instintiva", "majestad_draconica", "sublimacion_astral",
    }
    assert ids_base.isdisjoint(removidos)
    assert len(ids_base) == 14
    assert PROMPT_SCHEMA_VERSION == "2.6"

    bloque3 = "\n".join(REGLA_BLOQUE_3_DIRECCION)
    assert "0 a 1 línea" in bloque3
    assert "nombres propios" in bloque3.lower()

    # Hash de traducción invariante ($0 COP)
    h1 = GestorTerminosYCache.calcular_hash_traduccion("Hello world.\n\nSecond line.")
    h2 = GestorTerminosYCache.calcular_hash_traduccion("Hello world.\n\nSecond line.", {"p1": {"nombre_mostrar": "X"}})
    assert h1 == h2

    # CSS emitido en HTML contiene SOLO las clases custom usadas en el capítulo
    slug = "novela_css"
    ndir = bib / slug
    ndir.mkdir(parents=True, exist_ok=True)
    guardar_regla_fx_novela(ndir, {"id_efecto": "usado_aqui", "clases_aplicar": ["fx-usado-aqui"]})
    guardar_regla_fx_novela(ndir, {"id_efecto": "no_usado_aqui", "clases_aplicar": ["fx-no-usado-aqui"]})

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        lex_scoped = resolver_lexico_efectos_novela(repositorio_global.get_lexico_efectos(), ndir)
        verbos = json.loads((gdb / "verbos_dialogo.json").read_text(encoding="utf-8"))
        parser = ParserTexto({}, {"sitios": {}, "cajas_especiales": {}}, verbos, slug=slug, biblioteca_path=bib)
        elems = parser.parsear_capitulo("Brilló con ⟦FX:usado-aqui|luz propia⟧.")
        gen = GeneradorHTML(REAL_GLOBAL_DB / "css", {})
        html = gen.compilar_html("Novela CSS", "Cap 1", elems, {}, lexico_efectos=lex_scoped)
        assert ".fx-usado-aqui {" in html
        assert ".fx-no-usado-aqui {" not in html
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)
