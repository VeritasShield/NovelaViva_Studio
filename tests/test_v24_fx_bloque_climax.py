"""
tests/test_v24_fx_bloque_climax.py - Pruebas herméticas ($0 COP) de Fase 2 v2.4.0.
Valida:
1. Promoción determinista de ⟦FX:escala-grito/rugido/colosal...|...⟧ en línea propia a div.fx-bloque + span.fx-materia.
2. Cero envoltura inválida <p><div class="fx-bloque"> en HTML5 compilado y cero etiquetas residuales.
3. Guardas estrictos anti-falso-positivo (prosa, diálogos, pensamientos, interior de .special-box, susurro, atómicos, >8 palabras o >65 chars).
4. Lista blanca de seguridad + escape HTML, contratos CSS/clamp/prefers-reduced-motion/print/A4 y escudo p.linea-dialogo intacto.
"""

from pathlib import Path
import re

from core.fx_bloque_climax import expandir_fx_bloques_climax
from core.generador_html import GeneradorHTML
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.validador_auditorias_dom import AuditoriasDOM


def _preparar_parser_y_gen() -> tuple[ParserTexto, GeneradorHTML, Path]:
    base_dir = Path(__file__).resolve().parent.parent
    global_dir = base_dir / "global_db"
    repositorio_global.inicializar(global_dir)
    verbos = repositorio_global.get_verbos_dialogo()
    db_personajes = {
        "elena": {
            "nombre_mostrar": "Elena",
            "alias": ["Elena"],
            "genero": "F",
            "emoji": "🗡️",
            "css_alias": "elena",
        }
    }
    parser = ParserTexto(db_personajes, {"sitios": {}, "cajas_especiales": {}}, verbos)
    gen = GeneradorHTML(css_base_path=global_dir / "css", config={})
    return parser, gen, base_dir


def test_01_standalone_climax_promotes_to_fx_bloque_html_bloque_and_full_html() -> None:
    parser, gen, _ = _preparar_parser_y_gen()
    doc = (
        "El sello antiguo se resquebrajó.\n\n"
        "⟦FX:escala-colosal+fx-revelacion+fx-luz|¡DRAGÓN!⟧\n\n"
        "⟦FX:escala-grito+fx-terror+fx-fuego|¡Arde todo!⟧\n\n"
        "⟦FX:escala-rugido+fx-impacto+fx-sangre|¡MUERE!⟧"
    )
    elems = AuditoriasDOM.ejecutar_auditorias(parser.parsear_capitulo(doc, es_tier_gemini=True), db_personajes=parser.db_personajes)
    bloques = [e for e in elems if "fx-bloque" in e.contenido_html]
    assert len(bloques) == 3
    for b in bloques:
        assert b.tipo == "html_bloque"
        assert 'role="presentation"' in b.contenido_html
        assert '<span class="fx-materia' in b.contenido_html

    assert '<div class="fx-bloque escala-colosal fx-revelacion" role="presentation"><span class="fx-materia fx-luz">¡DRAGÓN!</span></div>' in bloques[0].contenido_html
    assert '<div class="fx-bloque escala-grito fx-terror" role="presentation"><span class="fx-materia fx-fuego">¡Arde todo!</span></div>' in bloques[1].contenido_html
    assert '<div class="fx-bloque escala-rugido fx-impacto" role="presentation"><span class="fx-materia fx-sangre">¡MUERE!</span></div>' in bloques[2].contenido_html

    html_final = gen.compilar_html("Obra Test", "Capítulo 1", elems, parser.db_personajes)
    assert '<p><div class="fx-bloque' not in html_final
    assert "⟦FX:" not in html_final


