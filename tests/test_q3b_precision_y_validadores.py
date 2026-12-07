"""
tests/test_q3b_precision_y_validadores.py - Regresión hermética de fixes deterministas Q3-B ($0 COP, <= 280 LOC).
"""

import json
from pathlib import Path
from typing import Any, Dict

from core.auditoria_exportador import calcular_metricas_auditoria, renderizar_auditoria_markdown
from core.auditoria_hooks import registrar_elementos_en_auditoria
from core.auditoria_traza import ColectorAuditoriaCapitulo, OrigenAtribucion
from core.ia_atribucion_huerfanos import atribuir_dialogos_huerfanos
from core.ia_terminos_y_cache import GestorTerminosYCache
from core.parser_modelos import ElementoTexto
from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.validador_auditorias_dom import AuditoriasDOM
from core.validador_doble_check import ValidadorDobleCheck


def _db_base() -> Dict[str, Any]:
    return {
        "elena": {"nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F", "emoji": "🗡️", "css_alias": "elena"},
        "marco": {"nombre_mostrar": "Marco", "alias": ["Marco"], "genero": "M", "emoji": "🛡️", "css_alias": "marco"},
        "clara": {"nombre_mostrar": "Clara", "alias": ["Clara"], "genero": "F", "emoji": "📜", "css_alias": "clara"},
    }


def _parser(db: Dict[str, Any], audit: Any = None) -> ParserTexto:
    global_dir = Path(__file__).resolve().parent.parent / "global_db"
    repositorio_global.inicializar(global_dir)
    sitios = {"sitios": {}, "cajas_especiales": {}}
    return ParserTexto(db, sitios, repositorio_global.get_verbos_dialogo(), audit=audit)


def test_01_validador_desfase_estricto_y_ssot_verbos() -> None:
    db = _db_base()
    raw_en = '"One," said Elena. "Two," said Marco. "Three," said Elena.'
    bp = ValidadorDobleCheck.extraer_blueprint_origen(raw_en, db)
    assert len(bp) == 3

    aud = ColectorAuditoriaCapitulo("cronica_test", "cap_1", idioma_detectado="en", modo_validacion="bilingue")
    trad_desfasada = "—Uno.\n\n—Dos."
    res_drift = ValidadorDobleCheck.alinear_y_corregir_traduccion(trad_desfasada, bp, db, texto_crudo=raw_en, audit=aud)
    assert res_drift == trad_desfasada
    reg = aud.construir_registro()
    assert any(d.regla_id == "blueprint_desfase_estricto" and d.accion == "omitido_por_desfase" for d in reg.decisiones_validador)

    # Alineación exacta (drift == 0) + verbo SSOT 'asintió' no debe duplicar '—dijo'
    raw_en_1 = '"Yes," Elena nodded.'
    bp_1 = ValidadorDobleCheck.extraer_blueprint_origen(raw_en_1, db)
    res_ok = ValidadorDobleCheck.alinear_y_corregir_traduccion("—Sí —asintió Elena.", bp_1, db, texto_crudo=raw_en_1)
    assert res_ok == "—Sí —asintió Elena."
    assert "—dijo" not in res_ok


def test_02_supervivencia_tags_especiales_comillas_y_vocativo_estrecho() -> None:
    db = _db_base()
    # Curado de caché preserva ⟦H:id⟧ antes de comillas latinas/inglesas
    curado = GestorTerminosYCache.curar_artefactos_estructura_cache('⟦H:elena⟧ «Nos vamos ahora.»')
    assert "⟦H:elena⟧" in curado

    aud = ColectorAuditoriaCapitulo("cronica_test", "cap_1")
    parser = _parser(db, audit=aud)
    texto = (
        '⟦H:anonimo⟧ —Por aquí, por favor.\n\n'
        '⟦H:elena⟧ «Elena cree que funcionará» —susurró en voz baja.\n\n'
        '⟦H:elena⟧ «Marco, escucha» —agregó sin detenerse.\n\n'
        '⟦H:desconocido⟧ —¿Qué fue ese ruido?\n\n'
        '⟦H:marco⟧ —Marco, ven aquí ahora.'
    )
    elems = parser.parsear_capitulo(texto, es_tier_gemini=True)
    registrar_elementos_en_auditoria(aud, elems)
    trazas = aud.construir_registro().traza_elementos

    # 1) anonimo -> rol anónimo (personaje_id None, es_rol_anonimo True)
    assert elems[0].personaje_id is None and elems[0].metadata.get("es_rol_anonimo") is True
    assert trazas[0].es_rol_anonimo is True and trazas[0].origen_atribucion == OrigenAtribucion.ROL_ANONIMO
    # 2) m_pseudo + ⟦H:elena⟧ y mención no vocativa ('Elena cree...') NO descartan a elena
    assert elems[1].personaje_id == "elena" and trazas[1].gemini_tag_resuelto == "elena"
    assert elems[2].personaje_id == "elena"
    # 3) ⟦H:desconocido⟧ no se marca como no_resuelto y permite fallback contextual
    assert trazas[3].gemini_tag_resuelto == "desconocido" and trazas[3].gemini_tag_descartado_razon is None
    # 4) Vocativo directo real ('Marco, ven aquí') sí veta ⟦H:marco⟧ y registra motivo
    assert trazas[4].gemini_tag_descartado_razon == "vocativo_directo_en_habla"


