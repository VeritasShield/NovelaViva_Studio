"""
NovelaViva Studio - Atribución de Diálogos Huérfanos y Limpieza de Transcripción
===============================================================================
Módulo responsable de:
- Atribución determinista de hablantes en diálogos huérfanos sin acotación explícita.
- Respeto a roles anónimos, distancias narrativas y alternancia de interlocutores.
- Limpieza de timestamps y artefactos en transcripciones de audio.
"""

import logging
import re
from typing import Any, Dict, List, Optional

from core.auditoria_hooks import marcar_audit_elem
from core.auditoria_traza import OrigenAtribucion
from core.parser_dialogo_atribucion import es_item_lista_no_dialogo
from core.sanitizador_html_css import escapar_html, validar_identificador_css

logger = logging.getLogger("NovelaViva.AtribucionHuerfanos")


def atribuir_dialogos_huerfanos(
    elementos: Any,
    db_personajes: Dict[str, Any],
    audit: Optional[Any] = None,
) -> Any:
    """Atribuye interlocutores a diálogos sin hablante siguiendo inercia y alternancia escénica."""
    aud_on = bool(audit and getattr(audit, "habilitado", False))
    personajes_activos: List[str] = []
    for elem in elementos:
        if getattr(elem, "personaje_id", None) and elem.personaje_id not in personajes_activos:
            personajes_activos.append(elem.personaje_id)

    ultimo_hablante: Optional[str] = None
    interlocutores_escena: List[str] = []
    distancia_narrativa: int = 0

    for elem in elementos:
        tipo = getattr(elem, "tipo", "")
        if tipo in ("separador", "h2", "h1"):
            ultimo_hablante = None
            interlocutores_escena.clear()
            distancia_narrativa = 0
            continue

        if tipo == "parrafo":
            distancia_narrativa += 1
            continue

        if tipo == "dialogo":
            if elem.personaje_id:
                if elem.personaje_id == "__ROL_ANONIMO__":
                    ultimo_hablante = "__ROL_ANONIMO__"
                    distancia_narrativa = 0
                    continue
                ultimo_hablante = elem.personaje_id
                distancia_narrativa = 0
                if elem.personaje_id not in interlocutores_escena:
                    interlocutores_escena.append(elem.personaje_id)
            else:
                if getattr(elem, "metadata", {}).get("es_rol_anonimo"):
                    ultimo_hablante = "__ROL_ANONIMO__"
                    distancia_narrativa = 0
                    if aud_on:
                        marcar_audit_elem(elem, audit=audit, es_rol_anonimo=True, origen_atribucion=OrigenAtribucion.ROL_ANONIMO)
                    continue

                raw_elem = getattr(elem, "contenido_raw", "")
                if es_item_lista_no_dialogo(raw_elem):
                    distancia_narrativa = 0
                    if aud_on:
                        marcar_audit_elem(elem, audit=audit, origen_atribucion=OrigenAtribucion.SIN_ATRIBUIR)
                    continue

                from core.nlp_dialogo import PATRON_SUJETO_ROL_GENERICO
                html_elem = getattr(elem, "contenido_html", "")
                if PATRON_SUJETO_ROL_GENERICO.search(raw_elem) or PATRON_SUJETO_ROL_GENERICO.search(html_elem):
                    ultimo_hablante = "__ROL_ANONIMO__"
                    distancia_narrativa = 0
                    if aud_on:
                        marcar_audit_elem(elem, audit=audit, es_rol_anonimo=True, origen_atribucion=OrigenAtribucion.ROL_ANONIMO)
                    continue

                if distancia_narrativa > 3:
                    distancia_narrativa = 0
                    continue

                distancia_narrativa = 0
                origen_huerfano = None
                if len(interlocutores_escena) == 2 and ultimo_hablante in interlocutores_escena:
                    hablante_alterno = (
                        interlocutores_escena[1]
                        if ultimo_hablante == interlocutores_escena[0]
                        else interlocutores_escena[0]
                    )
                    elem.personaje_id = hablante_alterno
                    ultimo_hablante = hablante_alterno
                    origen_huerfano = OrigenAtribucion.HUERFANO_ALTERNANCIA
                elif len(interlocutores_escena) == 1:
                    elem.personaje_id = interlocutores_escena[0]
                    ultimo_hablante = elem.personaje_id
                    origen_huerfano = OrigenAtribucion.HUERFANO_ALTERNANCIA
                elif len(interlocutores_escena) >= 3 or db_personajes:
                    cand_adelante = None
                    try:
                        idx_elem = elementos.index(elem)
                    except ValueError:
                        idx_elem = -1
                    if idx_elem != -1:
                        for f_i in range(idx_elem + 1, min(len(elementos), idx_elem + 4)):
                            el_futuro = elementos[f_i]
                            pid_f = getattr(el_futuro, "personaje_id", None)
                            if pid_f:
                                cand_adelante = pid_f
                                break
                            txt_f = getattr(el_futuro, "contenido_raw", "")
                            for pid_cand, pdata_cand in db_personajes.items():
                                nom_cand = pdata_cand.get("nombre_mostrar", "")
                                if nom_cand and re.search(rf'\b{re.escape(nom_cand)}\b', txt_f, re.IGNORECASE):
                                    cand_adelante = pid_cand
                                    break
                            if cand_adelante:
                                break
                    fallback_unico = personajes_activos[0] if len(personajes_activos) == 1 else (next(iter(db_personajes)) if len(db_personajes) == 1 else None)
                    elem.personaje_id = cand_adelante or fallback_unico
                    if elem.personaje_id:
                        ultimo_hablante = elem.personaje_id
                        if elem.personaje_id not in interlocutores_escena:
                            interlocutores_escena.append(elem.personaje_id)
                        origen_huerfano = OrigenAtribucion.HUERFANO_FALLBACK_DB
                    elif aud_on:
                        marcar_audit_elem(elem, audit=audit, origen_atribucion=OrigenAtribucion.SIN_ATRIBUIR)
                        continue
                if aud_on and origen_huerfano is not None:
                    marcar_audit_elem(elem, audit=audit, origen_atribucion=origen_huerfano)

                if elem.personaje_id and db_personajes:
                    pdata = db_personajes.get(elem.personaje_id, {})
                    raw_alias = pdata.get("css_alias") or (elem.personaje_id.split("_")[0] if "_" in elem.personaje_id else elem.personaje_id)
                    alias = validar_identificador_css(str(raw_alias), "personaje")
                    emoji = escapar_html(pdata.get("emoji", "👤"))
                    nombre = escapar_html(pdata.get("nombre_mostrar", elem.personaje_id.capitalize()))
                    tag_id = validar_identificador_css(str(pdata.get("css_alias") or elem.personaje_id), alias)
                    badge = f'<span class="c-tag c-{tag_id}">[ {emoji} {nombre} ]</span>'

                    m_open_p = re.match(r'^(<p\b[^>]*>)(.*)(</p>)$', elem.contenido_html, flags=re.DOTALL)
                    if m_open_p:
                        open_tag, inner_html, close_tag = m_open_p.groups()
                    else:
                        open_tag, inner_html, close_tag = '<p class="linea-dialogo">', elem.contenido_html, '</p>'

                    if "c-texto-" not in inner_html:
                        inner_html = inner_html.replace('class="dialogo-habla"', f'class="dialogo-habla c-texto-{alias}"')

                    if "c-tag" not in inner_html:
                        if 'class="acotacion"' in inner_html:
                            inner_html = re.sub(r'(<span class="acotacion">[^<]*?)(\.?</span>)', rf'\1 {badge}\2', inner_html, count=1)
                        else:
                            inner_html = f'{inner_html} <span class="acotacion">—dijo {badge}.</span>'

                    elem.contenido_html = f"{open_tag}{inner_html}{close_tag}"

                    if hasattr(elem, "metadata") and isinstance(elem.metadata, dict):
                        elem.metadata["personaje_id"] = elem.personaje_id
                        elem.metadata["css_alias"] = alias
                    if getattr(elem, "tokens", None):
                        for t in elem.tokens:
                            if getattr(t, "tipo", "") == "HABLA":
                                t.hablante_id = elem.personaje_id

    return elementos


def traducir_o_limpiar_transcripcion(texto_crudo: str) -> str:
    """Limpia timestamps y artefactos repetitivos de transcripciones."""
    texto_limpio = re.sub(r'\[\d{1,2}:\d{2}(?::\d{2})?\]', '', texto_crudo)
    texto_limpio = re.sub(r'\(\d{1,2}:\d{2}(?::\d{2})?\)', '', texto_limpio)
    texto_limpio = re.sub(r'\b(\w+)\.{3}\s+\1\b', r'\1', texto_limpio, flags=re.IGNORECASE)
    return texto_limpio.strip()

