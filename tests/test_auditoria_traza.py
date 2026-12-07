"""
tests/test_auditoria_traza.py - Suite hermética de Audit Trace (Q1-A, <= 260 LOC).
Valida redacción de secretos, DRY de system_instruction, lock único sin deadlocks y aislamiento de escáneres.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
from typing import Dict
import pytest

from core.auditoria_exportador import (
    calcular_metricas_auditoria,
    persistir_auditoria_atomica,
    renderizar_auditoria_markdown,
)
from core.auditoria_redaccion import REDACTION_TOKEN, huella_secreto, redactar_secretos
from core.auditoria_traza import (
    ColectorAuditoriaCapitulo,
    ColectorAuditoriaNulo,
    OrigenAtribucion,
    TrazaElementoNarrativo,
    crear_colector_auditoria,
    resolver_auditoria_habilitada,
)
from core.navegacion_capitulos import obtener_vecinos_capitulo
from core.seguridad_rutas import RutaInseguraError, _normalizar_prefijo_win, resolver_ruta_segura
from core.studio_engine import StudioEngine
from ui.api.novelas_metricas import calcular_resumen_disco


_MOCK_KEY_PROMPT = "AIza" + "SyDummySecretValue1234567890abcd"
_MOCK_KEY_MD = "AIza" + "SyMarkdownSecretLeak1234567890"
_MOCK_KEY_A = "AIza" + "SySecretKeyABCDEF1234567890XYZ"


def _construir_traza_muestra(slug: str = "cronica_prueba", cap: str = "capitulo_1") -> ColectorAuditoriaCapitulo:
    col = ColectorAuditoriaCapitulo(slug, cap, idioma_detectado="en", modo_validacion="bilingue")
    sys_prompt = "Sistema editorial NovelaViva: usar ⟦H:id⟧ y ⟦P:id|texto⟧."
    for lote in range(2):
        col.registrar_llamada_ia(
            operacion="traduccion_lote", lote_index=lote, lotes_total=2, proveedor="gemini",
            modelo_solicitado="gemini-3-flash-preview", modelo_efectivo="gemini-2.5-flash",
            key_slot_index=0, cache_hit=False, cache_hash="abc123def456",
            es_fallback=(lote == 1), motivo_fallback="429" if lote == 1 else None,
            usage_metadata={"prompt_tokens": 100, "candidates_tokens": 80, "thoughts_tokens": 0, "total_tokens": 180},
            system_instruction=sys_prompt,
            prompt_usuario=f"URL https://api.ejemplo.test/v1?key={_MOCK_KEY_PROMPT}",
            micro_glosario_inyectado={"elena": "Elena"},
            respuesta_cruda="⟦H:elena⟧ —Hola. Authorization: Bearer SuperSecretTokenValue99",
            tags_detectados_raw={"H": 1},
        )
    col.registrar_etapa("validador_doble_check", 10.0, 2.5, delta_stats={"citas_blueprint_en": 4, "lineas_dialogo_es": 5})
    col.registrar_advertencia(f"Fallo en endpoint ?key={_MOCK_KEY_MD}")
    col.registrar_decision_validador("auditorias_dom", "auditoria_3_residuo", 1, "modificado", "⟦H:x⟧", "", "Residuo limpiado")
    col.registrar_decision_validador("auditorias_dom", "auditoria_4a_vocativo", 2, "rechazado", "Marco", "", "Veto vocativo")
    col.registrar_elemento(TrazaElementoNarrativo(0, "dialogo", "dialogo", "—Hola.", "⟦H:elena⟧", "elena", None, "elena", None, OrigenAtribucion.GEMINI_TAG))
    col.registrar_elemento(TrazaElementoNarrativo(1, "dialogo", "dialogo", "—¿Qué?", "⟦H:marco⟧", None, "vetado", None, None, OrigenAtribucion.SIN_ATRIBUIR, efectos_capa_ab=("fx-grito", "escala-fuerte")))
    col.registrar_elemento(TrazaElementoNarrativo(2, "dialogo", "dialogo", "—Oye.", None, None, None, "marco", None, OrigenAtribucion.HUERFANO_ALTERNANCIA))
    col.registrar_elemento(TrazaElementoNarrativo(3, "parrafo", "parrafo", "Elena caminó.", None, None, None, None, "elena", OrigenAtribucion.SOLILOQUIO_POV, pov_antes="elena", pov_despues="elena"))
    col.registrar_elemento(TrazaElementoNarrativo(4, "parrafo", "parrafo", "Marco pensó.", None, None, None, None, "marco", OrigenAtribucion.SOLILOQUIO_POV, pov_antes="elena", pov_despues="marco", efectos_capa_c=("fx-sangre",)))
    return col


def test_01_redaccion_secretos_y_cero_leaks(tmp_path: Path) -> None:
    secret_a = _MOCK_KEY_A
    secret_b = "tok_ultra_secreto_987654321"
    payload = {
        "api_key": secret_a,
        "key": secret_a,
        "key_slot_index": 2,
        "key_fingerprint": huella_secreto(secret_a),
        "cache_hash": "deadbeef1234",
        "prompt_tokens": 120,
        "nested": [f"https://host.local/gen?key={secret_a}&api_key={secret_b}", f"Authorization: Bearer {secret_b}", f"x-goog-api-key: {secret_a}"],
    }
    red = redactar_secretos(payload)
    assert red["api_key"] == REDACTION_TOKEN
    assert red["key"] == REDACTION_TOKEN
    assert red["key_slot_index"] == 2
    assert red["key_fingerprint"].startswith("sha256:")
    assert red["cache_hash"] == "deadbeef1234"
    assert red["prompt_tokens"] == 120
    dumped = json.dumps(red)
    assert secret_a not in dumped and secret_b not in dumped
    col = _construir_traza_muestra()
    reg = col.construir_registro()
    j_path, m_path = persistir_auditoria_atomica(tmp_path, "cronica_prueba", "capitulo_1", reg)
    for txt in (j_path.read_text(encoding="utf-8"), m_path.read_text(encoding="utf-8")):
        assert _MOCK_KEY_PROMPT not in txt
        assert "SuperSecretTokenValue99" not in txt
        assert _MOCK_KEY_MD not in txt
        assert REDACTION_TOKEN in txt


def test_02_inmutabilidad_dry_system_instruction_y_null_object() -> None:
    col = _construir_traza_muestra()
    reg = col.construir_registro()
    assert len(reg.system_instructions) == 1
    ref_0 = reg.llamadas_ia[0].system_instruction_ref
    assert ref_0 is not None and ref_0 == reg.llamadas_ia[1].system_instruction_ref
    assert ref_0 in reg.system_instructions
    with pytest.raises(FrozenInstanceError):
        reg.novela_slug = "otro"  # type: ignore[misc]
    with pytest.raises(TypeError):
        reg.system_instructions["x"] = "y"  # type: ignore[index]
    d1 = reg.to_dict()
    d1["llamadas_ia"].append({"fake": True})
    assert len(reg.llamadas_ia) == 2

    nulo = ColectorAuditoriaNulo("a", "b")
    assert nulo.habilitado is False
    assert nulo.registrar_system_instruction("abc") is None
    nulo.registrar_etapa("x", 0.0, 1.0)
    nulo.registrar_llamada_ia("traduccion_lote")
    assert nulo.construir_registro() is None


def test_03_precedencia_activacion_y_testing() -> None:
    env_test = {"NOVELAVIVA_TESTING": "1"}
    assert resolver_auditoria_habilitada(env=env_test) is False
    assert resolver_auditoria_habilitada(generar_auditoria=True, env=env_test) is True
    assert isinstance(crear_colector_auditoria("s", "c", generar_auditoria=True, env=env_test), ColectorAuditoriaCapitulo)
    assert isinstance(crear_colector_auditoria("s", "c", env=env_test), ColectorAuditoriaNulo)
    assert resolver_auditoria_habilitada(opciones_ui={"generar_auditoria": True}, env=env_test) is True
    assert resolver_auditoria_habilitada(env={"NOVELAVIVA_TESTING": "1", "NOVELAVIVA_AUDIT_TRACE": "1"}) is True
    assert resolver_auditoria_habilitada(env={"NOVELAVIVA_AUDIT_TRACE": "0"}, config={"auditoria": {"habilitado": True}}) is False
    assert resolver_auditoria_habilitada(env={}, config={"auditoria": {"habilitado": False}}) is False
    assert resolver_auditoria_habilitada(env={}, config={}) is True


def test_04_metricas_calidad_y_markdown() -> None:
    col = _construir_traza_muestra()
    reg = col.construir_registro()
    m = calcular_metricas_auditoria(reg)
    assert m["tag_survival_rate"] == 0.5
    assert m["gemini_tag_discard_rate"] == 0.5
    assert m["blueprint_alignment_drift"] == 0.25
    assert m["fallback_rate"] == 0.5
    assert m["orphan_attribution_rate"] == round(1 / 3, 4)
    assert m["unattributed_dialogue_rate"] == round(1 / 3, 4)
    assert m["vocative_veto_rate"] == round(1 / 3, 4)
    assert m["dom_residual_tag_count"] == 1
    assert m["pov_flip_density"] == 5.0
    assert m["fx_anomaly_count"] == 1
    md = renderizar_auditoria_markdown(reg, metricas=m)
    for sec in ("## Métricas de Calidad", "## Resumen de Etapas", "## Llamadas IA", "## Decisiones de Validador y Auditorías DOM", "## Traza de Atribución por Elemento"):
        assert sec in md


def test_05_rechazo_path_traversal(tmp_path: Path) -> None:
    reg = _construir_traza_muestra().construir_registro()
    with pytest.raises(RutaInseguraError):
        persistir_auditoria_atomica(tmp_path, "../escape", "capitulo_1", reg)
    with pytest.raises(RutaInseguraError):
        persistir_auditoria_atomica(tmp_path, "cronica_prueba", "../../etc", reg)
    mal_reg = ColectorAuditoriaCapitulo("cronica_prueba", "capitulo_1")
    mal_reg.trace_id = "../bad_id"
    with pytest.raises(RutaInseguraError):
        persistir_auditoria_atomica(tmp_path, "cronica_prueba", "capitulo_1", mal_reg.construir_registro())


def test_06_concurrencia_poda_y_rollback_atomico(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def _worker(i: int) -> str:
        col = _construir_traza_muestra()
        col.registrar_advertencia(f"worker_{i}")
        jp, mp = persistir_auditoria_atomica(tmp_path, "cronica_prueba", "capitulo_1", col.construir_registro(), max_retencion=4)
        return jp.stem

    with ThreadPoolExecutor(max_workers=6) as pool:
        stems = list(pool.map(_worker, range(12)))
    assert len(stems) == 12

    cap_dir = tmp_path / "cronica_prueba" / ".auditoria" / "capitulo_1"
    jsons = sorted(cap_dir.glob("*.json"))
    mds = sorted(cap_dir.glob("*.md"))
    assert 1 <= len(jsons) <= 4
    assert [p.stem for p in jsons] == [p.stem for p in mds]
    for jf in jsons:
        data = json.loads(jf.read_text(encoding="utf-8"))
        assert data["schema_version"] == "1.0"
        assert _MOCK_KEY_PROMPT not in jf.read_text(encoding="utf-8")

    def _fallar_md(*_: object, **__: object) -> None:
        raise OSError("disco lleno simulado")

    monkeypatch.setattr("core.auditoria_exportador.escribir_texto_atomico", _fallar_md)
    antes_stems = {p.stem for p in cap_dir.glob("*.json")}
    with pytest.raises(OSError):
        persistir_auditoria_atomica(tmp_path, "cronica_prueba", "capitulo_1", _construir_traza_muestra().construir_registro(), max_retencion=4)
    despues_json = {p.stem for p in cap_dir.glob("*.json")}
    despues_md = {p.stem for p in cap_dir.glob("*.md")}
    assert despues_json == antes_stems and despues_md == antes_stems


def test_07_aislamiento_escaneres_novela_y_capitulos(tmp_path: Path) -> None:
    novel_dir = tmp_path / "cronica_prueba"
    (novel_dir / "capitulos_crudos").mkdir(parents=True)
    (novel_dir / "capitulos_html").mkdir(parents=True)
    (novel_dir / "metadata.json").write_text('{"titulo": "Crónica"}', encoding="utf-8")
    (novel_dir / "db_personajes.json").write_text("{}", encoding="utf-8")
    (novel_dir / "capitulos_crudos" / "capitulo_1.txt").write_text("Elena miró el cielo.", encoding="utf-8")
    (novel_dir / "capitulos_html" / "capitulo_1.html").write_text("<html><body>Cap 1</body></html>", encoding="utf-8")

    persistir_auditoria_atomica(tmp_path, "cronica_prueba", "capitulo_1", _construir_traza_muestra().construir_registro())
    engine = StudioEngine(base_dir=Path(__file__).resolve().parent.parent, biblioteca_path=tmp_path)
    assert engine.listar_novelas() == ["cronica_prueba"]
    assert obtener_vecinos_capitulo(tmp_path, "cronica_prueba", "capitulo_1") == (None, None)
    resumen: Dict[str, object] = calcular_resumen_disco(novel_dir)
    assert resumen["crudos_count"] == 1
    assert resumen["compilados_count"] == 1
    assert resumen["todos_caps"] == ["capitulo_1"]
    assert resumen["cache_count"] == 0


def test_08_seguridad_rutas_unc_y_traversal_mixto(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    unc_path = Path("\\\\?\\UNC\\servidor\\recurso\\x")
    assert _normalizar_prefijo_win(unc_path) == unc_path

    for bad in (
        "\\\\?\\UNC\\servidor\\recurso\\x",
        "//?/UNC/servidor/recurso/x",
        "\\\\?\\C:\\Windows\\System32",
        "sub\\..\\escape",
        "..\\/escape",
        "a/b",
    ):
        with pytest.raises(RutaInseguraError):
            resolver_ruta_segura(tmp_path, bad)

    orig_resolve = Path.resolve

    def _mock_resolve(self: Path, strict: bool = False) -> Path:
        if self.name == "capitulo_1":
            return Path("\\\\?\\UNC\\servidor\\recurso\\capitulo_1")
        return orig_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", _mock_resolve)
    with pytest.raises(RutaInseguraError):
        resolver_ruta_segura(tmp_path, "capitulo_1")
