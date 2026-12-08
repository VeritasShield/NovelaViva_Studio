"""
tests/test_hardening_idx22_blueprint_and_multikey.py - Pruebas herméticas ($0 COP) de endurecimiento.
Cubre: regresión idx 22, alineación blueprint con veto dicendi, SSOT de redacción (incl. AQ. con '-' final),
SSOT extraer_claves_api() con api_keys/GEMINI_API_KEYS/precedencia, rotación 429, UI placeholder y .gitignore.
"""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from core.auditoria_redaccion import REDACTION_TOKEN, redactar_texto
from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.ia_circuit_breaker import CircuitBreaker
from core.ia_cliente_gemini import (
    async_traducir_lote_literario,
    extraer_claves_api as extraer_claves_cliente,
)
from core.ia_gemini_config import extraer_claves_api
from core.ia_gemini_diagnostico import sanitizar_secretos_texto
from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
from core.parser_texto import ParserTexto
from core.sanitizador_literario import SanitizadorLiterario
from core.validador_blueprint import extraer_blueprint_origen
from core.validador_doble_check import ValidadorDobleCheck
from ui.api.configuracion import _enmascarar_clave, obtener_configuracion_ia


def _dyn_token(prefix: str, body: str = "DemoToken9876543210ABC", suffix: str = "") -> str:
    return "".join([prefix, body, suffix])


def _crear_parser_demo() -> ParserTexto:
    db_personajes = {
        "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie", "Viejo Wil"], "emoji": "☕", "css_alias": "lin_jie", "genero": "M"},
        "joseph": {"nombre_mostrar": "Joseph", "alias": ["Joseph", "Caballero"], "emoji": "⚔️", "css_alias": "joseph", "genero": "M"},
        "frank_wilde": {"nombre_mostrar": "Frank Wilde", "alias": ["Frank Wilde", "Wilde", "Old Wil"], "emoji": "🔮", "css_alias": "frank_wilde", "genero": "M"},
    }
    return ParserTexto(
        db_personajes=db_personajes,
        db_sitios_y_sistemas={"sitios": {}, "cajas_especiales": {}},
        verbos_dialogo={"dicendi": ["dijo", "preguntó", "respondió", "exclamó"], "morfologia": {}},
    )


def test_01_idx22_no_fabrica_raya_ni_fusiona_narrativa_tras_pensamiento() -> None:
    crudo = (
        "⟦H:lin_jie⟧ —Sí —Lin Jie asintió mientras se volvía más cauteloso y se preguntaba si este señor era un enemigo del Viejo Wil—. "
        "⟦P:lin_jie|¿Por qué parece que ha entrado queriendo buscar venganza?...⟧\n\n"
        "Joseph frunció el ceño. ⟦P:joseph|¿Por qué Wilde le daría a una persona común una gárgola de piedra de este nivel?⟧"
    )
    seg = SanitizadorLiterario.segmentar_bloques_narrativos(crudo)
    pre = sanitizar_rayas_espurias_y_asteriscos(seg)
    lineas = [l.strip() for l in pre.splitlines() if l.strip()]

    assert any(l.startswith("⟦P:lin_jie|") for l in lineas)
    assert not any("—⟦P:lin_jie|" in l for l in seg.splitlines())
    assert not any("—Joseph frunció" in l for l in lineas)

    parser = _crear_parser_demo()
    elementos = parser.parsear_capitulo(seg)
    htmls = [e.contenido_html for e in elementos]
    assert len(elementos) == 4
    assert "—Joseph frunció" not in "".join(htmls)
    assert "Joseph frunció el ceño." in htmls[2]
    assert "c-joseph" in htmls[3] or "Wilde" in htmls[3]


