"""
tests/test_wave2_propuesta_fx_idempotent_and_prompt.py - Suite hermética Wave 2 ($0 COP).
Verifica:
1. Renderizado idempotente en el mismo capítulo de PROPUESTA_FX válidas (1ra compilación y recompilación).
2. Degradación limpia de slugs inventados no propuestos y exclusión de propuestas ajenas en disco.
3. Síntesis CSS dinámica acotada al capítulo actual (screen + @media print) y rechazo seguro de CSS malicioso.
4. Límite máximo por capítulo (MAX_PROPUESTAS_FX_CAPITULO = 4) y bloques clímax .fx-bloque con PROPUESTA_FX.
5. Prioridad de reglas FX de usuario frente a truncamiento FIFO y claridad del prompt v2.5.
"""

import hashlib
import json
from pathlib import Path
import re
from typing import Any, Dict

from core.fx_deduplicador import MAX_ESTILOS_CUSTOM_PROMPT, formatear_catalogo_fx_compacto
from core.generador_html import GeneradorHTML
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_reglas import REGLA_BLOQUE_3_DIRECCION, REGLAS_MARCADORES_TRADUCCION
from core.parser_fx_tokens import MAX_PROPUESTAS_FX_CAPITULO, clasificar_capas_fx
from core.parser_texto import ParserTexto
from core.repositorio_global import combinar_reglas_lexico, repositorio_global

BASE_DIR = Path(__file__).resolve().parent.parent
REAL_GLOBAL_DB = BASE_DIR / "global_db"


