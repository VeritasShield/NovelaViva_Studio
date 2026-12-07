"""
tests/fixtures_golden_cases.py - Fixtures sintéticas 100% herméticas ($0 COP) para Sprint Q3-C.
Prohibido incluir nombres, alias, ubicaciones o frases específicas de novelas reales.
"""

import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from core.parser_texto import ParserTexto
from core.repositorio_global import repositorio_global
from core.studio_engine import StudioEngine

DB_CAST_BASE: Dict[str, Dict[str, Any]] = {
    "elena": {
        "nombre_mostrar": "Elena",
        "alias": ["Elena", "Capitana"],
        "genero": "F",
        "emoji": "🗡️",
        "css_alias": "elena",
        "personalidad": "Capitana de vanguardia en la torre fronteriza",
    },
    "marco": {
        "nombre_mostrar": "Marco",
        "alias": ["Marco", "Cronista"],
        "genero": "M",
        "emoji": "🛡️",
        "css_alias": "marco",
        "personalidad": "Cronista táctico y guardián del archivo",
    },
    "sora": {
        "nombre_mostrar": "Sora",
        "alias": ["Sora"],
        "genero": "F",
        "emoji": "🔭",
        "css_alias": "sora",
        "personalidad": "Observadora de señales en la muralla",
    },
    "taro": {
        "nombre_mostrar": "Taro",
        "alias": ["Taro"],
        "genero": "M",
        "emoji": "🧭",
        "css_alias": "taro",
        "personalidad": "Navegante de rutas del norte",
    },
    "valeria": {
        "nombre_mostrar": "Valeria",
        "alias": ["Valeria"],
        "genero": "F",
        "emoji": "📜",
        "css_alias": "valeria",
        "personalidad": "Archivista ausente de la escena principal",
    },
}

DB_SITIOS_BASE: Dict[str, Any] = {
    "sitios": {
        "posada_norte": {
            "nombres_clave": ["Posada del Norte", "posada norte"],
            "subtitulo_escena": "Posada del Norte",
            "titulo_ornamental": "Posada del Norte",
            "cita_impacto": None,
            "svg_predeterminado": None,
            "color_atmosfera": "#1e1b4b",
            "clase_extra": "",
        },
        "torre_central": {
            "nombres_clave": ["Torre Central"],
            "subtitulo_escena": "Torre Central",
            "titulo_ornamental": "Torre Central",
            "cita_impacto": None,
            "svg_predeterminado": None,
            "color_atmosfera": "#1e1b4b",
            "clase_extra": "",
        },
    },
    "cajas_especiales": {},
}


class FakeGeminiResponse:
    """Respuesta HTTP asíncrona sintética para mockear aiohttp en pruebas $0 COP."""

    def __init__(self, status: int, data: Dict[str, Any]) -> None:
        self.status = status
        self._data = data

    async def json(self) -> Dict[str, Any]:
        return self._data

    async def text(self) -> str:
        return json.dumps(self._data)

    async def __aenter__(self) -> "FakeGeminiResponse":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


