"""
tests/test_gemini_timeout_and_diagnostics.py - Pruebas herméticas ($0 COP) de timeouts, thinkingConfig en descubrimiento y diagnóstico seguro.
"""

import asyncio
import json
import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.compilador_capitulo import ejecutar_compilacion_capitulo
from core.gestor_ia import GestorIA
from core.ia_circuit_breaker import CircuitBreaker
from core.ia_cliente_gemini import async_consultar_gemini, async_traducir_lote_literario
from core.ia_gemini_config import construir_payload_descubrimiento_json
from core.ia_gemini_diagnostico import (
    TIMEOUT_FAST_SCAN_DEFECTO,
    TIMEOUT_TRADUCCION_DEFECTO,
    formatear_excepcion_segura,
)
from core.studio_engine import StudioEngine


def _build_dynamic_fake_key(prefix: str, tail_len: int = 24) -> str:
    return "".join([prefix, "X" * tail_len])


class _FakeHttpResp:
    def __init__(self, status: int, body: dict | str) -> None:
        self.status = status
        self._body = body

    async def __aenter__(self) -> "_FakeHttpResp":
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False

    async def json(self) -> dict:
        return self._body if isinstance(self._body, dict) else json.loads(self._body)

    async def text(self) -> str:
        return json.dumps(self._body) if isinstance(self._body, dict) else str(self._body)


def test_01_formatear_excepcion_segura_timeout_y_redaccion_secretos() -> None:
    msg_to = formatear_excepcion_segura(asyncio.TimeoutError(), elapsed_ms=95100.0)
    assert "TimeoutError" in msg_to
    assert "95.1s" in msg_to

    tok_a = _build_dynamic_fake_key("AIza" + "Sy")
    tok_b = _build_dynamic_fake_key("AQ.")
    err = RuntimeError(f"POST https://example.invalid/?key={tok_a} failed token={tok_b}")
    san = formatear_excepcion_segura(err, elapsed_ms=1200.0)
    assert "RuntimeError" in san
    assert tok_a not in san
    assert tok_b not in san
    assert "key=<REDACTED>" in san
    assert "<REDACTED>" in san


