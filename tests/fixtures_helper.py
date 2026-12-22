"""
tests/fixtures_helper.py - Constructores herméticos de novelas sintéticas y aislamiento en tmp_path.
Evita toda escritura sobre biblioteca_novelas/*, config.json y logs/* del workspace real.
"""

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import pytest

from core.ia_gemini_config import asegurar_prompts_defecto_config


def crear_novela_sintetica_hunter(biblioteca_path: Path) -> Path:
    """Crea una novela sintética determinista compatible con tests históricos de sss_class_suicide_hunter."""
    slug = "sss_class_suicide_hunter"
    nov_dir = Path(biblioteca_path) / slug
    (nov_dir / "capitulos_crudos").mkdir(parents=True, exist_ok=True)
    (nov_dir / "capitulos_html").mkdir(parents=True, exist_ok=True)

    meta = {
        "id": slug,
        "titulo": "SSS-Class Suicide Hunter (Sintética)",
        "autor": "Shin Noah",
        "genero": "Fantasía / Torre",
        "estilo_visual": "grimdark_sangriento",
    }
    personajes = {
        "gongja": {
            "nombre_mostrar": "Gongja",
            "alias": ["Gongja", "Kim Gongja"],
            "genero": "M",
            "es_protagonista_1ra_persona": True,
            "emoji": "💀",
            "css_alias": "gongja",
            "color_texto": "#60a5fa",
            "color_fondo": "rgba(30, 58, 138, 0.45)",
            "color_borde": "rgba(96, 165, 250, 0.4)",
            "fuente_especial": "Cinzel",
            "personalidad": "Cazador tenaz en primera persona",
        },
        "preta": {
            "nombre_mostrar": "Preta",
            "alias": ["Preta"],
            "genero": "F",
            "es_protagonista_1ra_persona": False,
            "emoji": "🥀",
            "css_alias": "preta",
            "color_texto": "#f472b6",
            "color_fondo": "rgba(136, 19, 55, 0.45)",
            "color_borde": "rgba(244, 114, 182, 0.4)",
            "fuente_especial": "Cinzel",
            "personalidad": "Espíritu trágico",
        },
        "emperador_espada": {
            "nombre_mostrar": "Emperador de la Espada",
            "alias": ["Emperador de la Espada", "El Emperador de la Espada"],
            "genero": "M",
            "es_protagonista_1ra_persona": False,
            "emoji": "⚔️",
            "css_alias": "emperador_espada",
            "color_texto": "#fef08a",
            "color_fondo": "rgba(45, 26, 14, 0.6)",
            "color_borde": "rgba(217, 119, 6, 0.4)",
            "fuente_especial": "Cinzel",
            "personalidad": "Espadachín legendario",
        },
    }
    sitios = {
        "sitios": {
            "torre_de_acero": {
                "nombres_clave": ["torre oscurecida", "salón de acero"],
                "subtitulo_escena": "La Torre Oscurecida",
                "titulo_ornamental": "Ecos en la Torre",
                "cita_impacto": "La espada resonó entre la sangre y el acero.",
                "svg_predeterminado": "espadas_cruzadas",
                "color_atmosfera": "#1e293b",
                "clase_extra": "",
            }
        },
        "cajas_especiales": {},
    }
    capitulo_txt = (
        "# Capítulo 1: El Comienzo de la Torre\n\n"
        "El viento helado recorría la torre oscurecida mientras observaba la sangre sobre la espada.\n\n"
        "—¡Gongja, resiste! —gritó Preta con angustia.\n\n"
        "—No me rendiré —dije con firmeza— jamás.\n\n"
        "—¡Muere! —rugió el Emperador de la Espada alzando el acero entre llamas y sangre.\n\n"
        "*Debo sobrevivir a este ciclo,* pensé mirando la torre."
    )
    (nov_dir / "metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    (nov_dir / "db_personajes.json").write_text(json.dumps(personajes, indent=2, ensure_ascii=False), encoding="utf-8")
    (nov_dir / "db_sitios_y_sistemas.json").write_text(json.dumps(sitios, indent=2, ensure_ascii=False), encoding="utf-8")
    (nov_dir / "capitulos_crudos" / "capitulo_1.txt").write_text(capitulo_txt, encoding="utf-8")
    return nov_dir


def crear_novela_sintetica_lotm(biblioteca_path: Path) -> Path:
    """Crea una novela sintética determinista compatible con lord_of_the_mysteries."""
    slug = "lord_of_the_mysteries"
    nov_dir = Path(biblioteca_path) / slug
    (nov_dir / "capitulos_crudos").mkdir(parents=True, exist_ok=True)
    (nov_dir / "capitulos_html").mkdir(parents=True, exist_ok=True)

    meta = {
        "id": slug,
        "titulo": "Lord of the Mysteries (Sintética)",
        "autor": "Cuttlefish",
        "genero": "Misterio Victoriano",
        "estilo_visual": "victoriano_oscuro",
    }
    personajes = {
        "klein": {
            "nombre_mostrar": "Klein Moretti",
            "alias": ["Klein Moretti", "Klein"],
            "genero": "M",
            "es_protagonista_1ra_persona": False,
            "emoji": "🎩",
            "css_alias": "klein",
            "color_texto": "#c4b5fd",
            "color_fondo": "rgba(30, 27, 75, 0.55)",
            "color_borde": "rgba(167, 139, 250, 0.45)",
            "fuente_especial": "Lora",
            "personalidad": "Erudito cauto",
        }
    }
    sitios = {
        "sitios": {},
        "cajas_especiales": {
            "diario_antiguo": {
                "palabras_gatillo": ["Diario de Roselle", "fragmento del diario"],
                "clase_css": "special-box victoriano-box",
                "icono": "📜",
                "titulo_caja": "Diario de Roselle:",
                "fuente": "Lora",
            }
        },
    }
    capitulo_txt = (
        "# Capítulo 1: Carmesí\n\n"
        "Klein Moretti abrió el antiguo cuaderno bajo la luz de la lámpara de gas.\n\n"
        "fragmento del diario: Todos los caminos secretos conducen más allá de la niebla.\n\n"
        "—Fascinante —murmuró Klein Moretti guardando la hoja."
    )
    (nov_dir / "metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    (nov_dir / "db_personajes.json").write_text(json.dumps(personajes, indent=2, ensure_ascii=False), encoding="utf-8")
    (nov_dir / "db_sitios_y_sistemas.json").write_text(json.dumps(sitios, indent=2, ensure_ascii=False), encoding="utf-8")
    (nov_dir / "capitulos_crudos" / "capitulo_1.txt").write_text(capitulo_txt, encoding="utf-8")
    return nov_dir


def copiar_novela_solo_lectura(origen_biblioteca: Path, destino_biblioteca: Path, slug: str) -> Optional[Path]:
    """Copia metadata, BD, crudos y caché de traducción a un directorio temporal sin tocar el origen."""
    src_dir = Path(origen_biblioteca) / slug
    if not src_dir.exists():
        return None
    dst_dir = Path(destino_biblioteca) / slug
    dst_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("metadata.json", "db_personajes.json", "db_sitios_y_sistemas.json", "entidades_propuestas.json"):
        src_f = src_dir / fname
        if src_f.exists():
            shutil.copy2(src_f, dst_dir / fname)
    for sub in ("capitulos_crudos", ".cache_traduccion"):
        src_sub = src_dir / sub
        if src_sub.exists():
            shutil.copytree(src_sub, dst_dir / sub, dirs_exist_ok=True)
    (dst_dir / "capitulos_html").mkdir(exist_ok=True)
    return dst_dir


def crear_entorno_aislado(
    base_dir: Path,
    incluir_reales: bool = True,
    incluir_sinteticas: bool = True,
    forzar_offline: bool = False,
) -> Tuple[tempfile.TemporaryDirectory, Path, Path, Path]:
    """Crea un entorno temporal completo (biblioteca, config.json y logs) aislado del workspace."""
    tmp_obj = tempfile.TemporaryDirectory(prefix="nv_hermetic_")
    tmp_root = Path(tmp_obj.name)
    bib_tmp = tmp_root / "biblioteca_novelas"
    logs_tmp = tmp_root / "logs"
    cfg_tmp = tmp_root / "config.json"
    bib_tmp.mkdir(parents=True, exist_ok=True)
    logs_tmp.mkdir(parents=True, exist_ok=True)

    orig_cfg = Path(base_dir) / "config.json"
    if orig_cfg.exists():
        cfg_data: Dict[str, Any] = json.loads(orig_cfg.read_text(encoding="utf-8"))
    else:
        cfg_data = {"paths": {"global_db": "global_db", "biblioteca_novelas": "biblioteca_novelas"}, "ia": {"provider": "offline"}}
    if forzar_offline:
        cfg_data.setdefault("ia", {})["provider"] = "offline"
    cfg_data.setdefault("ia", {})["modo_descubrimiento_entidades"] = "offline"
    cfg_data.setdefault("ia", {})["descubrimiento_entidades_solo_offline"] = True
    asegurar_prompts_defecto_config(cfg_data)
    compilador_cfg = cfg_data.setdefault("compilador", {})
    compilador_cfg["permitir_vinetas_decorativas_genericas"] = False
    compilador_cfg["max_vinetas_por_capitulo"] = 4
    compilador_cfg["max_notas_editor_por_capitulo"] = 2
    cfg_tmp.write_text(json.dumps(cfg_data, indent=2, ensure_ascii=False), encoding="utf-8")

    if incluir_reales:
        real_bib = Path(base_dir) / "biblioteca_novelas"
        for slug_real in ("no_soy_vasallo_del_dios_demonio", "hiding_tunnels_in_xianxia"):
            copiar_novela_solo_lectura(real_bib, bib_tmp, slug_real)

    if incluir_sinteticas:
        crear_novela_sintetica_hunter(bib_tmp)
        crear_novela_sintetica_lotm(bib_tmp)

    return tmp_obj, bib_tmp, cfg_tmp, logs_tmp


def requiere_novela_local(slug: str, subruta: Optional[str] = None) -> Any:
    """Devuelve pytest.mark.skipif cuando falta la novela local no rastreada en clones limpios."""
    base_dir = Path(__file__).resolve().parent.parent / "biblioteca_novelas" / slug
    target = (base_dir / subruta) if subruta else base_dir
    return pytest.mark.skipif(
        not target.exists(),
        reason=f"Novela local no presente en clon limpio: {slug}/{subruta or ''}",
    )


def compilar_sintetica_si_falta(engine: Any, slug: str = "sss_class_suicide_hunter", cap: str = "capitulo_1") -> None:
    """Compila el capítulo base de una novela sintética si aún no existe su HTML."""
    html_file = engine.biblioteca_path / slug / "capitulos_html" / f"{cap}.html"
    if not html_file.exists():
        engine.compilar_capitulo(slug, cap, exportar_pdf=False)


def preparar_engine_capitulos_reales_hermetico(
    base_dir: Path, tmp_bib: Path, slug: str, capitulos: Tuple[str, ...],
) -> Any:
    """Prepara StudioEngine para tests de capítulos reales garantizando $0 COP (sin Gemini en vivo)."""
    from core.sanitizador_literario import SanitizadorLiterario
    from main import StudioEngine

    copiar_novela_solo_lectura(base_dir / "biblioteca_novelas", tmp_bib, slug)
    if os.environ.get("NV_ALLOW_LIVE_GEMINI_TESTS") == "1":
        return StudioEngine(base_dir=base_dir, biblioteca_path=tmp_bib)

    cfg_path = tmp_bib.parent / "config_reales_hermetico.json"
    cfg_data: Dict[str, Any] = {
        "paths": {"global_db": str(base_dir / "global_db"), "biblioteca_novelas": str(tmp_bib)},
        "ia": {
            "provider": "gemini",
            "fallback_to_offline": False,
            "modo_descubrimiento_entidades": "offline",
            "descubrimiento_entidades_solo_offline": True,
            "gemini": {"api_key": "", "api_keys": [], "api_key_env": "__NV_TEST_NO_LIVE_KEY__"},
        },
        "compilador": {
            "permitir_vinetas_decorativas_genericas": False,
            "max_vinetas_por_capitulo": 4,
            "max_notas_editor_por_capitulo": 2,
        },
    }
    asegurar_prompts_defecto_config(cfg_data)
    cfg_path.write_text(json.dumps(cfg_data, indent=2, ensure_ascii=False), encoding="utf-8")
    engine = StudioEngine(base_dir=base_dir, biblioteca_path=tmp_bib, config_path=cfg_path, ejecutar_migraciones=False)

    _, db_p, db_s = engine.cargar_datos_novela(slug)
    faltantes = []
    for cap in capitulos:
        raw_p = tmp_bib / slug / "capitulos_crudos" / f"{cap}.txt"
        if not raw_p.exists():
            faltantes.append(cap)
            continue
        seg = SanitizadorLiterario.segmentar_bloques_narrativos(
            SanitizadorLiterario.limpiar_ruido_scraper(raw_p.read_text(encoding="utf-8"))
        )
        ck = engine.gestor_ia.calcular_hash_traduccion(seg, db_p, db_s)
        cached = engine.gestor_ia._obtener_traduccion_cache(
            ck, slug=slug, biblioteca_path=tmp_bib, tier="gemini",
            nombre_capitulo=cap, texto_referencia=seg,
        )
        orig_prov = (getattr(engine.gestor_ia.repositorio, "ultimo_cache_meta", None) or (None, None))[0]
        if cached is None or orig_prov == "web_bridge":
            faltantes.append(cap)

    if faltantes:
        pytest.skip(
            f"Caché local determinista ausente para {slug}/{faltantes} "
            "($0 COP: sin llamadas Gemini en vivo; define NV_ALLOW_LIVE_GEMINI_TESTS=1 para optar por API real)"
        )

    async def _bloquear_gemini_vivo(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("Prohibida llamada Gemini en vivo durante pytest $0 COP")

    engine.gestor_ia.async_traducir_lote_literario = _bloquear_gemini_vivo
    return engine
