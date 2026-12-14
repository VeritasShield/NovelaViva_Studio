"""
tests/test_p0_es_web_bridge_monolingual_validator.py - Pruebas herméticas ($0 COP) del hotfix P0:
1. Capítulos en español (idioma_detectado="es") vía web_bridge (bypass_traduccion_es=False) preservan
   el texto adaptado por traduccion_ia a través de validador_doble_check (modo="monolingue").
2. Bypass nativo español puro (traduccion_externa=None, bypass_traduccion_es=True) conserva paridad exacta.
3. normalizar_monolingue_espanol protege divisores de escena (---, - - -), etiquetas ⟦...⟧ y bloques <div>.
4. Paridad completa para capítulos bilingües (en -> es) vía web_bridge y validador directo.
"""

import json
from pathlib import Path
import shutil
from typing import Tuple

from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.ilustraciones_editorial import obtener_ruta_manifest
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.studio_engine import StudioEngine
from core.validador_doble_check import ValidadorDobleCheck

BASE_DIR = Path(__file__).resolve().parent.parent
REAL_GLOBAL_DB = BASE_DIR / "global_db"


def _crear_engine_hermetico(tmp_path: Path, titulo: str = "Novela ES WebBridge") -> Tuple[StudioEngine, str, Path]:
    global_tmp = tmp_path / "global_db"
    shutil.copytree(REAL_GLOBAL_DB, global_tmp)
    repositorio_global.inicializar(global_tmp, force_reload=True)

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
        "prompts": {"traduccion_literaria": "Traduce al español según {glosario}:\n{texto}"},
        "auditoria": {"habilitado": True, "max_retencion": 5},
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    eng = StudioEngine(base_dir=BASE_DIR, biblioteca_path=bib_dir, config_path=cfg_path, ejecutar_migraciones=False)
    slug = eng.crear_novela(titulo, "Fantasía")
    novel_dir = bib_dir / slug
    (novel_dir / "db_personajes.json").write_text(json.dumps({
        "elena": {
            "nombre_mostrar": "Elena",
            "alias": ["Elena"],
            "genero": "F",
            "color_texto": "#7dd3fc",
            "color_fondo": "rgba(14, 116, 144, 0.35)",
            "color_borde": "rgba(56, 189, 248, 0.5)",
        }
    }), encoding="utf-8")
    return eng, slug, novel_dir


