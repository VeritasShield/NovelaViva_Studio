"""
core/motor_efectos_reglas.py - Evaluación contextual Capa C con límites de palabra y veto de calma (<= 160 LOC).
Descompresión modular de core/motor_efectos.py para eliminar falsos positivos por subcadena y contagio POV.
"""

from functools import lru_cache
import re
from typing import Any, Dict, List, Optional, Tuple

PATRON_ACOTACION_CALMA_AMABLE = re.compile(
    r'\b(?:sonrisa\s+amable|con\s+calma|suavemente|amablemente|'
    r'tono\s+(?:c[aá]lido|tranquilo|amable|suave)|sonri[oó]\s+con\s+(?:calidez|amabilidad|suavidad)|'
    r'con\s+una\s+sonrisa\s+(?:c[aá]lida|serena|tranquila))\b',
    re.IGNORECASE,
)

CLASES_BLOQUEABLES_POR_CALMA = frozenset({"fx-terror", "fx-sangre", "fx-intencion-asesina"})


@lru_cache(maxsize=512)
def _compilar_patron_frontera(termino_lower: str) -> re.Pattern:
    """Compila un regex con límites de palabra seguros (`(?<!\\w)...(?!\\w)`) para términos alfanuméricos."""
    esc = re.escape(termino_lower)
    pref = r'(?<!\w)' if termino_lower and termino_lower[0].isalnum() else ""
    suf = r'(?!\w)' if termino_lower and termino_lower[-1].isalnum() else ""
    return re.compile(f"{pref}{esc}{suf}")


def coincide_termino_frontera(termino: str, texto_lower: str) -> bool:
    """True si `termino` coincide en `texto_lower` respetando límites léxicos (evita 'ayuda' en 'ayudarte')."""
    t = (termino or "").strip().lower()
    if not t or not texto_lower:
        return False
    return bool(_compilar_patron_frontera(t).search(texto_lower))


def evaluar_capa_c_detallado(
    reglas_combinadas: List[Dict[str, Any]], texto_dialogo: str, contexto_previo: str, *,
    acotacion_texto: str = "", contexto_pensador_id: Optional[str] = None, hablante_id: Optional[str] = None,
) -> Tuple[List[str], bool, List[str]]:
    """Evalúa Capa C omitiendo `modo_aplicacion == 'etiqueta'` y devolviendo IDs disparados reales."""
    clases_c: List[str] = []
    ids_disparados: List[str] = []
    activar_grito = False
    dialogo_lower = (texto_dialogo or "").lower()
    contexto_efectivo = "" if (contexto_pensador_id and hablante_id and contexto_pensador_id != hablante_id) else (contexto_previo or "").lower()
    if not contexto_efectivo or not dialogo_lower:
        return clases_c, False, ids_disparados

    es_calma = bool(acotacion_texto and PATRON_ACOTACION_CALMA_AMABLE.search(acotacion_texto))
    for regla in reglas_combinadas:
        if not isinstance(regla, dict) or str(regla.get("modo_aplicacion") or "automatico").strip().lower() == "etiqueta":
            continue
        if not (
            any(coincide_termino_frontera(p, contexto_efectivo) for p in regla.get("contexto_previo_requerido", []))
            and any(coincide_termino_frontera(f, dialogo_lower) for f in regla.get("frases_o_palabras_dialogo", []))
        ):
            continue
        clases_aplicar = regla.get("clases_aplicar", [])
        clases_filtradas = [c for c in clases_aplicar if c not in CLASES_BLOQUEABLES_POR_CALMA] if es_calma else list(clases_aplicar)
        if not clases_filtradas:
            continue
        clases_c.extend(c for c in clases_filtradas if c not in clases_c)
        rid = str(regla.get("id_efecto") or "").strip()
        if rid and rid not in ids_disparados:
            ids_disparados.append(rid)
        if regla.get("sumar_grito_si_exclamacion"):
            activar_grito = True
    return clases_c, activar_grito, ids_disparados


def evaluar_capa_c_con_disparo(
    reglas_combinadas: List[Dict[str, Any]], texto_dialogo: str, contexto_previo: str, *,
    acotacion_texto: str = "", contexto_pensador_id: Optional[str] = None, hablante_id: Optional[str] = None,
) -> Tuple[List[str], bool]:
    """Calcula clases de Capa C con límites de palabra, aislamiento POV y veto de calma."""
    c, g, _ = evaluar_capa_c_detallado(
        reglas_combinadas, texto_dialogo, contexto_previo,
        acotacion_texto=acotacion_texto, contexto_pensador_id=contexto_pensador_id, hablante_id=hablante_id,
    )
    return c, g


