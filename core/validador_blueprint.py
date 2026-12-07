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
            if len(contenido_cita.split()) == 1 and re.match(r'^[A-Z][a-z]+$', contenido_cita):
                post_txt = l[m.end():m.end() + 15].strip()
                pre_txt = l[max(0, m.start() - 15):m.start()].strip()
                if (
                    (post_txt and post_txt[0].isupper())
                    or any(pre_txt.lower().endswith(w) for w in ('sigil of', 'rank of', 'called', 'named', 'the', 'knight'))
                    or any(post_txt.lower().startswith(w) for w in ('sigil', 'badge', 'emblem', 'was', 'is'))
                ):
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
