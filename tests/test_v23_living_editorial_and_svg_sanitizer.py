"""Pruebas herméticas ($0 COP) para Motor Editorial Vivo (v2.3-A) y Sanitizador XML SVG."""

from __future__ import annotations

import json
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import patch

from core.auditoria_traza import ColectorAuditoriaCapitulo, OrigenAtribucion
from core.compilador_capitulo import ejecutar_compilacion_capitulo
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_diagnostico import diagnosticar_completitud_lote
from core.ia_gemini_prompt import (
    construir_system_instruction_traduccion,
    resolver_max_vinetas_svg,
)
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.sanitizador_svg import MAX_SVG_BYTES, procesar_vinetas_svg_en_texto, sanitizar_svg_contextual
from core.studio_engine import StudioEngine
from core.validador_auditorias_dom import AuditoriasDOM


def test_01_svg_sanitizer_blocks_xxe_xss_size_nodes_and_enforces_cap() -> None:
    # 1. Bloqueos pre-parse: XXE, XML stylesheet, CDATA y >16 KB
    assert sanitizar_svg_contextual('<!DOCTYPE svg><svg viewBox="0 0 10 10"><path d="M0 0"/></svg>') is None
    assert sanitizar_svg_contextual('<!ENTITY x "1"><svg viewBox="0 0 10 10"><path d="M0 0"/></svg>') is None
    assert sanitizar_svg_contextual('<?xml-stylesheet href="a.css"?><svg viewBox="0 0 10 10"><path d="M0 0"/></svg>') is None
    assert sanitizar_svg_contextual('<svg viewBox="0 0 10 10"><![CDATA[x]]><path d="M0 0"/></svg>') is None
    gigante = f'<svg viewBox="0 0 100 100"><path d="M0 0 {"L1 1 " * 3500}"/></svg>'
    assert len(gigante.encode("utf-8")) > MAX_SVG_BYTES
    assert sanitizar_svg_contextual(gigante) is None

    # 2. Bloqueos estructurales: viewBox inválido, >120 nodos, solo <script>/<text>
    assert sanitizar_svg_contextual('<svg><path d="M0 0"/></svg>') is None
    assert sanitizar_svg_contextual('<svg viewBox="0 0 0 10"><path d="M0 0"/></svg>') is None
    nodos_exceso = "".join('<circle cx="5" cy="5" r="1"/>' for _ in range(121))
    assert sanitizar_svg_contextual(f'<svg viewBox="0 0 10 10">{nodos_exceso}</svg>') is None
    assert sanitizar_svg_contextual('<svg viewBox="0 0 100 100"><script>alert(1)</script><text x="1" y="2">Hola</text></svg>') is None

    # 3. Limpieza quirúrgica por lista blanca + scope de IDs en <defs>
    peligroso = (
        '<svg xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 200 100" onload="alert(1)" style="position:fixed">'
        '<defs><linearGradient id="gHero" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#f97316"/><stop offset="100%" stop-color="#1e293b"/>'
        '</linearGradient></defs>'
        '<script>fetch("https://evil.invalid")</script>'
        '<foreignObject><body xmlns="http://www.w3.org/1999/xhtml"><img src="x"/></body></foreignObject>'
        '<image href="https://evil.invalid/a.png" width="10" height="10"/>'
        '<use xlink:href="#otro"/><a href="javascript:alert(1)"><circle cx="5" cy="5" r="2"/></a>'
        '<text x="10" y="20">Titulo prohibido</text>'
        '<path d="M10 80 L100 20 L190 80 Z" fill="url(#gHero)" onclick="evil()" transform="rotate(15) scale(1.1)"/>'
        '<circle cx="100" cy="40" r="12" fill="url(#inexistente)" stroke="javascript:bad"/>'
        '</svg>'
    )
    limpio = sanitizar_svg_contextual(peligroso, indice=0)
    assert limpio is not None
    for prohibido in ("<script", "foreignObject", "<image", "<use", "<a ", "<text", "onload", "onclick", "style=", "javascript:", "evil.invalid", "inexistente"):
        assert prohibido not in limpio
    assert "nv-svg-0-" in limpio
    assert 'fill="url(#nv-svg-0-' in limpio
    assert 'transform="rotate(15) scale(1.1)"' in limpio

    # 4. Enforcement estricto del cupo max_vinetas_por_capitulo
    texto_dos = (
        'Párrafo uno.\n\n'
        '⟦VINETA_SVG: <svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="20" fill="#38bdf8"/></svg>⟧\n\n'
        'Párrafo dos.\n\n'
        '⟦VINETA_SVG: <svg viewBox="0 0 100 100"><rect x="10" y="10" width="80" height="80" fill="#f43f5e"/></svg>⟧'
    )
    out_cero, st_cero = procesar_vinetas_svg_en_texto(texto_dos, max_vinetas=0)
    assert "<figure" not in out_cero
    assert "<svg" not in out_cero
    assert st_cero["aceptadas"] == 0 and st_cero["descartadas_limite"] == 2

    out_uno, st_uno = procesar_vinetas_svg_en_texto(texto_dos, max_vinetas=1)
    assert out_uno.count('class="vineta-escena vineta-solo-imagen"') == 1
    assert 'data-vineta-contextual="1"' in out_uno
    assert "vineta-titulo" not in out_uno and "<figcaption" not in out_uno
    assert st_uno["aceptadas"] == 1 and st_uno["descartadas_limite"] == 1


