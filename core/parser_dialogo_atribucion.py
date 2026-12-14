"""
core/parser_dialogo_atribucion.py - Fallback de atribución y Veto Vocativo para líneas de diálogo (<= 350 LOC).
"""

import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.auditoria_traza import OrigenAtribucion
from core.nlp_dialogo import PATRON_SUJETO_ROL_GENERICO, TokenDialogo

logger = logging.getLogger("NovelaViva.ParserDialogoAtribucion")

_PATRON_ACCION_SIGUIENTE = re.compile(
    r'\b(mir[oó]|miraba|observ[oó]|observaba|sac[oó]|abri[oó]|tom[oó]|empuj[oó]|avanz[oó]|'
    r'camin[oó]|procedi[oó]|volvi[oó]|sonri[oó]|frunci[oó]|suspir[oó]|se\s+calm[oó]|se\s+sent[oó]|se\s+levant[oó]|'
    r'se\s+movi[oó]|movi[oó]|produjo|se\s+tambale[oó]|se\s+apoyaba|se\s+recompuso|ech[oó]\s+la\s+cabeza|'
    r'tembl[oó]|jade[oó]|gimi[oó]|tose[oó]|tosi[oó]|qued[oó]|se\s+qued[oó]|articul[oó]|apret[oó]|reaccion[oó]|congel[oó]|se\s+congel[oó]|'
    r'intent[oó]|trat[oó]\s+de|se\s+esforz[oó]|esforz[oó]|'
    r'looked|pulled|picked|pushed|opened|stepped|smiled|frowned|sighed|answered|probed|stated|cleared|asked|tried|attempted|struggled)\b',
    re.IGNORECASE,
)
_PATRON_SALIDA_ESCENA = re.compile(
    r'\b(?:salir|sali[oó]|se\s+march[oó]|abandon[oó]|abandonar|marcharse)\s+(?:de\s+)?'
    r'(?:la\s+(?:librer[íi]a|tienda|habitaci[oó]n|sala)|el\s+lugar)\b',
    re.IGNORECASE,
)
_RE_BULLET_COLON = re.compile(r'^(?:—|--)\s*[A-ZÁÉÍÓÚ][a-záéíóúñA-ZÁÉÍÓÚ0-9\s]{1,28}:\s+\S+')
_RE_BULLET_RECORD = re.compile(
    r'^(?:—|--)\s*(?:Fecha|Variedad|Registro|Nombre|Tipo|Nivel|Estado|Cantidad|Ubicaci[oó]n|'
    r'Resultado|Efecto|Duraci[oó]n|Costo|Coste|Requisito|Objetivo|Categor[íi]a|Rango|Clase|'
    r'Atributo|Habilidad|Descripci[oó]n|Resumen|T[íi]tulo|Autor|Origen|Destino|Material|Peso|'
    r'Altura|Edad|Raza|Afiliaci[oó]n|Misi[oó]n|Recompensa|Penalizaci[oó]n|Condici[oó]n|Nota|Hora|Lugar)'
    r'(?:\s+(?:de|del|final|inicial|actual|m[aá]ximo|m[ií]nimo|total)|\b)',
)
_RE_MARCAS_HABLA = re.compile(r'[¿?¡!…]|\b(?:yo|t[uú]|me|te|nos|mi|mis|tu|tus|conmigo|contigo|hola|s[íi]|no|claro|gracias|oye|mira|espera|vamos)\b', re.IGNORECASE)
_TITULOS_VOCATIVO = r'(?:se[ñn]or(?:a|ita)?|don|do[ñn]a|maestr[oa]|ancian[oa]|profesor(?:a)?|jef[ea]|lord|lady|elder|master|sir)'


def es_item_lista_no_dialogo(linea: str) -> bool:
    """Detecta ítems declarativos con raya inicial (fichas/registros) que no son diálogo hablado."""
    t = (linea or "").strip()
    if not t.startswith(("—", "--")) or "⟦H:" in t or "—" in t[2:] or _RE_MARCAS_HABLA.search(t):
        return False
    return bool(_RE_BULLET_COLON.match(t) or _RE_BULLET_RECORD.match(t))


