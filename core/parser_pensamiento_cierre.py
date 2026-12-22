"""
core/parser_pensamiento_cierre.py - Resolución de cláusulas trailing de pensamiento dual (<= 350 LOC).
"""

import re
from typing import Any, List, Optional, Tuple

from core.auditoria_hooks import marcar_pov_elem
from core.auditoria_traza import OrigenAtribucion
from core.parser_modelos import ElementoTexto

_RE_SUPERFICIE_EFIMERA = re.compile(
    r'\b(?:manchas?|gotas?|humedad|sangre|tinta|cenizas?|runas?|stains?|drops?|moisture)\b',
    re.IGNORECASE,
)
_RE_TRANSICION_ESCENA_TRAS = re.compile(
    r'^(?:Mientras\s+tanto|Por\s+otro\s+lado|Por\s+otra\s+parte|Por\s+su\s+parte|'
    r'Al\s+mismo\s+tiempo|En\s+otro\s+lugar|Poco\s+despu[eé]s)\b',
    re.IGNORECASE,
)
_RE_CONTINUIDAD_TRAS = re.compile(
    r'^(?:En\s+el\s+momento\s+en\s+que|En\s+ese\s+(?:momento|instante)|Justo\s+entonces|'
    r'Al\s+(?:o[ií]r|ver|sentir|notar)|Tras\s+(?:eso|aquello)|Con\s+esa\s+(?:idea|noci[oó]n))\b',
    re.IGNORECASE,
)


def detectar_cita_efimera_sola(linea: str, elementos: List[ElementoTexto]) -> Tuple[bool, Optional[re.Match]]:
    """Detecta citas efímeras aisladas únicamente cuando existe contexto de superficie en la escena actual."""
    es_intro_efim = bool(
        elementos and elementos[-1].tipo == "parrafo"
        and elementos[-1].contenido_raw.rstrip().endswith(":")
        and _RE_SUPERFICIE_EFIMERA.search(elementos[-1].contenido_raw)
    )
    ctx_escena_actual: List[str] = []
    for elem_prev in reversed(elementos[-25:]):
        if elem_prev.tipo in ("separador", "h1", "h2"):
            break
        ctx_escena_actual.append(elem_prev.contenido_raw)
    tiene_ctx_efim = es_intro_efim or bool(_RE_SUPERFICIE_EFIMERA.search(" ".join(ctx_escena_actual)))
    m_efim = (
        re.match(r'^«([^»\n]+)»\.?$', linea.strip())
        if es_intro_efim
        else (re.match(r'^«(S[íi]\.?|Yes\.?|No\.?|\.\.\.|…)»\.?$', linea.strip(), re.IGNORECASE) if tiene_ctx_efim else None)
    )
    return es_intro_efim, m_efim


def evaluar_corte_escena_tras_pensamiento(
    ctx: Any, txt_tras: str, pensador_parrafo: Optional[str]
) -> Tuple[List[str], bool]:
    """Filtra incapacitados y determina si la cláusula narrativa posterior constituye corte de escena."""
    incap_tras = getattr(ctx, "personajes_incapacitados_escena", set())
    menciones_tras = ctx.dialogo_nlp.buscar_menciones_personajes(txt_tras)
    sujs_tras = [p for _, _, _, p, es_o in menciones_tras if not es_o and p not in incap_tras]
    corte = bool(
        sujs_tras and pensador_parrafo and sujs_tras[0] != pensador_parrafo
        and not _RE_CONTINUIDAD_TRAS.match(txt_tras)
        and (
            _RE_TRANSICION_ESCENA_TRAS.match(txt_tras)
            or any(ini <= 2 and p == sujs_tras[0] and not es_o for ini, _, _, p, es_o in menciones_tras)
        )
    )
    return sujs_tras, corte


def deduplicar_em_eco_p_tag(linea: str) -> str:
    """Colapsa ecos duplicados `<em>A</em> <em>B</em>` producidos junto a etiquetas ⟦P:id|A⟧."""
    if not linea or "</em>" not in linea:
        return linea

    def _norm(txt: str) -> str:
        return re.sub(r'\s+', ' ', txt).strip().rstrip(".,;!?¡¿").lower()

    def _colapsar(m: re.Match) -> str:
        a, b = m.group(1), m.group(2)
        if _norm(a) and _norm(a) == _norm(b):
            return f"<em>{b}</em>" if b.rstrip().endswith(",") else f"<em>{a}</em>"
        return m.group(0)

    return re.sub(r'<em>([\s\S]*?)</em>\s+<em>([\s\S]*?)</em>', _colapsar, linea)


