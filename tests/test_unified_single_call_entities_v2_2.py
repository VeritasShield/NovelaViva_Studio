"""
tests/test_unified_single_call_entities_v2_2.py - Pruebas herméticas ($0 COP) para v2.2.0 unificado.
Verifica: 1 sola llamada LLM por capítulo, auto-registro personaje/sitio, remapeo y degradación segura,
propagación multi-lote, tombstones aislados, idempotencia cache_hit, selector tri-estado y caché v2.2.
"""

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.compilador_capitulo import ejecutar_compilacion_capitulo
from core.ia_entidades_unificadas import (
    aplicar_deltas_entidades_lote,
    leer_entidades_rechazadas,
    registrar_entidad_rechazada,
)
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION, resolver_modo_descubrimiento_entidades
from core.ia_gemini_prompt import construir_system_instruction_traduccion
from core.studio_engine import StudioEngine
from ui.server import app, app_state


def _dyn_fake_key(tag: str) -> str:
    return "".join(["AI", "za", "Test", tag, "9988776655443322"])


def _crear_engine_aislado(tmp_path: Path, modo: str = "unificado", extra_ia: dict | None = None) -> tuple[StudioEngine, str]:
    bib = tmp_path / "biblioteca_novelas"
    cfg_path = tmp_path / "config.json"
    ia_cfg = {
        "provider": "gemini",
        "fallback_to_offline": False,
        "modo_descubrimiento_entidades": modo,
        "gemini": {"model": "gemini-3.8-flash", "api_key": _dyn_fake_key("Unified")},
    }
    if extra_ia:
        ia_cfg.update(extra_ia)
    cfg = {
        "paths": {"global_db": "global_db", "biblioteca_novelas": str(bib)},
        "ia": ia_cfg,
        "compilador": {"max_notas_editor_por_capitulo": 0, "permitir_vinetas_decorativas_genericas": False},
        "prompts": {"traduccion_literaria": "Traduce al español según {glosario}:\n{texto}"},
        "auditoria": {"habilitado": True, "max_retencion": 5},
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    base_dir = Path(__file__).resolve().parent.parent
    eng = StudioEngine(base_dir=base_dir, biblioteca_path=bib, config_path=cfg_path, ejecutar_migraciones=False)
    slug = eng.crear_novela("Crónica Unificada Demo", "Fantasía")
    eng.repositorio.guardar_personajes(slug, {
        "arthur_hale": {
            "nombre_mostrar": "Arthur Hale",
            "alias": ["Arthur Hale", "Maestro Hale"],
            "genero": "M",
            "emoji": "🗡️",
            "css_alias": "arthur",
            "color_texto": "#60a5fa",
            "color_fondo": "rgba(30, 58, 138, 0.45)",
            "color_borde": "rgba(96, 165, 250, 0.4)",
            "fuente_especial": "Cinzel",
            "personalidad": "Espadachín veterano",
        }
    })
    return eng, slug


class _MockHttpResp:
    def __init__(self, payload: dict) -> None:
        self.status = 200
        self._payload = payload

    async def __aenter__(self) -> "_MockHttpResp":
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False

    async def json(self) -> dict:
        return self._payload

    async def text(self) -> str:
        return json.dumps(self._payload)


def test_01_single_call_e2e_autoregistro_personaje_sitio_y_auditoria(tmp_path: Path) -> None:
    eng, slug = _crear_engine_aislado(tmp_path, modo="unificado")
    cap_txt = (
        "# Chapter 1: Nocturne Gate\n\n"
        "The heavy rain fell while Arthur Hale stepped into Nightfall Sanctuary and waited in the courtyard.\n\n"
        '"Stay alert tonight, because the enemy is near," Valeria Quinn whispered to him.'
    )
    (eng.biblioteca_path / slug / "capitulos_crudos" / "capitulo_1.txt").write_text(cap_txt, encoding="utf-8")

    llm_calls: list[dict] = []
    respuesta_llm = (
        "# Capítulo 1: Puerta del Nocturno\n\n"
        "Mientras caía la lluvia, Arthur Hale se encontraba en Santuario del Ocaso aguardando con calma.\n\n"
        "⟦H:valeria_quinn⟧ —Mantente alerta esta noche —susurró Valeria Quinn con suavidad.\n\n"
        '⟦PROPUESTA_ENTIDAD: {"id":"valeria_quinn","tipo":"personaje","nombre_mostrar":"Valeria Quinn","alias":["Valeria"],"genero":"F","rol":"Centinela nocturna"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"santuario_ocaso","tipo":"sitio","nombre_mostrar":"Santuario del Ocaso","claves":["Nightfall Sanctuary","Santuario del Ocaso"]}⟧'
    )

    class _Sess:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_Sess":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> _MockHttpResp:
            llm_calls.append({"url": url, "json": json})
            return _MockHttpResp({"candidates": [{"content": {"parts": [{"text": respuesta_llm}]}}]})

    with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _Sess), patch(
        "core.ia_cliente_gemini.esperar_pacing_clave", return_value=None
    ), patch("core.ia_descubrimiento_offline.DescubridorOffline.descubrir_entidades_offline", side_effect=AssertionError("No debe ejecutarse offline en Gemini unificado")):
        res = ejecutar_compilacion_capitulo(eng, slug, "capitulo_1", generar_auditoria=True)

    assert len(llm_calls) == 1
    sys_txt = llm_calls[0]["json"]["systemInstruction"]["parts"][0]["text"]
    assert "ENTIDADES NUEVAS Y ALIAS" in sys_txt
    import re
    nums_u = re.findall(r"(?m)^(\d+)\.\s+", sys_txt)
    assert nums_u == [str(i) for i in range(1, len(nums_u) + 1)]

    db_p = eng.repositorio.leer_personajes(slug)
    db_s = eng.repositorio.leer_sitios_y_sistemas(slug)
    assert "valeria_quinn" in db_p
    assert db_p["valeria_quinn"]["genero"] == "F"
    assert "santuario_ocaso" in db_s["sitios"]

    html = res.ruta_html.read_text(encoding="utf-8")
    assert "Valeria Quinn" in html
    assert "PROPUESTA_ENTIDAD" not in html

    aud_json = json.loads(res.ruta_auditoria.read_text(encoding="utf-8"))
    assert aud_json["metricas_calidad"]["tag_survival_rate"] == 1.0
    assert aud_json["metricas_calidad"]["dom_residual_tag_count"] == 0
    etapa_trad = next(e for e in aud_json["etapas"] if e["nombre"] == "traduccion_ia")
    assert etapa_trad["delta_stats"]["modo_descubrimiento"] == "unificado"
    assert etapa_trad["delta_stats"]["deltas_entidades"]["auto_registradas"] == 2


