"""
tests/test_v271_fx_flow_scenebreak_and_literal_em.py - Regresión hermética v2.7.1 ($0 COP + Playwright).
Verifica:
1. Frente 1: .fx-dinamico.fx-flujo en prosa/diálogo multipalabra fluye como display:inline sin estirar text-align:justify ni huérfanos `.`, preservando estallidos cortos inline-block y .fx-bloque.
2. Frente 2: Separadores `——` tras ⟦P:...⟧, diálogos, <em>, ilustraciones o editor-note sobreviven e inyectan separador + reinicio POV sin romper Ley 3A ni stacked ⟦H:...⟧ en una línea.
3. Frente 3: <em> literal del LLM se preserva como <em class="enfasis-lexico"> en narrativa/editor-note y se estiliza neutro en narrativa, .editor-note, diálogos y .special-box sin afectar pensamientos púrpuras.
"""

import json
from pathlib import Path
import re

from playwright.sync_api import sync_playwright

from core.auditoria_hooks import registrar_elementos_en_auditoria
from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.fx_estilos_dinamicos import generar_css_efectos_personalizados
from core.generador_html import GeneradorHTML
from core.parser_fx_tokens import _es_fx_flujo_multipalabra
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.validador_auditorias_dom import AuditoriasDOM

BASE_DIR = Path(__file__).resolve().parent.parent
REAL_GLOBAL_DB = BASE_DIR / "global_db"


def _crear_parser_aislado(tmp_path: Path, audit: ColectorAuditoriaCapitulo | None = None) -> tuple[ParserTexto, Path]:
    gdb = tmp_path / "global_db"
    bib = tmp_path / "biblioteca_novelas"
    gdb.mkdir(parents=True, exist_ok=True)
    bib.mkdir(parents=True, exist_ok=True)
    (gdb / "lexico_efectos.json").write_bytes((REAL_GLOBAL_DB / "lexico_efectos.json").read_bytes())
    (gdb / "verbos_dialogo.json").write_bytes((REAL_GLOBAL_DB / "verbos_dialogo.json").read_bytes())
    (gdb / "banco_vinetas_svg.json").write_text(json.dumps({"vinetas": []}), encoding="utf-8")
    (gdb / "falsos_amigos_lexicos.json").write_text(json.dumps({}), encoding="utf-8")
    (gdb / "lexico_efectos_propuestas.json").write_text("[]", encoding="utf-8")
    verbos = json.loads((gdb / "verbos_dialogo.json").read_text(encoding="utf-8"))
    db_p = {
        "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie"], "genero": "M", "color_texto": "#38bdf8"},
        "ji_zhixiu": {"nombre_mostrar": "Ji Zhixiu", "alias": ["Ji Zhixiu"], "genero": "F", "color_texto": "#f472b6"},
        "elena": {"nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F", "color_texto": "#fbbf24"},
    }
    parser = ParserTexto(db_p, {"sitios": {}, "cajas_especiales": {}}, verbos, slug="novela_test", biblioteca_path=bib, audit=audit)
    return parser, gdb