def test_02_descubrimiento_incluye_thinking_zero_y_reintenta_400_con_log(caplog: pytest.LogCaptureFixture) -> None:
    payload_38 = construir_payload_descubrimiento_json("Analiza texto", modelo="gemini-3.8-flash")
    assert payload_38["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}
    payload_legacy = construir_payload_descubrimiento_json("Analiza texto", modelo="gemini-2.0-flash")
    assert "thinkingConfig" not in payload_legacy["generationConfig"]

    sent: list[tuple[str, dict]] = []
    timeouts_seen: list[object] = []

    class _FakeDescSession:
        def __init__(self, *args: object, timeout: object = None, **kwargs: object) -> None:
            timeouts_seen.append(timeout)

        async def __aenter__(self) -> "_FakeDescSession":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> _FakeHttpResp:
            sent.append((url, json))
            if "thinkingConfig" in json.get("generationConfig", {}):
                return _FakeHttpResp(400, {"error": {"message": "thinkingBudget is not supported for schema"}})
            return _FakeHttpResp(200, {"candidates": [{"content": {"parts": [{"text": '[{"id":"elena","tipo":"personaje"}]'}]}}]})

    fake_k = _build_dynamic_fake_key("AIza" + "Desc")
    with caplog.at_level(logging.WARNING, logger="NovelaViva.ClienteGemini"), patch(
        "core.ia_cliente_gemini.aiohttp.ClientSession", _FakeDescSession
    ), patch("core.ia_cliente_gemini.esperar_pacing_clave", return_value=None):
        res = asyncio.run(
            async_consultar_gemini(
                "Extrae", CircuitBreaker(), [fake_k], "gemini-3.8-flash", {}, fallback_models=["gemini-3.6-flash"]
            )
        )

    assert res == [{"id": "elena", "tipo": "personaje"}]
    assert len(sent) == 2
    assert "thinkingConfig" in sent[0][1]["generationConfig"]
    assert "thinkingConfig" not in sent[1][1]["generationConfig"]
    assert getattr(timeouts_seen[0], "total", None) == TIMEOUT_FAST_SCAN_DEFECTO
    assert "[Gemini-Desc-400-Retry]" in caplog.text
    assert fake_k not in caplog.text


def test_03_traduccion_rota_inmediato_en_timeout_y_mide_latencia_ganadora(caplog: pytest.LogCaptureFixture) -> None:
    calls: list[str] = []
    timeouts_seen: list[object] = []

    class _FakeSlowTimeoutResp:
        async def __aenter__(self) -> "_FakeSlowTimeoutResp":
            await asyncio.sleep(0.08)
            raise asyncio.TimeoutError()

        async def __aexit__(self, *args: object) -> bool:
            return False

    class _FakeTradSession:
        def __init__(self, *args: object, timeout: object = None, **kwargs: object) -> None:
            timeouts_seen.append(timeout)

        async def __aenter__(self) -> "_FakeTradSession":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> object:
            calls.append(url)
            if "gemini-3.8-flash" in url:
                return _FakeSlowTimeoutResp()
            return _FakeHttpResp(
                200,
                {
                    "candidates": [{"content": {"parts": [{"text": "⟦H:elena⟧ —Hola."}]}}],
                    "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20, "thoughtsTokenCount": 7, "totalTokenCount": 127},
                },
            )

    aud = ColectorAuditoriaCapitulo("novela_demo", "cap_1", "en", "gemini")
    fake_k = _build_dynamic_fake_key("AIza" + "Trad")
    with caplog.at_level(logging.WARNING, logger="NovelaViva.ClienteGemini"), patch(
        "core.ia_cliente_gemini.aiohttp.ClientSession", _FakeTradSession
    ), patch("core.ia_cliente_gemini.esperar_pacing_clave", return_value=None):
        txt, _, err = asyncio.run(
            async_traducir_lote_literario(
                'Elena said, "Hello."',
                "Elena: Elena",
                CircuitBreaker(),
                [fake_k],
                "gemini-3.8-flash",
                {},
                {"traduccion_literaria": "Traduce con {glosario}:\n{texto}"},
                audit=aud,
                fallback_models=["gemini-3.6-flash"],
            )
        )

    assert err is None
    assert txt == "⟦H:elena⟧ —Hola."
    assert len(calls) == 2
    assert sum(1 for c in calls if "gemini-3.8-flash" in c) == 1
    assert getattr(timeouts_seen[0], "total", None) == TIMEOUT_TRADUCCION_DEFECTO
    assert "[Gemini-Trad] Timeout con gemini-3.8-flash" in caplog.text
    assert "TimeoutError" in caplog.text
    assert fake_k not in caplog.text

    reg = aud.construir_registro()
    call_rec = reg.llamadas_ia[0]
    assert call_rec.modelo_solicitado == "gemini-3.8-flash"
    assert call_rec.modelo_efectivo == "gemini-3.6-flash"
    assert call_rec.es_fallback is True
    assert call_rec.latencia_ms < 60.0
    assert "TimeoutError" in (call_rec.motivo_fallback or "")
    assert call_rec.usage_metadata["thoughts_tokens"] == 7
    assert any("TimeoutError" in w for w in reg.errores_y_advertencias)


def test_04_gestor_ia_timeouts_y_compilador_no_repite_descubrimiento_remoto(tmp_path: Path) -> None:
    gestor_def = GestorIA({"ia": {"provider": "gemini", "gemini": {"model": "gemini-3.8-flash"}}})
    assert gestor_def.timeout_traduccion == 150.0
    assert gestor_def.timeout_fast_scan == 35.0

    gestor_custom = GestorIA({"ia": {"provider": "gemini", "timeout_traduccion": 180.0, "timeout_fast_scan": 42.0}})
    assert gestor_custom.timeout_traduccion == 180.0
    assert gestor_custom.timeout_fast_scan == 42.0

    bib = tmp_path / "bib"
    cfg_p = tmp_path / "cfg.json"
    cfg_p.write_text(json.dumps({"ia": {"provider": "gemini", "descubrimiento_entidades_solo_offline": False}}), encoding="utf-8")
    eng = StudioEngine(base_dir=Path(__file__).resolve().parent.parent, biblioteca_path=bib, config_path=cfg_p, ejecutar_migraciones=False)
    slug = eng.crear_novela("Novela Hermética Demo", "Fantasía")
    texto_en = (
        "# Chapter 1: Quiet Evening\n\n"
        "The heavy rain poured down the street outside the quiet bookstore while she checked the wooden shelves. "
        "He walked toward the counter and looked around carefully before speaking.\n\n"
        '"Are you ready to leave now?" Elena asked with a faint smile.\n'
    )
    (bib / slug / "capitulos_crudos" / "capitulo_1.txt").write_text(texto_en, encoding="utf-8")

    llamadas_offline: list[bool] = []

    def _spy_descubrir(engine_arg, slug_arg, texto_arg, meta, db_p, db_s, solo_offline=False, forzar_recarga_si_vacio=False):
        llamadas_offline.append(bool(solo_offline))
        return meta, db_p, db_s

    with patch("core.compilador_capitulo._descubrir_y_recargar_entidades", side_effect=_spy_descubrir), patch(
        "core.motor_traduccion.MotorTraduccionLiteraria.traducir_capitulo",
        return_value='# Capítulo 1\n\nLa lluvia caía.\n\n⟦H:elena⟧ —¿Estás listo para salir? —preguntó Elena.',
    ) as mock_trad:
        ejecutar_compilacion_capitulo(eng, slug, "capitulo_1", generar_auditoria=False)

    assert mock_trad.call_count == 1
    assert llamadas_offline == [False, True]