def es_vocativo_directo_para(texto_habla: str, pid: str, db_personajes: Dict[str, Any]) -> bool:
    """Detecta vocativo directo en 2da persona; no penaliza menciones referenciales/3ra persona."""
    if not texto_habla or not pid or pid == "__ROL_ANONIMO__":
        return False
    pdata = db_personajes.get(pid) or {}
    cands: List[str] = [str(pdata.get("nombre_mostrar") or "").strip()] + [str(a).strip() for a in pdata.get("alias", [])]
    tokens = {c for c in cands if len(c) >= 3}
    for tok in list(tokens):
        tokens.update(part for part in tok.split() if len(part) >= 3)
    for nom in tokens:
        esc = re.escape(nom)
        if re.search(rf'\b{_TITULOS_VOCATIVO}\s+{esc}\b', texto_habla, re.IGNORECASE):
            return True
        if re.match(rf'^(?:[¡¿]\s*)?(?:oye,?\s+|eh,?\s+)?{esc}\s*[,!?]', texto_habla.strip(), re.IGNORECASE):
            return True
        if re.search(rf',\s*{esc}\s*(?:[,!?]|[.!?…]*$)', texto_habla.strip(), re.IGNORECASE):
            return True
    return False


def aplicar_fallback_atribucion(
    ctx: Any,
    tokens: List[TokenDialogo],
    linea_reconstruida: str,
    linea_siguiente: Optional[str],
    adjuntar_badge_fn: Callable[[str, List[TokenDialogo], str, str], str],
    *,
    es_hablante_incierto: bool = False,
) -> Tuple[str, Optional[str]]:
    """Resuelve el hablante cuando la acotación no lo identificó explícitamente."""
    ctx._ultimo_origen_fallback = None
    if es_hablante_incierto:
        ctx._ultimo_origen_fallback = OrigenAtribucion.SIN_ATRIBUIR
        return linea_reconstruida, None
    personaje_final: Optional[str] = None

    # 0.5. Continuación por párrafo puente inmediato (excluye intros terminadas en ':')
    if ctx.ultimo_elemento_narrativo and ctx.ultimo_elemento_narrativo.contenido_raw:
        prev_limpio = ctx.ultimo_elemento_narrativo.contenido_raw.strip()
        if not prev_limpio.endswith(":"):
            m_prev = ctx.dialogo_nlp.buscar_menciones_personajes(prev_limpio)
            sujetos_prev = [p for _, _, _, p, es_obj in m_prev if not es_obj]
            if len(set(sujetos_prev)) == 1 and len(m_prev) == 1 and ctx.dialogo_nlp.ultimo_hablante == sujetos_prev[0]:
                personaje_final = sujetos_prev[0]
                ctx._ultimo_origen_fallback = OrigenAtribucion.CONTINUACION_PUENTE
                return adjuntar_badge_fn(personaje_final, tokens, linea_reconstruida, "dijo"), personaje_final

    # 1. Lookahead directo (excluye líneas de diálogo o introducciones ':')
    if linea_siguiente:
        sig_limpia = linea_siguiente.strip()
        sig_sin_tag = re.sub(r'^(?:⟦[HP]:[^⟧]+⟧\s*)+', '', sig_limpia).strip()
        if sig_sin_tag and not sig_sin_tag.endswith(":") and not sig_sin_tag.startswith(("—", "--", "«", "“", '"')):
            menciones_sig = ctx.dialogo_nlp.buscar_menciones_personajes(sig_sin_tag)
            sujetos_sig = [s_pid for _, _, _, s_pid, es_obj in menciones_sig if not es_obj]
            if sujetos_sig and (_PATRON_ACCION_SIGUIENTE.search(sig_sin_tag) or ctx.dialogo_nlp.re_verbo_habla.search(sig_sin_tag)):
                personaje_final = sujetos_sig[0]
                ctx._ultimo_origen_fallback = OrigenAtribucion.LOOKAHEAD
                return adjuntar_badge_fn(personaje_final, tokens, linea_reconstruida, "dijo"), personaje_final

    # 1.5. Regla del Sándwich Interrogativo
    if ctx.consecutivos_narracion == 0 and linea_siguiente:
        p_a = ctx.dialogo_nlp.ultimo_hablante
        sig_es_pregunta_p_a = False
        if linea_siguiente.strip().startswith(("—", "--")) and ("?" in linea_siguiente or "¿" in linea_siguiente):
            nom_a = (ctx.db_personajes.get(p_a, {}).get("nombre_mostrar") or p_a or "") if p_a else ""
            alternativas = [re.escape(x) for x in (p_a, nom_a) if x]
            if alternativas and re.search(rf'—\s*(?:dijo|preguntó|inquirió|exclamó)\s+(?:{"|".join(alternativas)})\b', linea_siguiente, re.IGNORECASE):
                sig_es_pregunta_p_a = True

        texto_habla = " ".join(t.contenido for t in tokens if t.tipo == 'HABLA').strip()
        es_decl_resp = (
            not texto_habla.startswith("¿")
            and bool(re.search(r'\b(?:ya\s+lo\s+he|lo\s+he|he\s+hecho|hemos|estamos|habíamos|creo|sé|no\s+estoy|s[íi]|no)\b', texto_habla, re.IGNORECASE))
        )
        if p_a and sig_es_pregunta_p_a and es_decl_resp and len(ctx.dialogo_nlp.interlocutores_activos) >= 2:
            p_b = next((pid for pid in reversed(ctx.dialogo_nlp.interlocutores_activos) if pid != p_a), None)
            if p_b:
                ctx._ultimo_origen_fallback = OrigenAtribucion.SANDWICH_INTERROGATIVO
                return adjuntar_badge_fn(p_b, tokens, linea_reconstruida, "dijo"), p_b

    # 1.8. Continuous Multi-Paragraph Speech Rule
    if ctx.consecutivos_narracion == 0 and ctx.dialogo_nlp.ultimo_hablante:
        t_act = " ".join(t.contenido for t in tokens if t.tipo == 'HABLA').strip()
        t_prev = (ctx.dialogo_nlp.ultimo_texto_hablado or "").strip()
        prev_no_preg = not t_prev.endswith(("?", "¿"))
        prev_elipsis = t_prev.endswith(("...", "…", ".."))
        conector_cont = bool(re.search(
            r'^(?:—|--)?\s*(?:Ayer|Sin\s+embargo|Adem[áa]s|Pero|As[íi]\s+que|Por\s+lo\s+tanto|Luego|Entonces|En\s+cuanto\s+a|Tambi[eé]n)\b',
            t_act, re.IGNORECASE,
        ))
        if prev_no_preg and (conector_cont or prev_elipsis):
            pid_cont = ctx.dialogo_nlp.ultimo_hablante
            ctx._ultimo_origen_fallback = OrigenAtribucion.MULTI_PARRAFO
            return adjuntar_badge_fn(pid_cont, tokens, linea_reconstruida, "dijo"), pid_cont

    # 2. Ping-pong de 2 interlocutores
    if ctx.consecutivos_narracion <= 3 and len(ctx.dialogo_nlp.interlocutores_activos) == 2:
        pid_ping = ctx.resolver_hablante_ping_pong()
        if pid_ping:
            ctx._ultimo_origen_fallback = OrigenAtribucion.PING_PONG
            return adjuntar_badge_fn(pid_ping, tokens, linea_reconstruida, "dijo"), pid_ping

    # 3. Fallback: Soliloquio / POV solitario
    es_flashback = bool(linea_siguiente and re.search(
        r'\b(?:su\s+anciano\s+maestro|un\s+anciano|una\s+voz|el\s+maestro|su\s+maestro|desconocido|en\s+el\s+pasado|record[oó]|memoria|recuerdo)\b',
        linea_siguiente, re.IGNORECASE,
    ))
    acot_raw = " ".join(t.contenido for t in tokens if t.tipo == 'ACOTACION')
    tiene_rol = bool(PATRON_SUJETO_ROL_GENERICO.search(acot_raw))
    menc_pov = any(
        any(m_pid == ctx.pov_actual_id for _, _, _, m_pid, _ in ctx.dialogo_nlp.buscar_menciones_personajes(t.contenido))
        for t in tokens if t.tipo == 'HABLA'
    )
    if (
        ctx.pov_actual_id
        and len(ctx.dialogo_nlp.interlocutores_activos) <= 1
        and not es_flashback
        and not tiene_rol
        and not menc_pov
        and ctx.dialogo_nlp.ultimo_hablante != "__ROL_ANONIMO__"
    ):
        pid_sol = ctx.pov_actual_id
        ctx._ultimo_origen_fallback = OrigenAtribucion.SOLILOQUIO_POV
        return adjuntar_badge_fn(pid_sol, tokens, linea_reconstruida, "dijo"), pid_sol

    return linea_reconstruida, None