def test_02_blueprint_y_validador_evitan_falsos_positivos_y_protegen_veto_dicendi() -> None:
    db_p = {
        "lin_jie": {"nombre_mostrar": "Lin Jie", "alias": ["Lin Jie"]},
        "joseph": {"nombre_mostrar": "Joseph", "alias": ["Joseph"]},
        "frank_wilde": {"nombre_mostrar": "Frank Wilde", "alias": ["Frank Wilde", "Wilde"]},
        "klein": {"nombre_mostrar": "Klein", "alias": ["Klein"]},
    }
    en_epitetos = (
        'Joseph investigated where "Black-scaled Faceless Man" Wilde had spent an hour in.\n'
        'In the mist, "Lord of the Mysteries" Klein stood silently watching the fog.'
    )
    assert extraer_blueprint_origen(en_epitetos, db_p) == []

    en_veto = (
        '"Wait" John said hastily.\n'
        '"Stop" Mary shouted from the stairs.\n'
        '"Yes," Lin Jie nodded carefully.'
    )
    bp_veto = extraer_blueprint_origen(en_veto, db_p)
    assert [s.texto_cita for s in bp_veto] == ["Wait", "Stop", "Yes,"]

    en_cap15 = (
        'Where «Black-scaled Faceless Man» Wilde stood.\n'
        '—"Is this stone gargoyle yours?"\n'
        '—"Mm, it is a souvenir."\n'
        '—"Frank Wilde. He is your customer, right?" asked Joseph.\n'
        '—"Yes," Lin Jie nodded. *Why vengeance...*\n'
        '—"Are you Mr Wilde’s friend?"\n'
        '—"Friend? Two years ago we parted on bad terms."\n'
        '—"Ah, so that is why."\n'
        '—"Indeed, we knew each other well."\n'
        '—"It is an enviable friendship."\n'
        '—"Mr Wilde borrowed a book a few days ago."\n'
        '—"Or perhaps, have a book to read?"'
    ).replace('—"', '"')
    es_cap15 = (
        'Donde Wilde, el «Hombre sin Rostro de Escamas Negras», estuvo.\n'
        '⟦H:joseph⟧ —Esta gárgola, ¿es suya?\n'
        '⟦H:lin_jie⟧ —Mm, es un recuerdo.\n'
        '⟦H:joseph⟧ —Frank Wilde. Es su cliente, ¿verdad? —preguntó Joseph.\n'
        '⟦H:lin_jie⟧ —Sí —asintió Lin Jie—. ⟦P:lin_jie|¿Por qué venganza?...⟧\n\n'
        'Joseph frunció el ceño. ⟦P:joseph|¿Por qué...?⟧\n'
        '⟦H:lin_jie⟧ —¿Es usted amigo del Sr. Wilde?\n'
        '⟦H:joseph⟧ —¿Amigo? Nos separamos hace dos años.\n'
        '⟦P:lin_jie|Efectivamente⟧ —pensó Lin Jie para sí mismo.\n'
        '⟦H:lin_jie⟧ —Ah, así que es por eso.\n'
        '⟦H:joseph⟧ —En efecto, nos conocíamos bien.\n'
        '⟦H:lin_jie⟧ —Es una amistad envidiable.\n'
        '⟦H:lin_jie⟧ —El Sr. Wilde tomó prestado un libro.\n'
        '⟦H:lin_jie⟧ —¿O tal vez le gustaría leer?'
    )
    es_seg = SanitizadorLiterario.segmentar_bloques_narrativos(es_cap15)
    aud = ColectorAuditoriaCapitulo("novela_demo", "capitulo_15", "en", "gemini")
    bp_cap15 = ValidadorDobleCheck.extraer_blueprint_origen(en_cap15, db_p)
    assert len(bp_cap15) == 11
    ValidadorDobleCheck.alinear_y_corregir_traduccion(es_seg, bp_cap15, db_p, texto_crudo=en_cap15, audit=aud)
    reg = aud.construir_registro()
    etapa_v = next(e for e in reg.etapas if e.nombre == "validador_doble_check")
    assert etapa_v.delta_stats["citas_blueprint_en"] == 11
    assert etapa_v.delta_stats["lineas_dialogo_es"] == 11
    assert etapa_v.delta_stats["omitido_por_desfase"] is False


def test_03_ssot_secret_redaction_aiza_aq_trailing_hyphen_y_sk() -> None:
    k_aiza = _dyn_token("AI" + "za", "SyDemoKeyValue1234567890A")
    k_aq_dash = _dyn_token("AQ.", "AbC123Def456Ghi789", suffix="-")
    k_sk = _dyn_token("sk" + "-", "ProjTestSecretToken99887766")
    texto = (
        f"url=https://api.example.invalid/v1?key={k_aiza}&ok=1 "
        f"tok1={k_aq_dash} tok2='{k_aq_dash}' eof={k_aq_dash} "
        f"auth=Bearer {k_sk} alt={k_sk} header=x-goog-api-key: {k_aiza}"
    )
    red_aud = redactar_texto(texto)
    red_diag = sanitizar_secretos_texto(texto)
    for secret in (k_aiza, k_aq_dash, k_sk):
        assert secret not in red_aud
        assert secret not in red_diag
    assert REDACTION_TOKEN in red_aud
    assert "<REDACTED>" in red_diag
    assert f"tok1={REDACTION_TOKEN} tok2='{REDACTION_TOKEN}' eof={REDACTION_TOKEN}" in red_aud
    assert "tok1=<REDACTED> tok2='<REDACTED>' eof=<REDACTED>" in red_diag