def test_03_listas_guion_y_huerfanos_multihablante_sin_fallback_ciego() -> None:
    db = _db_base()
    parser = _parser(db)
    texto_lista = "Bitácora de campo:\n\n—Fecha de registro.\n\n—Nivel: 3.\n\n—Variedad sembrada."
    elems_p = parser.parsear_capitulo(texto_lista)
    assert all(e.tipo == "parrafo" and e.personaje_id is None for e in elems_p)

    # También atribuir_dialogos_huerfanos debe ignorar ítems de lista y no usar next(iter(db)) cuando len(db) > 1
    bullet = ElementoTexto(tipo="dialogo", contenido_raw="—Fecha de inspección.", contenido_html='<p class="linea-dialogo">—<span class="dialogo-habla">Fecha de inspección.</span></p>')
    huerfano = ElementoTexto(tipo="dialogo", contenido_raw="—Adelante.", contenido_html='<p class="linea-dialogo">—<span class="dialogo-habla">Adelante.</span></p>')
    res_h = atribuir_dialogos_huerfanos([bullet, huerfano], db)
    assert res_h[0].personaje_id is None and res_h[1].personaje_id is None

    # Escena de 3+ interlocutores no debe encerrar al huérfano en alternancia binaria rígida [0]/[1]
    d1 = ElementoTexto(tipo="dialogo", contenido_raw="—Hola.", contenido_html="<p>—Hola.</p>", personaje_id="elena")
    d2 = ElementoTexto(tipo="dialogo", contenido_raw="—Buenas.", contenido_html="<p>—Buenas.</p>", personaje_id="marco")
    d3 = ElementoTexto(tipo="dialogo", contenido_raw="—Saludos.", contenido_html="<p>—Saludos.</p>", personaje_id="clara")
    d4 = ElementoTexto(tipo="dialogo", contenido_raw="—Continuemos.", contenido_html="<p>—Continuemos.</p>", personaje_id=None)
    res_3 = atribuir_dialogos_huerfanos([d1, d2, d3, d4], db)
    assert res_3[3].personaje_id is None


def test_04_dom_audits_alcance_escenico() -> None:
    db = _db_base()  # elena (F), marco (M), clara (F)
    # 4a: Con >2 personajes en db_personajes, usa hablante reciente de escena antes que None
    d_elena = ElementoTexto(tipo="dialogo", contenido_raw="—Hola.", contenido_html='<p class="linea-dialogo">—<span class="dialogo-habla c-texto-elena">Hola.</span></p>', personaje_id="elena")
    d_voc = ElementoTexto(tipo="dialogo", contenido_raw="—Maestro Marco, mire esto.", contenido_html='<p class="linea-dialogo">—<span class="dialogo-habla c-texto-marco">Maestro Marco, mire esto.</span></p>', personaje_id="marco")
    # 4b: Clara NO está en la escena; solo Marco y Elena están en los elementos -> Audit 4b no puede asignar a clara aunque esté en db_personajes
    p_fem_fuera = ElementoTexto(tipo="parrafo", contenido_raw="<em>Estoy segura.</em>", contenido_html='<p><span class="thought-badge c-marco">[ 💭 Marco ]</span> <em>Estoy segura.</em></p>', metadata={"es_narracion": True, "pensador_id": "marco"})
    res_no_f = AuditoriasDOM.ejecutar_auditorias([ElementoTexto(tipo="dialogo", contenido_raw="—¡Vamos!", contenido_html='<p class="linea-dialogo">—<span class="dialogo-habla c-texto-marco">¡Vamos!</span></p>', personaje_id="marco"), p_fem_fuera], db_personajes=db)
    assert res_no_f[1].metadata["pensador_id"] == "marco"

    res_4a = AuditoriasDOM.ejecutar_auditorias([d_elena, d_voc], db_personajes=db)
    assert res_4a[1].personaje_id == "elena"


def test_05_cierre_puntos_ciegos_pov_y_subreglas() -> None:
    db = _db_base()
    aud = ColectorAuditoriaCapitulo("cronica_test", "cap_1")
    parser = _parser(db, audit=aud)
    texto = (
        "Elena observó la puerta cerrada.\n\n"
        "<em>¿Será una trampa?</em> Marco levantó su escudo.\n\n"
        "«No podemos quedarnos aquí», pensó Elena mientras retrocedía.\n\n"
        "Ella sonrió con calma."
    )
    elems = parser.parsear_capitulo(texto)
    registrar_elementos_en_auditoria(aud, elems)
    reg = aud.construir_registro()
    parrafos = [e for e in reg.traza_elementos if e.tipo_final == "parrafo"]
    assert parrafos and all(e.pov_despues is not None for e in parrafos)
    assert any(d.capa == "sincronizador_pov" for d in reg.decisiones_validador)


def test_06_metricas_na_y_purga_residuales() -> None:
    col = ColectorAuditoriaCapitulo("cronica_test", "cap_1")
    col.registrar_etapa("entrada", 0.0, 1.0)
    reg = col.construir_registro()
    m = calcular_metricas_auditoria(reg)
    assert m["tag_survival_rate"] is None
    assert m["gemini_tag_discard_rate"] is None
    md = renderizar_auditoria_markdown(reg, metricas=m)
    assert "| `tag_survival_rate` | `N/A` |" in md
    assert "| `gemini_tag_discard_rate` | `N/A` |" in md

    root = Path(__file__).resolve().parent.parent
    txt_trad = (root / "core" / "motor_traduccion.py").read_text(encoding="utf-8")
    txt_cache = (root / "core" / "ia_terminos_y_cache.py").read_text(encoding="utf-8")
    assert "Corpse Devouring Sect" not in txt_trad
    assert "Rites" not in txt_trad
    assert "sabidur" not in txt_cache