def aplicar_veto_vocativo_y_eviccion(
    ctx: Any,
    tokens: List[TokenDialogo],
    linea_reconstruida: str,
    personaje_final: Optional[str],
    autopresentacion_id: Optional[str],
    resuelto_por_acotacion: bool,
    adjuntar_badge_fn: Callable[[str, List[TokenDialogo], str, str], str],
) -> Tuple[str, Optional[str]]:
    """Aplica el Veto Vocativo y evalúa salidas de escena estrictamente sobre acotaciones."""
    if personaje_final and personaje_final != autopresentacion_id and not resuelto_por_acotacion:
        txt_habla = " ".join(t.contenido.split("—")[0] for t in tokens if t.tipo == 'HABLA')
        vocativo = es_vocativo_directo_para(txt_habla, personaje_final, ctx.db_personajes)
        if not vocativo and re.search(r'(?:¿\s*)?\b(?:eres|[eé]s\s+usted)\s+el\s+(?:dueño|librero|propietario|vendedor)\b', txt_habla, re.IGNORECASE):
            pdata_v = ctx.db_personajes.get(personaje_final, {})
            if any(k in str(pdata_v.get("personalidad", "")).lower() for k in ("dueño", "librer", "owner")):
                vocativo = True

        if vocativo:
            ctx._ultimo_veto_vocativo = True
            aud = getattr(ctx, "audit", None)
            pid_vetado = personaje_final
            contraparte = next((p for p in reversed(ctx.dialogo_nlp.interlocutores_activos) if p != personaje_final and p != "__ROL_ANONIMO__"), None)
            if not contraparte and ctx.dialogo_nlp.ultimo_hablante and ctx.dialogo_nlp.ultimo_hablante != personaje_final:
                contraparte = ctx.dialogo_nlp.ultimo_hablante
            if not contraparte:
                contraparte = next((p for p in ctx.personajes_en_escena_actual if p != personaje_final), None)
            if not contraparte:
                contraparte = next((p for p in getattr(ctx, "personajes_con_accion_fisica_escena", set()) if p != personaje_final), None)
            if aud and getattr(aud, "habilitado", False):
                aud.registrar_decision_validador("parser_veto_vocativo", "veto_vocativo_parser", 0, "modificado" if contraparte else "rechazado", str(pid_vetado), str(contraparte), txt_habla[:60])

            b_viejo = ctx.generar_badge_personaje(personaje_final)
            if contraparte:
                logger.info(f"[Vocative Veto] Corrigiendo hablante de '{personaje_final}' a '{contraparte}' por vocativo: '{txt_habla[:40]}...'")
                b_nuevo = ctx.generar_badge_personaje(contraparte)
                personaje_final = contraparte
                ctx.registrar_hablante(personaje_final, texto_habla=linea_reconstruida)
                if b_viejo and b_nuevo:
                    linea_reconstruida = linea_reconstruida.replace(b_viejo, b_nuevo)
                    for t in tokens:
                        if t.tipo == 'HABLA':
                            t.hablante_id = personaje_final
                        elif t.tipo == 'ACOTACION':
                            t.contenido = t.contenido.replace(b_viejo, b_nuevo)
                else:
                    linea_reconstruida = adjuntar_badge_fn(personaje_final, tokens, linea_reconstruida, "dijo")
            else:
                logger.info(f"[Vocative Veto] Limpiando hablante vetado '{personaje_final}' sin contraparte.")
                if b_viejo:
                    linea_reconstruida = linea_reconstruida.replace(f" —dijo {b_viejo}.", "").replace(b_viejo, "").strip()
                for t in tokens:
                    if t.tipo == 'HABLA':
                        t.hablante_id = None
                    elif t.tipo == 'ACOTACION' and b_viejo:
                        t.contenido = t.contenido.replace(b_viejo, "").strip()
                if personaje_final in ctx.dialogo_nlp.interlocutores_activos:
                    ctx.dialogo_nlp.interlocutores_activos.remove(personaje_final)
                if personaje_final in ctx.dialogo_nlp.cola_ping_pong:
                    ctx.dialogo_nlp.cola_ping_pong = [p for p in ctx.dialogo_nlp.cola_ping_pong if p != personaje_final]
                if ctx.dialogo_nlp.ultimo_hablante == personaje_final:
                    ctx.dialogo_nlp.ultimo_hablante = None
                personaje_final = None

    acotacion_txt = " ".join(t.contenido for t in tokens if t.tipo == 'ACOTACION')
    if personaje_final and acotacion_txt and _PATRON_SALIDA_ESCENA.search(acotacion_txt):
        if personaje_final in ctx.dialogo_nlp.interlocutores_activos:
            ctx.dialogo_nlp.interlocutores_activos.remove(personaje_final)
        ctx.personajes_en_escena_actual.discard(personaje_final)
        if ctx.dialogo_nlp.ultimo_hablante == personaje_final:
            ctx.dialogo_nlp.ultimo_hablante = None
        if ctx.dialogo_nlp.interlocutores_activos:
            ctx.pov_actual_id = ctx.dialogo_nlp.interlocutores_activos[-1]
        elif ctx.pov_actual_id == personaje_final:
            ctx.pov_actual_id = None

    return linea_reconstruida, personaje_final