def test_02_remapeo_canonico_y_degradacion_limpia_de_slugs_no_registrados(tmp_path: Path) -> None:
    eng, slug = _crear_engine_aislado(tmp_path)
    novel_dir = eng.biblioteca_path / slug
    registrar_entidad_rechazada(novel_dir, "espectro_burlon")
    db_p = eng.repositorio.leer_personajes(slug)
    db_s = eng.repositorio.leer_sitios_y_sistemas(slug)

    texto_ia = (
        "⟦H:maestro_hale⟧ —Escuchen todos.\n"
        "⟦P:maestro_hale|¿Quién anda ahí?⟧\n"
        "⟦H:espectro_burlon⟧ —No deberías verme.\n"
        "⟦P:en_cola_solamente|Pensamiento de entidad en cola.⟧\n"
        "⟦H:fantasma_sin_registro⟧ —Hola desde las sombras.\n"
        '⟦PROPUESTA_ENTIDAD: {"id":"maestro_hale","accion":"alias","alias":["Anciano Hale"]}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"espectro_burlon","tipo":"personaje","nombre_mostrar":"Espectro Burlon","genero":"O"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id":"en_cola_solamente","accion":"propuesta","tipo":"personaje","nombre_mostrar":"Sombra Opcional","genero":"O"}⟧\n'
        '⟦PROPUESTA_ENTIDAD: {"id": roto_json}⟧'
    )
    out, stats = aplicar_deltas_entidades_lote(
        texto_ia, db_p, db_s, slug=slug, repositorio=eng.repositorio, biblioteca_path=eng.biblioteca_path,
    )

    assert "PROPUESTA_ENTIDAD" not in out
    assert "⟦H:arthur_hale⟧ —Escuchen todos." in out
    assert "⟦P:arthur_hale|¿Quién anda ahí?⟧" in out
    assert out.count("⟦H:desconocido⟧") == 2
    assert "<em>Pensamiento de entidad en cola.</em>" in out
    assert "⟦H:espectro_burlon⟧" not in out
    assert "⟦H:fantasma_sin_registro⟧" not in out
    assert "⟦P:en_cola_solamente|" not in out
    assert "Anciano Hale" in db_p["arthur_hale"]["alias"]
    assert "espectro_burlon" not in db_p
    assert "en_cola_solamente" not in db_p
    assert stats["alias_fusionados"] == 1
    assert stats["descartadas"] == 1
    assert stats["propuestas"] == 1
    assert stats["malformadas"] == 1
    assert stats["slugs_remapeados"] == 5


