"""
core/nlp_lexico_dialogo.py - Submódulo NLP de léxico, morfología y compilación de reglas (<= 350 LOC).
Responsabilidad: Modelos de tokenización, patrones morfosintácticos, léxico dicendi y alias.
"""

import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Pattern, Set, Tuple

from core.parser_dialogo_tokens import _STOPWORDS_TOKENS_PERSONAJE, _normalizar_token

logger = logging.getLogger("NovelaViva.NLPLexicoDialogo")


@dataclass
class TokenDialogo:
    """Representa un fragmento léxico dentro de una línea de diálogo."""
    tipo: str  # 'HABLA' o 'ACOTACION' o 'NARRACION_CONTINUA'
    contenido: str
    guion_cierre: bool = False
    hablante_id: Optional[str] = None
    verbo_habla: Optional[str] = None

    @property
    def texto(self) -> str:
        return self.contenido

    @texto.setter
    def texto(self, val: str) -> None:
        self.contenido = val


# Multi-Novel Rule 8.4: Interlocutores con rol no registrado en db_personajes
PATRON_SUJETO_ROL_GENERICO = re.compile(
    r'\b(?:el|la|un|una|the|an?|one)\s+(?:'
    r'jefe(?:\s+de\s+la\s+aldea)?|anciano|anciana|viejo|vieja|hombre|mujer|joven|'
    r'chico|chica|muchacho|muchacha|niño|niña|médico|médica|doctor|doctora|guardia|soldado|'
    r'posadero|posadera|aldeano|aldeana|sacerdote|sacerdotisa|pastor|pastora|'
    r'comerciante|tendero|tendera|camarero|camarera|mesero|mesera|desconocido|desconocida|extraño|extraña|'
    r'discípulo(?:\s+exterior|\s+externo|\s+interno)?|discipulo(?:\s+exterior|\s+externo|\s+interno)?|aspirante|mayordomo|steward|'
    r'chief|village\s+chief|elder|old\s+man|old\s+woman|man|woman|young\s+man|young\s+woman|'
    r'boy|girl|child|kid|doctor|physician|guard|soldier|innkeeper|villager|priest|priestess|'
    r'merchant|shopkeeper|waiter|waitress|stranger|disciple|outer\s+disciple|inner\s+disciple'
    r')\b|\b(?:alguien|uno\s+de\s+ellos|una\s+voz|nadie|alguno|someone|somebody|a\s+voice)\b',
    re.IGNORECASE
)

# Bloqueo de modismos somáticos que contienen raíces de verbos dicendi (ej. 'se aclaró la garganta', 'alzó el rostro')
PATRON_IDIOMAS_SOMATICOS_BLOQUEADOS = re.compile(
    r'\b(?:(?:se\s+|le\s+|nos\s+)?aclar[oó]\s+la\s+garganta|aclarando\s+la\s+garganta|'
    r'alz[oó]\s+(?:el\s+rostro|la\s+cabeza|la\s+mirada|la\s+vista|la\s+voz|la\s+mano))\b',
    re.IGNORECASE
)

# SSOT: Verbos transitivos cuyo complemento directo es una parte somática ('constriñendo el alma de X')
PATRON_VERBO_TRANSITIVO_SOMATICO = re.compile(
    r'\b(?:constriñendo|constriñ[oó]|atacando|atac[oó]|rodeando|rode[oó]|sujetando|sujet[oó]|'
    r'golpeando|golpe[oó]|atravesando|atraves[oó]|mirando|mir[oó]|observando|observ[oó]|'
    r'tocando|toc[oó]|viendo|vio|destruyendo|destruy[oó]|devorando|devor[oó]|aplastando|aplast[oó]|'
    r'aferrando|aferr[oó]|envolviendo|envolvi[oó]|capturando|captur[oó]|sellando|sell[oó]|'
    r'desgarrando|desgarr[oó]|consumiendo|consumi[oó]|perforando|perfor[oó]|'
    r'constricting|attacking|surrounding|gripping|piercing|watching|crushing|devouring)\s+'
    r'(?:el|la|los|las|su|sus|un|una|the)\s*$',
    re.IGNORECASE,
)

PREPOSICIONES_OBJETO: Set[str] = {
    "a", "al", "hacia", "contra", "de", "del", "at", "to", "towards", "unto", "against", "of"
}

VERBOS_GESTO_REACCION: Set[str] = {
    "miró", "observó", "sonrió", "asintió", "negó", "frunció", "suspiró",
    "smiled", "nodded", "looked", "sighed", "frowned"
}

VERBOS_SINTETICOS_A_NORMALIZAR: Set[str] = {
    "habló", "hablo", "spoke", "speaks"
}