_RE_VERBO_MENTAL_ACOT = re.compile(
    r'\b(?:pens[oó]|sospechaba|reflexion[oó]|medit[oó]|cavil[oó]|se\s+dijo|se\s+pregunt[oó]|'
    r'consider[oó]|concluy[oó]|dedujo|imagin[oó]|record[oó])\b',
    re.IGNORECASE,
)


def normalizar_linea_dialogo_comillas(
    linea_sin_marc: str,
    tag_pre: str,
    regex_verbos_acotacion: re.Pattern,
    regex_verbos_percepcion: re.Pattern,
    es_texto_acotacion_fn: Callable[[str], bool],
) -> Optional[str]:
    """Normaliza parlamentos con comillas + acotación (`«...» —verbo`) o parlamentos autónomos."""
    pref = f"—{tag_pre} " if tag_pre else "—"
    m_em = re.match(
        r'^(?:—|--)?\s*(?:[“"«]([^”"»\n]+)[”"»]|([¡¿A-ZÁÉÍÓÚÑ][^—\n]+?))\s*,?\s*—\s*([^\n]+)$',
        linea_sin_marc,
    )
    if m_em:
        es_citado = m_em.group(1) is not None
        v_acot = m_em.group(3).strip()
        if not es_citado:
            if re.search(r'—\s*(?:[,;:]|[A-Za-zÁÉÍÓÚÑáéíóúñ]|[.!?]\s*$|$)', v_acot):
                return None
            v_acot_ini = v_acot.split("—", 1)[0].strip()
            if re.match(
                r'^(?:es[aeo]s?|est[aeo]s?|aquel(?:l[ao]s?)?|un[ao]?s?|lo|que|quien|cuy[ao]s?|donde|como|incluso|aunque|pero|porque)\b',
                v_acot_ini,
                re.IGNORECASE,
            ):
                return None
            v_head = " ".join(v_acot_ini.split()[:4])
            es_verbo_habla = bool(regex_verbos_acotacion.search(v_head))
            if not tag_pre and "—" in v_acot and not es_verbo_habla:
                return None
            es_verbo_acot = bool(es_verbo_habla or es_texto_acotacion_fn(v_head))
            if (
                es_verbo_acot
                and not regex_verbos_percepcion.search(v_acot_ini)
                and not _RE_VERBO_MENTAL_ACOT.search(v_acot_ini)
            ):
                return f"{pref}{m_em.group(2).strip()} —{v_acot}"
        elif (
            (regex_verbos_acotacion.search(v_acot) or es_texto_acotacion_fn(v_acot))
            and not regex_verbos_percepcion.search(v_acot)
            and not _RE_VERBO_MENTAL_ACOT.search(v_acot)
        ):
            return f"{pref}{m_em.group(1).strip()} —{v_acot}"

    m_coma = re.match(r'^[“"«]([^”"»\n]+)[”"»]\s*,\s*([a-záéíóúñ][^\n]+)$', linea_sin_marc)
    if m_coma:
        v_acot = m_coma.group(2).strip()
        if (
            (regex_verbos_acotacion.search(v_acot) or es_texto_acotacion_fn(v_acot))
            and not regex_verbos_percepcion.search(v_acot)
            and not _RE_VERBO_MENTAL_ACOT.search(v_acot)
        ):
            return f"{pref}{m_coma.group(1).strip()} —{v_acot}"

    if tag_pre and (m_q := re.match(r'^[“"«]([^”"»\n]+)[”"»]\s*([.!?]?)$', linea_sin_marc)):
        return f"—{tag_pre} {m_q.group(1).strip()}{m_q.group(2)}"

    m_full = re.match(r'^«([^«»\n]+)»\s*([.!?]?)$', linea_sin_marc)
    if m_full:
        contenido = m_full.group(1).strip()
        punct = m_full.group(2)
        termina_oracion = contenido.endswith((".", "!", "?", "…")) or punct in (".", "!", "?")
        if len(contenido.split()) >= 5 and termina_oracion:
            return f"—{contenido}{punct}"

    return None
