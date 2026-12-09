"""
core/motor_vinetas_onomatopeyas.py - Selector dinámico de viñetas escénicas y onomatopeyas (<= 350 LOC).
SRP: Selección contextual climática no repetitiva de viñetas vectoriales y renderizado de onomatopeyas.
"""

import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.parser_texto import ElementoTexto
from core.sanitizador_html_css import escapar_html, validar_lista_clases_css

logger = logging.getLogger("NovelaViva.VinetasOnomatopeyas")


def generar_vineta_escena(
    banco_vinetas: Dict[str, Any],
    svg_id: str,
    titulo_ornamental: str,
    cita_impacto: str,
    clase_extra: str = ""
) -> Optional[str]:
    """Genera el bloque HTML de viñeta escénica pura con SVG vectorial."""
    vinetas_db = banco_vinetas.get("vinetas", {})
    info_svg = vinetas_db.get(svg_id)
    if not info_svg:
        if not vinetas_db:
            return None
        svg_id = next(iter(vinetas_db))
        info_svg = vinetas_db[svg_id]

    svg_code = info_svg.get("svg", "")
    if not svg_code:
        return None

    if '<svg' in svg_code and 'class="svg-emblem"' not in svg_code:
        svg_code = re.sub(r'<svg\b', '<svg class="svg-emblem"', svg_code, count=1)

    clase_final = validar_lista_clases_css(clase_extra or info_svg.get("clase_extra", ""), "")
    clase_attr = f"vineta-escena {clase_final}".strip()

    return (
        f'<figure class="{clase_attr}">\n'
        f'  <span class="vineta-titulo">{escapar_html(titulo_ornamental)}</span>\n'
        f'  {svg_code}\n'
        f'  <figcaption>{escapar_html(cita_impacto)}</figcaption>\n'
        f'</figure>'
    )