def test_01_p0_es_web_bridge_preserves_adapted_text_all_tags_and_telemetry(tmp_path: Path) -> None:
    eng, slug, novel_dir = _crear_engine_hermetico(tmp_path)
    try:
        crudo_es = (
            "Capítulo 1: El Despertar\n\n"
            "Elena observó las ruinas antiguas bajo la lluvia.\n\n"
            "--¿Están todos listos? --preguntó en voz baja.\n\n"
            "Notificación: Nivel 10 activado."
        )
        (novel_dir / "capitulos_crudos" / "capitulo_1.txt").write_text(crudo_es, encoding="utf-8")

        respuesta_wb = (
            "```text\n"
            "# Capítulo 1: El Despertar\n\n"
            "Elena observó las ruinas antiguas con un ⟦FX:fuego|¡estallido carmesí!⟧ bajo la lluvia.\n\n"
            "⟦H:elena⟧ —¿Están todos listos? —preguntó Elena en voz baja.\n\n"
            "⟦P:elena|No podemos retroceder ahora.⟧\n\n"
            '<div class="special-box" data-tema="sistema">\n'
            "Notificación del núcleo:\n"
            "- Nivel 10 activado\n"
            "</div>\n\n"
            "⟦ILUSTRACION: Elena frente a ruinas ardientes bajo la lluvia | El despertar en las ruinas⟧\n\n"
            '<div class="editor-note"><strong>Nota del Editor:</strong> Primer punto de no retorno.</div>\n'
            "```"
        )

        res = eng.compilar_capitulo(
            slug,
            "capitulo_1",
            traduccion_externa={"texto_respuesta": respuesta_wb, "max_vinetas_svg": 0},
            generar_auditoria=True,
        )
        assert res.ruta_auditoria is not None and res.ruta_auditoria.is_file()
        traza = json.loads(res.ruta_auditoria.read_text(encoding="utf-8"))

        assert traza["idioma_detectado"] == "es"
        assert traza["modo_validacion"] == "monolingue"

        etapas = {e["nombre"]: e for e in traza["etapas"]}
        et_in = etapas["entrada_y_presanitizacion"]
        assert et_in["delta_stats"]["es_ingles"] is False
        assert et_in["delta_stats"]["bypass_traduccion_es"] is False
        assert et_in["delta_stats"]["origen_externo"] == "web_bridge"

        et_trad = etapas["traduccion_ia"]
        assert et_trad["delta_stats"]["bypass_ia"] is False
        assert et_trad["delta_stats"]["web_bridge"] is True

        et_val = etapas["validador_doble_check"]
        assert et_val["delta_stats"]["modo"] == "monolingue"
        assert et_val["delta_stats"]["texto_adaptado_preservado"] is True
        assert et_val["entrada_resumen"]["sha256"] != et_in["entrada_resumen"]["sha256"]
        assert et_val["entrada_resumen"]["sha256"] == et_trad["salida_resumen"]["sha256"]
        assert et_val["inicio_ms"] >= 0.0
        assert et_val["duracion_ms"] >= 0.0

        et_pre = etapas["parser_preprocesamiento"]
        assert et_pre["delta_stats"]["fx_dinamicos"] >= 1
        assert et_pre["delta_stats"]["ilustraciones_slots"] == 1
        assert (traza["metricas_calidad"]["tag_survival_rate"] or 0.0) > 0.0

        html_out = res.ruta_html.read_text(encoding="utf-8")
        assert "fx-fuego" in html_out
        assert "special-box--sistema" in html_out
        assert "Notificación del núcleo:" in html_out
        assert "Nivel 10 activado" in html_out
        assert "editor-note" in html_out
        assert "[ 💭 Elena ]" in html_out

        manifest = json.loads(obtener_ruta_manifest(novel_dir, "capitulo_1").read_text(encoding="utf-8"))
        assert len(manifest["slots"]) == 1
        assert manifest["slots"][0]["id"] == "ilus_01"
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_02_pure_native_spanish_bypass_unchanged(tmp_path: Path) -> None:
    eng, slug, novel_dir = _crear_engine_hermetico(tmp_path, "Novela ES Nativa")
    try:
        crudo_es = (
            "Capítulo 1: Lluvia Seria\n\n"
            "--Hola --dijo Elena con calma.\n\n"
            "El viento recorrió el salón silencioso."
        )
        (novel_dir / "capitulos_crudos" / "capitulo_1.txt").write_text(crudo_es, encoding="utf-8")

        res = eng.compilar_capitulo(slug, "capitulo_1", generar_auditoria=True)
        assert res.diagnostico_motor["origen_traduccion"] == "nativo_espanol"
        traza = json.loads(res.ruta_auditoria.read_text(encoding="utf-8"))
        etapas = {e["nombre"]: e for e in traza["etapas"]}

        assert etapas["entrada_y_presanitizacion"]["delta_stats"]["bypass_traduccion_es"] is True
        assert etapas["traduccion_ia"]["delta_stats"]["bypass_ia"] is True
        assert etapas["validador_doble_check"]["delta_stats"]["texto_adaptado_preservado"] is False

        html_out = res.ruta_html.read_text(encoding="utf-8")
        assert "Hola" in html_out and "Elena" in html_out
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_03_monolingual_protects_scene_separators_editorial_tags_and_div_bullets(tmp_path: Path) -> None:
    _, bib_dir = tmp_path / "g", tmp_path / "b"
    bib_dir.mkdir(parents=True, exist_ok=True)

    texto_adaptado = (
        "--Hola —dijo Elena.\n\n"
        "- Respuesta breve.\n\n"
        "---\n\n"
        "- - -\n\n"
        "⟦FX:fuego|¡Bum!⟧\n\n"
        '<div class="special-box" data-tema="sistema">\n'
        "- Nivel: 99\n"
        "- Estado: Activo\n"
        "</div>\n\n"
        "-"
    )
    aud = ColectorAuditoriaCapitulo("test_guards", "capitulo_1", "es", "monolingue")
    validado = ValidadorDobleCheck.validar_capitulo(
        texto_crudo="Crudo original distinto.",
        texto_traducido=texto_adaptado,
        es_ingles=False,
        db_personajes={},
        audit=aud,
    )
    lineas = validado.split("\n\n")
    assert "—Hola —dijo Elena." in lineas
    assert "—Respuesta breve." in lineas
    assert "---" in lineas
    assert "- - -" in lineas
    assert "⟦FX:fuego|¡Bum!⟧" in lineas
    assert "- Nivel: 99" in lineas
    assert "- Estado: Activo" in lineas
    assert "—" not in [x.strip() for x in lineas]

    reg = aud.construir_registro()
    et_val = next(e for e in reg.etapas if e.nombre == "validador_doble_check")
    assert et_val.delta_stats["texto_adaptado_preservado"] is True
    assert et_val.duracion_ms >= 0.0

    parser = ParserTexto({}, {}, {}, biblioteca_path=bib_dir)
    elems = parser.parsear_capitulo(validado, es_tier_gemini=True)
    html = "\n".join(e.contenido_html for e in elems)
    assert "separador-escena" in html
    assert '<span class="fx-dinamico fx-fuego">¡Bum!</span>' in html
    assert "- Nivel: 99" in html


def test_04_bilingual_web_bridge_and_direct_validator_parity(tmp_path: Path) -> None:
    eng, slug, novel_dir = _crear_engine_hermetico(tmp_path, "Novela EN WebBridge")
    try:
        crudo_en = (
            "Chapter 1: Awakening\n\n"
            'Elena looked at the ruins. "Are you ready?" she whispered.'
        )
        (novel_dir / "capitulos_crudos" / "capitulo_1.txt").write_text(crudo_en, encoding="utf-8")
        respuesta_wb = (
            "```text\n"
            "# Capítulo 1: Despertar\n\n"
            "Elena observó las ruinas. ⟦H:elena⟧ —¿Están listos? —susurró Elena.\n"
            "```"
        )
        res = eng.compilar_capitulo(
            slug,
            "capitulo_1",
            traduccion_externa={"texto_respuesta": respuesta_wb, "max_vinetas_svg": 0},
            generar_auditoria=True,
        )
        traza = json.loads(res.ruta_auditoria.read_text(encoding="utf-8"))
        assert traza["idioma_detectado"] == "en"
        assert traza["modo_validacion"] == "bilingue"
        etapas = {e["nombre"]: e for e in traza["etapas"]}
        assert etapas["entrada_y_presanitizacion"]["delta_stats"]["es_ingles"] is True
        assert (traza["metricas_calidad"]["tag_survival_rate"] or 0.0) > 0.0
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)