def test_03_propagacion_glosario_entre_lotes_multi_batch(tmp_path: Path) -> None:
    eng, slug = _crear_engine_aislado(tmp_path)
    p1 = "# Chapter 2\n\nMarcus Vance drew his blade and spoke firmly."
    p2 = '"Hold the northern gate," Marcus Vance ordered sharply.'
    cap_txt = f"{p1}\n\n{p2}"
    lotes_prompts: list[str] = []

    class _MultiSess:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "_MultiSess":
            return self

        async def __aexit__(self, *args: object) -> bool:
            return False

        def post(self, url: str, json: dict) -> _MockHttpResp:
            user_txt = json["contents"][0]["parts"][0]["text"]
            lotes_prompts.append(user_txt)
            if len(lotes_prompts) == 1:
                txt = (
                    "# Capítulo 2\n\nMarcus Vance desenvainó su hoja.\n\n"
                    '⟦PROPUESTA_ENTIDAD: {"id":"marcus_vance","tipo":"personaje","nombre_mostrar":"Marcus Vance","alias":["Comandante Vance"],"genero":"M","rol":"Oficial"}⟧'
                )
            else:
                txt = "⟦H:marcus_vance⟧ —Sostengan la puerta norte —ordenó Marcus Vance."
            return _MockHttpResp({"candidates": [{"content": {"parts": [{"text": txt}]}}]})

    with patch("core.ia_cliente_gemini.aiohttp.ClientSession", _MultiSess), patch(
        "core.ia_cliente_gemini.esperar_pacing_clave", return_value=None
    ), patch.object(eng.gestor_ia, "dividir_en_lotes", return_value=[p1, p2]):
        db_p = eng.repositorio.leer_personajes(slug)
        db_s = eng.repositorio.leer_sitios_y_sistemas(slug)
        out = asyncio.run(
            eng.gestor_ia.async_traducir_capitulo(
                cap_txt, db_personajes=db_p, db_sitios=db_s, slug=slug, biblioteca_path=eng.biblioteca_path,
            )
        )

    assert len(lotes_prompts) == 2
    assert "marcus_vance" not in lotes_prompts[0]
    assert "id=marcus_vance | nombre=Marcus Vance" in lotes_prompts[1]
    assert "PROPUESTA_ENTIDAD" not in out