def compilar_patrones_reliquias_aura(
    reliquias_cfg: Dict[str, Any], aura_tabu_cfg: Dict[str, Any],
) -> Tuple[re.Pattern, re.Pattern, re.Pattern]:
    """Compila patrones universales de entrega/reliquias y aura tabú desde lexico_efectos."""
    verbos_ent = "|".join(re.escape(v) for v in reliquias_cfg.get("verbos_entrega_extracto", [])) or (
        r"sacar|sacó|extraer|extrajo|entregó|tendió|colocó sobre|puso sobre|depositó sobre"
    )
    sust_art = "|".join(re.escape(s) for s in reliquias_cfg.get("sustantivos_artefactos", [])) or (
        r"escultura|estatuilla|estatua|figura|talla|ídolo|efigie|anillo|amuleto|medallón|pergamino|"
        r"reliquia|llave|cáliz|sello|moneda|orbe|cristal|daga|caja|piedra"
    )
    mat_nob = "|".join(re.escape(m) for m in reliquias_cfg.get("materiales_nobles", [])) or (
        r"piedra|jade|oro|plata|bronce|hueso|obsidiana|hierro|madera|cristal|marfil|sangre"
    )
    atr_rel = "|".join(re.escape(a) for a in reliquias_cfg.get("atributos_reliquia", [])) or (
        r"azabache|antiguo|antigua|negro|negra|carmesí|dorado|dorada|plateado|plateada"
    )
    pat_verbo = re.compile(rf'\b(?:{verbos_ent})\b', re.IGNORECASE)
    pat_rel = re.compile(
        rf'\b((?:una?\s+)?(?:{sust_art})\s+(?:de\s+(?:{mat_nob})\s*)?(?:(?:de\s+)?color\s+[a-záéíóúñ]+'
        rf'(?:\s+(?!\b(?:de|del|en|a|al|con|por|para|sin|sobre|tras|y|o|que|su|sus|mi|mis|el|la|los|las|un|una)\b)'
        rf'[a-záéíóúñ]+)?|[a-záéíóúñ]+\s+(?:{atr_rel})|(?:{atr_rel})))\b',
        re.IGNORECASE,
    )
    c_tab = "|".join(re.escape(c) for c in aura_tabu_cfg.get("sustantivos_conceptos", [])) or (
        r"aura|energía|presencia|vibra|poder|magia|rito|ritual|tribu|secta|tema|asunto|conocimiento|maldición|consecuencia|origen"
    )
    a_tab = "|".join(re.escape(a) for a in aura_tabu_cfg.get("adjetivos_prohibicion", [])) or (
        r"siniestro|siniestra|tabú|demoníaco|demoníaca|prohibido|prohibida|maldito|maldita|inimaginable|profano|profana|abismal"
    )
    m_tab = "|".join(re.escape(m) for m in aura_tabu_cfg.get("modismos_mal", [])) or r"alinead[oa]s?\s+con\s+el\s+mal"
    pat_aura = re.compile(rf'\b((?:(?:{c_tab})s?\s+(?:{a_tab})s?|(?:{m_tab})))\b', re.IGNORECASE)
    return pat_verbo, pat_rel, pat_aura


def extraer_habla_y_acotacion(raw_dialogo: str, tokens: List[Any]) -> Tuple[List[str], str, str]:
    """Extrae `(frases_habladas, frase_hablada, acotacion_texto)` desde tokens o raya cruda."""
    if tokens:
        frases = [t.contenido.strip() for t in tokens if getattr(t, "tipo", "").lower() == "habla" and t.contenido.strip()]
        acot = " ".join(t.contenido for t in tokens if getattr(t, "tipo", "").lower() == "acotacion").strip()
        return frases, " ".join(frases), acot
    resto = re.sub(r'^—\s*', '', raw_dialogo)
    acots: List[str] = []
    frases = []
    pos = 0
    for m in re.finditer(r'—([^—\n]+)(?:—|$)', resto):
        if m.start() > pos and (th := resto[pos:m.start()].strip()):
            frases.append(th)
        acots.append(m.group(1).strip())
        pos = m.end()
    if pos < len(resto) and (tf := resto[pos:].strip()):
        frases.append(tf)
    return frases, " ".join(frases), " ".join(acots)


_RE_ACOT_SINTETICA = re.compile(r'^dijo\s+<span\b[^>]*class="[^"]*\bc-tag\b[^"]*"[^>]*>[\s\S]*?</span>\.?$', re.IGNORECASE)


def permitir_onomatopeya_dialogo(raw_dialogo: str, tokens_d: List[Any]) -> bool:
    """Impide degradar un diálogo con acotación real o múltiples HABLA a bloque onomatopeya."""
    if tokens_d:
        tiene_acot_real = any(
            getattr(t, "tipo", "").lower() == "acotacion" and not _RE_ACOT_SINTETICA.match(str(getattr(t, "contenido", "")).strip())
            for t in tokens_d
        )
        return (not tiene_acot_real) and (sum(1 for t in tokens_d if getattr(t, "tipo", "").lower() == "habla") <= 1)
    return "—" not in re.sub(r'^—\s*', '', raw_dialogo or "")
