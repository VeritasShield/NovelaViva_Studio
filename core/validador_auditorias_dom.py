"""
core/validador_auditorias_dom.py - Escudo Universal de Doble Verificación DOM (<= 350 LOC).
Ejecuta 4 auditorías de autocorrección sobre elementos estructurados antes de compilar HTML.
"""

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from core.parser_modelos import PATRON_FX_DINAMICO, PATRON_ILUSTRACION_EDITORIAL, PATRON_VINETA_SVG
from core.parser_pre_sanitizador_patrones import convertir_asteriscos_markdown_seguro
from core.parser_preprocesador import formatear_fx_dinamico_match
from core.sanitizador_html_css import escapar_html, validar_identificador_css

logger = logging.getLogger("NovelaViva.AuditoriasDOM")

_VERBOS_NARRATIVOS_NO_HABLA_RE = re.compile(
    r'^(?:había|habían|fue|fueron|era|eran|estaba|estaban|sabía|conocía|tenía|podía|'
    r'quería|sentía|pensaba|creía|descubrió|determinó|empleaba|asintió|negó|tomó|'
    r'abrió|cerró|miró|observó|notó|vio|hizo|se\s+(?:esforzó|levantó|sentó|aclaró|quedó|puso))\b',
    re.IGNORECASE
)

_PATRON_SPLIT_ACOTACION = re.compile(
    r'<span class="acotacion">—([^<]+?)—\s*(?:<span class="c-tag[^"]*">[^<]+</span>)?\s*</span>\s*<span class="dialogo-habla[^"]*">\s*([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)([^<]*)</span>'
)

_PATRON_RESIDUAL_P = re.compile(
    r'⟦P:(?P<autor>[^⟧|]+)\|(?P<texto>[^⟧]+)⟧'
)


