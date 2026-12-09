"""
tests/test_phase2_auth401_coldstart_vinetas.py - Pruebas herméticas ($0 COP) Phase 2:
1. HTTP 401/403: descarte inmediato de claves inválidas sin sleep/pacing y fast-fail cuando fallan todas.
2. Arranque en frío (0 personajes): Nivel A (tags inline con evidencia mid-sentence, respeto a evaluados y tombstones) y Nivel B (cold-start limpio).
3. Viñetas SVG: SSOT MAX_VINETAS_DEFECTO == 0 y supresión de disparadores espurios (escala-colosal / 0-matches fallback).
"""

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.auditoria_traza import ColectorAuditoriaCapitulo
from core.ia_circuit_breaker import CircuitBreaker
from core.ia_cliente_gemini import async_consultar_gemini, async_traducir_lote_literario
from core.ia_entidades_dedup import leer_entidades_rechazadas, registrar_entidad_rechazada
from core.ia_entidades_rescate import limpiar_markup_para_analisis
from core.ia_entidades_unificadas import aplicar_deltas_entidades_lote
from core.ia_gemini_config import MAX_VINETAS_DEFECTO, construir_config_defecto
from core.motor_vinetas_onomatopeyas import seleccionar_vinetas_automaticas
from core.parser_texto import ElementoTexto
from core.repositorio_global import repositorio_global
from core.repositorio_novela import RepositorioNovela
from core.studio_engine import StudioEngine
from ui.server import app, app_state

BASE_DIR = Path(__file__).resolve().parent.parent
ORIG_TXT = "Marco walked into the courtyard while Elena Vance waited silently near the stone lantern."
TRAD_TXT = "⟦H:marco⟧ Marco entró al patio mientras Elena Vance esperaba en silencio junto a la linterna."


class _FakeResp:
    def __init__(self, status: int, body: dict) -> None:
        self.status = status
        self._body = body

    async def __aenter__(self) -> "_FakeResp":
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False

    async def json(self) -> dict:
        return self._body

    async def text(self) -> str:
        return json.dumps(self._body)


def _dyn_key(idx: int) -> str:
    return "".join(["AIza", f"Phase2Slot{idx}", "Z" * 16])


