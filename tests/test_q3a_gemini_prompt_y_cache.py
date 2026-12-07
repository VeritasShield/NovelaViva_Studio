"""
tests/test_q3a_gemini_prompt_y_cache.py - Pruebas herméticas $0 COP de Sprint Q3-A.
Valida systemInstruction nativa, supresión <figure>/<svg>, thinkingBudget configurable,
micro-glosario estructurado, descubrimiento multi-ventana, caché versionada y reporte cache-hit.
"""

import asyncio
import json
from pathlib import Path
from typing import Any, Dict, List
import pytest

from core.ia_circuit_breaker import CircuitBreaker
from core.ia_cliente_gemini import (
    async_descubrir_entidades_gemini,
    async_traducir_lote_literario,
)
from core.ia_gemini_config import PROMPT_SCHEMA_VERSION
from core.ia_gemini_prompt import formatear_micro_glosario_estructurado
from core.studio_engine import StudioEngine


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


def _crear_motor_aislado(tmp_path: Path, gemini: bool = True, api_key: str = "", extra_ia: Dict[str, Any] | None = None, prompt_tpl: str | None = None) -> tuple[StudioEngine, str]:
    cfg_path = tmp_path / "config_q3a.json"
    bib_path = tmp_path / "bib"
    ia_cfg: Dict[str, Any] = {
        "provider": "gemini" if gemini else "offline",
        "fallback_to_offline": False if gemini else True,
        "descubrimiento_entidades_solo_offline": True,
        "gemini": {"model": "gemini-3-flash-preview", "api_key": api_key},
    }
    if extra_ia:
        ia_cfg.update(extra_ia)
    cfg = {
        "paths": {"global_db": "global_db", "biblioteca_novelas": str(bib_path)},
        "ia": ia_cfg,
        "prompts": {
            "traduccion_literaria": prompt_tpl or "Traduce al español.\n{glosario}\n{texto}",
            "descubrir_entidades": "Conocidos: {conocidos_json}\nTexto:\n{texto}",
        },
        "auditoria": {"habilitado": True, "max_retencion": 5},
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    base_dir = Path(__file__).resolve().parent.parent
    engine = StudioEngine(base_dir=base_dir, biblioteca_path=bib_path, config_path=cfg_path, ejecutar_migraciones=False)
    slug = engine.crear_novela("Crónica Horizonte", "Fantasía")
    engine.repositorio.guardar_personajes(slug, {
        "elena": {"nombre_mostrar": "Elena", "alias": ["Elena", "Guardiana"], "genero": "F", "emoji": "🗡️", "css_alias": "elena", "personalidad": "Capitana de la guardia fronteriza"},
        "marco": {"nombre_mostrar": "Marco", "alias": ["Marco"], "genero": "M", "emoji": "🛡️", "css_alias": "marco", "personalidad": "Estratega del consejo"},
    })
    return engine, slug


def test_01_system_instruction_nativa_sin_svg_thinking_budget_y_auditoria(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mock_secret = "AIza" + "SySecretTestKey1234567890abcd"
    legacy_tpl = (
        "Actúa como Motor Editorial.\n{glosario}\n\n"
        "3. PENSAMIENTOS INTERNOS (<em>): Envuelve en <em>...</em> todo pensamiento.\n"
        "6. VIÑETAS SVG Y CLÍMAX: Inserta <figure class=\"vineta-escena\"><svg viewBox=\"0 0 100 100\"></svg></figure>.\n\n"
        "Texto a traducir:\n{texto}"
    )
    engine, slug = _crear_motor_aislado(
        tmp_path,
        gemini=True,
        api_key=mock_secret,
        extra_ia={"gemini": {"model": "gemini-3-flash-preview", "api_key": mock_secret, "thinking_budget": 256}},
        prompt_tpl=legacy_tpl,
    )
    cap_file = engine.biblioteca_path / slug / "capitulos_crudos" / "capitulo_1.txt"
    cap_file.write_text('# Chapter 1: Rain\n\nElena looked outside and said, "Time to move."', encoding="utf-8")

    payloads: List[Dict[str, Any]] = []

    async def _no_pacing(*_: object, **__: object) -> None:
        return None

    def _fake_post(self: Any, url: str, **kwargs: Any) -> _FakeResp:
        payloads.append(kwargs.get("json") or {})
        return _FakeResp(200, {
            "candidates": [{"content": {"parts": [{"text": "# Capítulo 1: Lluvia\n\n⟦H:elena⟧ —Es hora de movernos —dijo Elena."}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 40, "totalTokenCount": 90},
        })

    monkeypatch.setattr("core.ia_cliente_gemini.esperar_pacing_clave", _no_pacing)
    monkeypatch.setattr("aiohttp.ClientSession.post", _fake_post)

    res = engine.compilar_capitulo(slug, "capitulo_1", generar_auditoria=True, forzar_re_traduccion=True)
    assert len(payloads) == 1
    pl = payloads[0]
    assert "systemInstruction" in pl
    sys_txt = pl["systemInstruction"]["parts"][0]["text"]
    assert "⟦H:desconocido⟧" in sys_txt
    assert "⟦H:anonimo⟧" in sys_txt
    assert "⟦P:id|texto" in sys_txt
    assert "VIÑETAS SVG" not in sys_txt
    assert "<svg viewBox=" not in sys_txt
    assert "{glosario}" not in sys_txt and "{texto}" not in sys_txt
    assert pl["generationConfig"]["thinkingConfig"]["thinkingBudget"] == 256
    assert pl["contents"][0]["role"] == "user"
    user_txt = pl["contents"][0]["parts"][0]["text"]
    assert "[GLOSARIO ESTRUCTURADO]:" in user_txt and "id=elena" in user_txt
    assert "REGLAS ESTRICTAS DE DIÁLOGO" not in user_txt

    assert res.ruta_auditoria is not None
    aud_raw = res.ruta_auditoria.read_text(encoding="utf-8")
    assert mock_secret not in aud_raw
    aud_data = json.loads(aud_raw)
    assert len(aud_data["system_instructions"]) == 1
    assert aud_data["llamadas_ia"][0]["prompt_schema_version"] == PROMPT_SCHEMA_VERSION
    assert aud_data["llamadas_ia"][0]["cache_schema_stale"] is False

    # Default thinking_budget = 0 when omitted from config
    pl_default: List[Dict[str, Any]] = []

    def _capture_default(self: Any, url: str, **kwargs: Any) -> _FakeResp:
        pl_default.append(kwargs.get("json") or {})
        return _FakeResp(200, {"candidates": [{"content": {"parts": [{"text": "—Hola —dijo Marco."}]}}]})

    monkeypatch.setattr("aiohttp.ClientSession.post", _capture_default)
    txt_def, _, err_def = asyncio.run(async_traducir_lote_literario(
        'Marco said, "Hello."', "- id=marco | nombre=Marco", CircuitBreaker(),
        ["k_test"], "gemini-3-flash-preview", {}, {"traduccion_literaria": legacy_tpl},
    ))
    assert err_def is None and txt_def
    assert pl_default[0]["generationConfig"]["thinkingConfig"]["thinkingBudget"] == 0


def test_02_micro_glosario_estructurado_determinista() -> None:
    db_p = {
        "marco": {"nombre_mostrar": "Marco", "alias": ["Marco", "Capitán"], "genero": "M", "personalidad": "Estratega " * 20},
        "elena": {"nombre_mostrar": "Elena", "alias": ["Elena"], "genero": "F", "personalidad": "Exploradora ágil"},
        "ausente": {"nombre_mostrar": "Ausente", "alias": ["Sombra"], "genero": "O", "personalidad": "No aparece"},
    }
    db_s = {"sitios": {"posada_norte": {"subtitulo_escena": "Posada del Norte", "nombres_clave": ["Posada del Norte"]}}}
    texto = "Elena y Marco entraron en la Posada del Norte."
    bloque_1, meta_1 = formatear_micro_glosario_estructurado(texto, db_p, db_s)
    db_p_rev = dict(reversed(list(db_p.items())))
    bloque_2, meta_2 = formatear_micro_glosario_estructurado(texto, db_p_rev, db_s)
    assert bloque_1 == bloque_2 and meta_1 == meta_2
    assert "- id=elena | nombre=Elena | genero=F | alias=Elena | rol=Exploradora ágil" in bloque_1
    assert "- id=marco | nombre=Marco | genero=M | alias=Marco, Capitán | rol=" in bloque_1
    assert len(meta_1["personajes"]["marco"]["rol"]) <= 60
    assert "ausente" not in meta_1["personajes"]
    assert "sitio_id=posada_norte" in bloque_1
    assert bloque_1.index("id=elena") < bloque_1.index("id=marco")


def test_03_descubrimiento_multiventana_y_conocidos_deterministas(monkeypatch: pytest.MonkeyPatch) -> None:
    inicio = "Inicio del capítulo con Elena revisando documentos antiguos. " * 60
    medio = "En la sección intermedia Marco inspeccionó el mapa central. " * 60
    cola = "Finalmente, en el último tramo apareció Zara Vance portando un farol dorado. " * 25
    texto_largo = f"{inicio}\n\n{medio}\n\n{cola}"
    assert len(texto_largo) > 8500
    assert texto_largo.index("Zara Vance") > 5000

    conocidos = {f"Entidad_{i:03d}" for i in range(75)} | {"Elena", "Marco"}
    captured_prompts: List[str] = []

    async def _no_pacing(*_: object, **__: object) -> None:
        return None

    def _fake_post(self: Any, url: str, **kwargs: Any) -> _FakeResp:
        pl = kwargs.get("json") or {}
        captured_prompts.append(pl["contents"][0]["parts"][0]["text"])
        return _FakeResp(200, {"candidates": [{"content": {"parts": [{"text": "[]"}]}}]})

    monkeypatch.setattr("core.ia_cliente_gemini.esperar_pacing_clave", _no_pacing)
    monkeypatch.setattr("aiohttp.ClientSession.post", _fake_post)

    prompts = {"descubrir_entidades": "Conocidos: {conocidos_json}\n\nTexto:\n{texto}"}
    res_1 = asyncio.run(async_descubrir_entidades_gemini(texto_largo, conocidos, {}, CircuitBreaker(), ["k_1"], "gemini-3-flash-preview", {}, prompts))
    res_2 = asyncio.run(async_descubrir_entidades_gemini(texto_largo, set(conocidos), {}, CircuitBreaker(), ["k_1"], "gemini-3-flash-preview", {}, prompts))
    assert res_1 == [] and res_2 == []
    assert len(captured_prompts) == 2
    assert captured_prompts[0] == captured_prompts[1]
    assert "Zara Vance" in captured_prompts[0]
    assert "mapa central" in captured_prompts[0]
    assert "Elena" in captured_prompts[0] and "Marco" in captured_prompts[0]


def test_04_cache_prompt_schema_version_y_stale_audit_trace(tmp_path: Path) -> None:
    engine, slug = _crear_motor_aislado(tmp_path, gemini=True, api_key="")
    raw_en = '# Chapter 2: Vault\n\nElena looked at the heavy door and said, "This was sealed before they left."'
    (engine.biblioteca_path / slug / "capitulos_crudos" / "capitulo_2.txt").write_text(raw_en, encoding="utf-8")

    from core.sanitizador_literario import SanitizadorLiterario
    seg = SanitizadorLiterario.segmentar_bloques_narrativos(SanitizadorLiterario.limpiar_ruido_scraper(raw_en))
    cache_hash = engine.gestor_ia.calcular_hash_traduccion(seg)
    cache_dir = engine.biblioteca_path / slug / ".cache_traduccion"
    cache_dir.mkdir(parents=True, exist_ok=True)
    legacy_file = cache_dir / f"{cache_hash}_gemini.json"
    legacy_file.write_text(json.dumps({
        "tier": "gemini",
        "hash": cache_hash,
        "texto_traducido": "# Capítulo 2: Bóveda\n\n—Está sellada —dijo Elena a Marco.",
    }), encoding="utf-8")

    res_stale = engine.compilar_capitulo(slug, "capitulo_2", generar_auditoria=True)
    assert res_stale.ruta_auditoria is not None
    aud_stale = json.loads(res_stale.ruta_auditoria.read_text(encoding="utf-8"))
    md_stale = res_stale.ruta_auditoria.with_suffix(".md").read_text(encoding="utf-8")
    etapa_cache = next(e for e in aud_stale["etapas"] if e["nombre"] == "cache_y_roster")
    assert etapa_cache["delta_stats"]["cache_hit"] is True
    assert etapa_cache["delta_stats"]["cache_schema_stale"] is True
    assert aud_stale["llamadas_ia"][0]["cache_schema_stale"] is True
    assert aud_stale["llamadas_ia"][0]["prompt_schema_version"] is None
    assert aud_stale["metricas_calidad"]["cache_schema_stale"] is True
    assert "schema=legacy stale=True" in md_stale

    # New cache write stores active PROMPT_SCHEMA_VERSION and marks cache_schema_stale=False
    engine.repositorio.guardar_traduccion_cache(slug, cache_hash, "# Capítulo 2: Bóveda\n\n⟦H:elena⟧ —Está sellada —dijo Elena.", tier="gemini")
    guardado = json.loads(legacy_file.read_text(encoding="utf-8"))
    assert guardado["prompt_schema_version"] == PROMPT_SCHEMA_VERSION

    res_fresh = engine.compilar_capitulo(slug, "capitulo_2", generar_auditoria=True)
    assert res_fresh.ruta_auditoria is not None
    aud_fresh = json.loads(res_fresh.ruta_auditoria.read_text(encoding="utf-8"))
    md_fresh = res_fresh.ruta_auditoria.with_suffix(".md").read_text(encoding="utf-8")
    assert aud_fresh["llamadas_ia"][0]["prompt_schema_version"] == PROMPT_SCHEMA_VERSION
    assert aud_fresh["llamadas_ia"][0]["cache_schema_stale"] is False
    assert aud_fresh["metricas_calidad"]["cache_schema_stale"] is False
    assert f"schema={PROMPT_SCHEMA_VERSION} stale=False" in md_fresh


def test_05_ultimo_reporte_traduccion_cache_hit_sin_api_key(tmp_path: Path) -> None:
    engine, slug = _crear_motor_aislado(tmp_path, gemini=True, api_key="")
    raw_en = '# Chapter 3: Bridge\n\nMarco was waiting with Elena in the rain before the door and said, "Look at that."'
    (engine.biblioteca_path / slug / "capitulos_crudos" / "capitulo_3.txt").write_text(raw_en, encoding="utf-8")

    from core.sanitizador_literario import SanitizadorLiterario
    seg = SanitizadorLiterario.segmentar_bloques_narrativos(SanitizadorLiterario.limpiar_ruido_scraper(raw_en))
    cache_hash = engine.gestor_ia.calcular_hash_traduccion(seg)
    engine.repositorio.guardar_traduccion_cache(slug, cache_hash, "# Capítulo 3: Puente\n\nMarco esperó junto al puente bajo la lluvia.", tier="gemini")

    res = engine.compilar_capitulo(slug, "capitulo_3", generar_auditoria=True)
    assert res.reporte_traduccion["proveedor_usado"] == "gemini_cache"
    assert res.reporte_traduccion["cache_hit"] is True
    assert res.reporte_traduccion["prompt_schema_version"] == PROMPT_SCHEMA_VERSION
    assert res.diagnostico_motor["origen_traduccion"] == "cache_gemini"

    # Verify fallback cache reporting when no _gemini.json exists
    (engine.biblioteca_path / slug / ".cache_traduccion" / f"{cache_hash}_gemini.json").unlink()
    engine.gestor_ia._cache_traduccion.clear()
    engine.repositorio.guardar_traduccion_cache(slug, cache_hash, "# Capítulo 3: Puente\n\nMarco aguardó junto al puente.", tier="fallback")
    res_fb = engine.compilar_capitulo(slug, "capitulo_3", generar_auditoria=True)
    assert res_fb.reporte_traduccion["proveedor_usado"] == "fallback_cache"
    assert res_fb.diagnostico_motor["origen_traduccion"] == "cache_fallback"
