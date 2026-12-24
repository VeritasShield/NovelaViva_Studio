"""
core/fx_estilos_dinamicos.py - Generador SSOT de reglas CSS para efectos personalizados/propuestos (<= 350 LOC).
SRP: Sintetiza CSS oscuro Zero-Reflow para clases fx-* ausentes de global_db/css/02..04 sin E/S de disco.
"""

import hashlib
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
import unicodedata

from core.fx_catalogo_data import ESTILOS_DINAMICOS_ATOMICOS
from core.sanitizador_html_css import validar_identificador_css

CLASES_FX_INTEGRADO: frozenset[str] = frozenset({
    "fx-dinamico", "escala-susurro", "escala-fuerte", "escala-grito", "escala-solemne",
    "escala-rugido", "escala-colosal", "escala-ensordecedor", "fx-grito", "fx-terror",
    "fx-impacto", "fx-revelacion", "fx-locura", "fx-susurro", "fx-sangre", "fx-corte",
    "fx-fuego", "fx-hielo", "fx-veneno", "fx-luz", "fx-oscuridad",
}) | frozenset(
    item["clase"] for item in ESTILOS_DINAMICOS_ATOMICOS
    if isinstance(item, dict) and isinstance(item.get("clase"), str)
)

_ARQUETIPOS_SEMANTICOS: Tuple[Tuple[Tuple[str, ...], Dict[str, str]], ...] = (
    (
        ("astral", "espiritu", "alma", "cosmos", "estelar", "etereo", "sublim"),
        {"color": "#7dd3fc", "aura": "rgba(56, 189, 248, 0.76)", "anim": "nv-fx-deriva 3.1s infinite ease-in-out", "extra": "font-style: italic; letter-spacing: 0.03em;"},
    ),
    (
        ("realeza", "imperial", "corona", "majestad", "soberan", "dorado", "divin", "sagrado", "luz"),
        {"color": "#fef08a", "aura": "rgba(250, 204, 21, 0.78)", "anim": "nv-fx-aura-pulso 2.4s infinite ease-in-out", "extra": "font-weight: 700; letter-spacing: 0.04em;"},
    ),
    (
        ("escaneo", "sistema", "digital", "hologram", "matriz", "genet", "tecn", "ciber"),
        {"color": "#38bdf8", "aura": "rgba(56, 189, 248, 0.75)", "anim": "nv-fx-eco 2.5s infinite ease-in-out", "extra": "font-weight: 600; letter-spacing: 0.05em;"},
    ),
    (
        ("fuego", "llama", "magma", "ardiente", "infierno", "ceniza", "brasa", "calor"),
        {"color": "#fb923c", "aura": "rgba(249, 115, 22, 0.76)", "anim": "nv-fx-aura-pulso 2.2s infinite ease-in-out", "extra": "font-weight: 700;"},
    ),
    (
        ("hielo", "escarcha", "glaciar", "gelid", "congel", "nieve", "invierno"),
        {"color": "#bae6fd", "aura": "rgba(103, 232, 249, 0.76)", "anim": "nv-fx-aura-pulso 2.8s infinite ease-in-out", "extra": "letter-spacing: 0.04em; font-weight: 700;"},
    ),
    (
        ("sangre", "letal", "viscer", "organ", "metamor", "carmes", "herida", "pulso"),
        {"color": "#fb7185", "aura": "rgba(225, 29, 72, 0.82)", "anim": "nv-fx-latido-asesino 1.95s infinite ease-in-out", "extra": "font-weight: 700;"},
    ),
    (
        ("rayo", "electr", "torment", "trueno", "relampag", "chispa", "volt"),
        {"color": "#fde047", "aura": "rgba(250, 204, 21, 0.82)", "anim": "nv-fx-temblor 2.2s infinite ease-in-out", "extra": "font-weight: 700;"},
    ),
    (
        ("venen", "acid", "toxic", "plaga", "corros", "ponzon", "esmerald"),
        {"color": "#4ade80", "aura": "rgba(34, 197, 94, 0.76)", "anim": "nv-fx-deriva 2.6s infinite ease-in-out", "extra": "font-weight: 700;"},
    ),
    (
        ("sombra", "abism", "vacio", "oscur", "tiniebl", "locur", "pesadill", "maldic"),
        {"color": "#c084fc", "aura": "rgba(168, 85, 247, 0.78)", "anim": "nv-fx-delirio 2.7s infinite ease-in-out", "extra": "font-weight: 700;"},
    ),
    (
        ("acero", "corte", "metal", "espada", "impact", "golpe", "rugid", "estruend"),
        {"color": "#e2e8f0", "aura": "rgba(203, 213, 225, 0.76)", "anim": "nv-fx-temblor 2.6s infinite ease-in-out", "extra": "font-weight: 700; letter-spacing: 0.03em;"},
    ),
    (
        ("sello", "runa", "contrat", "ritual", "arcano", "hechiz"),
        {"color": "#fbbf24", "aura": "rgba(245, 158, 11, 0.75)", "anim": "nv-fx-aura-pulso 2.7s infinite ease-in-out", "extra": "border-bottom: 1px dotted rgba(245, 158, 11, 0.75);"},
    ),
    (
        ("glamour", "ilusion", "espejism", "seducc", "fae", "encant"),
        {"color": "#f472b6", "aura": "rgba(244, 114, 182, 0.76)", "anim": "nv-fx-aura-pulso 2.6s infinite ease-in-out", "extra": "font-style: italic;"},
    ),
)