VERBOS_BASE_FALLBACK: List[str] = [
    "dijo", "habló", "hablo", "preguntó", "pregunto", "exclamó", "exclamo", "murmuró", "murmuro",
    "gritó", "grito", "susurró", "susurro", "respondió", "respondio", "contestó", "contesto",
    "inquirió", "inquirio", "indagó", "indago", "sondeó", "sondeo", "interrogó", "interrogo",
    "cuestionó", "cuestiono", "comentó", "comento", "añadió", "anadio", "agregó", "agrego",
    "declaró", "declaro", "afirmó", "afirmo", "repuso", "replicó", "replico", "intervino",
    "prosiguió", "prosiguio", "continuó", "continuo", "señaló", "señalo", "expresó", "expreso",
    "mencionó", "menciono", "observó", "observo", "manifestó", "manifesto", "aseguró", "aseguro",
    "aclaró", "aclaro", "explicó", "explico", "advirtió", "advirtio", "avisó", "aviso",
    "espetó", "espeto", "reprochó", "reprocho", "rezongó", "rezongo", "gruñó", "gruño",
    "bramó", "bramo", "rugió", "rugio", "aulló", "aullo", "chilló", "chillo", "clamó", "clamo",
    "sollozó", "sollozo", "gimió", "gimio", "suplicó", "suplico", "rogó", "rogo",
    "jadeó", "jadeo", "masculló", "mascullo", "siseó", "siseo", "musitó", "musito",
    "bromeó", "bromeo", "ironizó", "ironizo", "burló", "burlo", "tartamudeó", "tartamudeo",
    "titubeó", "titubeo", "vaciló", "vacilo", "interrumpió", "interrumpio", "atajó", "atajo",
    "cortó", "corto", "saludó", "saludo", "sonrió", "sonrio", "asintió", "asintio",
    "negó", "nego", "miró", "miro", "frunció", "fruncio", "suspiró", "suspiro",
    "propuso", "ofreció", "ofrecio", "presentó", "presento", "invitó", "invito",
    "brindó", "brindo", "despidió", "despidio", "sugirió", "sugirio", "reconoció", "reconocio",
    "admitió", "admitio", "felicitó", "felicito", "instruyó", "instruyo", "exhaló", "exhalo",
    "resopló", "resoplo", "remarcó", "remarco", "refunfuñó", "refunfuño", "prometió", "prometio",
    "exigió", "exigio", "reportó", "reporto", "informó", "informo",
    "reflexionó", "reflexiono", "confesó", "confeso", "amenazó", "amenazo", "maldijo",
    "consideró", "considero", "concluyó", "concluyo", "caviló", "cavilo", "dedujo",
    "supuso", "reveló", "revelo", "protestó", "protesto", "objetó", "objeto",
    "reprendió", "reprendio", "regañó", "regano", "amonestó", "amonesto",
    "pidió", "pidio", "pedía", "pedia", "pide", "piden", "pidiendo",
    "consoló", "consolo", "consolaba", "consolando",
    "disculpó", "disculpo", "disculpaba",
    "leyó", "leyo", "leía", "leia", "leyendo",
    "ordenó", "ordeno", "ordenaba",
    "animó", "animo", "animaba",
    "decía", "decia", "preguntaba", "exclamaba", "murmuraba", "gritaba", "susurraba",
    "respondía", "respondia", "contestaba", "añadía", "anadia", "agregaba", "continuaba", "proseguía", "proseguia",
    "averiguó", "averiguo", "confirmó", "confirmo", "cuestionó", "cuestiono",
    "quejó", "quejo", "quejaba", "quejaron", "relató", "relato", "narró", "narro",
    "recriminó", "recrimino", "increpó", "increpo", "sentenció", "sentencio",
    "puntualizó", "puntualizo", "apostilló", "apostillo",
    "mintió", "mintio", "mentía", "mentia", "fingió", "fingio", "fingía", "fingia"
]