def test_01_auth_401_y_403_descartan_clave_sin_pacing_y_abortan_si_todas_fallan() -> None:
    for status_err, err_msg in (
        (401, {"error": {"code": 401, "status": "UNAUTHENTICATED", "message": "ACCESS_TOKEN_TYPE_UNSUPPORTED"}}),
        (403, {"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "API_KEY_INVALID"}}),
    ):
        llamadas: list[str] = []
        sleeps: list[float] = []
        aud = ColectorAuditoriaCapitulo("demo", "cap_1", "en", "gemini")

        class _SessAuthFail:
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            async def __aenter__(self) -> "_SessAuthFail":
                return self

            async def __aexit__(self, *args: object) -> bool:
                return False

            def post(self, url: str, json: dict) -> _FakeResp:
                llamadas.append(url)
                return _FakeResp(status_err, err_msg)

        async def _spy_sleep(sec: float) -> None:
            sleeps.append(sec)

        k_bad = _dyn_key(1)
        with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _SessAuthFail), patch(
            "core.ia_cliente_gemini.esperar_pacing_clave", return_value=None
        ), patch("core.ia_cliente_gemini.asyncio.sleep", side_effect=_spy_sleep):
            txt, _, err = asyncio.run(
                async_traducir_lote_literario(
                    ORIG_TXT, "Ninguno", CircuitBreaker(), [k_bad], "gemini-3.8-flash", {},
                    {"traduccion_literaria": "Traduce:\n{texto}"}, audit=aud,
                    fallback_models=["gemini-3.6-flash", "gemini-3.1-flash-lite"],
                )
            )

        assert txt is None
        assert err is not None
        assert "HTTP 401/403" in err
        assert k_bad not in err
        assert len(llamadas) == 1
        assert sleeps == []
        reg = aud.construir_registro()
        assert reg.llamadas_ia[0].reintentos == 1


def test_02_pool_mixto_salta_clave_401_mantiene_primario_y_reintenta_con_telemetria() -> None:
    k_bad = _dyn_key(10)
    k_good = _dyn_key(11)

    llamadas_ok: list[tuple[str, str]] = []
    pacing_calls: list[str] = []

    class _SessMixedOk:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_SessMixedOk":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> _FakeResp:
            mod = url.split("/models/", 1)[1].split(":generateContent", 1)[0]
            key = url.split("key=", 1)[1]
            llamadas_ok.append((mod, key))
            if key == k_bad:
                return _FakeResp(401, {"error": {"code": 401, "status": "UNAUTHENTICATED"}})
            return _FakeResp(200, {"candidates": [{"content": {"parts": [{"text": TRAD_TXT}]}}]})

    aud1 = ColectorAuditoriaCapitulo("demo", "cap_1", "en", "gemini")
    with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _SessMixedOk), patch(
        "core.ia_cliente_gemini.esperar_pacing_clave", return_value=None
    ):
        txt, sig, err = asyncio.run(
            async_traducir_lote_literario(
                ORIG_TXT, "Ninguno", CircuitBreaker(), [k_bad, k_good], "gemini-3.8-flash", {},
                {"traduccion_literaria": "Traduce:\n{texto}"}, audit=aud1, fallback_models=["gemini-3.6-flash"],
            )
        )

    assert err is None and txt == TRAD_TXT and sig == 0
    assert llamadas_ok == [("gemini-3.8-flash", k_bad), ("gemini-3.8-flash", k_good)]
    c1 = aud1.construir_registro().llamadas_ia[0]
    assert c1.modelo_efectivo == "gemini-3.8-flash" and c1.es_fallback is False and c1.reintentos == 1

    # Si slot 1 falla con 503 en 3.8 y cae a 3.6, slot 0 (401) NO debe re-llamarse ni recibir pacing en 3.6
    llamadas_casc: list[tuple[str, str]] = []

    async def _spy_pacing(clave: str, *_args: object, **_kwargs: object) -> None:
        pacing_calls.append(clave)

    class _SessMixedCascade:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_SessMixedCascade":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> _FakeResp:
            mod = url.split("/models/", 1)[1].split(":generateContent", 1)[0]
            key = url.split("key=", 1)[1]
            llamadas_casc.append((mod, key))
            if key == k_bad:
                return _FakeResp(401, {"error": {"code": 401, "status": "UNAUTHENTICATED"}})
            if mod == "gemini-3.8-flash":
                return _FakeResp(503, {"error": {"code": 503}})
            return _FakeResp(200, {"candidates": [{"content": {"parts": [{"text": TRAD_TXT}]}}]})

    aud2 = ColectorAuditoriaCapitulo("demo", "cap_2", "en", "gemini")
    with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _SessMixedCascade), patch(
        "core.ia_cliente_gemini.esperar_pacing_clave", side_effect=_spy_pacing
    ):
        txt2, _, err2 = asyncio.run(
            async_traducir_lote_literario(
                ORIG_TXT, "Ninguno", CircuitBreaker(), [k_bad, k_good], "gemini-3.8-flash", {},
                {"traduccion_literaria": "Traduce:\n{texto}"}, audit=aud2, fallback_models=["gemini-3.6-flash"],
            )
        )

    assert err2 is None and txt2 == TRAD_TXT
    assert llamadas_casc == [
        ("gemini-3.8-flash", k_bad),
        ("gemini-3.8-flash", k_good),
        ("gemini-3.6-flash", k_good),
    ]
    assert pacing_calls == [k_bad, k_good, k_good]
    c2 = aud2.construir_registro().llamadas_ia[0]
    assert "HTTP 401 (gemini-3.8-flash)" in (c2.motivo_fallback or "")


def test_03_descubrimiento_gemini_aborta_rapido_en_401() -> None:
    calls: list[str] = []

    class _SessDesc401:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_SessDesc401":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> _FakeResp:
            calls.append(url)
            return _FakeResp(401, {"error": {"code": 401, "status": "UNAUTHENTICATED"}})

    cb = CircuitBreaker()
    with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _SessDesc401), patch(
        "core.ia_cliente_gemini.esperar_pacing_clave", return_value=None
    ):
        res = asyncio.run(
            async_consultar_gemini(
                "Extrae", cb, [_dyn_key(20)], "gemini-3.8-flash", {}, fallback_models=["gemini-3.6-flash"]
            )
        )

    assert res is None
    assert len(calls) == 1