def _normalizar_texto_clave(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def _seleccionar_arquetipo_fx(clase_css: str, pista_semantica: str) -> Dict[str, str]:
    texto_busq = _normalizar_texto_clave(f"{clase_css} {pista_semantica}")
    for keywords, estilo in _ARQUETIPOS_SEMANTICOS:
        if any(kw in texto_busq for kw in keywords):
            return estilo
    digest = hashlib.sha256(clase_css.encode("utf-8")).digest()
    return _ARQUETIPOS_SEMANTICOS[digest[0] % len(_ARQUETIPOS_SEMANTICOS)][1]


def _extraer_pista(item: Dict[str, Any]) -> str:
    partes: List[str] = [str(item.get("id_efecto") or "")]
    for campo in ("contexto_previo_requerido", "frases_o_palabras_dialogo", "palabras_gatillo"):
        val = item.get(campo)
        if isinstance(val, (list, tuple)):
            partes.extend(str(x) for x in val)
        elif isinstance(val, str):
            partes.append(val)
    return " ".join(partes)


_ANIMACIONES_SIN_TRANSFORM: Tuple[str, ...] = ("nv-fx-aura-pulso", "nv-fx-eco")

_CLASES_FX_ESTATICAS: frozenset[str] = frozenset({
    "fx-dinamico", "fx-bloque", "fx-materia", "fx-flujo", "fx-agonia", "fx-apodo-amenaza",
    "fx-arma-maldita", "fx-aura-tabu", "fx-coro-voces", "fx-ejecucion-bestial",
    "fx-escritura-efimera", "fx-impacto-metalico", "fx-inscripcion-liquida",
    "fx-letania-dogma", "fx-palabra-poder", "fx-portada-libro", "fx-rango-poder",
    "fx-reaccion-muda", "fx-reliquia-item", "fx-sonido-ambiente", "fx-titulo-obra",
})
_RE_CLASE_ATTR_HTML = re.compile(r'\bclass="([^"]*\bfx-[^"]*)"', re.IGNORECASE)


def generar_css_efectos_capitulo(
    reglas_activas: Iterable[Dict[str, Any]],
    elementos: Optional[Iterable[Any]] = None,
    max_propuestas_inline: int = 4,
) -> str:
    """Emite CSS procedural estrictamente para clases fx-* personalizadas usadas en el capítulo actual."""
    reglas_lista = [r for r in (reglas_activas or ()) if isinstance(r, dict)]
    if elementos is None:
        return generar_css_efectos_personalizados(reglas_lista)

    excluidas: Set[str] = set(CLASES_FX_INTEGRADO) | set(_CLASES_FX_ESTATICAS)
    indice_por_clase: Dict[str, Dict[str, Any]] = {}
    for regla in reglas_lista:
        raw_c = regla.get("clases_aplicar") or ()
        lista = raw_c if isinstance(raw_c, (list, tuple, set)) else [raw_c]
        for rc in lista:
            val = validar_identificador_css(str(rc or ""), "")
            if val and val.startswith("fx-") and val not in excluidas and val not in indice_por_clase:
                indice_por_clase[val] = regla

    usadas_reglas: List[Dict[str, Any]] = []
    usadas_propuestas: List[Dict[str, Any]] = []
    vistas: Set[str] = set()
    for elem in elementos:
        html_txt = getattr(elem, "contenido_html", None) if not isinstance(elem, dict) else elem.get("contenido_html")
        if not isinstance(html_txt, str) or "fx-" not in html_txt:
            continue
        for m in _RE_CLASE_ATTR_HTML.finditer(html_txt):
            for tok in m.group(1).split():
                cls_seg = validar_identificador_css(tok, "")
                if not cls_seg or not cls_seg.startswith("fx-") or cls_seg in excluidas or cls_seg in vistas:
                    continue
                vistas.add(cls_seg)
                if cls_seg in indice_por_clase:
                    usadas_reglas.append(indice_por_clase[cls_seg])
                elif len(usadas_propuestas) < max(0, int(max_propuestas_inline)):
                    usadas_propuestas.append({"id_efecto": cls_seg[3:].replace("-", "_"), "clases_aplicar": [cls_seg]})

    if not usadas_reglas and not usadas_propuestas:
        return ""
    css_txt = generar_css_efectos_personalizados(usadas_reglas, propuestas=usadas_propuestas)
    return css_txt if "{" in css_txt else ""


def generar_css_efectos_personalizados(
    reglas: Iterable[Dict[str, Any]],
    propuestas: Iterable[Dict[str, Any]] = (),
) -> str:
    """Genera reglas CSS seguras para clases FX personalizadas y propuestas de IA."""
    clases_pistas: Dict[str, str] = {}
    for coleccion in (reglas or (), propuestas or ()):
        for item in coleccion:
            if not isinstance(item, dict):
                continue
            pista = _extraer_pista(item)
            raw_clases = item.get("clases_aplicar") or [f"fx-{item.get('id_efecto', '')}"]
            lista = raw_clases if isinstance(raw_clases, (list, tuple)) else [raw_clases]
            for raw_cls in lista:
                cls_seg = validar_identificador_css(str(raw_cls or ""), "")
                if not cls_seg or cls_seg in CLASES_FX_INTEGRADO:
                    continue
                if cls_seg not in clases_pistas:
                    clases_pistas[cls_seg] = pista

    if not clases_pistas:
        return "/* NovelaViva Studio: sin efectos personalizados adicionales */\n"

    lineas: List[str] = ["/* NovelaViva Studio: CSS SSOT de efectos personalizados y propuestas */"]
    selectores: List[str] = []
    for cls_seg, pista in clases_pistas.items():
        est = _seleccionar_arquetipo_fx(cls_seg, pista)
        extra = f" {est['extra']}" if est.get("extra") else ""
        selectores.append(f".{cls_seg}")
        usa_solo_flujo = est["anim"].startswith(_ANIMACIONES_SIN_TRANSFORM)
        display_css = (
            "display: inline; -webkit-box-decoration-break: clone; box-decoration-break: clone;"
            if usa_solo_flujo
            else "display: inline-block; max-width: 100%;"
        )
        lineas.append(
            f".{cls_seg} {{ {display_css} --fx-aura: {est['aura']}; "
            f"color: {est['color']}; text-shadow: 0 1px 2px rgba(2, 6, 23, 0.9), 0 0 11px var(--fx-aura); "
            f"animation: {est['anim']};{extra} }}"
        )

    lineas.append("@media (prefers-reduced-motion: reduce) {")
    lineas.append(f"  {', '.join(selectores)} {{ animation: none; }}")
    lineas.append("}")
    lineas.append("@media print {")
    lineas.append(
        f"  {', '.join(selectores)} {{ -webkit-print-color-adjust: exact; "
        "print-color-adjust: exact; animation: none !important; }"
    )
    lineas.append("}")
    return "\n".join(lineas) + "\n"