def compilar_lexico_verbos(verbos_dialogo: Dict[str, Any]) -> Tuple[Set[str], Pattern, Pattern, str, Pattern]:
    """Compila las estructuras regex de verbos de habla y relaciones somáticas desde la configuración SSOT."""
    verbos_habla_set: Set[str] = set()
    for cat in verbos_dialogo.get("categorias", {}).values():
        if isinstance(cat, list):
            verbos_habla_set.update(v.lower() for v in cat)
    for cat in verbos_dialogo.get("verbos_habla", {}).values():
        if isinstance(cat, list):
            verbos_habla_set.update(v.lower() for v in cat)

    somatico_cfg = verbos_dialogo.get("somatico") or {}
    for v in somatico_cfg.get("verbos_voz_conjugados", []):
        verbos_habla_set.add(v.lower())

    morf_es = verbos_dialogo.get("morfologia", {}).get("espanol", {})
    for v in morf_es.get("verbos_pronombre_postpuesto", []):
        verbos_habla_set.add(v.lower())

    morf_en = verbos_dialogo.get("morfologia", {}).get("ingles", {})
    for v in morf_en.get("raices_verbos_habla", []):
        verbos_habla_set.add(v.lower())

    verbos_habla_set.update(v.lower() for v in VERBOS_BASE_FALLBACK)

    for v_som in ("desvaneció", "desvanecio", "quebró", "quebro", "apagó", "apago"):
        verbos_habla_set.discard(v_som)

    patron_verbos = "|".join(re.escape(v) for v in sorted(verbos_habla_set, key=len, reverse=True))
    re_verbo_habla = re.compile(rf'\b({patron_verbos})\b', re.IGNORECASE)

    partes = somatico_cfg.get("partes_cuerpo") or [
        "rostro", "cara", "corazón", "mente", "cuerpo", "voz", "mirada",
        "ojos", "pupilas", "respiración", "expresión", "pecho", "mano", "manos",
        "cabeza", "alma", "atención", "dedo", "dedos", "dedo índice", "hombro", "hombros", "espalda"
    ]
    patron_partes = "|".join(re.escape(p) for p in sorted(partes, key=len, reverse=True))
    re_somatico_preposicional = re.compile(
        rf'\b(?:{patron_partes})\s+(?:de|del)(?:\s+(?:el|la|los|las))?\s*$',
        re.IGNORECASE
    )

    raices_voz = somatico_cfg.get("raices_verbos_voz") or [
        "apag", "quebr", "desvanec", "suaviz", "entrecort", "ahog", "alz"
    ]
    patron_raices_somaticas_str = "|".join(re.escape(r) for r in sorted(raices_voz, key=len, reverse=True))
    re_somatico_acotacion_voz = re.compile(
        rf'\b(?:la\s+voz\s+de\s+.+?\s+se\s+(?:{patron_raices_somaticas_str})(?:[oó]|i[oó]|i[eé]ron|[oóeéia]|ieron|aron|ía|aba)?)',
        re.IGNORECASE
    )

    return verbos_habla_set, re_verbo_habla, re_somatico_preposicional, patron_raices_somaticas_str, re_somatico_acotacion_voz


def construir_mapeo_alias_personajes(db_personajes: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Construye la lista ordenada de alias filtrando apellidos o tokens simples ambiguos entre personajes."""
    mapeo: List[Tuple[str, str]] = []
    duenos_tok_unico: Dict[str, Set[str]] = {}
    nombres_primarios_low: Set[str] = set()

    def _registrar_token(tok: str, pid: str) -> None:
        t_low = tok.strip().lower()
        if t_low:
            duenos_tok_unico.setdefault(t_low, set()).add(pid)

    for pid, pdata in db_personajes.items():
        if not isinstance(pdata, dict):
            continue
        nombre = str(pdata.get("nombre_mostrar", pid)).strip()
        mapeo.append((nombre, pid))
        nombres_primarios_low.add(nombre.lower())
        for tok in nombre.split():
            if len(tok) >= 3:
                _registrar_token(tok, pid)
        for alias in pdata.get("alias", []):
            alias_limpio = alias.strip()
            if alias_limpio and alias_limpio != nombre:
                mapeo.append((alias_limpio, pid))
                if len(alias_limpio.split()) == 1:
                    _registrar_token(alias_limpio, pid)

    alias_adicionales: List[Tuple[str, str]] = []
    pref_omitir = {"el", "la", "los", "las", "un", "una", "old", "viejo", "señor", "mr", "mr.", "lady", "lord"}
    for alias_str, pid in list(mapeo):
        a_low = alias_str.lower()
        if a_low.endswith("ora") and len(a_low) > 4:
            masc = alias_str[:-1]
            alias_adicionales.extend([(masc, pid), (f"el {masc}", pid), (f"la {alias_str}", pid)])
        elif a_low.endswith("or") and len(a_low) > 3:
            fem = f"{alias_str}a"
            alias_adicionales.extend([(fem, pid), (f"la {fem}", pid), (f"el {alias_str}", pid)])

        partes_alias = alias_str.split()
        if len(partes_alias) == 2 and a_low in nombres_primarios_low and partes_alias[0].lower() not in pref_omitir:
            apellido = partes_alias[1]
            if len(apellido) >= 4 and _normalizar_token(apellido) not in _STOPWORDS_TOKENS_PERSONAJE and len(duenos_tok_unico.get(apellido.lower(), set())) <= 1:
                alias_adicionales.append((apellido, pid))
                pref3 = apellido[:3]
                alias_adicionales.extend([(f"Viejo {pref3}", pid), (f"viejo {pref3}", pid), (f"Old {pref3}", pid)])

    for nuevo_alias, pid in alias_adicionales:
        if not any(a.lower() == nuevo_alias.lower() for a, _ in mapeo):
            mapeo.append((nuevo_alias, pid))

    mapeo_filtrado = [
        (a_str, pid) for a_str, pid in mapeo
        if len(a_str.split()) > 1 or len(duenos_tok_unico.get(a_str.strip().lower(), set())) <= 1
    ]
    mapeo_filtrado.sort(key=lambda x: len(x[0]), reverse=True)
    return mapeo_filtrado

