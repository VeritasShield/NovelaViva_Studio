"""
core/validador_blueprint.py - Extracción del plano estructural de citas origen en inglés (<= 350 LOC).
"""

from dataclasses import dataclass
import re
from typing import Any, Dict, List, Optional

RE_CITAS_INGLES = re.compile(r'["“”«»]([^"“”«»\n]+?)["“”«»]')
_VERBOS_INQUIT_EN = (
    r'said|asked|sighed|murmured|shouted|whispered|screamed|groaned|exclaimed|'
    r'inquired|replied|answered|yelled|roared|bellowed|snickered|gritted|muttered|'
    r'added|chuckled|sneered|cursed|berated|consoled|demanded|spoke|nodded|squeezed|grunted'
)
_PATRON_INQUIT_POST = re.compile(rf'\b((?i:{_VERBOS_INQUIT_EN}))\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b')
_PATRON_INQUIT_PRE = re.compile(rf'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+((?i:{_VERBOS_INQUIT_EN}))\b')
_CONECTORES_EPITETO = frozenset({
    "of", "the", "in", "on", "at", "to", "for", "and", "or",
    "de", "del", "la", "las", "los", "el", "y",
})
_RE_VERBO_INQUIT_INICIO = re.compile(rf'^(?:{_VERBOS_INQUIT_EN})\b', re.IGNORECASE)
_RE_NOMBRE_PROPIO_POST = re.compile(r'^([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b(.*)$')
_VERBOS_HABLA_INLINE_PRE = (
    rf'(?:{_VERBOS_INQUIT_EN}|called|cried|uttered|chanted|barked|hissed|snapped|'
    r'blurted|stammered|breathed|gasped|repeated|read|wrote|typed|hollered|shrieked|retorted)'
)
_PARTICULAS_HABLA_EN = r'(?:out|back|up|off|in|down|away|aloud|loudly|softly|quietly)'
_RE_VERBO_INQUIT_PRE_FIN = re.compile(
    rf'\b{_VERBOS_HABLA_INLINE_PRE}(?:\s+{_PARTICULAS_HABLA_EN})?$',
    re.IGNORECASE,
)
_RE_VERBO_HABLA_POST = re.compile(
    rf'^{_VERBOS_HABLA_INLINE_PRE}(?:\s+{_PARTICULAS_HABLA_EN})?\b',
    re.IGNORECASE,
)
_RE_PRONOMBRE_INQUIT_POST = re.compile(
    rf'^(?:he|she|they|i|we|it)\s+{_VERBOS_HABLA_INLINE_PRE}(?:\s+{_PARTICULAS_HABLA_EN})?\b',
    re.IGNORECASE,
)


def _es_epiteto_citado(contenido_cita: str, linea: str, ini: int, fin: int) -> bool:
    """Detecta epítetos, rangos o sellos entre comillas sin omitir diálogos reales."""
    if re.search(r'[.?!,;:]', contenido_cita):
        return False
    palabras = contenido_cita.split()
    if not (1 <= len(palabras) <= 6):
        return False
    if not re.match(r"^[A-Z][A-Za-z'’-]*$", palabras[0]):
        return False
    for tok in palabras[1:]:
        if tok not in _CONECTORES_EPITETO and not re.match(r"^[A-Z][A-Za-z'’-]*$", tok):
            return False

    post_seg = linea[fin:fin + 50].lstrip()
    pre_txt = linea[max(0, ini - 15):ini].strip()
    if _RE_VERBO_INQUIT_INICIO.match(post_seg):
        return False
    m_post = _RE_NOMBRE_PROPIO_POST.match(post_seg)
    if m_post and _RE_VERBO_INQUIT_INICIO.match(m_post.group(2).lstrip()):
        return False

    if len(palabras) == 1:
        return (
            bool(m_post)
            or any(pre_txt.lower().endswith(w) for w in ('sigil of', 'rank of', 'called', 'named', 'the', 'knight'))
            or any(post_seg.lower().startswith(w) for w in ('sigil', 'badge', 'emblem', 'was', 'is'))
        )
    return bool(m_post)


def _es_termino_entrecomillado_inline(contenido_cita: str, linea: str, ini: int, fin: int) -> bool:
    """Descarta términos en minúscula entrecomillados en medio de oración sin verbo de habla."""
    if re.search(r'[.?!,;:]', contenido_cita):
        return False
    palabras = contenido_cita.split()
    if not (1 <= len(palabras) <= 4):
        return False
    if not re.match(r"^[a-z][a-z'’-]*$", palabras[0]):
        return False
    if not all(re.match(r"^[a-zA-Z][a-zA-Z'’-]*$", tok) for tok in palabras):
        return False

    pre_txt = linea[:ini].rstrip()
    if not pre_txt or not re.search(r'[A-Za-z0-9\-]$', pre_txt):
        return False
    if _RE_VERBO_INQUIT_PRE_FIN.search(pre_txt):
        return False

    post_seg = linea[fin:fin + 50].lstrip()
    if _RE_VERBO_HABLA_POST.match(post_seg) or _RE_PRONOMBRE_INQUIT_POST.match(post_seg):
        return False
    m_post = _RE_NOMBRE_PROPIO_POST.match(post_seg)
    if m_post and _RE_VERBO_HABLA_POST.match(m_post.group(2).lstrip()):
        return False
    return True


