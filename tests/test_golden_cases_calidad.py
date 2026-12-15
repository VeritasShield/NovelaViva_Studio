"""
tests/test_golden_cases_calidad.py - Suite Golden Cases Q3-C ($0 COP, 100% hermética).
Bloquea contra regresiones los 10 contratos transversales de observabilidad y precisión Q1-Q3.
"""

import asyncio
import json
from pathlib import Path
from typing import Any, Dict, List
import pytest

from core.auditoria_exportador import calcular_metricas_auditoria, renderizar_auditoria_markdown
from core.auditoria_hooks import registrar_elementos_en_auditoria
from core.auditoria_traza import ColectorAuditoriaCapitulo, OrigenAtribucion
from core.ia_atribucion_huerfanos import atribuir_dialogos_huerfanos
from core.ia_circuit_breaker import CircuitBreaker
from core.ia_cliente_gemini import async_descubrir_entidades_gemini
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_prompt import formatear_micro_glosario_estructurado
from core.ia_terminos_y_cache import GestorTerminosYCache
from core.parser_modelos import ElementoTexto
from core.sanitizador_literario import SanitizadorLiterario
from core.validador_auditorias_dom import AuditoriasDOM
from core.validador_doble_check import ValidadorDobleCheck
from tests.fixtures_golden_cases import (
    DB_CAST_BASE,
    DB_SITIOS_BASE,
    GC01_GEMINI_MOCK,
    GC01_RAW_EN,
    GC01_RAW_ES,
    GC03_POV_RAW_ES,
    GC07_DRIFT_RAW_EN,
    GC07_DRIFT_TRANSLATED_29,
    GC08_LEDGER_RAW_ES,
    GC10_BATCH_1,
    GC10_BATCH_2,
    GC10_RAW_EN,
    FakeGeminiResponse,
    crear_engine_golden,
    crear_parser_golden,
)