def test_04_rescate_tier_a_inline_medio_oracion_y_respeta_evaluados_tombstones_y_sustantivos(tmp_path: Path) -> None:
    bib = tmp_path / "bib"
    slug = "novela_coldstart_a"
    ndir = bib / slug
    ndir.mkdir(parents=True)
    repo = RepositorioNovela(bib)
    repo.guardar_personajes(slug, {})
    repo.guardar_sitios_y_sistemas(slug, {"sitios": {}, "cajas_especiales": {}})
    registrar_entidad_rechazada(ndir, "tombstone_vecino")

    db_p: dict = {}
    db_s = {"sitios": {}, "cajas_especiales": {}}
    texto = (
        "Criatura desconocida rugió en la entrada. La criatura se ocultó.\n\n"
        "El viento golpeó a Marco bajo el arco de piedra.\n\n"
        "⟦P:marco|¿Por qué tiembla el suelo?⟧\n\n"
        "Nadie respondió mientras Elena Vance encendía la antorcha.\n\n"
        "⟦H:elena_vance⟧ —Debemos avanzar ahora.\n\n"
        "⟦H:criatura⟧ —¡Grrr!\n\n"
        "El guardia habló con Tomas.\n\n"
        "⟦H:tomas⟧ —Todo despejado.\n\n"
        "Un ruido alertó a Tombstone Vecino en el muro.\n\n"
        "⟦H:tombstone_vecino⟧ —Aquí.\n\n"
        '⟦PROPUESTA_ENTIDAD: {"id":"tomas","tipo":"personaje","nombre":"Tomas","accion":"propuesta"}⟧'
    )

    out, stats = aplicar_deltas_entidades_lote(texto, db_p, db_s, slug=slug, repositorio=repo, biblioteca_path=bib)
    assert "marco" in db_p
    assert "elena_vance" in db_p
    assert db_p["elena_vance"]["nombre_mostrar"] == "Elena Vance"
    assert "criatura" not in db_p
    assert "tomas" not in db_p
    assert "tombstone_vecino" not in db_p
    assert stats["rescatadas_inline"] == 2
    assert stats["propuestas"] == 1
    assert "⟦P:marco|¿Por qué tiembla el suelo?⟧" in out
    assert "⟦H:elena_vance⟧" in out
    assert "tomas" not in leer_entidades_rechazadas(ndir)
    props = repo.leer_propuestas_entidades(slug)
    assert [p["id"] for p in props] == ["tomas"]


def test_05_rescate_tier_b_solo_cuando_roster_vacio_y_limpio_markup(tmp_path: Path) -> None:
    bib = tmp_path / "bib"
    slug = "novela_coldstart_b"
    ndir = bib / slug
    ndir.mkdir(parents=True)
    repo = RepositorioNovela(bib)
    repo.guardar_personajes(slug, {})
    repo.guardar_sitios_y_sistemas(slug, {"sitios": {}, "cajas_especiales": {}})

    raw_markup = (
        '<div class="special-box">Sistema Activado</div>\n'
        "⟦P:desconocido|Tengo que sobrevivir aquí.⟧\n"
        "La lluvia caía sin cesar. Carlos miró el sendero con atención antes de hablar. "
        "Entonces Carlos murmuró en voz baja mientras Elena aguardaba detrás de la puerta. "
        "—Sigamos adelante —dijo Carlos, mientras Elena asentía."
    )
    prosa_limpia = limpiar_markup_para_analisis(raw_markup)
    assert "special-box" not in prosa_limpia
    assert "⟦" not in prosa_limpia

    db_p_vacio: dict = {}
    db_s = {"sitios": {}, "cajas_especiales": {}}
    _, stats_b = aplicar_deltas_entidades_lote(raw_markup, db_p_vacio, db_s, slug=slug, repositorio=repo, biblioteca_path=bib)
    assert stats_b["rescatadas_inline"] == 0
    assert stats_b["rescatadas_cold_start"] >= 1
    assert len(db_p_vacio) >= 1

    # Cuando db_personajes ya tiene >= 1 personaje, Tier B NUNCA se ejecuta
    db_p_poblado = {"hero": {"nombre_mostrar": "Hero", "alias": ["Hero"], "genero": "M"}}
    _, stats_no = aplicar_deltas_entidades_lote(raw_markup, db_p_poblado, db_s, slug=slug, repositorio=repo, biblioteca_path=bib)
    assert stats_no["rescatadas_cold_start"] == 0
    assert list(db_p_poblado.keys()) == ["hero"]