class AuditoriasDOM:
    """Implementa 4 auditorías de autocorrección profunda sobre ElementoTexto."""

    @classmethod
    def ejecutar_auditorias(
        cls,
        elementos: List[Any],
        db_personajes: Optional[Dict[str, Any]] = None,
        parser_ref: Optional[Any] = None,
        audit: Optional[Any] = None,
    ) -> List[Any]:
        """Ejecuta en secuencia las 4 auditorías DOM garantizando estabilidad e idempotencia."""
        db = db_personajes or {}
        elementos_curados: List[Any] = []
        hablante_pendiente_de_narrativa: Optional[str] = None
        aud_on = bool(audit and getattr(audit, "habilitado", False))
        personajes_escena = cls._recolectar_personajes_escena(elementos, db, parser_ref)
        hablantes_recientes: List[str] = []

        for idx, elem in enumerate(elementos):
            tipo = getattr(elem, "tipo", "")
            html = getattr(elem, "contenido_html", "") or ""

            # Auditoría 3: Limpieza universal de asteriscos y etiquetas residuales (en cualquier elemento)
            html_pre3 = html
            html, elem = cls._auditar_residuos_y_asteriscos(html, elem, db)
            if aud_on and html != html_pre3:
                audit.registrar_decision_validador("auditorias_dom", "auditoria_3_residuo", idx, "modificado", html_pre3[:70], html[:70], "Etiqueta o asterisco residual curado")

            # Auditoría 1: Reparar acotaciones escindidas por raya espuria
            if tipo == "dialogo":
                html_pre1 = html
                html, elem = cls._auditar_acotacion_escindida(html, elem, db, parser_ref=parser_ref)
                if aud_on and html != html_pre1:
                    audit.registrar_decision_validador("auditorias_dom", "auditoria_1_acotacion_escindida", idx, "modificado", html_pre1[:70], html[:70], f"Reparada acotación ({elem.personaje_id})")

            # Auditoría 2: Rescate de párrafos narrativos disfrazados de diálogo
            if tipo == "dialogo":
                es_narr, nuevo_elem, h_pend = cls._auditar_narrativa_disfrazada(html, elem, db)
                if es_narr:
                    if aud_on:
                        audit.registrar_decision_validador("auditorias_dom", "auditoria_2_narrativa_disfrazada", idx, "modificado", html[:70], nuevo_elem.contenido_html[:70], "Convertido de diálogo a narración")
                    elementos_curados.append(nuevo_elem)
                    if h_pend:
                        hablante_pendiente_de_narrativa = h_pend
                    continue

            # Si el elemento previo era narrativa introductoria con ':', atribuir al siguiente diálogo
            if tipo == "dialogo" and hablante_pendiente_de_narrativa:
                if not getattr(elem, "personaje_id", None) or elem.personaje_id == "__ROL_ANONIMO__":
                    elem.personaje_id = hablante_pendiente_de_narrativa
                    alias = validar_identificador_css((db.get(hablante_pendiente_de_narrativa) or {}).get("css_alias", hablante_pendiente_de_narrativa), "personaje")
                    html = re.sub(r'class="dialogo-habla(?:\s+c-texto-[a-z0-9_-]+)?"', f'class="dialogo-habla c-texto-{alias}"', html)
                    elem.contenido_html = html
                hablante_pendiente_de_narrativa = None

            # Auditoría 4: Veto Vocativo y Concordancia de Género (con alcance escénico)
            if tipo in ("separador", "h1", "h2"):
                hablantes_recientes.clear()
            if tipo == "dialogo":
                pid_pre4 = getattr(elem, "personaje_id", None)
                cls._auditar_vocativos(elem, db, hablantes_recientes=hablantes_recientes)
                if aud_on and getattr(elem, "personaje_id", None) != pid_pre4:
                    audit.registrar_decision_validador("auditorias_dom", "auditoria_4a_vocativo", idx, "rechazado" if elem.personaje_id is None else "modificado", str(pid_pre4), str(elem.personaje_id), "Veto de vocativo directo DOM")
                pid_post4 = getattr(elem, "personaje_id", None)
                if pid_post4 and pid_post4 != "__ROL_ANONIMO__" and pid_post4 not in hablantes_recientes:
                    hablantes_recientes.append(pid_post4)
            elif tipo == "parrafo" and "<em>" in html:
                pens_pre4 = (getattr(elem, "metadata", None) or {}).get("pensador_id")
                cls._auditar_genero_pensamientos(elem, db, personajes_escena=personajes_escena)
                pens_post4 = (getattr(elem, "metadata", None) or {}).get("pensador_id")
                if aud_on and pens_post4 != pens_pre4:
                    audit.registrar_decision_validador("auditorias_dom", "auditoria_4b_genero_pensamiento", idx, "modificado", str(pens_pre4), str(pens_post4), "Concordancia de género")

            elementos_curados.append(elem)

        return elementos_curados

    @classmethod
    def _auditar_acotacion_escindida(
        cls, html: str, elem: Any, db: Dict[str, Any], parser_ref: Optional[Any] = None
    ) -> Tuple[str, Any]:
        """Auditoría 1: Repara acotaciones donde el nombre quedó fuera por raya espuria."""
        m = _PATRON_SPLIT_ACOTACION.search(html)
        if not m:
            return html, elem

        verbo_acot = m.group(1).strip()
        nombre_expulsado = m.group(2).strip()
        resto_habla = m.group(3).strip()

        # Resolver el ID del personaje expulsado
        pid = None
        if parser_ref is not None:
            pid = parser_ref.resolver_entidad_por_nombre_o_fuzzy(nombre_expulsado)
        if not pid:
            for p_id, pdata in db.items():
                if pdata.get("nombre_mostrar", "").lower() == nombre_expulsado.lower() or nombre_expulsado.lower() in [a.lower() for a in pdata.get("alias", [])]:
                    pid = p_id
                    break

        if pid:
            elem.personaje_id = pid
            pdata = db.get(pid, {})
            alias = validar_identificador_css(pdata.get("css_alias", pid), "personaje")
            emoji = escapar_html(pdata.get("emoji", "👤"))
            nom_mostrar = escapar_html(pdata.get("nombre_mostrar", nombre_expulsado))
            badge_html = f'<span class="c-tag c-{alias}">[ {emoji} {nom_mostrar} ]</span>'
            acot_reparada = f'<span class="acotacion">—{verbo_acot} {badge_html}.</span>'

            if resto_habla:
                nueva_habla = f'<span class="dialogo-habla c-texto-{alias}">{resto_habla}</span>'
                html = html[:m.start()] + acot_reparada + nueva_habla + html[m.end():]
            else:
                html = html[:m.start()] + acot_reparada + html[m.end():]

            # Actualizar burbujas de habla precedentes al nuevo hablante
            html = re.sub(r'class="dialogo-habla(?:\s+c-texto-[a-z0-9_-]+)?"', f'class="dialogo-habla c-texto-{alias}"', html)

            # Eliminar cola "—dijo [...]." duplicada si se había añadido al final
            html = re.sub(
                r'(</span>)\s*<span class="acotacion">—dijo\s+<span class="c-tag[^"]*">[^<]+</span>\.?</span>\s*$',
                r'\1',
                html
            )
            elem.contenido_html = html

        return html, elem

    @classmethod
    def _auditar_narrativa_disfrazada(cls, html: str, elem: Any, db: Dict[str, Any]) -> Tuple[bool, Any, Optional[str]]:
        """Auditoría 2: Detecta párrafos narrativos marcados erróneamente como diálogo."""
        texto_plano = re.sub(r'<[^>]+>', '', html).strip('—').strip()
        m_inicio = re.match(r'^([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)\s+(.+)$', texto_plano)
        if not m_inicio:
            return False, elem, None

        posible_nombre = m_inicio.group(1).strip()
        resto = m_inicio.group(2).strip()

        if _VERBOS_NARRATIVOS_NO_HABLA_RE.match(resto):
            # No hay acotación secundaria de diálogo ni signos de habla
            tiene_acot_habla = bool(re.search(r'\b(?:dijo|preguntó|respondió|exclamó|gritó|murmuró|susurró)\b', resto, re.IGNORECASE))
            if not tiene_acot_habla and not re.search(r'\b(?:yo|tú|me|te|mi|mis|conmigo|contigo)\b', resto, re.IGNORECASE):
                pid = None
                for p_id, pdata in db.items():
                    if pdata.get("nombre_mostrar", "").lower() == posible_nombre.lower() or posible_nombre.lower() in [a.lower() for a in pdata.get("alias", [])]:
                        pid = p_id
                        break

                elem.tipo = "parrafo"
                elem.personaje_id = None
                elem.metadata["es_narracion"] = True
                elem.metadata.pop("es_dialogo", None)
                elem.contenido_html = f"<p>{texto_plano}</p>"
                h_pendiente = pid if texto_plano.endswith(":") else None
                return True, elem, h_pendiente

        return False, elem, None

    @classmethod
    def _auditar_residuos_y_asteriscos(cls, html: str, elem: Any, db: Dict[str, Any]) -> Tuple[str, Any]:
        """Auditoría 3: Transforma asteriscos residuales y etiquetas ⟦...⟧ en HTML válido."""
        # Limpieza de ⟦P:id|texto⟧ residual
        if "⟦P:" in html:
            def _sub_p(m: re.Match) -> str:
                autor = m.group("autor").strip()
                txt = escapar_html(m.group("texto").strip())
                pdata = db.get(autor.lower(), {})
                alias = validar_identificador_css(pdata.get("css_alias", autor.lower()), "personaje")
                nom = escapar_html(pdata.get("nombre_mostrar", autor.title()))
                return f'<span class="thought-badge c-{alias}">[ 💭 {nom} ]</span> <em>{txt}</em>'
            html = _PATRON_RESIDUAL_P.sub(_sub_p, html)

        # Limpieza de ⟦FX:...⟧ y ⟦VINETA_SVG:...⟧ residuales
        if "⟦FX:" in html:
            html = PATRON_FX_DINAMICO.sub(formatear_fx_dinamico_match, html)
            html = re.sub(r'⟦FX:[^⟧]*⟧', '', html)
        if "⟦VINETA_SVG:" in html:
            html = PATRON_VINETA_SVG.sub('', html)
            html = re.sub(r'⟦VINETA_SVG:[^⟧]*⟧', '', html)
        if "⟦ILUSTRACION" in html.upper():
            html = PATRON_ILUSTRACION_EDITORIAL.sub('', html)
            html = re.sub(r'⟦ILUSTRACION[^⟧]*⟧', '', html, flags=re.IGNORECASE)
        if "⟦NV_ILUS_SLOT:" in html:
            html = re.sub(r'⟦NV_ILUS_SLOT:[^⟧]*⟧', '', html)

        # Limpieza de ⟦H:...⟧ residual
        if "⟦H:" in html:
            html = re.sub(r'⟦H:[^⟧]+⟧\s*', '', html)

        if "*" in html:
            html = convertir_asteriscos_markdown_seguro(html)

        elem.contenido_html = html
        return html, elem

    @staticmethod
    def _recolectar_personajes_escena(
        elementos: List[Any], db: Dict[str, Any], parser_ref: Optional[Any] = None
    ) -> List[str]:
        presentes: List[str] = []
        for pid in (getattr(parser_ref, "personajes_en_escena_actual", None) or ()):
            if pid in db and pid not in presentes:
                presentes.append(pid)
        for el in elementos:
            for cand in (getattr(el, "personaje_id", None), (getattr(el, "metadata", None) or {}).get("pensador_id")):
                if cand and cand in db and cand not in presentes:
                    presentes.append(cand)
        if not presentes and db:
            txt_cap = "\n".join(str(getattr(el, "contenido_raw", "") or "") for el in elementos).lower()
            for pid, pdata in db.items():
                nombres = [pdata.get("nombre_mostrar", "")] + list(pdata.get("alias", []))
                if any(n and len(str(n).strip()) >= 3 and re.search(rf'\b{re.escape(str(n).strip().lower())}\b', txt_cap) for n in nombres):
                    presentes.append(pid)
        return presentes

    @classmethod
    def _auditar_vocativos(
        cls, elem: Any, db: Dict[str, Any], hablantes_recientes: Optional[List[str]] = None
    ) -> None:
        """Auditoría 4a: Veto de vocativo directo priorizando interlocutores activos en escena."""
        pid = getattr(elem, "personaje_id", None)
        if not pid or pid == "__ROL_ANONIMO__" or not isinstance(db, dict):
            return

        pdata = db.get(pid) or {}
        nombre = str(pdata.get("nombre_mostrar") or "").strip()
        tokens_nombre = [t for t in nombre.split() if len(t) >= 3]
        if not tokens_nombre:
            return

        titulos = r'(?:se[ñn]or(?:ita)?|maestr[oa]|profesor(?:a)?|lord|lady|jef[ea]|elder|master)'
        patrones = [rf'\b{titulos}\s+{re.escape(tok)}\b' for tok in tokens_nombre]
        html = getattr(elem, "contenido_html", "")
        html_habla = " ".join(re.findall(r'<span class="dialogo-habla[^"]*">(.*?)</span>', html))
        if not html_habla:
            return

        if any(re.search(pat, html_habla, re.IGNORECASE) for pat in patrones):
            contraparte = next((p for p in reversed(hablantes_recientes or []) if p != pid and p != "__ROL_ANONIMO__"), None)
            if not contraparte:
                otros = [oid for oid in db if oid != pid]
                if len(otros) == 1:
                    contraparte = otros[0]
            if contraparte:
                elem.personaje_id = contraparte
                alias_otro = validar_identificador_css((db.get(contraparte) or {}).get("css_alias", contraparte), "personaje")
                elem.contenido_html = re.sub(
                    r'class="dialogo-habla(?:\s+c-texto-[a-z0-9_-]+)?"',
                    f'class="dialogo-habla c-texto-{alias_otro}"',
                    html,
                )
            else:
                elem.personaje_id = None
                elem.contenido_html = re.sub(
                    r'class="dialogo-habla(?:\s+c-texto-[a-z0-9_-]+)?"',
                    'class="dialogo-habla"',
                    html,
                )

    @classmethod
    def _auditar_genero_pensamientos(
        cls, elem: Any, db: Dict[str, Any], personajes_escena: Optional[List[str]] = None
    ) -> None:
        """Auditoría 4b: Concordancia morfológica de género limitada a personajes presentes en escena."""
        pid = elem.metadata.get("pensador_id")
        if not pid or pid not in db or personajes_escena is None:
            return

        gen = db[pid].get("genero")
        html = elem.contenido_html
        if gen == "M" and re.search(r'\b(?:soy\s+la\s+m[aá]s|estoy\s+segura|me\s+volv[ií]\s+la\s+m[aá]s|sola|agradecida|ansiosa|aterrorizada)\b', html, re.IGNORECASE):
            for otro_id in personajes_escena:
                pdata = db.get(otro_id) or {}
                if otro_id != pid and pdata.get("genero") == "F":
                    elem.metadata["pensador_id"] = otro_id
                    alias = validar_identificador_css(pdata.get("css_alias", otro_id), "personaje")
                    nom = escapar_html(pdata.get("nombre_mostrar", otro_id.title()))
                    elem.contenido_html = re.sub(
                        r'<span class="thought-badge[^"]*">\[\s*💭\s*[^\]]+\]</span>',
                        f'<span class="thought-badge c-{alias}">[ 💭 {nom} ]</span>',
                        html
                    )
                    break