def test_02_combinable_3layer_fx_whitelist_and_nested_spans() -> None:
    global_dir = Path(__file__).resolve().parent.parent / "global_db"
    repositorio_global.inicializar(global_dir)
    parser = ParserTexto({}, {}, repositorio_global.get_verbos_dialogo())

    raw = (
        "La llama rugió ⟦FX:escala-grito+fx-terror+fx-fuego|¡Arde en silencio!⟧ al instante.\n\n"
        "⟦FX:aura-oscura|Bruma etérea⟧\n\n"
        "⟦FX:clase-invalida+fx-xss|Texto plano protegido⟧\n\n"
        "Sonó ⟦FX:escala-rugido+clase-no-autorizada+fx-sangre|¡Estruendo!⟧ en la sala."
    )
    pre = parser._preprocesar_texto(raw)
    assert '<span class="fx-dinamico escala-grito fx-terror"><span class="fx-fuego">¡Arde en silencio!</span></span>' in pre
    assert "fx-escala-grito" not in pre
    assert '<span class="fx-dinamico fx-aura-oscura">Bruma etérea</span>' in pre
    assert "clase-invalida" not in pre and "fx-xss" not in pre
    assert "Texto plano protegido" in pre
    assert '<span class="fx-dinamico escala-rugido"><span class="fx-sangre">¡Estruendo!</span></span>' in pre


