"""
tests/test_auditoria_pipeline_api.py - Pruebas herméticas E2E de instrumentación Q1-B y API de auditoría (<= 280 LOC).
"""

import json
from pathlib import Path
from typing import Any, Dict
from fastapi.testclient import TestClient
import pytest

from core.studio_engine import StudioEngine
from ui.server import app_state, create_app


class _FakeResp:
    def __init__(self, status: int, data: Dict[str, Any]) -> None:
        self.status = status
        self._data = data

    async def json(self) -> Dict[str, Any]:
        return self._data

    async def text(self) -> str:
        return json.dumps(self._data)

    async def __aenter__(self) -> "_FakeResp":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


_MOCK_KEY_ALPHA = "AIza" + "SyDummyAlpha1234567890abcd"
_MOCK_KEY_BETA = "AIza" + "SyDummyBeta9876543210wxyz"


def _crear_motor_aislado(tmp_path: Path, gemini: bool = False) -> tuple[StudioEngine, str]:
    cfg_path = tmp_path / "config_test.json"
    bib_path = tmp_path / "bib"
    cfg: Dict[str, Any] = {
        "paths": {"global_db": "global_db", "biblioteca_novelas": str(bib_path)},
        "ia": {
            "provider": "gemini" if gemini else "offline",
            "fallback_to_offline": False if gemini else True,
            "descubrimiento_entidades_solo_offline": True,
            "gemini": {
                "model": "gemini-3-flash-preview",
                "api_key": f"{_MOCK_KEY_ALPHA},{_MOCK_KEY_BETA}" if gemini else "",
            },
        },
        "prompts": {"traduccion_literaria": "Traduce literariamente:\n{glosario}\n{texto}"},
        "auditoria": {"habilitado": True, "max_retencion": 5},
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    base_dir = Path(__file__).resolve().parent.parent
    engine = StudioEngine(base_dir=base_dir, biblioteca_path=bib_path, config_path=cfg_path, ejecutar_migraciones=False)
    slug = engine.crear_novela("Crónica API", "Fantasía")
    engine.repositorio.guardar_personajes(slug, {
        "elena": {"nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F", "emoji": "🗡️", "css_alias": "elena"},
        "marco": {"nombre_mostrar": "Marco", "alias": ["Marco"], "genero": "M", "emoji": "🛡️", "css_alias": "marco"},
    })
    return engine, slug


def test_01_pipeline_7_etapas_en_gemini_mock_y_dry_system_instruction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, slug = _crear_motor_aislado(tmp_path, gemini=True)
    raw_en = (
        "# Chapter 1: First Contact\n\n"
        'Elena looked at the rain and said, "We move now!"\n\n'
        'Marco asked, "Where are we going?"\n\n'
        "Elena waited in the cold hall before answering."
    )
    cap_file = engine.biblioteca_path / slug / "capitulos_crudos" / "capitulo_1.txt"
    cap_file.write_text(raw_en, encoding="utf-8")

    async def _no_pacing(*_: object, **__: object) -> None:
        return None

    monkeypatch.setattr("core.ia_cliente_gemini.esperar_pacing_clave", _no_pacing)
    monkeypatch.setattr(engine.gestor_ia, "dividir_en_lotes", lambda txt, max_chars=30000: [txt[:len(txt) // 2], txt[len(txt) // 2:]])

    lote_respuestas = [
        "# Capítulo 1: Primer Contacto\n\n⟦H:elena⟧ —¡Nos movemos ahora!! —exclamó Elena.",
        "⟦H:marco⟧ —¿A dónde vamos? —preguntó Marco.\n\nElena esperó en el frío salón antes de responder.",
    ]
    call_idx = {"n": 0}

    def _fake_post(self: Any, url: str, **kwargs: Any) -> _FakeResp:
        txt = lote_respuestas[min(call_idx["n"], len(lote_respuestas) - 1)]
        call_idx["n"] += 1
        return _FakeResp(200, {
            "candidates": [{
                "content": {"parts": [{"text": txt}]},
                "finishReason": "STOP",
                "safetyRatings": [{"category": "HARM_CATEGORY_HARASSMENT", "probability": "NEGLIGIBLE"}],
            }],
            "usageMetadata": {"promptTokenCount": 90, "candidatesTokenCount": 70, "thoughtsTokenCount": 0, "totalTokenCount": 160},
        })

    monkeypatch.setattr("aiohttp.ClientSession.post", _fake_post)
    res = engine.compilar_capitulo(slug, "capitulo_1", generar_auditoria=True, forzar_re_traduccion=True)
    ruta_html, ruta_pdf, md_block = res
    assert ruta_html.exists() and ruta_pdf is None and "</html>" in md_block
    assert res.ruta_auditoria is not None and res.ruta_auditoria.exists()
    assert res.resumen_auditoria is not None and res.resumen_auditoria["trace_id"]

    traza_json = res.ruta_auditoria.read_text(encoding="utf-8")
    traza_md = res.ruta_auditoria.with_suffix(".md").read_text(encoding="utf-8")
    assert _MOCK_KEY_ALPHA not in traza_json
    assert _MOCK_KEY_BETA not in traza_json
    assert _MOCK_KEY_ALPHA not in traza_md
    assert "_audit" not in ruta_html.read_text(encoding="utf-8")

    data = json.loads(traza_json)
    nombres_etapas = [e["nombre"] for e in data["etapas"]]
    for esperada in ("entrada_y_presanitizacion", "cache_y_roster", "traduccion_ia", "validador_doble_check", "parser_preprocesamiento", "parseo_y_atribucion", "motor_efectos", "auditorias_dom_y_html"):
        assert esperada in nombres_etapas

    assert len(data["system_instructions"]) == 1
    assert len(data["llamadas_ia"]) == 2
    refs = {ll["system_instruction_ref"] for ll in data["llamadas_ia"]}
    assert len(refs) == 1 and next(iter(refs)) in data["system_instructions"]
    assert all(ll["usage_metadata"]["total_tokens"] == 160 for ll in data["llamadas_ia"])
    assert all(ll["finish_reason"] == "STOP" for ll in data["llamadas_ia"])
    assert any(el["tipo_final"] == "dialogo" and el["personaje_id_final"] == "elena" for el in data["traza_elementos"])


def test_02_pipeline_espanol_nativo_bypass_ia(tmp_path: Path) -> None:
    engine, slug = _crear_motor_aislado(tmp_path, gemini=False)
    raw_es = (
        "# Capítulo 1: Eco\n\n"
        "—¡Corre hacia la puerta! —gritó Elena.\n\n"
        "<em>¿Podré llegar a tiempo?</em> —pensó Marco mientras avanzaba."
    )
    res = engine.compilar_capitulo(slug, "capitulo_1", texto_crudo=raw_es, generar_auditoria=True)
    assert res.ruta_auditoria is not None and res.ruta_auditoria.exists()
    data = json.loads(res.ruta_auditoria.read_text(encoding="utf-8"))
    assert data["idioma_detectado"] == "es"
    assert data["modo_validacion"] == "monolingue"
    assert data["llamadas_ia"] == []
    st_trad = next(e for e in data["etapas"] if e["nombre"] == "traduccion_ia")
    assert st_trad["delta_stats"]["bypass_ia"] is True
    assert any(el["tipo_final"] == "dialogo" and el["personaje_id_final"] == "elena" for el in data["traza_elementos"])


def test_03_api_compilar_y_endpoints_auditoria_solo_lectura(tmp_path: Path) -> None:
    engine, slug = _crear_motor_aislado(tmp_path, gemini=False)
    prev_engine = app_state._engine
    app_state.engine = engine
    try:
        client = TestClient(create_app())
        resp_comp = client.post("/api/compilar", json={
            "novela_slug": slug,
            "nombre_capitulo": "capitulo_2",
            "texto_crudo": "# Capítulo 2: Prueba\n\n—Hola —dijo Elena.",
            "exportar_pdf": False,
            "generar_auditoria": True,
        })
        assert resp_comp.status_code == 200
        body = resp_comp.json()
        trace_id = body["audit_trace_id"]
        assert trace_id and body["audit_summary"]["trace_id"] == trace_id

        aud_dir = engine.biblioteca_path / slug / ".auditoria" / "capitulo_2"
        (aud_dir / ".auditoria.lock").touch()
        (aud_dir / "temporal.json.tmp").write_text("{bad", encoding="utf-8")
        (aud_dir / "notas.txt").write_text("ignorar", encoding="utf-8")

        resp_list = client.get(f"/api/auditoria/{slug}/capitulo_2")
        assert resp_list.status_code == 200
        trazas = resp_list.json()["trazas"]
        assert len(trazas) == 1 and trazas[0]["trace_id"] == trace_id

        resp_json = client.get(f"/api/auditoria/{slug}/capitulo_2/{trace_id}?formato=json")
        assert resp_json.status_code == 200 and resp_json.json()["trace_id"] == trace_id

        resp_md = client.get(f"/api/auditoria/{slug}/capitulo_2/{trace_id}?formato=md")
        assert resp_md.status_code == 200 and f"`{trace_id}`" in resp_md.text

        assert client.get(f"/api/auditoria/{slug}/capitulo_2/.auditoria.lock").status_code == 400
        assert client.get(f"/api/auditoria/{slug}/capitulo_2/not-hex").status_code == 400
        assert client.get(f"/api/auditoria/{slug}/../bad/{trace_id}").status_code in (400, 404)
        assert client.get(f"/api/auditoria/{slug}/capitulo_2/{trace_id}?formato=xml").status_code == 400
        assert client.get(f"/api/auditoria/{slug}/capitulo_2/deadbeef12345678").status_code == 404
    finally:
        app_state.engine = prev_engine


def test_04_get_auditoria_sin_efectos_secundarios_en_disco(tmp_path: Path) -> None:
    engine, slug = _crear_motor_aislado(tmp_path, gemini=False)
    prev_engine = app_state._engine
    app_state.engine = engine
    try:
        client = TestClient(create_app())
        aud_root = engine.biblioteca_path / slug / ".auditoria"
        assert not aud_root.exists()

        resp_list = client.get(f"/api/auditoria/{slug}/capitulo_sin_auditar")
        assert resp_list.status_code == 200
        assert resp_list.json() == {"novela_slug": slug, "nombre_capitulo": "capitulo_sin_auditar", "trazas": []}

        resp_detail = client.get(f"/api/auditoria/{slug}/capitulo_sin_auditar/deadbeef12345678")
        assert resp_detail.status_code == 404
        assert not aud_root.exists()
    finally:
        app_state.engine = prev_engine