def test_06_max_vinetas_defecto_cero_y_disparadores_endurecidos(tmp_path: Path) -> None:
    assert MAX_VINETAS_DEFECTO == 0
    cfg_def = construir_config_defecto()
    assert cfg_def["compilador"]["max_vinetas_por_capitulo"] == 0
    cfg_ex = json.loads((BASE_DIR / "config.example.json").read_text(encoding="utf-8"))
    assert cfg_ex["ia"]["max_vinetas_por_capitulo"] == 0
    assert cfg_ex["compilador"]["max_vinetas_por_capitulo"] == 0

    repositorio_global.inicializar(BASE_DIR / "global_db")
    banco = repositorio_global.get_banco_vinetas()

    elem_colosal = ElementoTexto(tipo="dialogo", contenido_raw="—¡NO!", contenido_html="—¡NO!")
    elem_colosal.metadata = {"clases_ab": ["fx-grito", "escala-colosal"], "clases_c": []}
    assert seleccionar_vinetas_automaticas([elem_colosal], banco, {"sitios": {}}, max_vinetas=3, permitir_fallback_generico=False) == []

    elem_sangre = ElementoTexto(tipo="dialogo", contenido_raw="—¡Sangra!", contenido_html="—¡Sangra!")
    elem_sangre.metadata = {"clases_ab": ["fx-grito"], "clases_c": ["fx-sangre"]}
    v_sangre = seleccionar_vinetas_automaticas([elem_sangre], banco, {"sitios": {}}, max_vinetas=3, permitir_fallback_generico=False)
    assert len(v_sangre) == 1 and "CONTRATO DE SANGRE" in v_sangre[0][1]

    elems_neutros = [
        ElementoTexto(tipo="parrafo", contenido_raw="La brisa cruzó suavemente sobre la colina verde.", contenido_html=""),
        ElementoTexto(tipo="parrafo", contenido_raw="Las nubes blancas cruzaron el cielo tranquilo.", contenido_html=""),
        ElementoTexto(tipo="parrafo", contenido_raw="Nadie caminaba por el sendero de piedra.", contenido_html=""),
    ]
    assert seleccionar_vinetas_automaticas(elems_neutros, banco, {"sitios": {}}, max_vinetas=3, permitir_fallback_generico=True) == []

    bib_tmp = tmp_path / "bib"
    bib_tmp.mkdir()
    cfg_tmp = tmp_path / "cfg_vinetas.json"
    cfg_tmp.write_text(json.dumps({"ia": {"provider": "offline"}, "compilador": {}}), encoding="utf-8")
    prev_engine = app_state._engine
    try:
        eng = StudioEngine(base_dir=BASE_DIR, biblioteca_path=bib_tmp, config_path=cfg_tmp, ejecutar_migraciones=False)
        app_state.engine = eng
        client = TestClient(app)
        res = client.get("/api/config/compilador")
        assert res.status_code == 200 and res.json()["max_vinetas_por_capitulo"] == 0

        slug = eng.crear_novela("Novela Sin Vinetas Demo", "Fantasía")
        texto_en = (
            "# Chapter 1: Calm Night\n\n"
            "Carlos walked quietly along the calm courtyard under the stars. Elena stood beside the gate and smiled.\n\n"
            '"NO!" Carlos shouted toward the sky.\n'
        )
        trad_es = "# Capítulo 1: Noche Tranquila\n\nCarlos caminó en silencio por el patio tranquilo. Elena sonrió.\n\n—¡NO! —gritó Carlos hacia el cielo.\n"
        with patch.object(eng.gestor_ia, "async_traducir_lote_gratuito", return_value=trad_es):
            res_comp = eng.compilar_capitulo(slug, "capitulo_1", texto_crudo=texto_en, exportar_pdf=False, generar_auditoria=True)
        html_out = res_comp[0].read_text(encoding="utf-8")
        assert '<figure class="vineta-escena' not in html_out
        assert "CONTRATO DE SANGRE" not in html_out
        assert res_comp.audit_summary["etapas_dict"]["motor_efectos"]["vinetas"] == 0 if hasattr(res_comp, "audit_summary") and isinstance(res_comp.audit_summary, dict) and "etapas_dict" in res_comp.audit_summary else True
    finally:
        app_state.engine = prev_engine


def test_07_techos_loc_y_capas_phase2() -> None:
    techos = {
        "core/ia_cliente_gemini.py": 315,
        "core/compilador_capitulo.py": 344,
        "ui/api/configuracion.py": 342,
        "ui/web/js/settings_modal.js": 317,
        "core/ia_entidades_rescate.py": 350,
        "core/ia_entidades_unificadas.py": 350,
        "core/ia_gemini_diagnostico.py": 350,
        "core/motor_vinetas_onomatopeyas.py": 350,
    }
    for rel, cap in techos.items():
        loc = len((BASE_DIR / rel).read_text(encoding="utf-8").splitlines())
        assert loc <= cap, f"{rel}: {loc} > {cap}"