def test_03_dynamic_rule6_expressive_rules_and_svg_completitud() -> None:
    assert PROMPT_SCHEMA_VERSION == "2.5"
    assert resolver_max_vinetas_svg({"compilador": {"max_vinetas_por_capitulo": 2}, "ia": {"max_vinetas_por_capitulo": 0}}) == 2

    sys_cero = construir_system_instruction_traduccion({}, max_notas_editor=0, max_vinetas_svg=0)
    assert "VIÑETAS SVG" not in sys_cero
    assert "<svg viewBox=" not in sys_cero
    assert "NOTAS DE EDITOR: (DESACTIVADAS) PROHIBIDO" in sys_cero
    assert "BLOQUE 1 — FIDELIDAD Y ESTRUCTURA:" in sys_cero
    assert "BLOQUE 2 — VOCES Y PERSONAJES:" in sys_cero
    assert "BLOQUE 3 — DIRECCIÓN EDITORIAL VIVA:" in sys_cero
    assert "DIRECCIÓN DE ESCALA Y FX COMBINABLES (2–4 MOMENTOS)" in sys_cero
    assert "1–5 palabras de alto impacto" in sys_cero
    assert "pensamientos de pánico, terror o conmoción genuina SÍ puedes usar `escala-grito`" in sys_cero
    assert sys_cero.index("escala-grito+fx-terror+fx-fuego") < sys_cero.index("complemento secundario")
    nums_std = re.findall(r"(?m)^(\d+)\.\s+", sys_cero)
    assert nums_std == [str(i) for i in range(1, len(nums_std) + 1)]

    sys_unif = construir_system_instruction_traduccion({}, max_notas_editor=2, max_vinetas_svg=2, incluir_entidades_unificadas=True)
    assert "VIÑETAS SVG CONTEXTUALES (ACTIVAS)" in sys_unif
    assert "(OPCIONAL)" not in sys_unif
    assert "de 1 a 2 viñeta(s)" in sys_unif
    assert "radialGradient" in sys_unif
    assert "de 1 a 2" in sys_unif
    assert "Nota del Editor:</strong>" in sys_unif
    assert "🍿" in sys_unif and "💀" in sys_unif
    nums_unif = re.findall(r"(?m)^(\d+)\.\s+", sys_unif)
    assert nums_unif == [str(i) for i in range(1, len(nums_unif) + 1)]
    assert len(nums_unif) == len(nums_std) + 1

    orig = ("A brave explorer walked across the ancient obsidian bridge under twin pale moons. " * 6).strip()
    prosa = ("Un valiente explorador cruzó el antiguo puente de obsidiana bajo dos lunas pálidas. " * 5).strip()

    valido_svg = prosa + '\n⟦VINETA_SVG: <svg viewBox="0 0 120 80"><path d="M10 70 Q60 10 110 70" stroke="#94a3b8" fill="none"/></svg>⟧'
    assert diagnosticar_completitud_lote(valido_svg, orig) is None
    assert diagnosticar_completitud_lote(
        valido_svg + '\n⟦PROPUESTA_ENTIDAD: {"id":"expl","nombre":"Explorador","tipo":"personaje"}⟧',
        orig,
    ) is None

    truncado_svg = prosa + '\n⟦VINETA_SVG: <svg viewBox="0 0 120 80"><path d="M10 70'
    assert "tag_sin_cerrar" in (diagnosticar_completitud_lote(truncado_svg, orig) or "")

    solo_svg = '⟦VINETA_SVG: <svg viewBox="0 0 120 80"><circle cx="60" cy="40" r="15"/></svg>⟧'
    assert diagnosticar_completitud_lote(solo_svg, orig) == "solo_propuestas_sin_prosa"

    prosa_corta_mas_svg_largo = (
        "Frase corta final. "
        f'⟦VINETA_SVG: <svg viewBox="0 0 120 80"><path d="{"M1 1 " * 180}"/></svg>⟧'
    )
    assert "longitud_insuficiente" in (diagnosticar_completitud_lote(prosa_corta_mas_svg_largo, orig) or "")