def test_04_ssot_extraer_claves_precedencia_dedup_y_rotacion_429(monkeypatch: pytest.MonkeyPatch) -> None:
    assert extraer_claves_cliente is extraer_claves_api
    k1 = _dyn_token("AQ.", "KeySlotOneAAA111222")
    k2 = _dyn_token("AQ.", "KeySlotTwoBBB333444", suffix="-")
    k3 = _dyn_token("AI" + "za", "KeySlotThreeCCC555666")
    k_env_s = _dyn_token("AI" + "za", "EnvSingularOnly000111")
    k_env_p = _dyn_token("AQ.", "EnvPluralPool999888")

    monkeypatch.setenv("GEMINI_API_KEY", k_env_s)
    monkeypatch.setenv("GEMINI_API_KEYS", f"{k_env_p}, {k3}, {k_env_p}")

    # Precedencia: config.json (api_keys + api_key deduplicadas) > GEMINI_API_KEYS > GEMINI_API_KEY
    cfg = {"ia": {"gemini": {"api_keys": [k1, f"{k2}, {k1}"], "api_key": k3}}}
    assert extraer_claves_api(config=cfg) == [k1, k2, k3]

    # Sin claves en config -> GEMINI_API_KEYS antes que GEMINI_API_KEY
    assert extraer_claves_api(config={"ia": {"gemini": {"api_key": ""}}}) == [k_env_p, k3]
    monkeypatch.delenv("GEMINI_API_KEYS", raising=False)
    assert extraer_claves_api(config={"ia": {"gemini": {"api_key": ""}}}) == [k_env_s]

    # UI masking y GET /api/config/ia comparten la misma precedencia y soportan listas
    assert _enmascarar_clave([k1, k2, k1, k3]) == f"{k1[:6]}...{k1[-4:]} (+2 más)"
    fake_engine = SimpleNamespace(
        config=cfg | {"ia": {"provider": "gemini", "gemini": {"api_keys": [k1, k2], "api_key": k3, "model": "gemini-3.8-flash"}}},
        gestor_ia=SimpleNamespace(circuit_breaker=None, proveedor_activo_traduccion="gemini"),
    )
    resp_api = obtener_configuracion_ia(engine=fake_engine)
    assert resp_api.api_key_configured is True
    assert resp_api.api_key_masked == f"{k1[:6]}...{k1[-4:]} (+2 más)"

    # Rotación 429: agota las 3 claves en gemini-3.6-flash antes de caer a gemini-3-flash-preview
    llamadas: list[tuple[str, str]] = []

    class _FakeResp:
        def __init__(self, status: int, data: dict) -> None:
            self.status = status
            self._data = data

        async def __aenter__(self) -> "_FakeResp":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        async def json(self) -> dict:
            return self._data

        async def text(self) -> str:
            return str(self._data)

    class _FakeSession:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_FakeSession":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, **kwargs: object) -> _FakeResp:
            modelo = url.split("/models/", 1)[1].split(":generateContent", 1)[0]
            clave = url.split("key=", 1)[1]
            llamadas.append((modelo, clave))
            if modelo == "gemini-3.6-flash":
                return _FakeResp(429, {"error": {"message": "RESOURCE_EXHAUSTED"}})
            return _FakeResp(200, {"candidates": [{"content": {"parts": [{"text": "⟦H:joseph⟧ —Hola."}]}}]})

    with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _FakeSession), patch(
        "core.ia_cliente_gemini.esperar_pacing_clave", return_value=None
    ):
        txt, sig_idx, err = asyncio.run(
            async_traducir_lote_literario(
                'Joseph said, "Hello."',
                "Joseph: Joseph",
                CircuitBreaker(),
                [k1, k2, k3],
                "gemini-3.6-flash",
                {},
                {"traduccion_literaria": "Traduce {glosario}:\n{texto}"},
                fallback_models=["gemini-3-flash-preview"],
            )
        )
    assert err is None
    assert txt == "⟦H:joseph⟧ —Hola."
    assert sig_idx == 1
    assert llamadas == [
        ("gemini-3.6-flash", k1),
        ("gemini-3.6-flash", k2),
        ("gemini-3.6-flash", k3),
        ("gemini-3-flash-preview", k1),
    ]


def test_05_ui_placeholder_y_gitignore_actualizados() -> None:
    root = Path(__file__).resolve().parent.parent
    modal_html = (root / "ui/web/partials/modal_config_sistema.html").read_text(encoding="utf-8")
    gitignore = (root / ".gitignore").read_text(encoding="utf-8")
    assert "AIza... o AQ...." in modal_html
    assert "separadas por coma" in modal_html
    assert "global_db/lexico_efectos_rechazados.json" in gitignore