def test_gc01_dialogo_rapido_2_hablantes_es_y_en(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """GC-01: Ping-pong continuo en ES + 100% supervivencia de ⟦H:id⟧ en EN sin falsos vetos vocativos."""
    engine_es, slug_es = crear_engine_golden(tmp_path / "es", gemini=False)
    res_es = engine_es.compilar_capitulo(slug_es, "cap_es", texto_crudo=GC01_RAW_ES, generar_auditoria=True)
    assert res_es.ruta_auditoria is not None
    aud_es = json.loads(res_es.ruta_auditoria.read_text(encoding="utf-8"))
    dials_es = [el for el in aud_es["traza_elementos"] if el["tipo_final"] == "dialogo"]
    assert [d["personaje_id_final"] for d in dials_es] == ["elena", "marco", "elena", "marco", "elena"]
    assert any(d["origen_atribucion"] == "ping_pong" for d in dials_es[2:])

    engine_en, slug_en = crear_engine_golden(tmp_path / "en", gemini=True, api_key="AIza" + "SyDummyGoldenGC01")
    cap_en = engine_en.biblioteca_path / slug_en / "capitulos_crudos" / "cap_en.txt"
    cap_en.write_text(GC01_RAW_EN, encoding="utf-8")

    async def _no_pacing(*_: object, **__: object) -> None:
        return None

    monkeypatch.setattr("core.ia_cliente_gemini.esperar_pacing_clave", _no_pacing)
    monkeypatch.setattr("aiohttp.ClientSession.post", lambda *a, **kw: FakeGeminiResponse(200, {
        "candidates": [{"content": {"parts": [{"text": GC01_GEMINI_MOCK}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 35, "totalTokenCount": 75},
    }))
    res_en = engine_en.compilar_capitulo(slug_en, "cap_en", generar_auditoria=True, forzar_re_traduccion=True)
    assert res_en.ruta_auditoria is not None
    aud_en = json.loads(res_en.ruta_auditoria.read_text(encoding="utf-8"))
    assert aud_en["metricas_calidad"]["tag_survival_rate"] == 1.0
    assert aud_en["metricas_calidad"]["gemini_tag_discard_rate"] == 0.0
    assert aud_en["metricas_calidad"]["vocative_veto_rate"] == 0.0


def test_gc02_escena_3_hablantes_no_binaria_y_huerfanos() -> None:
    """GC-02: Escena con 3+ hablantes preserva ⟦H:id⟧ sin candado binario [0]/[1] ni fallback ciego."""
    db_3 = {k: dict(v) for k, v in DB_CAST_BASE.items() if k in ("elena", "marco", "sora")}
    parser = crear_parser_golden(db_3)
    elems = parser.parsear_capitulo(
        "⟦H:elena⟧ —Revisen el ala oeste.\n\n"
        "⟦H:marco⟧ —El mapa está listo.\n\n"
        "⟦H:sora⟧ —Veo luces en la torre.\n\n"
        "—Mantengan la guardia.",
        es_tier_gemini=True,
    )
    dials = [e for e in elems if e.tipo == "dialogo"]
    assert [d.personaje_id for d in dials[:3]] == ["elena", "marco", "sora"]

    orphan_only = [
        ElementoTexto(tipo="dialogo", contenido_raw="—Buenos días.", contenido_html="<p>—Buenos días.</p>", personaje_id="elena"),
        ElementoTexto(tipo="dialogo", contenido_raw="—Conforme.", contenido_html="<p>—Conforme.</p>", personaje_id="marco"),
        ElementoTexto(tipo="dialogo", contenido_raw="—Entendido.", contenido_html="<p>—Entendido.</p>", personaje_id="sora"),
        ElementoTexto(tipo="dialogo", contenido_raw="—Avancemos.", contenido_html="<p>—Avancemos.</p>", personaje_id=None),
    ]
    res_h = atribuir_dialogos_huerfanos(orphan_only, db_3)
    assert res_h[3].personaje_id is None


def test_gc03_salto_abrupto_pov_y_separador_escena() -> None:
    """GC-03: Salto de POV tras *** reinicia interlocutores y traza transición POV completa."""
    aud = ColectorAuditoriaCapitulo("golden_gc03", "cap_3")
    parser = crear_parser_golden(audit=aud)
    elems = parser.parsear_capitulo(GC03_POV_RAW_ES)
    registrar_elementos_en_auditoria(aud, elems)
    reg = aud.construir_registro()

    separadores = [e for e in reg.traza_elementos if e.tipo_final == "separador"]
    assert len(separadores) == 1 and separadores[0].interlocutores_activos == ()
    pensamientos = [e for e in elems if e.metadata and e.metadata.get("es_pensamiento") or (e.contenido_html and "thought-badge" in e.contenido_html)]
    assert any(p.metadata.get("pensador_id") == "elena" for p in pensamientos)
    assert any("marco" in (e.pov_despues or "") for e in reg.traza_elementos if e.tipo_final == "parrafo")
    assert any(d.capa == "sincronizador_pov" for d in reg.decisiones_validador)


def test_gc04_pensamientos_indirectos_p_vs_enfasis_em_y_audit_4b() -> None:
    """GC-04: ⟦P:marco|...⟧ y Audit 4b escénico nunca asignan a Valeria (fuera de escena); <em> breve queda libre."""
    db_sub = {k: dict(v) for k, v in DB_CAST_BASE.items() if k in ("marco", "valeria")}
    parser = crear_parser_golden(db_sub)
    elems = parser.parsear_capitulo(
        "Marco levantó la vista.\n\n"
        "⟦P:marco|No debo soltar el escudo pase lo que pase.⟧\n\n"
        "El puente estaba <em>completamente</em> vacío aquella tarde."
    )
    assert any("thought-badge" in e.contenido_html and "Marco" in e.contenido_html for e in elems)
    p_enfasis = elems[-1]
    assert '<em class="enfasis-lexico">completamente</em>' in p_enfasis.contenido_html and "thought-badge" not in p_enfasis.contenido_html

    d_esc = ElementoTexto(tipo="dialogo", contenido_raw="—Firme.", contenido_html='<p class="linea-dialogo">—<span class="dialogo-habla c-marco">Firme.</span></p>', personaje_id="marco")
    p_amb = ElementoTexto(tipo="parrafo", contenido_raw="<em>Estoy lista.</em>", contenido_html='<p><span class="thought-badge c-marco">[ 💭 Marco ]</span> <em>Estoy lista.</em></p>', metadata={"es_narracion": True, "pensador_id": "marco"})
    res_4b = AuditoriasDOM.ejecutar_auditorias([d_esc, p_amb], db_personajes=db_sub)
    assert res_4b[1].metadata["pensador_id"] == "marco"


def test_gc05_apodos_alias_y_descubrimiento_tardio_multiventana(monkeypatch: pytest.MonkeyPatch) -> None:
    """GC-05: Muestreo multi-ventana cubre >5,000 chars y micro-glosario resuelve alias deterministamente."""
    p1 = "La Capitana revisó la Torre Central al amanecer. " * 70
    p2 = "El Cronista anotó el relevo de la guardia sur. " * 70
    p3 = "Cerca del cierre apareció Kaelen Voss con una brújula de bronce. " * 25
    texto_largo = f"{p1}\n\n{p2}\n\n{p3}"
    assert texto_largo.index("Kaelen Voss") > 6500

    conocidos = {f"Registro_{i:03d}" for i in range(72)} | {"Capitana", "Cronista"}
    prompts_enviados: List[str] = []

    async def _no_pacing(*_: object, **__: object) -> None:
        return None

    def _fake_post(self: Any, url: str, **kwargs: Any) -> FakeGeminiResponse:
        prompts_enviados.append((kwargs.get("json") or {})["contents"][0]["parts"][0]["text"])
        return FakeGeminiResponse(200, {"candidates": [{"content": {"parts": [{"text": "[]"}]}}]})

    monkeypatch.setattr("core.ia_cliente_gemini.esperar_pacing_clave", _no_pacing)
    monkeypatch.setattr("aiohttp.ClientSession.post", _fake_post)

    tpl = {"descubrir_entidades": "Conocidos: {conocidos_json}\n\nTexto:\n{texto}"}
    asyncio.run(async_descubrir_entidades_gemini(texto_largo, conocidos, DB_CAST_BASE, CircuitBreaker(), ["k_gc5"], "gemini-3-flash-preview", {}, tpl))
    asyncio.run(async_descubrir_entidades_gemini(texto_largo, set(conocidos), DB_CAST_BASE, CircuitBreaker(), ["k_gc5"], "gemini-3-flash-preview", {}, tpl))
    assert prompts_enviados[0] == prompts_enviados[1]
    assert "Kaelen Voss" in prompts_enviados[0]

    bloque, meta = formatear_micro_glosario_estructurado("La Capitana habló con el Cronista en la Torre Central.", DB_CAST_BASE, DB_SITIOS_BASE)
    assert "- id=elena | nombre=Elena | genero=F | alias=Elena, Capitana |" in bloque
    assert "- id=marco | nombre=Marco | genero=M | alias=Marco, Cronista |" in bloque
    assert "torre_central" in meta["sitios"]


def test_gc06_tags_especiales_anonimo_desconocido_y_comillas() -> None:
    """GC-06: ⟦H:anonimo⟧, ⟦H:desconocido⟧ y ⟦H:id⟧ ante «/“/\" sobreviven curación y m_pseudo."""
    for cita in ('⟦H:elena⟧ «Nos movemos ya.»', '⟦H:elena⟧ "Nos movemos ya."', '⟦H:elena⟧ “Nos movemos ya.”'):
        assert cita in GestorTerminosYCache.curar_artefactos_estructura_cache(cita)

    aud = ColectorAuditoriaCapitulo("golden_gc06", "cap_6")
    parser = crear_parser_golden(audit=aud)
    elems = parser.parsear_capitulo(
        "⟦H:anonimo⟧ —Abran paso en la entrada.\n\n"
        "⟦H:elena⟧ «Elena piensa seguir adelante» —murmuró sin detenerse.\n\n"
        "⟦H:desconocido⟧ —¿Quién apagó las antorchas?\n\n"
        "Marco sonrió tranquilo.",
        es_tier_gemini=True,
    )
    registrar_elementos_en_auditoria(aud, elems)
    trazas = aud.construir_registro().traza_elementos

    assert elems[0].personaje_id is None and elems[0].metadata.get("es_rol_anonimo") is True
    assert trazas[0].es_rol_anonimo is True and trazas[0].origen_atribucion == OrigenAtribucion.ROL_ANONIMO
    assert elems[1].personaje_id == "elena" and trazas[1].gemini_tag_resuelto == "elena"
    assert trazas[2].gemini_tag_resuelto == "desconocido" and trazas[2].gemini_tag_descartado_razon is None
    assert "desconocido" not in parser.dialogo_nlp.interlocutores_activos


def test_gc07_desfase_citas_en_es_estricto_y_verbos_ssot() -> None:
    """GC-07: Desfase 1/30 omite blueprint completo; drift == 0 con verbos SSOT evita doble '—dijo'."""
    bp = ValidadorDobleCheck.extraer_blueprint_origen(GC07_DRIFT_RAW_EN, DB_CAST_BASE)
    assert len(bp) == 30
    aud = ColectorAuditoriaCapitulo("golden_gc07", "cap_7", idioma_detectado="en", modo_validacion="bilingue")
    salida_drift = ValidadorDobleCheck.alinear_y_corregir_traduccion(GC07_DRIFT_TRANSLATED_29, bp, DB_CAST_BASE, texto_crudo=GC07_DRIFT_RAW_EN, audit=aud)
    assert salida_drift == GC07_DRIFT_TRANSLATED_29
    reg = aud.construir_registro()
    assert any(d.regla_id == "blueprint_desfase_estricto" and d.accion == "omitido_por_desfase" for d in reg.decisiones_validador)

    en_exact = '"Fine," Elena nodded. "Agreed," Marco added.'
    es_exact = "—Bien —asintió Elena.\n\n—De acuerdo —agregó Marco."
    bp_exact = ValidadorDobleCheck.extraer_blueprint_origen(en_exact, DB_CAST_BASE)
    res_exact = ValidadorDobleCheck.alinear_y_corregir_traduccion(es_exact, bp_exact, DB_CAST_BASE, texto_crudo=en_exact)
    assert res_exact == es_exact and "—dijo" not in res_exact


def test_gc08_listas_guion_no_dialogo_sin_fallback_protagonista(tmp_path: Path) -> None:
    """GC-08: Ítems con raya no dialogales nunca se emiten como diálogo ni se atribuyen al protagonista."""
    db_prot = dict(DB_CAST_BASE)
    db_prot["elena"] = {**DB_CAST_BASE["elena"], "es_protagonista_1ra_persona": True}
    engine, slug = crear_engine_golden(tmp_path, gemini=False, db_personajes=db_prot)
    res = engine.compilar_capitulo(slug, "cap_8", texto_crudo=GC08_LEDGER_RAW_ES, generar_auditoria=True)
    assert res.ruta_auditoria is not None
    aud = json.loads(res.ruta_auditoria.read_text(encoding="utf-8"))
    assert [e for e in aud["traza_elementos"] if e["tipo_final"] == "dialogo"] == []
    assert all(e["personaje_id_final"] is None for e in aud["traza_elementos"] if "Fecha de registro" in e["raw_excerpt"] or "Nivel: 4" in e["raw_excerpt"])


def test_gc09_system_instruction_cache_versionada_na_y_telemetria_sin_apikey(tmp_path: Path) -> None:
    """GC-09: Caché legada sin api_key reporta cache_schema_stale, N/A en métricas y origen cache_gemini."""
    cfg_real = Path(__file__).resolve().parent.parent / "config.json"
    cfg_hash_pre = cfg_real.read_bytes() if cfg_real.exists() else None

    engine, slug = crear_engine_golden(
        tmp_path,
        gemini=True,
        api_key="",
        prompt_tpl='Traduce.\n{glosario}\n6. VIÑETAS SVG: <figure><svg viewBox="0 0 100 100"></svg></figure>\n{texto}',
    )
    from core.ia_gemini_prompt import construir_system_instruction_traduccion
    sys_txt = construir_system_instruction_traduccion(engine.gestor_ia.prompts)
    assert "VIÑETAS SVG" not in sys_txt and "<svg viewBox=" not in sys_txt

    raw_en = '# Chapter 9: Archive\n\nElena looked at the stone door before they left and said, "Stay close."'
    (engine.biblioteca_path / slug / "capitulos_crudos" / "cap_9.txt").write_text(raw_en, encoding="utf-8")
    seg = SanitizadorLiterario.segmentar_bloques_narrativos(SanitizadorLiterario.limpiar_ruido_scraper(raw_en))
    h_cap = engine.gestor_ia.calcular_hash_traduccion(seg)
    cache_dir = engine.biblioteca_path / slug / ".cache_traduccion"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{h_cap}_gemini.json"
    cache_file.write_text(json.dumps({"tier": "gemini", "hash": h_cap, "texto_traducido": "# Capítulo 9: Archivo\n\n—Manténganse cerca."}), encoding="utf-8")

    res_stale = engine.compilar_capitulo(slug, "cap_9", generar_auditoria=True)
    assert res_stale.reporte_traduccion["proveedor_usado"] == "gemini_cache"
    assert res_stale.diagnostico_motor["origen_traduccion"] == "cache_gemini"
    assert res_stale.ruta_auditoria is not None
    aud_stale = json.loads(res_stale.ruta_auditoria.read_text(encoding="utf-8"))
    md_stale = res_stale.ruta_auditoria.with_suffix(".md").read_text(encoding="utf-8")
    assert aud_stale["llamadas_ia"][0]["cache_schema_stale"] is True
    assert aud_stale["metricas_calidad"]["tag_survival_rate"] is None
    assert "| `tag_survival_rate` | `N/A` |" in md_stale

    engine.repositorio.guardar_traduccion_cache(slug, h_cap, "# Capítulo 9: Archivo\n\n⟦H:elena⟧ —Manténganse cerca —dijo Elena.", tier="gemini")
    assert json.loads(cache_file.read_text(encoding="utf-8"))["prompt_schema_version"] == PROMPT_SCHEMA_VERSION
    if cfg_hash_pre is not None:
        assert cfg_real.read_bytes() == cfg_hash_pre


def test_gc10_fx_capas_abc_auditoria_seguridad_y_retencion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """GC-10: FX Capas A/B/C + onomatopeya + ⟦FX:⟧, poda max_retencion y cero fugas de secretos."""
    clave_sec = "AIza" + "SySecretGoldenLeak99887766"
    engine, slug = crear_engine_golden(tmp_path, gemini=True, api_key=clave_sec, max_retencion=2)
    (engine.biblioteca_path / slug / "capitulos_crudos" / "cap_10.txt").write_text(GC10_RAW_EN, encoding="utf-8")

    async def _no_pacing(*_: object, **__: object) -> None:
        return None

    monkeypatch.setattr("core.ia_cliente_gemini.esperar_pacing_clave", _no_pacing)
    monkeypatch.setattr(engine.gestor_ia, "dividir_en_lotes", lambda txt, max_chars=30000: [txt[:len(txt) // 2], txt[len(txt) // 2:]])
    idx = {"n": 0}

    def _fake_post(self: Any, url: str, **kwargs: Any) -> FakeGeminiResponse:
        resp_txt = GC10_BATCH_1 if idx["n"] % 2 == 0 else GC10_BATCH_2
        idx["n"] += 1
        return FakeGeminiResponse(200, {
            "candidates": [{"content": {"parts": [{"text": resp_txt}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 55, "candidatesTokenCount": 45, "totalTokenCount": 100},
        })

    monkeypatch.setattr("aiohttp.ClientSession.post", _fake_post)

    res = None
    for _ in range(3):
        res = engine.compilar_capitulo(slug, "cap_10", generar_auditoria=True, forzar_re_traduccion=True)
    assert res is not None and res.ruta_auditoria is not None

    aud_dir = engine.biblioteca_path / slug / ".auditoria" / "cap_10"
    jsons = sorted(p.stem for p in aud_dir.glob("*.json"))
    mds = sorted(p.stem for p in aud_dir.glob("*.md"))
    assert len(jsons) == 2 and jsons == mds

    aud_json_txt = res.ruta_auditoria.read_text(encoding="utf-8")
    aud_md_txt = res.ruta_auditoria.with_suffix(".md").read_text(encoding="utf-8")
    assert clave_sec not in aud_json_txt and clave_sec not in aud_md_txt
    assert "?key=" not in aud_json_txt and "?key=" not in aud_md_txt

    aud_data = json.loads(aud_json_txt)
    assert len(aud_data["system_instructions"]) == 1
    assert any(el.get("efectos_capa_c") or el.get("efectos_capa_ab") for el in aud_data["traza_elementos"])
    assert any(el.get("onomatopeya_aplicada") for el in aud_data["traza_elementos"])