def test_04_auditoria3_editor_note_dedup_and_end_to_end_compile(tmp_path: Path) -> None:
    css_vinetas = (Path(__file__).resolve().parent.parent / "global_db" / "css" / "05_contenedores_vinetas.css").read_text(encoding="utf-8")
    assert "figure.vineta-escena.vineta-solo-imagen" in css_vinetas

    el = SimpleNamespace(contenido_html="")
    html_res, _ = AuditoriasDOM._auditar_residuos_y_asteriscos(
        '<p>Sonó ⟦FX:escala-grito+fx-impacto|¡CRAC!⟧ ⟦VINETA_SVG: <svg viewBox="0 0 10 10"><path d="M0 0"/></svg>⟧</p>',
        el,
        {},
    )
    assert "⟦FX:" not in html_res and "⟦VINETA_SVG:" not in html_res
    assert '<span class="fx-dinamico escala-grito fx-impacto">¡CRAC!</span>' in html_res

    base_dir = Path(__file__).resolve().parent.parent
    bib_dir = tmp_path / "biblioteca_novelas"
    cfg_path = tmp_path / "config.json"
    cfg = {
        "paths": {"global_db": "global_db", "biblioteca_novelas": str(bib_dir)},
        "ia": {"provider": "offline", "modo_descubrimiento_entidades": "offline"},
        "compilador": {"max_vinetas_por_capitulo": 1, "max_notas_editor_por_capitulo": 2, "permitir_vinetas_decorativas_genericas": False},
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    eng = StudioEngine(base_dir=base_dir, biblioteca_path=bib_dir, config_path=cfg_path, ejecutar_migraciones=False)
    slug = eng.crear_novela("Editorial V23 Demo", "Fantasía")
    eng.repositorio.guardar_personajes(slug, {
        "elena": {
            "nombre_mostrar": "Elena",
            "alias": ["Elena"],
            "genero": "F",
            "emoji": "🏮",
            "css_alias": "elena",
            "color_texto": "#38bdf8",
            "color_fondo": "rgba(14, 116, 144, 0.35)",
            "color_borde": "rgba(56, 189, 248, 0.45)",
        }
    })
    (bib_dir / slug / "capitulos_crudos" / "capitulo_1.txt").write_text(
        "The cold stone cavern trembled in the dark night as Elena raised her iron lantern and looked into the gloom.\n\n"
        '"Hold steady right now!" Elena shouted while the shadows closed in around them.',
        encoding="utf-8",
    )
    respuesta_mock = (
        "# Capítulo 1\n\n"
        "La caverna tembló cuando Elena alzó su linterna ⟦FX:escala-grito+fx-luz|¡Resplandece!⟧.\n\n"
        '⟦VINETA_SVG: <svg viewBox="0 0 200 120"><rect x="20" y="20" width="160" height="80" fill="#1e293b"/><circle cx="100" cy="60" r="24" fill="#fbbf24"/></svg>⟧\n\n'
        '<div class="editor-note"><strong>[ 🍿 Editor: ]</strong> Nota del Editor: Nadie trae baterías de repuesto a una caverna.</div>\n\n'
        "⟦H:elena⟧ —¡Mantengan la calma! —gritó Elena."
    )
    with patch.object(eng.gestor_ia, "traducir_capitulo_literario", return_value=respuesta_mock):
        res = ejecutar_compilacion_capitulo(eng, slug, "capitulo_1", generar_auditoria=False)

    html_final = res.ruta_html.read_text(encoding="utf-8")
    body_final = html_final.split("<body", 1)[1]
    assert 'class="vineta-escena vineta-solo-imagen"' in body_final
    assert 'data-vineta-contextual="1"' in body_final
    assert "<figcaption>" not in body_final
    assert "vineta-titulo" not in body_final
    assert body_final.count("Nota del Editor:") == 1
    assert '<span class="fx-dinamico escala-grito"><span class="fx-luz">¡Resplandece!</span></span>' in body_final


def test_05_trace_a812da6d_nested_fx_quotes_css_display_and_brief_em_guard() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    global_dir = base_dir / "global_db"
    repositorio_global.inicializar(global_dir)

    css_02 = (global_dir / "css" / "02_badges_escalas.css").read_text(encoding="utf-8")
    css_03 = (global_dir / "css" / "03_efectos_capas_bc.css").read_text(encoding="utf-8")
    assert "display: inline-block;" in css_02
    assert "span.escala-grito" in css_02 and "display: inline !important;" not in css_02
    assert ".fx-grito {\n  display: inline-block;" in css_03.replace("\r\n", "\n")
    assert ".fx-terror {\n  display: inline-block;" in css_03.replace("\r\n", "\n")

    db_p = {
        "elena": {
            "nombre_mostrar": "Elena",
            "alias": ["Elena"],
            "genero": "F",
            "emoji": "🏮",
            "css_alias": "elena",
            "color_texto": "#38bdf8",
        }
    }
    aud = ColectorAuditoriaCapitulo("demo_slug", "capitulo_1", "en", "bilingue")
    parser = ParserTexto(db_p, {}, repositorio_global.get_verbos_dialogo(), audit=aud)
    parser._preparar_alias_personajes()

    texto_test = (
        "⟦H:elena⟧ —No hay salida —susurró Elena mirando el sello.\n\n"
        '⟦P:elena|⟦FX:escala-grito+fx-terror+fx-veneno|¡Oh, no, es una serpiente!⟧ Esto es "crítico".⟧\n\n'
        "Elena observó la grieta de obsidiana y descubrió horrorizada que aquel enemigo sabía <em>volar</em> sobre la muralla.\n\n"
        "<em>¿Acaso podré sobrevivir a esta emboscada?</em>"
    )
    elems = parser.parsear_capitulo(texto_test, es_tier_gemini=True)
    for elem in elems:
        meta = elem.metadata if isinstance(elem.metadata, dict) else {}
        audit_box = meta.get("_audit", {})
        if "serpiente" in (elem.contenido_html or ""):
            assert 'class="fx-dinamico escala-grito fx-terror"' in elem.contenido_html
            assert 'class="fx-veneno"' in elem.contenido_html
            assert "class=«" not in elem.contenido_html
            assert "«crítico»" in elem.contenido_html
        if "sabía" in (elem.contenido_raw or ""):
            assert "thought-badge" not in elem.contenido_html
            assert meta.get("pensador_id") is None
            assert audit_box.get("pensador_id_final") is None
            assert audit_box.get("origen_atribucion") == OrigenAtribucion.SIN_ATRIBUIR
        if "sobrevivir" in (elem.contenido_raw or ""):
            assert audit_box.get("pensador_id_final") == "elena"
            assert audit_box.get("origen_atribucion") == OrigenAtribucion.SOLILOQUIO_POV


def _extraer_bloques_css_top_level(css: str):
    """Extrae bloques de primer nivel (header, body) respetando llaves anidadas."""
    bloques = []
    i = 0
    n = len(css)
    while i < n:
        if css[i:i + 2] == "/*":
            fin_c = css.find("*/", i + 2)
            i = n if fin_c == -1 else fin_c + 2
            continue
        brace = css.find("{", i)
        if brace == -1:
            break
        header = css[i:brace].strip()
        depth = 1
        j = brace + 1
        while j < n and depth > 0:
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
            j += 1
        bloques.append((header, css[brace + 1:j - 1]))
        i = j
    return bloques


def test_06_editor_note_single_header_ssot() -> None:
    from core.ia_circuit_breaker import NotaEditor

    base_dir = Path(__file__).resolve().parent.parent
    global_dir = base_dir / "global_db"
    repositorio_global.inicializar(global_dir)
    verbos = repositorio_global.get_verbos_dialogo()

    variantes = [
        ('<div class="editor-note"><strong>[🦎] Nota del Editor:</strong> Los lagartos no pagan alquiler.</div>', "🦎"),
        ('<div class="editor-note"><strong>[ 🍿 Editor: ]</strong> Los lagartos no pagan alquiler.</div>', "🍿"),
        ('<div class="editor-note">🕵️‍♂️ Nota del Editor: Los lagartos no pagan alquiler.</div>', "🕵️‍♂️"),
        ('<div class="editor-note">Los lagartos no pagan alquiler.</div>', "🍿"),
    ]
    for input_html, emoji in variantes:
        parser = ParserTexto({}, {}, verbos)
        elems = parser.parsear_capitulo(input_html)
        assert len(elems) == 1
        html = elems[0].contenido_html or ""
        assert html.count("Nota del Editor:") == 1
        assert html.count("Editor") == 1
        assert html.count("editor-title") == 1
        assert html.count(emoji) == 1
        assert "Los lagartos no pagan alquiler." in html

    nota_obj_html = NotaEditor(indice_parrafo=0, texto="Hola.", icono="💀").html
    assert nota_obj_html.count("Nota del Editor:") == 1
    assert nota_obj_html.count("💀") == 1

    for css_name in ("04_efectos_dinamicos.css", "04b_cajas_y_bloques.css", "05_contenedores_vinetas.css"):
        css_txt = (global_dir / "css" / css_name).read_text(encoding="utf-8")
        assert (
            re.search(
                r'\.editor-note[^{}]*::?(?:before|after)[^{}]*\{[^}]*content\s*:\s*["\'][^"\']+["\']',
                css_txt,
            )
            is None
        )


def test_07_fx_activos_dynamic_css_visual_contract() -> None:
    from core.fx_catalogo_data import ESTILOS_DINAMICOS_ATOMICOS

    base_dir = Path(__file__).resolve().parent.parent
    css = (base_dir / "global_db" / "css" / "04_efectos_dinamicos.css").read_text(encoding="utf-8")
    assert len(css.splitlines()) <= 350
    assert "prefers-reduced-motion" in css

    bloques = _extraer_bloques_css_top_level(css)
    keyframes_con_transform = set()
    reglas_top = []
    for header, body in bloques:
        if header.startswith("@keyframes"):
            kf_nombre = header.split()[1]
            if "transform" in body:
                keyframes_con_transform.add(kf_nombre)
        elif not header.startswith("@"):
            reglas_top.append((header, body))

    for item in ESTILOS_DINAMICOS_ATOMICOS:
        clase = item["clase"]
        pat_sel = re.compile(rf'\.{re.escape(clase)}(?![a-zA-Z0-9_-])')
        cuerpo = "\n".join(body for header, body in reglas_top if pat_sel.search(header))
        assert "text-shadow" in cuerpo, f"Falta text-shadow en .{clase}"
        assert "animation" in cuerpo, f"Falta animation en .{clase}"
        m_anim = re.search(r'animation\s*:\s*([a-zA-Z0-9_-]+)', cuerpo)
        assert m_anim is not None
        if m_anim.group(1) in keyframes_con_transform:
            assert "display: inline-block" in cuerpo, f"Falta display: inline-block en .{clase}"

    for clase_req in ("fx-intencion-asesina", "fx-susurro-mental", "fx-delirio-protagonista"):
        pat_req = re.compile(rf'\.{re.escape(clase_req)}(?![a-zA-Z0-9_-])')
        cuerpo_req = "\n".join(body for header, body in reglas_top if pat_req.search(header))
        m_req = re.search(r'animation\s*:\s*([a-zA-Z0-9_-]+)', cuerpo_req)
        assert m_req is not None and m_req.group(1) in keyframes_con_transform
        assert "display: inline-block" in cuerpo_req


def test_08_special_box_plain_text_multiline_paragraphs_and_html_idempotency() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    global_dir = base_dir / "global_db"
    repositorio_global.inicializar(global_dir)
    verbos = repositorio_global.get_verbos_dialogo()

    # 1. Forma exacta de 7 avisos en texto plano sin <p>/<br> + FX en línea final (Traza 49f0afc2a063403b)
    caja_plana_7 = (
        '<div class="special-box">\n'
        'Criatura desconocida detectada. Solicitando escaneo…\n\n'
        'Escaneo completado con éxito. El alma y la carne poseen una singularidad particular.\n\n'
        'De acuerdo con la «Ley de Vida Inteligente», se permitirá «sobrevivir» conforme al primer criterio.\n\n'
        'Solicitando compatibilidad genética…\n\n'
        'Compatibilidad genética finalizada. Coincidencia del 12,6 %. Iniciando proyecto.\n\n'
        'Solicitud aprobada; iniciando transformación de especie…\n\n'
        'Objetivo de transformación: criatura mágica... ⟦FX:escala-colosal+fx-revelacion+fx-luz|¡Dragón!⟧\n'
        '</div>'
    )
    parser = ParserTexto({}, {}, verbos)
    elems_7 = AuditoriasDOM.ejecutar_auditorias(parser.parsear_capitulo(caja_plana_7, es_tier_gemini=True), db_personajes={})
    assert len(elems_7) == 1
    assert elems_7[0].tipo == "html_bloque"
    html_7 = elems_7[0].contenido_html
    parrafos_7 = re.findall(r'<p>(.*?)</p>', html_7, re.DOTALL)
    assert len(parrafos_7) == 7
    assert '<span class="fx-dinamico escala-colosal fx-revelacion"><span class="fx-luz">¡Dragón!</span></span>' in parrafos_7[-1]
    assert "⟦FX:" not in html_7
    assert "<p><p>" not in html_7
    assert "<p></p>" not in html_7

    # 2. Cajas hermanas (.system-box, .victoriano-box y .box-content multilínea plano)
    for cls_box in ("system-box", "special-box victoriano-box"):
        raw_sib = f'<div class="{cls_box}">\nLínea uno.\n\nLínea dos.\n</div>'
        elems_sib = ParserTexto({}, {}, verbos).parsear_capitulo(raw_sib, es_tier_gemini=True)
        assert len(re.findall(r'<p>(.*?)</p>', elems_sib[0].contenido_html, re.DOTALL)) == 2

    raw_bc = '<div class="special-box">\n<div class="box-header">Sistema</div>\n<div class="box-content">\nAviso uno.\nAviso dos.\n</div>\n</div>'
    elems_bc = ParserTexto({}, {}, verbos).parsear_capitulo(raw_bc, es_tier_gemini=True)
    assert len(re.findall(r'<p>(.*?)</p>', elems_bc[0].contenido_html, re.DOTALL)) == 2

    # 3. Idempotencia estricta sobre HTML ya estructurado (<p>, <strong>/<em>, <ul><li>) y caja vacía
    caja_con_p = '<div class="special-box">\n<p><strong>Aviso:</strong> Primer bloque.</p>\n<p><em>Segundo</em> bloque.</p>\n</div>'
    elems_p = ParserTexto({}, {}, verbos).parsear_capitulo(caja_con_p, es_tier_gemini=True)
    html_p = elems_p[0].contenido_html
    assert len(re.findall(r'<p>(.*?)</p>', html_p, re.DOTALL)) == 2
    assert "<p><p>" not in html_p and "<p></p>" not in html_p

    caja_con_ul = '<div class="special-box">\n<strong>Registro</strong>\n<ul>\n<li>Ítem A</li>\n<li>Ítem B</li>\n</ul>\n</div>'
    elems_ul = ParserTexto({}, {}, verbos).parsear_capitulo(caja_con_ul, es_tier_gemini=True)
    html_ul = elems_ul[0].contenido_html
    assert "<ul>" in html_ul and "<li>Ítem A</li>" in html_ul
    assert "<p><ul>" not in html_ul and "<p></p>" not in html_ul

    caja_vacia = '<div class="special-box">   \n  </div>'
    elems_vacia = ParserTexto({}, {}, verbos).parsear_capitulo(caja_vacia, es_tier_gemini=True)
    assert "<p></p>" not in elems_vacia[0].contenido_html

    # 4. Contrato CSS para párrafos dentro de .special-box / .system-box / .victoriano-box
    from core.generador_html import GeneradorHTML
    css_04 = (global_dir / "css" / "04_efectos_dinamicos.css").read_text(encoding="utf-8")
    css_04b = (global_dir / "css" / "04b_cajas_y_bloques.css").read_text(encoding="utf-8")
    css_ensamblado = GeneradorHTML.leer_css_base_texto(global_dir / "css")
    assert len(css_04.splitlines()) <= 215
    assert len(css_04b.splitlines()) <= 350
    for target_css in (css_04b, css_ensamblado):
        assert ".system-box p, .special-box p" in target_css
        assert ".system-box p:last-child, .special-box p:last-child" in target_css
        assert ".victoriano-box p" in target_css

