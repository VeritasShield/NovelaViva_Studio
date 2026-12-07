"""
core/motor_efectos_html.py - Reconstrucción HTML de diálogos y párrafos bestiales (<= 350 LOC).
"""

import re
from typing import Any, Callable, List


def aplicar_clase_ejecucion_bestial(elem: Any, lexico_efectos: dict[str, Any]) -> None:
    """Etiqueta párrafos con densidad depredadora/visceral preservando bloques ya envueltos."""
    bestial_cfg = lexico_efectos.get("ejecucion_bestial", {})
    raices_pred = bestial_cfg.get("raices_verbos_depredacion", [])
    raices_visc = bestial_cfg.get("raices_anatomia_visceral", [])
    if not (raices_pred and raices_visc) or elem.contenido_html.startswith("<div"):
        return
    texto_p_low = elem.contenido_raw.lower()
    if sum(1 for r in raices_pred if r in texto_p_low) >= 2 and sum(1 for r in raices_visc if r in texto_p_low) >= 2:
        html_curr = elem.contenido_html
        if html_curr.startswith("<p>") and html_curr.endswith("</p>"):
            elem.contenido_html = f'<p class="fx-ejecucion-bestial">{html_curr[3:-4].strip()}</p>'
        elif 'class="' in html_curr:
            elem.contenido_html = re.sub(r'class="([^"]*)"', r'class="\1 fx-ejecucion-bestial"', html_curr, count=1)


def reconstruir_html_dialogo_con_efectos(
    elem: Any,
    tokens: List[Any],
    frases_habladas: List[str],
    clases_ab: List[str],
    clases_c: List[str],
    envolver_fn: Callable[[str, List[str], List[str]], str],
) -> None:
    """Reconstruye el HTML del diálogo con efectos conservando badges previos si existen."""
    alias = elem.metadata.get("css_alias") or (
        elem.personaje_id.split("_")[0] if elem.personaje_id and "_" in elem.personaje_id else elem.personaje_id
    )
    clase_habla = f"dialogo-habla c-texto-{alias}" if alias else "dialogo-habla"

    m_open_p = re.match(r'^(<p\b[^>]*>)(.*)(</p>)$', elem.contenido_html, flags=re.DOTALL)
    open_tag = m_open_p.group(1) if m_open_p else '<p class="linea-dialogo">'
    inner_prev = m_open_p.group(2) if m_open_p else elem.contenido_html
    close_tag = m_open_p.group(3) if m_open_p else '</p>'

    if tokens:
        m_pref = re.match(
            r'^((?:(?!—|<span\s+class="dialogo-habla)[\s\S])+?)(?=—|<span\s+class="dialogo-habla)',
            inner_prev,
        )
        prefijo_badges = m_pref.group(1) if m_pref else ""
        partes_reconstruidas: List[str] = ["—"]
        for idx, token in enumerate(tokens):
            t_tipo = getattr(token, "tipo", "").upper()
            if t_tipo == "HABLA":
                contenido_habla = token.contenido
                l_spaces = len(contenido_habla) - len(contenido_habla.lstrip())
                r_spaces = len(contenido_habla) - len(contenido_habla.rstrip())
                prefijo = contenido_habla[:l_spaces]
                sufijo = contenido_habla[len(contenido_habla) - r_spaces:] if r_spaces > 0 else ""
                frase_nucleo = contenido_habla.strip()
                if frase_nucleo:
                    habla_envuelta = envolver_fn(frase_nucleo, clases_ab, clases_c)
                    contenido_habla = f"{prefijo}{habla_envuelta}{sufijo}"
                partes_reconstruidas.append(f'<span class="{clase_habla}">{contenido_habla}</span>')
            elif t_tipo == "ACOTACION":
                tiene_punto_post = getattr(token, "guion_cierre", False) and token.contenido.endswith(".")
                cierre = "—. " if tiene_punto_post else ("— " if getattr(token, "guion_cierre", False) else "")
                acot_txt = token.contenido.rstrip('.') if tiene_punto_post else token.contenido
                prefijo = "" if (idx == 0 and len(tokens) == 1) else "—"
                partes_reconstruidas.append(f'<span class="acotacion">{prefijo}{acot_txt}{cierre}</span>')

        linea_reconstruida = "".join(partes_reconstruidas)
        elem.contenido_html = f'{open_tag}{prefijo_badges}{linea_reconstruida}{close_tag}'
    else:
        inner_html = inner_prev
        for f_txt in frases_habladas:
            f_clean = f_txt.strip()
            if f_clean and f_clean in inner_html:
                inner_html = inner_html.replace(f_clean, envolver_fn(f_clean, clases_ab, clases_c), 1)
        elem.contenido_html = f"{open_tag}{inner_html}{close_tag}"

    elem.metadata["clases_ab"] = clases_ab
    elem.metadata["clases_c"] = clases_c