def test_02_strict_anti_false_positive_guards_and_trace_special_box() -> None:
    parser, _, _ = _preparar_parser_y_gen()
    doc = (
        "El cielo se partió con ⟦FX:escala-colosal+fx-luz|¡DRAGÓN!⟧ sobre la colina.\n\n"
        "⟦H:elena⟧ —⟦FX:escala-grito+fx-terror+fx-fuego|¡Arde!⟧\n\n"
        "⟦P:elena|⟦FX:escala-grito+fx-terror+fx-veneno|¡Oh, no, es una serpiente!⟧⟧\n\n"
        '<div class="special-box">\n'
        "Objetivo de transformación detectado.\n\n"
        "⟦FX:escala-colosal+fx-revelacion+fx-luz|¡DRAGÓN!⟧\n"
        "</div>\n\n"
        "⟦FX:escala-susurro+fx-susurro+fx-oscuridad|silencio⟧\n\n"
        "⟦FX:fx-aura-oscura|sombra⟧\n\n"
        "⟦FX:escala-grito+fx-fuego|uno dos tres cuatro cinco seis siete ocho nueve⟧\n\n"
        "⟦FX:escala-colosal+fx-luz|A" + ("B" * 65) + "⟧"
    )
    elems = AuditoriasDOM.ejecutar_auditorias(parser.parsear_capitulo(doc, es_tier_gemini=True), db_personajes=parser.db_personajes)
    html_total = "\n".join(e.contenido_html for e in elems)
    assert "fx-bloque" not in html_total
    assert "fx-dinamico" in html_total
    assert "⟦FX:" not in html_total
    assert "class=«" not in html_total
    # Dentro de special-box se envuelve en <p> con span.fx-dinamico intacto
    caja_elem = next(e for e in elems if "special-box" in e.contenido_html)
    assert '<p><span class="fx-dinamico escala-colosal fx-revelacion"><span class="fx-luz">¡DRAGÓN!</span></span></p>' in caja_elem.contenido_html


def test_03_security_whitelist_rejects_injected_classes_and_html() -> None:
    parser, _, _ = _preparar_parser_y_gen()
    # 1. Atributos/caracteres inválidos en estilo nunca se promueven por _RE_LINEA_FX_UNICA
    raw_inyeccion, n = expandir_fx_bloques_climax('⟦FX:escala-grito+evil"onclick=x|¡Boom!⟧')
    assert n == 0
    assert "onclick" not in raw_inyeccion or "fx-bloque" not in raw_inyeccion

    # 2. Identificador desconocido + payload HTML en texto: expansión directa y vía ParserTexto
    html_directo, n_dir = expandir_fx_bloques_climax(
        '⟦FX:escala-grito+clase-maliciosa+fx-fuego|<img src=x onerror=1> ¡Boom!⟧'
    )
    assert n_dir == 1
    assert "clase-maliciosa" not in html_directo
    assert "<img" not in html_directo
    assert "&lt;img src=x onerror=1&gt;" in html_directo

    doc = '⟦FX:escala-grito+clase-maliciosa+fx-fuego|<img src=x onerror=1> ¡Boom!⟧'
    elems = parser.parsear_capitulo(doc, es_tier_gemini=True)
    assert len(elems) == 1
    assert elems[0].tipo == "html_bloque"
    html = elems[0].contenido_html
    assert "clase-maliciosa" not in html
    assert "<img" not in html
    assert "&lt;img" in html
    assert 'class="fx-bloque escala-grito"' in html
    assert 'class="fx-materia fx-fuego"' in html


def test_04_css_print_pagination_dialogue_shield_and_schema_frozen() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    css_04b = (base_dir / "global_db" / "css" / "04b_cajas_y_bloques.css").read_text(encoding="utf-8")
    css_06 = (base_dir / "global_db" / "css" / "06_navegacion_print.css").read_text(encoding="utf-8")
    css_02 = (base_dir / "global_db" / "css" / "02_badges_escalas.css").read_text(encoding="utf-8")
    gen_css = (base_dir / "core" / "generador_estilos_css.py").read_text(encoding="utf-8")

    assert len(css_04b.splitlines()) <= 350
    assert len(css_06.splitlines()) <= 350
    for token in (
        ".fx-bloque",
        ".fx-bloque.escala-grito",
        ".fx-bloque.escala-rugido",
        ".fx-bloque.escala-colosal",
        "clamp(",
        ".fx-bloque .fx-materia",
        "prefers-reduced-motion",
    ):
        assert token in css_04b

    assert "@import" not in css_04b.lower()
    assert re.search(r"https?://", css_04b, re.IGNORECASE) is None
    assert ".fx-bloque" in css_06
    assert ".fx-bloque.escala-colosal" in css_06
    assert ".fx-bloque" in gen_css
    assert "p.linea-dialogo .escala-grito" in css_02
    assert PROMPT_SCHEMA_VERSION == "2.4"