def procesar_cierre_penso_dual(
    ctx: Any,
    m_penso_final: re.Match,
    linea: str,
    idx: int,
    estado: Any,
    elementos: List[ElementoTexto],
    pov_antes: Optional[str] = None,
    p_tag_raw: Optional[str] = None,
    p_tag_resuelto: Optional[str] = None,
) -> int:
    """Procesa cláusulas de pensamiento trailing dual preservando tags ⟦P:id|...⟧ e itálicas."""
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
    pid_p = p_tag_resuelto or ctx.resolver_entidad_por_nombre_o_fuzzy(nom_pens)
    badge_prev = (m_penso_final.group("badge_prev") or "").strip() if "badge_prev" in m_penso_final.groupdict() else ""
    if badge_prev:
        badge_p = badge_prev
    elif p_tag_resuelto:
        badge_p = ""
    else:
        badge_p = "" if (pid_p and pid_p == ctx.ultimo_pensador_id) else (ctx.generar_badge_pensamiento(pid_p) if pid_p else "")
    if not cuerpo_em.endswith(('.', '!', '?', '»')):
        cuerpo_em += '.'
    html_pens = f"{badge_p} <em>{cuerpo_em}</em>".strip()
    elem_p = ElementoTexto(tipo="parrafo", contenido_raw=f"<em>{cuerpo_em}</em>", contenido_html=f'<p>{html_pens}</p>', metadata={"es_narracion": True, "pensador_id": pid_p})
    ctx.ultimo_pensador_id = pid_p
    origen_p = OrigenAtribucion.GEMINI_TAG if p_tag_resuelto else (OrigenAtribucion.SOLILOQUIO_POV if pid_p else OrigenAtribucion.SIN_ATRIBUIR)
    marcar_pov_elem(
        elem_p, ctx, pov_antes,
        gemini_tag_raw=p_tag_raw, gemini_tag_resuelto=p_tag_resuelto,
        pensador_id_final=pid_p, origen_atribucion=origen_p,
    )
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


def normalizar_comillas_texto_p(texto_p: str) -> str:
    """Convierte comillas rectas/tipográficas a «...» solo en prosa fuera de etiquetas HTML (<...>)."""
    if not texto_p or ('"' not in texto_p and '“' not in texto_p and '”' not in texto_p):
        return texto_p
    partes = re.split(r'(<[^>]+>)', texto_p)
    for i in range(0, len(partes), 2):
        if partes[i]:
            partes[i] = re.sub(r'["“]([^"”]+)["”]', r'«\1»', partes[i])
    return "".join(partes)


_RE_EM_ENFASIS_LEXICO = re.compile(r'<em\s+class=["\']enfasis-lexico["\']>([\s\S]*?)</em>', re.IGNORECASE)
_RE_EM_SIN_CLASE = re.compile(r'<em>([\s\S]*?)</em>')


def marcar_enfasis_lexico_em(parrafo_em: str) -> str:
    """Etiqueta spans <em> sin clase en párrafos de énfasis léxico breve como <em class="enfasis-lexico">."""
    if not parrafo_em or "<em>" not in parrafo_em:
        return parrafo_em
    return _RE_EM_SIN_CLASE.sub(r'<em class="enfasis-lexico">\1</em>', parrafo_em)


def es_enfasis_lexico_breve(parrafo_em: str, p_tag_raw: Optional[str] = None) -> bool:
    """Detecta énfasis léxico breve (1–3 palabras) incrustado en prosa narrativa para evitar falsos soliloquio_pov."""
    if p_tag_raw or "thought-badge" in parrafo_em:
        return False
    tiene_lex = bool(_RE_EM_ENFASIS_LEXICO.search(parrafo_em))
    if "<em>" not in parrafo_em:
        return tiene_lex
    parrafo_sin_lex = _RE_EM_ENFASIS_LEXICO.sub(r'\1', parrafo_em)
    if parrafo_sin_lex.strip().startswith("<em>"):
        return False
    fuera = re.sub(r'<[^>]+>', ' ', re.sub(r'<em>[\s\S]*?</em>', '', parrafo_sin_lex)).strip()
    if len(re.findall(r'[a-zA-ZáéíóúñÁÉÍÓÚÑ]+', fuera)) < 4:
        return False
    spans_em = re.findall(r'<em>([\s\S]*?)</em>', parrafo_sin_lex)
    if not spans_em:
        return False
    for raw_em in spans_em:
        s_limp = re.sub(r'<[^>]+>', '', raw_em).strip()
        palabras = re.findall(r'[a-zA-ZáéíóúñÁÉÍÓÚÑ]+', s_limp)
        if not (1 <= len(palabras) <= 3):
            return False
        if s_limp.startswith(('«', '"', '“', '¡', '¿')) or any(c in s_limp for c in ('?', '!', '¿', '¡')):
            return False
        if not (s_limp[0].islower() or not s_limp.endswith(('.', '…'))):
            return False
    return True