@dataclass
class SegmentoOrigen:
    """Representa una unidad de diálogo o pensamiento detectada en el texto origen."""
    indice: int
    texto_cita: str
    sujeto_inquit: Optional[str] = None
    verbo_habla: Optional[str] = None
    es_pensamiento: bool = False
    mismo_hablante_que_anterior: bool = False


def extraer_blueprint_origen(
    texto_ingles: str,
    db_personajes: Dict[str, Any],
) -> List[SegmentoOrigen]:
    """Extrae el plano estructural de citas, sujetos y verbos del texto original en inglés."""
    blueprint: List[SegmentoOrigen] = []
    if not texto_ingles:
        return blueprint

    mapeo_nombres: Dict[str, str] = {}
    for pid, pdata in db_personajes.items():
        nom = pdata.get("nombre_mostrar", pid)
        mapeo_nombres[nom.lower()] = pid
        for alias in pdata.get("alias", []):
            mapeo_nombres[alias.lower()] = pid

    ultimo_sujeto: Optional[str] = None
    lineas = [l.strip() for l in texto_ingles.splitlines() if l.strip()]
    if len(lineas) <= 5 and any("  " in l for l in lineas):
        lineas = [p.strip() for p in re.split(r'\s{2,}', texto_ingles) if p.strip()]

    idx_cita = 0
    for l in lineas:
        matches_citas = list(RE_CITAS_INGLES.finditer(l))
        for i, m in enumerate(matches_citas):
            contenido_cita = m.group(1).strip()
            if not contenido_cita:
                continue
            if _es_epiteto_citado(contenido_cita, l, m.start(), m.end()) or _es_termino_entrecomillado_inline(contenido_cita, l, m.start(), m.end()):
                continue
            if contenido_cita in ('...', '…') and i == 0 and len(matches_citas) > 1:
                continue

            ini_ctx = max(0, m.start() - 140)
            fin_ctx = min(len(l), m.end() + 100)
            ctx = l[ini_ctx:fin_ctx]
            ctx_pre = l[ini_ctx:m.start()]

            sujeto_detectado: Optional[str] = None
            verbo_detectado: Optional[str] = None
            m_inquit = _PATRON_INQUIT_POST.search(ctx)
            if m_inquit:
                verbo_detectado, sujeto_detectado = m_inquit.group(1).lower(), m_inquit.group(2)
            else:
                m_inquit = _PATRON_INQUIT_PRE.search(ctx)
                if m_inquit:
                    sujeto_detectado, verbo_detectado = m_inquit.group(1), m_inquit.group(2).lower()

            if not sujeto_detectado and ctx_pre:
                for nom_k, _ in mapeo_nombres.items():
                    if len(nom_k) >= 3 and (m_nom := re.search(rf'\b{re.escape(nom_k)}\b', ctx_pre, re.IGNORECASE)):
                        words = ctx_pre[:m_nom.start()].strip().split()
                        if not words or words[-1].lower() not in ('to', 'with', 'from', 'at', 'by', 'for', 'of', 'eyed', 'asked', 'saw'):
                            sujeto_detectado = nom_k
                            break

            pid_resuelto: Optional[str] = None
            if sujeto_detectado:
                s_low = sujeto_detectado.lower()
                pid_resuelto = mapeo_nombres.get(s_low)
                if not pid_resuelto:
                    for nom_k, pid_v in mapeo_nombres.items():
                        if s_low in nom_k.split():
                            pid_resuelto = pid_v
                            break

            mismo_hablante = (i > 0 and len(matches_citas) > 1 and not sujeto_detectado)
            if mismo_hablante and ultimo_sujeto:
                pid_resuelto = ultimo_sujeto
            if pid_resuelto:
                ultimo_sujeto = pid_resuelto

            blueprint.append(SegmentoOrigen(
                indice=idx_cita,
                texto_cita=contenido_cita,
                sujeto_inquit=pid_resuelto,
                verbo_habla=verbo_detectado,
                es_pensamiento=False,
                mismo_hablante_que_anterior=mismo_hablante,
            ))
            idx_cita += 1

    return blueprint
