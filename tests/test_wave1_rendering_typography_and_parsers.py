"""
tests/test_wave1_rendering_typography_and_parsers.py - Pruebas herméticas ($0 COP) y Playwright de Wave 1.
Valida:
1. Preservación de párrafo ante ⟦FX:...⟧ inline atmosférico vs split ante escala clímax.
2. Clasificación correcta de diálogos con ⟦FX:escala-grito+...⟧ como .dialogo-habla (no .acotacion).
3. Geometría real en Chromium/Playwright: .c-tag sin colisión ni desbordamiento, puntuación ajustada,
   reseteo de text-indent en FX dentro de p.linea-dialogo, .thought-badge alineado y em.enfasis-lexico no púrpura.
4. Conversión SSOT de *...* cortos (*li*, *ja*) y alrededor de paréntesis en narrativa, diálogo,
   .editor-note y .special-box sin romper **bold**, ***, 2*3 ni XSS.
"""

from pathlib import Path
from typing import Any, Dict

from playwright.sync_api import sync_playwright

from core.generador_html import GeneradorHTML
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.validador_auditorias_dom import AuditoriasDOM

BASE_DIR = Path(__file__).resolve().parent.parent
GLOBAL_DB_DIR = BASE_DIR / "global_db"


def _crear_parser_y_generador() -> tuple[ParserTexto, GeneradorHTML]:
    repositorio_global.inicializar(GLOBAL_DB_DIR)
    verbos = repositorio_global.get_verbos_dialogo()
    db_personajes: Dict[str, Any] = {
        "lee_hyun": {
            "nombre_mostrar": "Lee Hyun",
            "alias": ["Lee Hyun"],
            "genero": "M",
            "emoji": "☕",
            "css_alias": "lee",
            "color_texto": "#f59e0b",
            "color_fondo": "rgba(180, 83, 9, 0.25)",
            "color_borde": "rgba(245, 158, 11, 0.45)",
        }
    }
    parser = ParserTexto(db_personajes, {"sitios": {}, "cajas_especiales": {}}, verbos)
    gen = GeneradorHTML(css_base_path=GLOBAL_DB_DIR / "css", config={})
    return parser, gen


def test_01_inline_fx_preserves_paragraph_and_climax_splits() -> None:
    parser, _ = _crear_parser_y_generador()
    doc_inline = (
        "Aparte de su piel ligeramente más pálida, nada había cambiado. "
        "⟦FX:aura-oscura|Sin embargo, permaneció igual.⟧"
    )
    elems_inline = AuditoriasDOM.ejecutar_auditorias(
        parser.parsear_capitulo(doc_inline, es_tier_gemini=True),
        db_personajes=parser.db_personajes,
    )
    assert len(elems_inline) == 1
    assert elems_inline[0].tipo == "parrafo"
    assert '<span class="fx-dinamico fx-aura-oscura">Sin embargo, permaneció igual.</span>' in elems_inline[0].contenido_html

    doc_unapproved_inline = (
        "Aparte de su piel ligeramente más pálida, nada había cambiado. "
        "⟦FX:quietud-inmutable|Sin embargo, permaneció igual.⟧"
    )
    elems_unapp = parser.parsear_capitulo(doc_unapproved_inline, es_tier_gemini=True)
    assert len(elems_unapp) == 1
    assert elems_unapp[0].tipo == "parrafo"

    doc_climax = "El sello antiguo se resquebrajó. ⟦FX:escala-colosal+fx-revelacion+fx-luz|¡DRAGÓN!⟧"
    elems_climax = AuditoriasDOM.ejecutar_auditorias(
        parser.parsear_capitulo(doc_climax, es_tier_gemini=True),
        db_personajes=parser.db_personajes,
    )
    assert len(elems_climax) == 2
    assert elems_climax[0].tipo == "parrafo"
    assert elems_climax[1].tipo == "html_bloque"
    assert 'class="fx-bloque escala-colosal fx-revelacion"' in elems_climax[1].contenido_html


def test_02_dialogue_climax_fx_classified_as_habla_not_acotacion() -> None:
    parser, _ = _crear_parser_y_generador()
    doc = (
        "⟦H:lee_hyun⟧ —⟦FX:escala-grito+fx-terror+fx-fuego|¡Arde todo!⟧\n\n"
        "⟦H:lee_hyun⟧ —⟦FX:escala-grito+fx-terror|Alto⟧"
    )
    elems = AuditoriasDOM.ejecutar_auditorias(
        parser.parsear_capitulo(doc, es_tier_gemini=True),
        db_personajes=parser.db_personajes,
    )
    assert len(elems) == 2
    for elem in elems:
        assert elem.tipo == "dialogo"
        assert elem.personaje_id == "lee_hyun"
        assert "fx-bloque" not in elem.contenido_html
        assert '<span class="dialogo-habla c-texto-lee">' in elem.contenido_html
        assert '<span class="acotacion">—dijo <span class="c-tag c-lee">[ ☕ Lee Hyun ]</span>.</span>' in elem.contenido_html
        assert '<span class="acotacion"> —' not in elem.contenido_html