def test_04_tombstones_overflow_y_cache_hit_idempotente(tmp_path: Path) -> None:
    eng, slug = _crear_engine_aislado(tmp_path)
    novel_dir = eng.biblioteca_path / slug
    db_p = eng.repositorio.leer_personajes(slug)
    db_s = eng.repositorio.leer_sitios_y_sistemas(slug)

    nombres = ["Lucia", "Mateo", "Helena", "Tomas", "Clara", "Bruno", "Nadia", "Dario", "Irene"]
    deltas = [
        {"id": n.lower(), "tipo": "personaje", "nombre_mostrar": n, "genero": "O"}
        for n in nombres
    ] + [{"id": "cliente_falso", "tipo": "personaje", "nombre_mostrar": "cliente", "genero": "O"}]
    payload_txt = "\n".join(f'⟦PROPUESTA_ENTIDAD: {json.dumps(d)}⟧' for d in deltas)
    _, st = aplicar_deltas_entidades_lote(payload_txt, db_p, db_s, slug=slug, repositorio=eng.repositorio, biblioteca_path=eng.biblioteca_path)
    assert st["auto_registradas"] == 8
    assert st["propuestas"] == 1
    assert st["descartadas"] == 1
    assert "irene" not in eng.repositorio.leer_personajes(slug)
    props = eng.repositorio.leer_propuestas_entidades(slug)
    assert [p["id"] for p in props] == ["irene"]

    prev_eng = app_state._engine
    app_state.engine = eng
    try:
        client = TestClient(app)
        del_r = client.delete(f"/api/entidades/propuestas/{slug}/irene")
        assert del_r.status_code == 200
        assert "irene" in leer_entidades_rechazadas(novel_dir)

        _, st2 = aplicar_deltas_entidades_lote(
            '⟦PROPUESTA_ENTIDAD: {"id":"irene","tipo":"personaje","nombre_mostrar":"Irene","genero":"F"}⟧',
            eng.repositorio.leer_personajes(slug), eng.repositorio.leer_sitios_y_sistemas(slug),
            slug=slug, repositorio=eng.repositorio, biblioteca_path=eng.biblioteca_path,
        )
        assert st2["descartadas"] == 1 and st2["auto_registradas"] == 0

        eng.repositorio.guardar_propuestas_entidades(slug, [{"id": "irene", "tipo": "personaje", "nombre_mostrar": "Irene", "genero": "F"}])
        app_r = client.post(f"/api/entidades/propuestas/{slug}/irene/aprobar")
        assert app_r.status_code == 200
        assert "irene" not in leer_entidades_rechazadas(novel_dir)
    finally:
        app_state.engine = prev_eng

    (novel_dir / "capitulos_crudos" / "capitulo_9.txt").write_text(
        "# Chapter 9: Quiet Night\n\nThe wind blew through the quiet street while he looked at the lanterns in the dark.\n",
        encoding="utf-8",
    )
    p_antes = novel_dir / "db_personajes.json"
    bytes_antes = p_antes.read_bytes()
    with patch.object(eng.gestor_ia, "_obtener_traduccion_cache", return_value="# Capítulo 9\n\nEscena tranquila."):
        eng.gestor_ia.ultimo_cache_schema_version = "2.2"
        eng.gestor_ia.ultimo_cache_schema_stale = True
        with patch("core.ia_entidades_unificadas.procesar_deltas_entidades", side_effect=AssertionError("No debe ingerir deltas en cache_hit")):
            res_hit = ejecutar_compilacion_capitulo(eng, slug, "capitulo_9", generar_auditoria=False)
    assert res_hit.reporte_traduccion["cache_hit"] is True
    assert p_antes.read_bytes() == bytes_antes


def test_05_ssot_modo_descubrimiento_tri_estado_y_sync_legacy(tmp_path: Path) -> None:
    assert PROMPT_SCHEMA_VERSION == "2.4"
    assert resolver_modo_descubrimiento_entidades({"ia": {"provider": "gemini"}}) == "unificado"
    assert resolver_modo_descubrimiento_entidades({"ia": {"provider": "offline"}}) == "offline"
    assert resolver_modo_descubrimiento_entidades({"ia": {"provider": "gemini", "descubrimiento_entidades_solo_offline": True}}) == "offline"
    assert resolver_modo_descubrimiento_entidades({"ia": {"provider": "gemini", "descubrimiento_entidades_solo_offline": False}}) == "dos_llamadas"
    assert resolver_modo_descubrimiento_entidades({"ia": {"provider": "gemini", "modo_descubrimiento_entidades": "unificado", "descubrimiento_entidades_solo_offline": True}}) == "unificado"

    sys_unif = construir_system_instruction_traduccion({}, incluir_entidades_unificadas=True)
    sys_no = construir_system_instruction_traduccion({}, incluir_entidades_unificadas=False)
    assert "PROPUESTA_ENTIDAD" in sys_unif
    assert "PROPUESTA_ENTIDAD" not in sys_no

    eng, _ = _crear_engine_aislado(tmp_path, modo="dos_llamadas")
    prev_eng = app_state._engine
    app_state.engine = eng
    try:
        client = TestClient(app)
        g1 = client.get("/api/config/ia").json()
        assert g1["modo_descubrimiento_entidades"] == "dos_llamadas"
        assert g1["descubrimiento_entidades_solo_offline"] is False

        p1 = client.put("/api/config/ia", json={"provider": "gemini", "model": "gemini-3.8-flash", "modo_descubrimiento_entidades": "offline"}).json()
        assert p1["modo_descubrimiento_entidades"] == "offline"
        assert p1["descubrimiento_entidades_solo_offline"] is True

        p2 = client.put("/api/config/ia", json={"provider": "gemini", "model": "gemini-3.8-flash", "modo_descubrimiento_entidades": "unificado"}).json()
        assert p2["modo_descubrimiento_entidades"] == "unificado"
        assert p2["descubrimiento_entidades_solo_offline"] is False
    finally:
        app_state.engine = prev_eng