def seleccionar_vinetas_automaticas(
    elementos: List[ElementoTexto],
    banco_vinetas: Dict[str, Any],
    db_sitios_y_sistemas: Dict[str, Any],
    max_vinetas: int = 3,
    permitir_fallback_generico: bool = True
) -> List[Tuple[int, str]]:
    """
    Analiza el capítulo y selecciona hasta max_vinetas posiciones climáticas
    donde intercalar viñetas vectoriales con citas dinámicas auténticas del capítulo actual.
    """
    if max_vinetas <= 0 or not elementos:
        return []

    sitios_config = db_sitios_y_sistemas.get("sitios", {})
    candidatos: List[Tuple[int, str, str, str, str]] = []
    sitios_usados: Set[str] = set()

    total = len(elementos)
    for idx, elem in enumerate(elementos):
        c_raw = elem.contenido_raw.lower()

        sitio_encontrado = False
        if elem.tipo == "parrafo":
            c_html = getattr(elem, "contenido_html", "")
            if "<em>" in c_html or "thought-badge" in c_html or elem.metadata.get("es_pensamiento"):
                continue

            for sid, sdata in sitios_config.items():
                if sid in sitios_usados or not isinstance(sdata, dict):
                    continue
                nombres_clave = sdata.get("nombres_clave_vineta") or sdata.get("nombres_clave", [])
                for clave in nombres_clave:
                    clave_low = clave.lower()
                    if clave_low in c_raw:
                        svg_id = sdata.get("svg_predeterminado")
                        if not svg_id:
                            for vid, vdata in banco_vinetas.get("vinetas", {}).items():
                                vnom = vdata.get("nombre", "").lower()
                                if clave_low in vnom or any(w in vnom for w in clave_low.split() if len(w) > 3):
                                    svg_id = vid
                                    break
                        if not svg_id:
                            continue
                        if svg_id == "caceria_sangre" and "ecos_caceria" in banco_vinetas.get("vinetas", {}):
                            svg_id = "ecos_caceria"
                        if not permitir_fallback_generico and svg_id not in banco_vinetas.get("vinetas", {}):
                            continue
                        clase_extra = sdata.get("clase_extra", "")
                        sdata_override_titulo = None

                        # Guardias contextuales por tipo de escenario
                        if clave_low in ("callejón", "callejon") or clase_extra == "v-sangre":
                            ventana_sangre = " ".join(
                                elementos[k].contenido_raw.lower()
                                for k in range(max(0, idx - 3), min(total, idx + 4))
                            )
                            if not re.search(
                                r'\b(?:sangre|cad[aá]ver|cad[aá]veres|pelea|batalla|cacer[íi]a|herida|cuello|charco|blood|corpse|corpses)\b',
                                ventana_sangre, re.IGNORECASE
                            ):
                                continue

                        if clave_low in ("librería", "libreria"):
                            if idx < max(3, int(total * 0.15)):
                                continue
                            if re.search(r'\b(?:salir\s+de\s+la\s+librer[íi]a|sali[oó]\s+de\s+la\s+librer[íi]a|se\s+detuvo\s+en\s+una\s+librer[íi]a)\b', c_raw, re.IGNORECASE):
                                continue
                            ventana_lib = " ".join(
                                elementos[k].contenido_raw.lower()
                                for k in range(max(0, idx - 2), min(total, idx + 3))
                            )
                            if not re.search(r'\b(?:mostrador|estanter[íi]as|estantes|libros|puerta\s+de\s+madera|campanilla|taza|t[eé]|sill[oó]n|campana)\b', ventana_lib, re.IGNORECASE):
                                continue
                            if not re.search(r'\b(?:taza|t[eé]|caf[eé]|sorbo|bebi[oó]|bebida)\b', ventana_lib, re.IGNORECASE):
                                svg_id = "tomo_prohibido"
                                sdata_override_titulo = "SABIDURÍA ARCANA"
                            else:
                                sdata_override_titulo = None

                        if clave_low in ("torre", "la torre", "tower", "the tower"):
                            ventana_torre = " ".join(
                                elementos[k].contenido_raw.lower()
                                for k in range(max(0, idx - 2), min(total, idx + 3))
                            )
                            if not re.search(r'\b(?:piso|oficina|pasillos|ascensor(?:es)?|ventana|dentro\s+de\s+la\s+torre|en\s+lo\s+alto\s+de\s+la\s+torre|estructura|edificio|sede|sala|cuartel|floor|office|corridor|elevator|window|inside\s+the\s+tower|hall)\b', ventana_torre, re.IGNORECASE):
                                continue

                        titulo = sdata_override_titulo or sdata.get("titulo_ornamental") or sdata.get("subtitulo_escena") or sdata.get("nombre", clave.upper())
                        cita = sdata.get("cita_impacto")
                        # Extracción dinámica obligatoria para capítulos largos
                        es_estatica = (not cita or any(t in str(cita) for t in ("Horizontes de", "Un aura imponente", "Las sombras y el misterio")))
                        if es_estatica or len(elementos) > 5:
                            oraciones_elem = [o.strip() for o in re.split(r'(?<=[.!?])\s+', elem.contenido_raw) if o.strip()]
                            cand_orac = next((o for o in oraciones_elem if clave_low in o.lower()), None)
                            if not cand_orac and oraciones_elem:
                                cand_orac = oraciones_elem[0]
                            if cand_orac:
                                cita = cand_orac
                            elif not cita:
                                cita = f"En las inmediaciones de {clave}"

                        if cita and len(cita) > 130:
                            corte = cita[:127].rsplit(" ", 1)[0]
                            cita = f"{corte}..."

                        candidatos.append((idx, svg_id, titulo, str(cita), clase_extra))
                        sitios_usados.add(sid)
                        sitio_encontrado = True
                        break
                if sitio_encontrado:
                    break

        if sitio_encontrado:
            continue

        # Clímax visceral de sangre
        clases_c = elem.metadata.get("clases_c", [])
        if "fx-sangre" in clases_c:
            candidatos.append(
                (idx, "ecos_caceria", "CONTRATO DE SANGRE", "La sangre dictó la sentencia en la penumbra", "v-sangre")
            )

    candidatos_filtrados: List[Tuple[int, str]] = []
    ultimo_idx = -10
    for idx, svg_id, titulo, cita, extra in candidatos:
        if idx - ultimo_idx >= 3 and len(candidatos_filtrados) < max_vinetas:
            html_v = generar_vineta_escena(banco_vinetas, svg_id, titulo, cita, extra)
            if html_v:
                candidatos_filtrados.append((idx, html_v))
                ultimo_idx = idx

    # Fallback contextual por arquetipos si se permite y no hubo candidatos
    permitir_fb = permitir_fallback_generico
    if isinstance(permitir_fb, str):
        permitir_fb = permitir_fb.strip().lower() in ("true", "1", "yes")
    elif not isinstance(permitir_fb, bool):
        permitir_fb = bool(permitir_fb)

    if not candidatos_filtrados and total > 2 and permitir_fb and max_vinetas > 0:
        texto_cap = " ".join(e.contenido_raw for e in elementos).lower()
        tiene_espadas = any(w in texto_cap for w in ["espada", "espadas", "filo", "acero", "tajo", "duelo", "mandoble", "esgrima"])
        arqs: List[Tuple[int, Tuple[str, str, str, str]]] = [
            (sum(len(re.findall(rf'\b{re.escape(w)}\b', texto_cap)) for w in ["libro", "libros", "páginas", "caracteres", "lectura", "tomo"]), ("tomo_prohibido", "SABIDURÍA ARCANA", "Las palabras susurraron verdades olvidadas", "")),
            (sum(len(re.findall(rf'\b{re.escape(w)}\b', texto_cap)) for w in ["taza", "té", "brindis", "beber", "mostrador", "librería", "sorbo"]), ("taza_destino", "LA TAZA DEL DESTINO", "Un cálido refugio contra la fría noche", "")),
            (sum(len(re.findall(rf'\b{re.escape(w)}\b', texto_cap)) for w in ["lluvia", "paraguas", "tormenta", "noche", "calle", "aguacero", "viento"]), ("presagio_tormenta", "PRESAGIO EN LA TORMENTA", "Bajo el velo incesante del aguacero", "")),
            (sum(len(re.findall(rf'\b{re.escape(w)}\b', texto_cap)) for w in ["sangre", "mutación", "bestia", "herida", "venas", "cadáver", "garras"]), ("ecos_caceria", "ECOS DE LA CACERÍA", "El despertar de la naturaleza salvaje", "v-sangre")),
        ]
        if tiene_espadas:
            arqs.append((sum(len(re.findall(rf'\b{re.escape(w)}\b', texto_cap)) for w in ["espada", "espadas", "filo", "acero", "tajo", "duelo"]), ("espadas_cruzadas", "DESTINO DE ACERO", "El choque de voluntades en la penumbra", "")))
        arqs.sort(key=lambda x: x[0], reverse=True)
        if arqs and arqs[0][0] > 0:
            s_id, tit, cit, ext = arqs[0][1]
            html_fb = generar_vineta_escena(banco_vinetas, s_id, tit, cit, ext)
            if html_fb:
                candidatos_filtrados.append((total // 2, html_fb))

    return candidatos_filtrados


def evaluar_onomatopeya(texto: str, lexico_efectos: Dict[str, Any]) -> Optional[str]:
    """
    Evalúa párrafos breves (< 25 caracteres) contra el diccionario fonético
    de onomatopeyas de global_db/lexico_efectos.json y genera la estructura CSS de 3 capas.
    """
    t_limpio = (texto or "").strip()
    m_em_puro = re.fullmatch(r'<em>([^<]+)</em>', t_limpio, flags=re.IGNORECASE)
    if m_em_puro:
        t_limpio = m_em_puro.group(1).strip()
    if not t_limpio or len(t_limpio) >= 25 or t_limpio.startswith("<"):
        return None

    tokens = re.findall(r'[a-zA-ZáéíóúÁÉÍÓÚñÑ]+', t_limpio.lower())
    if not tokens:
        return None

    onomatopeyas_db = lexico_efectos.get("onomatopeyas", {})
    for cat_id, cat_cfg in onomatopeyas_db.items():
        palabras_clave = cat_cfg.get("palabras", [])
        if any(t in palabras_clave for t in tokens):
            clases_ab = validar_lista_clases_css(" ".join(cat_cfg.get("clases_ab", [])), "")
            clases_c = validar_lista_clases_css(" ".join(cat_cfg.get("clases_c", [])), "")

            if cat_id in ("corte_desenvaine", "impacto_quiebre"):
                token_u = tokens[0].upper()
                return f'<div class="{clases_ab}"><span class="{clases_c}">¡{token_u}!</span></div>'
            elif cat_id == "agonia_sangre":
                token_u = tokens[0].lower()
                sonido = "—¡Gggrrk...!" if token_u == "gurk" else f"—¡{token_u.capitalize()}...!"
                return f'<div class="{clases_ab}"><span class="{clases_c}">{sonido}</span></div>'
            elif cat_id == "ambiente_goteo":
                cuenta = len(tokens)
                texto_onom = " ".join(["¡Goteo!"] * min(cuenta, 2))
                return f'<div class="{clases_ab}">\n    <p>{texto_onom}</p>\n</div>'
            elif cat_id == "sonido_ambiente":
                texto_onom = escapar_html(t_limpio if "," in t_limpio else " ".join(t.capitalize() for t in tokens))
                return f'<div class="fx-sonido-ambiente"><span class="ambiente-onda">((</span> {texto_onom} <span class="ambiente-onda">))</span></div>'

    return None