def test_03_playwright_badge_fx_and_thought_geometry() -> None:
    parser, gen = _crear_parser_y_generador()
    doc = (
        "⟦H:lee_hyun⟧ —Uf... Lo siento.\n\n"
        "⟦H:lee_hyun⟧ —⟦FX:escala-grito+fx-terror+fx-fuego|¡Arde todo!⟧\n\n"
        "⟦P:lee_hyun|Debo mantener la calma en este lugar.⟧\n\n"
        "Recorrió diez *li* (1 *li* equivale a unos 400 metros) y cinco *ja*."
    )
    elems = AuditoriasDOM.ejecutar_auditorias(
        parser.parsear_capitulo(doc, es_tier_gemini=True),
        db_personajes=parser.db_personajes,
    )
    html_doc = gen.compilar_html("Novela Test", "Capítulo 2", elems, parser.db_personajes)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1000, "height": 800})
            page.set_content(html_doc, wait_until="load")
            metrics = page.evaluate(
                """() => {
                    const pDial = document.querySelectorAll('p.linea-dialogo')[0];
                    const pDialFx = document.querySelectorAll('p.linea-dialogo')[1];
                    const acot = pDial.querySelector('.acotacion');
                    const tag = pDial.querySelector('.c-tag');
                    const csTag = getComputedStyle(tag);

                    const rBefore = document.createRange();
                    rBefore.selectNodeContents(acot.firstChild);
                    const rectBefore = rBefore.getBoundingClientRect();

                    const rInner = document.createRange();
                    rInner.selectNodeContents(tag.firstChild);
                    const rectInner = rInner.getBoundingClientRect();

                    const rAfter = document.createRange();
                    rAfter.selectNodeContents(acot.lastChild);
                    const rectAfter = rAfter.getBoundingClientRect();

                    const rectTag = tag.getBoundingClientRect();
                    const fxSpan = pDialFx.querySelector('.fx-dinamico');
                    const csFx = getComputedStyle(fxSpan);

                    const tBadge = document.querySelector('.thought-badge');
                    const csThought = getComputedStyle(tBadge);
                    const thoughtEm = tBadge.parentElement.querySelector('em');
                    const lexEm = document.querySelector('em.enfasis-lexico');

                    return {
                        tagTextIndent: csTag.textIndent,
                        tagFontStyle: csTag.fontStyle,
                        innerOverflowLeftPx: +(rectTag.left - rectInner.left).toFixed(2),
                        collisionGapPx: +(rectTag.left - rectBefore.right).toFixed(2),
                        trailingDotGapPx: +(rectAfter.left - rectTag.right).toFixed(2),
                        fxTextIndent: csFx.textIndent,
                        thoughtMarginLeft: csThought.marginLeft,
                        thoughtTextIndent: csThought.textIndent,
                        thoughtEmColor: getComputedStyle(thoughtEm).color,
                        lexEmColor: getComputedStyle(lexEm).color,
                    };
                }"""
            )
        finally:
            browser.close()

    assert metrics["tagTextIndent"] == "0px"
    assert metrics["tagFontStyle"] == "normal"
    assert metrics["innerOverflowLeftPx"] <= 0.0
    assert metrics["collisionGapPx"] > 0.0
    assert 0.0 <= metrics["trailingDotGapPx"] <= 3.0
    assert metrics["fxTextIndent"] == "0px"
    assert metrics["thoughtMarginLeft"] == "0px"
    assert metrics["thoughtTextIndent"] == "0px"
    assert metrics["thoughtEmColor"] == "rgb(196, 181, 253)"
    assert metrics["lexEmColor"] != "rgb(196, 181, 253)"


def test_04_markdown_short_italics_parentheses_and_contexts() -> None:
    parser, _ = _crear_parser_y_generador()
    doc = (
        "Recorrió diez *li* (1 *li* equivale a unos 400 metros) antes de parar. Lee Hyun miró alrededor.\n\n"
        "Su estatura apenas superaba los cinco *ja* de altura.\n\n"
        "⟦H:lee_hyun⟧ —Recorrió *li* (1 *li* equivale a unos 400 metros) y cinco *ja*.\n\n"
        '<div class="editor-note"><strong>[📏] Nota del Editor:</strong> Un *li* (1 *li* equivale a 400 m) y cinco *ja* <script>alert(1)</script> son medidas clásicas.</div>\n\n'
        '<div class="special-box" data-tema="pergamino">Distancia: diez *li* (1 *li* equivale a 400 m) y cinco *ja*.</div>\n\n'
        "**Manual del Cielo**\n\n"
        "***\n\n"
        "Calculó 2*3 = 6 pasos exactos.\n\n"
        "*Could this be a heart attack?*"
    )
    elems = AuditoriasDOM.ejecutar_auditorias(
        parser.parsear_capitulo(doc, es_tier_gemini=True),
        db_personajes=parser.db_personajes,
    )
    html_narr = elems[0].contenido_html
    assert '<em class="enfasis-lexico">li</em> (1 <em class="enfasis-lexico">li</em> equivale' in html_narr
    assert "thought-badge" not in html_narr
    assert "Lee Hyun miró alrededor." in html_narr

    html_ja = elems[1].contenido_html
    assert '<em class="enfasis-lexico">ja</em>' in html_ja
    assert "*" not in html_ja

    html_dial = elems[2].contenido_html
    assert '<em class="enfasis-lexico">li</em> (1 <em class="enfasis-lexico">li</em> equivale' in html_dial
    assert '<em class="enfasis-lexico">ja</em>' in html_dial
    assert "*" not in html_dial

    html_note = elems[3].contenido_html
    assert 'class="editor-note"' in html_note
    assert '<em class="enfasis-lexico">li</em> (1 <em class="enfasis-lexico">li</em> equivale' in html_note
    assert '<em class="enfasis-lexico">ja</em>' in html_note
    assert "<script>" not in html_note

    html_box = elems[4].contenido_html
    assert 'class="special-box' in html_box
    assert '<em class="enfasis-lexico">li</em> (1 <em class="enfasis-lexico">li</em> equivale' in html_box
    assert '<em class="enfasis-lexico">ja</em>' in html_box

    assert "«Manual del Cielo»" in elems[5].contenido_html
    assert elems[6].tipo == "separador"
    assert "2*3 = 6" in elems[7].contenido_html
    assert "<em>Could this be a heart attack?</em>" in elems[8].contenido_html
