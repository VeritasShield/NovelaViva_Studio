"""
core/parser_pensamiento_cierre.py - Resolución de cláusulas trailing de pensamiento dual (<= 350 LOC).
"""

import re
from typing import Any, List, Optional

from core.auditoria_hooks import marcar_pov_elem
from core.auditoria_traza import OrigenAtribucion
from core.parser_modelos import ElementoTexto


def procesar_cierre_penso_dual(
    ctx: Any,
    m_penso_final: re.Match,
    linea: str,
    idx: int,
    estado: Any,
    elementos: List[ElementoTexto],
    pov_antes: Optional[str] = None,
) -> int:
    """Procesa cláusulas de pensamiento trailing dual con pre-narrativa y subordinadas."""
    pre_nar = (m_penso_final.group("pre_narrativa") or "").strip()
    if pre_nar:
        elem_pre = ElementoTexto(tipo="parrafo", contenido_raw=pre_nar, contenido_html=f'<p>{pre_nar}</p>', metadata={"es_narracion": True})
        marcar_pov_elem(elem_pre, ctx, pov_antes, origen_atribucion=OrigenAtribucion.SIN_ATRIBUIR)
        elementos.append(elem_pre)
        ctx.ultimo_elemento_narrativo = elem_pre
        estado.total_parrafos_emitidos += 1
        intro_pre = ctx.dialogo_nlp.detectar_introduccion_habla(pre_nar, pov_actual_id=ctx.pov_actual_id)
        if intro_pre:
            ctx.hablante_pendiente_intro = ctx.ultimo_hablante_introducido = intro_pre

    cuerpo_em = (m_penso_final.group("pensamiento") or "").strip("«»").rstrip(", ").strip()
    nom_pens = (m_penso_final.group("autor1") or m_penso_final.group("autor2") or "").strip()
    pid_p = ctx.resolver_entidad_por_nombre_o_fuzzy(nom_pens)
    badge_p = ctx.generar_badge_pensamiento(pid_p) if pid_p else ""
    if not cuerpo_em.endswith(('.', '!', '?', '»')):
        cuerpo_em += '.'
    html_pens = f"{badge_p} <em>{cuerpo_em}</em>".strip()
    elem_p = ElementoTexto(tipo="parrafo", contenido_raw=cuerpo_em, contenido_html=f'<p>{html_pens}</p>', metadata={"es_narracion": True, "pensador_id": pid_p})
    ctx.ultimo_pensador_id = pid_p
    marcar_pov_elem(elem_p, ctx, pov_antes, pensador_id_final=pid_p, origen_atribucion=OrigenAtribucion.SOLILOQUIO_POV if pid_p else OrigenAtribucion.SIN_ATRIBUIR)
    elementos.append(elem_p)
    estado.total_parrafos_emitidos += 1

    subord_txt = (m_penso_final.group("subordinada") or "").strip()
    resto_txt = (m_penso_final.group("resto") or "").strip()
    if "<em>" in resto_txt:
        if subord_txt:
            acc_s = re.sub(r'^mientras\s+', '', subord_txt, flags=re.IGNORECASE).strip().rstrip(".,; ")
            tiene_suj_prop = bool(re.match(r'^(?:su|sus|el|la|los|las)\b', acc_s, re.IGNORECASE))
            narr_sub = f"{acc_s[0].upper() + acc_s[1:]}." if tiene_suj_prop else (f"{nom_pens} {acc_s}." if (re.match(r'^mientras\s+', subord_txt, re.IGNORECASE) and nom_pens) else f"{subord_txt[0].upper() + subord_txt[1:].rstrip('.,; ')}.")
            elem_sub = ElementoTexto(tipo="parrafo", contenido_raw=narr_sub, contenido_html=f'<p>{narr_sub}</p>', metadata={"es_narracion": True})
            marcar_pov_elem(elem_sub, ctx, pov_antes, origen_atribucion=OrigenAtribucion.SIN_ATRIBUIR)
            elementos.append(elem_sub)
            ctx.ultimo_elemento_narrativo = elem_sub
            estado.total_parrafos_emitidos += 1
        resto_limp = resto_txt.lstrip(".,; ")
        resto_html = re.sub(r'<em>', f'{badge_p} <em>', resto_limp, count=1) if (badge_p and "thought-badge" not in resto_limp) else resto_limp
        elem_resto = ElementoTexto(tipo="parrafo", contenido_raw=resto_limp, contenido_html=f'<p>{resto_html}</p>', metadata={"es_narracion": True, "pensador_id": pid_p})
        marcar_pov_elem(elem_resto, ctx, pov_antes, pensador_id_final=pid_p, origen_atribucion=OrigenAtribucion.SOLILOQUIO_POV if pid_p else OrigenAtribucion.SIN_ATRIBUIR)
        elementos.append(elem_resto)
        estado.total_parrafos_emitidos += 1
        estado.ultimo_parrafo_narrativo = resto_limp
        return idx + 1

    partes_post: List[str] = []
    if subord_txt:
        sub_cap = subord_txt[0].upper() + subord_txt[1:].rstrip(".,; ")
        if resto_txt:
            resto_limp = re.sub(r'\b(?:para\s+s[ií](?:\s+mism[oa])?|para\s+sus\s+adentros|en\s+silencio|interiormente)\b', '', resto_txt, flags=re.IGNORECASE).strip()
            if re.match(r'^(?:mientras|cuando|al\s+|tras\s+|antes\s+de\s+|conforme)\b', subord_txt, re.IGNORECASE):
                if resto_limp and not bool(ctx.dialogo_nlp.buscar_menciones_personajes(resto_limp[:30])):
                    resto_limp = resto_limp[0].lower() + resto_limp[1:]
                narr_final = f"{sub_cap}, {resto_limp}"
            else:
                narr_final = f"{sub_cap}. {resto_limp}"
            if not narr_final.endswith(('.', '!', '?')):
                narr_final += '.'
            partes_post.append(narr_final)
        elif re.match(r'^mientras\s+', subord_txt, re.IGNORECASE) and nom_pens:
            acc = re.sub(r'^mientras\s+', '', subord_txt, flags=re.IGNORECASE).strip().rstrip(".,; ")
            tiene_suj_prop = bool(re.match(r'^(?:su|sus|el|la|los|las)\b', acc, re.IGNORECASE))
            partes_post.append(f"{acc[0].upper() + acc[1:]}." if tiene_suj_prop else f"{nom_pens} {acc}.")
    elif resto_txt:
        resto_limp = re.sub(r'\b(?:para\s+s[ií](?:\s+mism[oa])?|para\s+sus\s+adentros|en\s+silencio|interiormente)\b', '', resto_txt, flags=re.IGNORECASE).strip()
        if resto_limp:
            if not resto_limp.endswith(('.', '!', '?')):
                resto_limp += '.'
            partes_post.append(resto_limp)
    if partes_post:
        narr_final = " ".join(partes_post)
        elem_post = ElementoTexto(tipo="parrafo", contenido_raw=narr_final, contenido_html=f'<p>{narr_final}</p>', metadata={"es_narracion": True})
        marcar_pov_elem(elem_post, ctx, pov_antes, origen_atribucion=OrigenAtribucion.SIN_ATRIBUIR)
        elementos.append(elem_post)
        ctx.ultimo_elemento_narrativo, ctx.ultimo_pensador_id = elem_post, None
        estado.total_parrafos_emitidos += 1
        estado.ultimo_parrafo_narrativo = narr_final
    else:
        estado.ultimo_parrafo_narrativo = linea
    return idx + 1