def _sha256(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _preparar_entorno(tmp_path: Path, propuestas_disco: list[Dict[str, Any]] | None = None) -> tuple[Path, Path]:
    gdb = tmp_path / "global_db"
    bib = tmp_path / "biblioteca_novelas"
    gdb.mkdir(parents=True)
    bib.mkdir(parents=True)
    (gdb / "lexico_efectos.json").write_text(json.dumps({
        "efectos_onomatopeyas": {"*¡bum!*": "fx-dinamico fx-impacto"},
        "reglas_combinadas": [],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (gdb / "lexico_efectos_propuestas.json").write_text(
        json.dumps(propuestas_disco or [], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (gdb / "verbos_dialogo.json").write_bytes((REAL_GLOBAL_DB / "verbos_dialogo.json").read_bytes())
    (gdb / "banco_vinetas_svg.json").write_text(json.dumps({"vinetas": []}), encoding="utf-8")
    (gdb / "falsos_amigos_lexicos.json").write_text(json.dumps({}), encoding="utf-8")
    return gdb, bib


def _compilar_capitulo_aislado(gdb: Path, bib: Path, texto: str) -> str:
    lexico = repositorio_global.get_lexico_efectos()
    verbos = json.loads((gdb / "verbos_dialogo.json").read_text(encoding="utf-8"))
    parser = ParserTexto({}, {"sitios": {}, "cajas_especiales": {}}, verbos, slug="novela_test", biblioteca_path=bib)
    elementos = parser.parsear_capitulo(texto)
    gen = GeneradorHTML(REAL_GLOBAL_DB / "css", {})
    return gen.compilar_html("Novela Test", "Capítulo 1", elementos, {})


def _extraer_css_custom_y_print(html: str, clase: str) -> tuple[str, str]:
    m_cls = re.search(rf'\.{re.escape(clase)}\s*\{{[^}}]+\}}', html)
    m_print = re.search(rf'@media print\s*\{{[^}}]*\.{re.escape(clase)}[^}}]*print-color-adjust:\s*exact[^}}]*\}}', html, re.DOTALL)
    return (m_cls.group(0) if m_cls else ""), (m_print.group(0) if m_print else "")


def test_01_propuesta_fx_mismo_capitulo_es_idempotente_y_emite_css(tmp_path: Path) -> None:
    prop_ajena = {
        "id_efecto": "otra_escena_pendiente",
        "clases_aplicar": ["fx-otra-escena-pendiente"],
        "contexto_previo_requerido": ["niebla"],
        "frases_o_palabras_dialogo": ["eco lejano"],
    }
    gdb, bib = _preparar_entorno(tmp_path, propuestas_disco=[prop_ajena])
    texto_cap = (
        "# Capítulo 1\n\n"
        "El suelo vibró con ⟦FX:estruendo-sismico|un golpe tectónico⟧ bajo sus botas.\n\n"
        "También intentó ⟦FX:inventado-sin-propuesta|algo prohibido⟧ sin éxito.\n\n"
        "⟦FX:escala-colosal+fx-impacto+fx-estruendo-sismico|¡CRACK!⟧\n\n"
        "⟦PROPUESTA_FX: {\"id_efecto\":\"estruendo_sismico\",\"clases_aplicar\":[\"fx-estruendo-sismico\"],"
        "\"contexto_previo_requerido\":[\"suelo vibró\"],\"frases_o_palabras_dialogo\":[\"golpe tectónico\"]}⟧"
    )

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        html_1 = _compilar_capitulo_aislado(gdb, bib, texto_cap)
        assert '<span class="fx-dinamico fx-estruendo-sismico">un golpe tectónico</span>' in html_1
        assert '<div class="fx-bloque escala-colosal fx-impacto" role="presentation">' in html_1
        assert '<span class="fx-materia fx-estruendo-sismico">¡CRACK!</span></div>' in html_1
        assert "fx-inventado-sin-propuesta" not in html_1
        assert "algo prohibido" in html_1
        assert "fx-otra-escena-pendiente" not in html_1

        regla_1, print_1 = _extraer_css_custom_y_print(html_1, "fx-estruendo-sismico")
        assert regla_1 and "color:" in regla_1 and "animation:" in regla_1
        assert ".fx-estruendo-sismico" in print_1

        propuestas_global = json.loads((gdb / "lexico_efectos_propuestas.json").read_text(encoding="utf-8"))
        assert [p.get("id_efecto") for p in propuestas_global] == ["otra_escena_pendiente"]

        prop_nov_file = bib / "novela_test" / "fx_propuestas.json"
        assert prop_nov_file.is_file()
        propuestas_tras_1 = json.loads(prop_nov_file.read_text(encoding="utf-8"))
        ids_1 = [p.get("id_efecto") for p in propuestas_tras_1]
        assert ids_1 == ["estruendo_sismico"]
        sha_props = _sha256(prop_nov_file)

        # Segunda compilación / recompilación: 100% idempotente, cero duplicación en disco
        html_2 = _compilar_capitulo_aislado(gdb, bib, texto_cap)
        assert '<span class="fx-dinamico fx-estruendo-sismico">un golpe tectónico</span>' in html_2
        assert '<span class="fx-materia fx-estruendo-sismico">¡CRACK!</span></div>' in html_2
        regla_2, _ = _extraer_css_custom_y_print(html_2, "fx-estruendo-sismico")
        assert regla_2 == regla_1
        assert _sha256(prop_nov_file) == sha_props
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_02_propuesta_fx_combinada_inline_emite_css_y_rechaza_inyeccion_y_tope(tmp_path: Path) -> None:
    gdb, bib = _preparar_entorno(tmp_path)
    propuestas = "\n".join(
        f'⟦PROPUESTA_FX: {{"id_efecto":"cap_fx_{i}","clases_aplicar":["fx-cap-{i}"]}}⟧'
        for i in range(1, MAX_PROPUESTAS_FX_CAPITULO + 3)
    )
    texto_cap = (
        "# Capítulo 2\n\n"
        "Gritó con furia: ⟦FX:escala-grito+fx-terror+fx-cap-1|¡Retumbó el abismo!⟧\n\n"
        "Estilos extra: ⟦FX:cap-4|cuarto⟧ y ⟦FX:cap-5|quinto excedido⟧.\n\n"
        "Intento XSS: ⟦FX:malicioso-xss|peligro⟧.\n\n"
        '⟦PROPUESTA_FX: {"id_efecto":"malicioso_xss","clases_aplicar":["fx-malo;color:red"]}⟧\n'
        f"{propuestas}"
    )

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        html = _compilar_capitulo_aislado(gdb, bib, texto_cap)
        assert (
            '<span class="fx-dinamico escala-grito fx-terror">'
            '<span class="fx-cap-1">¡Retumbó el abismo!</span></span>'
        ) in html
        assert '<span class="fx-dinamico fx-cap-4">cuarto</span>' in html
        assert "fx-cap-5" not in html
        assert "quinto excedido" in html
        assert "fx-malo" not in html and "color:red" not in html
        assert "fx-malicioso-xss" not in html and "peligro" in html
        assert ".fx-cap-1 {" in html
        assert ".fx-cap-4 {" in html
        assert ".fx-cap-5 {" not in html
        assert clasificar_capas_fx("cap-1") == ([], [])
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_03_reglas_usuario_tienen_prioridad_sobre_truncamiento_fifo() -> None:
    base_rules = [
        {"id_efecto": f"base_{i}", "clases_aplicar": [f"fx-base-{i}"]}
        for i in range(1, MAX_ESTILOS_CUSTOM_PROMPT + 6)
    ]
    user_rules = [
        {"id_efecto": f"usr_{j}", "clases_aplicar": [f"fx-usr-{j}"]}
        for j in range(1, MAX_ESTILOS_CUSTOM_PROMPT + 8)
    ]

    combinado_uno = combinar_reglas_lexico(
        {"reglas_combinadas": base_rules},
        {"reglas_combinadas": [user_rules[-1]]},
    )
    catalogo_uno = formatear_catalogo_fx_compacto(combinado_uno)
    assert f"usr-{MAX_ESTILOS_CUSTOM_PROMPT + 7}" in catalogo_uno

    combinado_muchos = combinar_reglas_lexico(
        {"reglas_combinadas": base_rules},
        {"reglas_combinadas": user_rules},
    )
    catalogo_muchos = formatear_catalogo_fx_compacto(combinado_muchos)
    # Los más recientes aprobados por el usuario deben sobrevivir al tope FIFO
    assert f"usr-{MAX_ESTILOS_CUSTOM_PROMPT + 7}" in catalogo_muchos
    assert "usr-1," not in catalogo_muchos


def test_04_prompt_claridad_fx_bloque_y_propuesta_fx_preserva_schema_2_5() -> None:
    assert PROMPT_SCHEMA_VERSION == "2.6"
    bloque3 = "\n".join(REGLA_BLOQUE_3_DIRECCION)
    assert ".fx-bloque" in bloque3
    assert "⟦H:...⟧" in bloque3 and "⟦P:...⟧" in bloque3
    assert "misma compilación" in bloque3 and "texto plano" in bloque3
    assert ".fx-bloque" in REGLAS_MARCADORES_TRADUCCION