def test_01_fx_flujo_playwright_440_760_y_estallidos_cortos(tmp_path: Path) -> None:
    parser, gdb = _crear_parser_aislado(tmp_path)
    doc = (
        "# Capítulo 14\n\n"
        "Sus ojos agudos y cansados recorrieron todo el local, como si fuera "
        "⟦FX:presion-leonina|un león en reposo inspeccionando su propio territorio⟧.\n\n"
        "Sintió una oleada helada cuando "
        "⟦FX:intencion-asesina|una intención asesina abrumadora recorrió toda la habitación vacía⟧.\n\n"
        "El impacto lanzó chispas tras "
        "⟦FX:escala-grito+fx-terror|¡Bum!⟧.\n\n"
        "⟦FX:escala-colosal+fx-impacto|¡TRUENO!⟧\n\n"
        '⟦PROPUESTA_FX: {"id_efecto":"presion_leonina","clases_aplicar":["fx-presion-leonina"],'
        '"contexto_previo_requerido":["ojos agudos"],"frases_o_palabras_dialogo":["león en reposo"]}⟧'
    )

    assert not _es_fx_flujo_multipalabra("<em>¡Bum!</em>")
    assert not _es_fx_flujo_multipalabra('<span class="x">¡Cuidado ya!</span>')
    assert _es_fx_flujo_multipalabra("un león en reposo inspeccionando su propio territorio")
    css_aura = generar_css_efectos_personalizados([], propuestas=[{"id_efecto": "realeza_aura", "clases_aplicar": ["fx-realeza-aura"]}])
    assert ".fx-realeza-aura { display: inline;" in css_aura

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        elems = AuditoriasDOM.ejecutar_auditorias(parser.parsear_capitulo(doc, es_tier_gemini=True), db_personajes=parser.db_personajes)
        gen = GeneradorHTML(REAL_GLOBAL_DB / "css", {})
        html = gen.compilar_html("Novela", "Capítulo 14", elems, parser.db_personajes)

        assert '<span class="fx-dinamico fx-presion-leonina fx-flujo">un león en reposo inspeccionando su propio territorio</span>' in html
        assert '<span class="fx-dinamico fx-intencion-asesina fx-flujo">una intención asesina abrumadora recorrió toda la habitación vacía</span>' in html
        assert '<span class="fx-dinamico escala-grito fx-terror">¡Bum!</span>' in html
        assert '<div class="fx-bloque escala-colosal fx-impacto" role="presentation">' in html
        assert ".fx-flujo {" not in html

        mediciones = {}
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            try:
                for ancho in (440, 760):
                    page = br.new_page(viewport={"width": ancho, "height": 900})
                    page.set_content(html, wait_until="load")
                    mediciones[ancho] = page.evaluate(
                        """() => {
                            const fxs = Array.from(document.querySelectorAll('span.fx-dinamico.fx-flujo'));
                            const corto = document.querySelector('span.fx-dinamico.escala-grito.fx-terror');
                            const medirFlujo = (s) => {
                                const cs = getComputedStyle(s);
                                const rects = Array.from(s.getClientRects()).map(r => ({x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}));
                                const prevR = document.createRange();
                                prevR.selectNodeContents(s.previousSibling);
                                const prevRects = Array.from(prevR.getClientRects()).map(r => Math.round(r.width));
                                const dotR = document.createRange();
                                dotR.selectNodeContents(s.nextSibling);
                                const dot = dotR.getBoundingClientRect();
                                return {
                                    display: cs.display,
                                    containerW: s.parentElement.clientWidth,
                                    rectCount: rects.length,
                                    prevLastLineW: prevRects.length ? prevRects[prevRects.length - 1] : 0,
                                    dotOrphan: rects.length > 0 && dot.y >= (rects[rects.length - 1].y + rects[rects.length - 1].h - 4),
                                };
                            };
                            return {
                                propuesto: medirFlujo(fxs[0]),
                                estatico: medirFlujo(fxs[1]),
                                cortoDisplay: getComputedStyle(corto).display,
                            };
                        }"""
                    )
                    page.close()
            finally:
                br.close()

        for ancho in (440, 760):
            assert mediciones[ancho]["propuesto"]["display"] == "inline"
            assert mediciones[ancho]["estatico"]["display"] == "inline"
            assert mediciones[ancho]["propuesto"]["prevLastLineW"] < mediciones[ancho]["propuesto"]["containerW"] * 0.85
            assert mediciones[ancho]["propuesto"]["dotOrphan"] is False
            assert mediciones[ancho]["estatico"]["dotOrphan"] is False
            assert mediciones[ancho]["cortoDisplay"] == "inline-block"
        assert mediciones[440]["propuesto"]["prevLastLineW"] < 200
        assert mediciones[440]["propuesto"]["rectCount"] >= 2
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_02_separador_doble_raya_y_cuatro_patrones_preservan_corte(tmp_path: Path) -> None:
    aud = ColectorAuditoriaCapitulo("novela_test", "capitulo_14", "en", "bilingue")
    parser, gdb = _crear_parser_aislado(tmp_path, audit=aud)
    doc = (
        "# Capítulo 14\n\n"
        "⟦P:ji_zhixiu|¡Es sencillamente demasiado admirable!⟧\n\n"
        "——\n\n"
        "Lin Jie estaba ordenando los libros en las estanterías.\n\n"
        "El silencio cayó sobre el local.\n\n"
        "——\n\n"
        "⟦H:lin_jie⟧ —Buenos días —saludó Lin Jie.\n\n"
        "——\n\n"
        "Lin Jie observó la lluvia caer fuera.\n\n"
        "<em>Qué extraño resulta todo esto.</em>\n\n"
        "——\n\n"
        "Elena pensó en el antiguo grimorio.\n\n"
        "⟦ILUSTRACION: Estantería oscura | Librería⟧\n\n"
        "——\n\n"
        '<div class="editor-note"><strong>[🍿] Nota del Editor:</strong> Gran transición.</div>\n\n'
        "——\n\n"
        "—Lin Jie estaba ordenando los libros en su mesa.\n\n"
        "Elena sonrió tranquila. ⟦H:elena⟧ —Seguimos en una línea."
    )

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        elems = AuditoriasDOM.ejecutar_auditorias(parser.parsear_capitulo(doc, es_tier_gemini=True), db_personajes=parser.db_personajes, audit=aud)
        registrar_elementos_en_auditoria(aud, elems)
        reg = aud.construir_registro()

        seps = [e for e in elems if e.tipo == "separador"]
        assert len(seps) == 6
        assert all(t.interlocutores_activos == () for t in reg.traza_elementos if t.tipo_final == "separador")
        # Regla 3A sigue limpiando raya espuria de línea única sin separador previo
        assert any(e.tipo == "parrafo" and e.contenido_raw == "Lin Jie estaba ordenando los libros en su mesa." for e in elems)
        # Marcador ⟦H:...⟧ encadenado en la misma línea sigue dividiendo
        assert any(e.tipo == "dialogo" and "Seguimos en una línea" in e.contenido_html for e in elems)
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def test_03_em_literal_enfasis_lexico_unificado_y_pensamientos_protegidos(tmp_path: Path) -> None:
    parser, gdb = _crear_parser_aislado(tmp_path)
    doc = (
        "# Capítulo 14\n\n"
        "Dio la casualidad de que el ejemplar elegido por Lin Jie era <em>El principito</em>.\n\n"
        "El aire de la calle se sentía frío al anochecer.\n\n"
        "⟦H:lin_jie⟧ —Creo que deberías leer <em>El principito</em> —dijo Lin Jie.\n\n"
        '<div class="special-box">Registro: ejemplar de <em>El principito</em> disponible.</div>\n\n'
        '<div class="editor-note"><strong>[🍿] Nota del Editor:</strong> Nada como ofrecer <em>El principito</em> '
        '<em onclick="alert(1)">malicioso</em> <script>alert(1)</script> para relajar el ambiente.</div>\n\n'
        "⟦P:ji_zhixiu|¡Es sencillamente demasiado admirable!⟧\n\n"
        "<em>¿Acaso podré sobrevivir a esta noche?</em>"
    )

    repositorio_global.inicializar(gdb, force_reload=True)
    try:
        elems = AuditoriasDOM.ejecutar_auditorias(parser.parsear_capitulo(doc, es_tier_gemini=True), db_personajes=parser.db_personajes)
        gen = GeneradorHTML(REAL_GLOBAL_DB / "css", {})
        html = gen.compilar_html("Novela", "Capítulo 14", elems, parser.db_personajes)

        elem_46 = next(e for e in elems if "ejemplar elegido" in e.contenido_raw)
        assert elem_46.metadata.get("pensador_id") is None
        assert "thought-badge" not in elem_46.contenido_html
        assert '<em class="enfasis-lexico">El principito</em>' in elem_46.contenido_html

        dialogos = [e for e in elems if e.tipo == "dialogo"]
        assert len(dialogos) == 1 and "El principito" in dialogos[0].contenido_html

        assert '<em class="enfasis-lexico">El principito</em>' in next(e.contenido_html for e in elems if "Nota del Editor:" in e.contenido_html)
        assert "<script>" not in html and "onclick=" not in html

        with sync_playwright() as pw:
            br = pw.chromium.launch()
            try:
                page = br.new_page(viewport={"width": 900, "height": 900})
                page.set_content(html, wait_until="load")
                colores = page.evaluate(
                    """() => {
                        const baseP = getComputedStyle(document.querySelectorAll('p')[1]).color;
                        const cNarr = getComputedStyle(document.querySelector('p em.enfasis-lexico')).color;
                        const cNota = getComputedStyle(document.querySelector('.editor-note em')).color;
                        const cDial = getComputedStyle(document.querySelector('p.linea-dialogo em')).color;
                        const cCaja = getComputedStyle(document.querySelector('.special-box em')).color;
                        const pBadge = document.querySelector('.thought-badge').parentElement;
                        const cPensP = getComputedStyle(pBadge.querySelector('em')).color;
                        const emSolo = Array.from(document.querySelectorAll('p > em')).pop();
                        const cPensSolo = getComputedStyle(emSolo).color;
                        return { baseP, cNarr, cNota, cDial, cCaja, cPensP, cPensSolo };
                    }"""
                )
            finally:
                br.close()

        assert colores["cNarr"] == colores["baseP"]
        assert colores["cNota"] == get_expected_rgb(colores["cNota"], colores["cPensP"])
        assert colores["cDial"] != colores["cPensP"]
        assert colores["cCaja"] != colores["cPensP"]
        assert colores["cPensP"] == colores["cPensSolo"]
        assert colores["cNarr"] != colores["cPensP"]
    finally:
        repositorio_global.inicializar(REAL_GLOBAL_DB, force_reload=True)


def get_expected_rgb(color_val: str, purple_val: str) -> str:
    assert color_val != purple_val
    return color_val