def crear_engine_golden(
    tmp_path: Path,
    *,
    gemini: bool = True,
    api_key: str = "",
    max_retencion: int = 5,
    prompt_tpl: Optional[str] = None,
    db_personajes: Optional[Dict[str, Any]] = None,
    db_sitios: Optional[Dict[str, Any]] = None,
) -> Tuple[StudioEngine, str]:
    """Crea un StudioEngine totalmente aislado en `tmp_path` con elenco sintético genérico."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    cfg_path = tmp_path / "config_golden.json"
    bib_path = tmp_path / "bib_golden"
    cfg: Dict[str, Any] = {
        "paths": {"global_db": "global_db", "biblioteca_novelas": str(bib_path)},
        "ia": {
            "provider": "gemini" if gemini else "offline",
            "fallback_to_offline": not gemini,
            "descubrimiento_entidades_solo_offline": True,
            "gemini": {
                "model": "gemini-3-flash-preview",
                "api_key": api_key,
            },
        },
        "prompts": {
            "traduccion_literaria": prompt_tpl or "Traduce al español.\n{glosario}\n{texto}",
            "descubrir_entidades": "Conocidos: {conocidos_json}\n\nTexto:\n{texto}",
        },
        "auditoria": {"habilitado": True, "max_retencion": max_retencion},
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    base_dir = Path(__file__).resolve().parent.parent
    engine = StudioEngine(
        base_dir=base_dir,
        biblioteca_path=bib_path,
        config_path=cfg_path,
        ejecutar_migraciones=False,
    )
    slug = engine.crear_novela("Crónica Sintética", "Fantasía")
    engine.repositorio.guardar_personajes(slug, db_personajes if db_personajes is not None else {
        k: dict(v) for k, v in DB_CAST_BASE.items() if k in ("elena", "marco", "sora")
    })
    engine.repositorio.guardar_sitios_y_sistemas(slug, db_sitios if db_sitios is not None else dict(DB_SITIOS_BASE))
    return engine, slug


def crear_parser_golden(
    db_personajes: Optional[Dict[str, Any]] = None,
    db_sitios: Optional[Dict[str, Any]] = None,
    audit: Optional[Any] = None,
) -> ParserTexto:
    """Inicializa ParserTexto hermético usando los léxicos canónicos de `global_db`."""
    global_dir = Path(__file__).resolve().parent.parent / "global_db"
    repositorio_global.inicializar(global_dir)
    personajes = db_personajes if db_personajes is not None else dict(DB_CAST_BASE)
    sitios = db_sitios if db_sitios is not None else dict(DB_SITIOS_BASE)
    return ParserTexto(personajes, sitios, repositorio_global.get_verbos_dialogo(), audit=audit)


GC01_RAW_ES = (
    "# Capítulo 1: Guardia Nocturna\n\n"
    "—¿Escuchaste los pasos junto al portón? —preguntó Elena.\n\n"
    "—Sí, pero ya no hay nadie afuera —respondió Marco.\n\n"
    "—Revisa el corredor superior.\n\n"
    "—Voy ahora mismo.\n\n"
    "—No dejes abierta la linterna."
)

GC01_RAW_EN = (
    '# Chapter 1: Night Watch\n\n'
    'Elena looked at the dark hall and said, "Elena thinks we should seal the gate before dusk."\n\n'
    'Marco was standing before the door and asked, "Did Marco check the map this morning?"'
)

GC01_GEMINI_MOCK = (
    "# Capítulo 1: Guardia Nocturna\n\n"
    "⟦H:elena⟧ —Elena cree que deberíamos sellar la puerta antes del anochecer —dijo Elena.\n\n"
    "⟦H:marco⟧ —¿Marco revisó el mapa esta mañana? —preguntó Marco."
)

GC03_POV_RAW_ES = (
    "# Capítulo 3: Dos Miradas\n\n"
    "Elena inspeccionó el puente de piedra bajo la lluvia.\n\n"
    "<em>¿Llegarán los mensajeros antes del alba?</em> Ella ajustó su capa con calma.\n\n"
    "«No puedo dudar ahora», pensó Elena mirando el horizonte.\n\n"
    "***\n\n"
    "Marco ordenó las bitácoras en silencio.\n\n"
    "<em>Falta un sello en este pergamino.</em> Él levantó la lámpara con cuidado."
)

GC07_DRIFT_RAW_EN = "\n\n".join(
    f'{"Elena" if i % 2 == 0 else "Marco"} looked before the door and said, "Line number {i + 1}."'
    for i in range(30)
)
GC07_DRIFT_TRANSLATED_29 = "\n\n".join(f"—Línea número {i + 1}." for i in range(29))

GC08_LEDGER_RAW_ES = (
    "# Capítulo 8: Registro de Inventario\n\n"
    "Elena abrió el cuaderno oficial del almacén:\n\n"
    "—Fecha de registro.\n\n"
    "—Nivel: 4.\n\n"
    "—Estado: verificado."
)

GC10_RAW_EN = (
    '# Chapter 10: Red Storm\n\n'
    'Marco gripped his sword while blood stained the stone floor and said, "Move back now!"\n\n'
    'Elena shouted with fury, "You will bleed if you cross that line!"\n\n'
    'A sharp crack echoed through the tower.'
)
GC10_BATCH_1 = (
    "# Capítulo 10: Tormenta Roja\n\n"
    "Marco empuñó su espada mientras la sangre cubría el suelo de piedra.\n\n"
    "⟦H:marco⟧ —¡Retrocedan ahora! —ordenó Marco."
)
GC10_BATCH_2 = (
    "⟦H:elena⟧ ⟦FX:sangre|¡Vas a pagar si cruzas esa línea, te mataré aquí mismo!⟧ —rugió Elena.\n\n"
    "¡CRACK!"
)
