"""
tests/test_gemini_flash_3_8_3_6_support.py - Pruebas herméticas ($0 COP) para gemini-3.8-flash y gemini-3.6-flash.
Valida:
1. Catálogo SSOT, config.example.json (api_key == ""), tier thinkingConfig=0 y cascada predeterminada.
2. Rotación 429/503 en cascada de gemini-3.8-flash -> gemini-3.6-flash con systemInstruction y auditoría v2.1.
3. Cascada personalizada sin Lite (`["gemini-3.6-flash"]`) y recuperación HTTP 400 sin thinkingConfig.
4. Contrato GET/PUT /api/config/ia (validación estricta HTTP 400) y HTML de Web Studio modal.
"""

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.ia_circuit_breaker import CircuitBreaker
from core.ia_cliente_gemini import async_traducir_lote_literario
from core.ia_gemini_config import (
    CATALOGO_MODELOS_GEMINI,
    MODELO_GEMINI_DEFECTO,
    MODELOS_CASCADA_DEFECTO,
    MODELOS_CON_THINKING_ZERO,
    PROMPT_SCHEMA_VERSION,
    es_modelo_gemini_valido,
    obtener_modelo_gemini_valido,
    resolver_cascada_modelos_gemini,
)
from ui.server import create_app


class _FakeHttpResp:
    def __init__(self, status: int, body: dict) -> None:
        self.status = status
        self._body = body

    async def __aenter__(self) -> "_FakeHttpResp":
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False

    async def json(self) -> dict:
        return self._body

    async def text(self) -> str:
        return json.dumps(self._body)


def test_01_ssot_catalog_thinking_and_config_example() -> None:
    assert MODELO_GEMINI_DEFECTO == "gemini-3.8-flash"
    assert MODELOS_CASCADA_DEFECTO[0] == "gemini-3.8-flash"
    assert MODELOS_CASCADA_DEFECTO[1] == "gemini-3.6-flash"
    assert {"gemini-3.8-flash", "gemini-3.6-flash"}.issubset(MODELOS_CON_THINKING_ZERO)
    assert [m["id"] for m in CATALOGO_MODELOS_GEMINI] == list(MODELOS_CASCADA_DEFECTO)

    assert es_modelo_gemini_valido("gemini-3.8-flash")
    assert es_modelo_gemini_valido("gemini-3.6-flash")
    assert not es_modelo_gemini_valido("gemini-3.5-flash-lite")
    assert obtener_modelo_gemini_valido("gemini-3.8-flash") == "gemini-3.8-flash"
    assert obtener_modelo_gemini_valido("gemini-3.6-flash") == "gemini-3.6-flash"
    assert obtener_modelo_gemini_valido() == "gemini-3.8-flash"

    cfg_ex = json.loads((Path(__file__).resolve().parent.parent / "config.example.json").read_text(encoding="utf-8"))
    gem_ex = cfg_ex["ia"]["gemini"]
    assert gem_ex["model"] == "gemini-3.8-flash"
    assert gem_ex["fallback_models"] == ["gemini-3.6-flash", "gemini-flash-lite-latest"]
    assert gem_ex["api_key"] == ""


def test_02_cascade_3_8_to_3_6_on_503_with_system_instruction_and_audit() -> None:
    calls = []

    class _FakeSession:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_FakeSession":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> _FakeHttpResp:
            calls.append((url, json))
            if "gemini-3.8-flash" in url:
                return _FakeHttpResp(503, {"error": "overloaded"})
            return _FakeHttpResp(200, {"candidates": [{"content": {"parts": [{"text": "⟦H:elena⟧ —Todo listo."}]}}]})

    aud = ColectorAuditoriaCapitulo("demo", "cap_1", "en", "gemini")
    with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _FakeSession), patch(
        "core.ia_cliente_gemini.esperar_pacing_clave", return_value=None
    ):
        txt, _, err = asyncio.run(
            async_traducir_lote_literario(
                'Elena said, "Ready."',
                "Elena: Elena",
                CircuitBreaker(),
                ["fake_key_slot_1"],
                "gemini-3.8-flash",
                {},
                {"traduccion_literaria": "Traduce con {glosario}:\n{texto}"},
                audit=aud,
                fallback_models=["gemini-3.6-flash"],
            )
        )

    assert err is None
    assert txt == "⟦H:elena⟧ —Todo listo."
    assert len(calls) == 2
    assert "gemini-3.8-flash:generateContent" in calls[0][0]
    assert "gemini-3.6-flash:generateContent" in calls[1][0]
    for _, payload in calls:
        assert "systemInstruction" in payload
        assert payload["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}

    reg = aud.construir_registro()
    assert reg.llamadas_ia[0].prompt_schema_version == PROMPT_SCHEMA_VERSION == "2.4"
    assert reg.llamadas_ia[0].modelo_solicitado == "gemini-3.8-flash"
    assert reg.llamadas_ia[0].modelo_efectivo == "gemini-3.6-flash"
    assert reg.llamadas_ia[0].es_fallback is True


def test_03_custom_non_lite_cascade_and_400_thinking_retry() -> None:
    cascada = resolver_cascada_modelos_gemini("gemini-3.8-flash", fallback_models=["gemini-3.6-flash", "gemini-3.5-flash-lite"])
    assert cascada == ["gemini-3.8-flash", "gemini-3.6-flash"]
    assert all("lite" not in m for m in cascada)

    sent_payloads = []

    class _FakeSession400:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_FakeSession400":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> _FakeHttpResp:
            sent_payloads.append(json)
            if "thinkingConfig" in json.get("generationConfig", {}):
                return _FakeHttpResp(400, {"error": "thinkingConfig unsupported"})
            return _FakeHttpResp(200, {"candidates": [{"content": {"parts": [{"text": "Traducción limpia."}]}}]})

    with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _FakeSession400), patch(
        "core.ia_cliente_gemini.esperar_pacing_clave", return_value=None
    ):
        txt, _, err = asyncio.run(
            async_traducir_lote_literario(
                "Hello.", "", CircuitBreaker(), ["fake_key_slot_1"], "gemini-3.8-flash", {}, {}, fallback_models=["gemini-3.6-flash"]
            )
        )
    assert err is None
    assert txt == "Traducción limpia."
    assert "thinkingConfig" in sent_payloads[0]["generationConfig"]
    assert "thinkingConfig" not in sent_payloads[1]["generationConfig"]


def test_04_api_config_ia_and_web_modal_support_3_8_and_3_6() -> None:
    client = TestClient(create_app())
    prev = client.get("/api/config/ia").json()
    try:
        assert "available_models" in prev
        ids = [item["id"] for item in prev["available_models"]]
        assert ids[:2] == ["gemini-3.8-flash", "gemini-3.6-flash"]

        bad = client.put("/api/config/ia", json={"provider": "gemini", "model": "gemini-3.5-flash-lite"})
        assert bad.status_code == 400

        ok = client.put(
            "/api/config/ia",
            json={
                "provider": "gemini",
                "model": "gemini-3.8-flash",
                "fallback_models": ["gemini-3.6-flash", "gemini-flash-lite-latest"],
            },
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["model"] == "gemini-3.8-flash"
        assert body["fallback_models"] == ["gemini-3.6-flash", "gemini-flash-lite-latest"]

        html = client.get("/").text
        assert 'value="gemini-3.8-flash"' in html
        assert 'value="gemini-3.6-flash"' in html
        assert 'id="fallback-models-list"' in html
        assert 'id="select-add-fallback-model"' in html
        assert 'id="btn-add-fallback-model"' in html
        assert 'id="btn-reset-fallback-models"' in html
        assert 'id="input-gemini-fallback-models"' not in html
        assert 'value="gemini-2.5-flash"' not in html
        assert "gemini-3.5-flash-lite" not in html
    finally:
        client.put(
            "/api/config/ia",
            json={
                "provider": prev["provider"],
                "model": prev["model"],
                "fallback_models": prev.get("fallback_models", []),
            },
        )
