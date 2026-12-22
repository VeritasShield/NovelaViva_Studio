"""
core/parser_dialogo_linea.py - Procesamiento de líneas de diálogo, turnos de habla y veto vocativo.
"""

import logging
import re
from typing import Any, List, Optional, Tuple

from core.auditoria_traza import OrigenAtribucion
from core.nlp_dialogo import TokenDialogo
from core.parser_dialogo_atribucion import (
    aplicar_fallback_atribucion,
    aplicar_veto_vocativo_y_eviccion,
    es_vocativo_directo_para,
)
from core.parser_modelos import PATRON_AUTOPRESENTACION

logger = logging.getLogger("NovelaViva.ParserDialogoLinea")


class ProcesadorLineaDialogo:
    """Orquesta la estructuración sintáctica, ping-pong y atribución de líneas de diálogo."""

    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx

    def extraer_hablante_introduccion_dos_puntos(
        self, linea: str
    ) -> Optional[Tuple[str, str]]:
        """Extrae (personaje_id, verbo_habla) de oraciones como 'El personaje sonrió y dijo:'."""
        return self.ctx.dialogo_nlp.detectar_introduccion_habla(linea, pov_actual_id=self.ctx.pov_actual_id)

    def construir_html_dialogo(
        self, tokens: List[TokenDialogo], pid: Optional[str]
    ) -> str:
        """Construye el HTML estructurado del diálogo envolviendo HABLA en .dialogo-habla .c-texto-{alias}."""
        alias = self.ctx._obtener_clase_css_personaje(pid) if (pid and pid != "__ROL_ANONIMO__") else None
        clase_habla = f"dialogo-habla c-texto-{alias}" if alias else "dialogo-habla"

        partes_html: List[str] = ["—"]
        for idx, token in enumerate(tokens):
            if token.tipo == 'HABLA':
                habla_txt = token.contenido.lstrip() if idx == 0 else token.contenido
                if idx + 1 < len(tokens) and tokens[idx + 1].tipo == 'ACOTACION':
                    habla_txt = re.sub(r'(?<!\.)\.(</span>)?\s*$', r'\1', habla_txt)
                partes_html.append(f'<span class="{clase_habla}">{habla_txt}</span>')
            elif token.tipo == 'ACOTACION':
                cierre = "—" if token.guion_cierre else ""
                contenido_acot = token.contenido.rstrip('.') if token.guion_cierre else token.contenido
                prefijo = "" if idx == 0 else "—"
                partes_html.append(f'<span class="acotacion">{prefijo}{contenido_acot}{cierre}</span>')

        return "".join(partes_html)

    def _adjuntar_badge_hablante(
        self,
        pid: str,
        tokens: List[TokenDialogo],
        linea_reconstruida: str,
        verbo: str = "dijo"
    ) -> str:
        """Helper DRY que asocia hablante_id, registra en NLP e inyecta o actualiza el badge en tokens."""
        if pid and pid != "__ROL_ANONIMO__":
            getattr(self.ctx, "personajes_incapacitados_escena", set()).discard(pid)
        self.ctx.registrar_hablante(pid, texto_habla=linea_reconstruida)
        badge = self.ctx.generar_badge_personaje(pid)
        acot_existentes = [t for t in tokens if t.tipo == 'ACOTACION']
        if acot_existentes:
            acot_txt = acot_existentes[-1].contenido
            patron_ap = re.compile(
                r'\b(el\s+anciano|el\s+viejo|la\s+joven|la\s+chica|el\s+joven|el\s+dueño|el\s+librero|el\s+cliente|the\s+old\s+man)\b',
                re.IGNORECASE
            )
            m_ap = patron_ap.search(acot_txt)
            if m_ap and not self.ctx._esta_dentro_de_badge(acot_txt, m_ap.start(), m_ap.end()):
                acot_existentes[-1].contenido = patron_ap.sub(badge, acot_txt, count=1)
            elif badge not in acot_txt:
                acot_existentes[-1].contenido = f"{acot_txt.rstrip('.')} {badge}."
        else:
            habla_limpia = tokens[-1].contenido.strip() if tokens else ""
            if re.match(r'^[¿¡\.\s…?!]+$', habla_limpia):
                for t in tokens:
                    if t.tipo == 'HABLA':
                        t.hablante_id = pid
                return linea_reconstruida
            if tokens and tokens[-1].tipo == 'HABLA':
                tokens[-1].contenido = re.sub(r'(?<!\.)\.(</span>)?\s*$', r'\1', tokens[-1].contenido)
            linea_reconstruida = re.sub(r'(?<!\.)\.\s*$', '', linea_reconstruida)
            linea_reconstruida = f"{linea_reconstruida} —{verbo} {badge}."
            tokens.append(TokenDialogo(tipo="ACOTACION", contenido=f"{verbo} {badge}."))
        for t in tokens:
            if t.tipo == 'HABLA':
                t.hablante_id = pid
        return linea_reconstruida

    def _resolver_alias_hint_seguro(self, hint_low: str) -> Optional[str]:
        """Resuelve un hint `⟦H:...⟧` por alias exacto o coincidencia de palabra completa única (>= 4 chars)."""
        alias_ord = getattr(self.ctx, "alias_ordenados", [])
        exactos = {pid for a_low, pid, _ in alias_ord if a_low == hint_low}
        if len(exactos) == 1:
            return next(iter(exactos))
        if len(hint_low) < 4:
            return None
        pids_palabra = {
            pid for a_low, pid, _ in alias_ord
            if len(a_low) >= 4 and (
                re.search(rf'\b{re.escape(a_low)}\b', hint_low)
                or re.search(rf'\b{re.escape(hint_low)}\b', a_low)
            )
        }
        return next(iter(pids_palabra)) if len(pids_palabra) == 1 else None

    def procesar_linea_dialogo(
        self, linea: str, linea_siguiente: Optional[str] = None
    ) -> Tuple[str, Optional[str]]:
        """Estructura líneas de diálogo con guion largo, acotaciones y badges."""
        aud_on = bool(getattr(self.ctx, "audit", None) and getattr(self.ctx.audit, "habilitado", False))
        hablante_override_id: Optional[str] = None
        gemini_tag_raw: Optional[str] = None
        gemini_tag_resuelto: Optional[str] = None
        gemini_tag_descartado_razon: Optional[str] = None
        origen_atr: Optional[OrigenAtribucion] = None
        es_tag_anonimo = es_hablante_incierto = False
        m_marcador = re.search(r'⟦H:([^⟧]+)⟧', linea)
        if m_marcador:
            gemini_tag_raw = m_marcador.group(0)
            nombre_hint = m_marcador.group(1).strip()
            hint_low = nombre_hint.lower()
            linea = re.sub(r'⟦H:[^⟧]+⟧\s*', '', linea)
            if hint_low in ("anonimo", "anónimo", "anonymous"):
                hablante_override_id = gemini_tag_resuelto = "__ROL_ANONIMO__"
                es_tag_anonimo = True
            elif hint_low in ("desconocido", "unknown", "incierto"):
                gemini_tag_resuelto = "desconocido"
                es_hablante_incierto = True
            else:
                pid_m = self.ctx.resolver_entidad_por_nombre_o_fuzzy(nombre_hint)
                hablante_override_id = pid_m or (hint_low if hint_low in self.ctx.db_personajes else self._resolver_alias_hint_seguro(hint_low))
                gemini_tag_resuelto = hablante_override_id
                if hablante_override_id is None:
                    gemini_tag_descartado_razon = "no_resuelto"

        tokens = self.ctx.tokenizar_linea_dialogo(linea)
        personaje_final: Optional[str] = None
        partes_reconstruidas: List[str] = ["—"]

        for idx, token in enumerate(tokens):
            token.contenido = re.sub(r'⟦[HP]:[^⟧]+⟧\s*', '', token.contenido)
            if token.tipo == 'HABLA':
                token.contenido = self.ctx._formatear_titulos_obras(token.contenido)
                token.contenido = self.ctx._formatear_rangos_poder(token.contenido)
                token.contenido = self.ctx._formatear_aura_tabu_y_reliquias(token.contenido)
                partes_reconstruidas.append(token.contenido)
            elif token.tipo == 'ACOTACION':
                acotacion_mod, pid = self.ctx.resolver_acotacion_dialogo(token.contenido, hablante_previo=self.ctx.dialogo_nlp.ultimo_hablante, hablante_override=hablante_override_id)
                token.contenido = acotacion_mod
                if pid:
                    personaje_final = pid
                cierre = "—" if token.guion_cierre else ""
                prefijo = "" if idx == 0 else "—"
                partes_reconstruidas.append(f"{prefijo}{acotacion_mod}{cierre}")

        linea_reconstruida = "".join(partes_reconstruidas)
        resuelto_por_acotacion = bool(personaje_final)

        autopresentacion_id: Optional[str] = None
        for t in tokens:
            if t.tipo == 'HABLA':
                m_auto = PATRON_AUTOPRESENTACION.search(t.contenido)
                if m_auto:
                    candidato_nombre = next((g for g in m_auto.groups() if g), "").strip()
                    pid_auto = self.ctx.resolver_entidad_por_nombre_o_fuzzy(candidato_nombre)
                    if pid_auto:
                        autopresentacion_id = pid_auto
                        break

        habla_inicial = next((t.contenido.strip() for t in tokens if t.tipo == 'HABLA'), "")
        if (
            personaje_final
            and self.ctx.dialogo_nlp.ultimo_hablante
            and personaje_final != self.ctx.dialogo_nlp.ultimo_hablante
            and personaje_final not in self.ctx.personajes_en_escena_actual
            and re.match(r'^(?:Adem[aá]s|Tambi[eé]n|Por\s+cierto|Asimismo|En\s+cuanto\s+a)\s*,', habla_inicial, re.IGNORECASE)
        ):
            b_erroneo = self.ctx.generar_badge_personaje(personaje_final)
            personaje_final = self.ctx.dialogo_nlp.ultimo_hablante
            b_correcto = self.ctx.generar_badge_personaje(personaje_final)
            if b_erroneo and b_correcto:
                linea_reconstruida = linea_reconstruida.replace(b_erroneo, b_correcto)
                for t in tokens:
                    if t.tipo == 'ACOTACION':
                        t.contenido = t.contenido.replace(b_erroneo, b_correcto)

        if hablante_override_id and hablante_override_id != "__ROL_ANONIMO__" and hablante_override_id != autopresentacion_id:
            for t in tokens:
                if t.tipo == 'HABLA' and es_vocativo_directo_para(t.contenido, hablante_override_id, self.ctx.db_personajes):
                    hablante_override_id = None
                    gemini_tag_descartado_razon = "vocativo_directo_en_habla"
                    break

        # Contrato de precedencia: 1. acotación_explicita > 2. ⟦H:anonimo⟧ > 3. ⟦H:id⟧ > 4. intro ':' > 5. autopresentación > 6. ⟦H:desconocido⟧ / heurísticas
        if es_tag_anonimo and not personaje_final:
            personaje_final = "__ROL_ANONIMO__"
            origen_atr = OrigenAtribucion.ROL_ANONIMO
        elif hablante_override_id and not personaje_final:
            personaje_final = hablante_override_id
            origen_atr = OrigenAtribucion.GEMINI_TAG
            if not any(t.tipo == 'ACOTACION' and self.ctx._regex_verbos_acotacion.search(t.contenido) for t in tokens):
                linea_reconstruida = self._adjuntar_badge_hablante(personaje_final, tokens, linea_reconstruida)

        candidato_intro = self.ctx.hablante_pendiente_intro or self.ctx.ultimo_hablante_introducido
        if es_hablante_incierto and not personaje_final:
            self.ctx.hablante_pendiente_intro = self.ctx.ultimo_hablante_introducido = None
        if not personaje_final and candidato_intro and not es_hablante_incierto:
            p_intro, verbo_intro = (candidato_intro[0], candidato_intro[1]) if isinstance(candidato_intro, (tuple, list)) else (candidato_intro, "dijo")
            personaje_final = p_intro
            origen_atr = OrigenAtribucion.INTRO_DOS_PUNTOS
            self.ctx.hablante_pendiente_intro = self.ctx.ultimo_hablante_introducido = None
            if personaje_final != "__ROL_ANONIMO__":
                verbos_norm = getattr(self.ctx.dialogo_nlp, "VERBOS_GESTO_REACCION", set()) | getattr(self.ctx.dialogo_nlp, "VERBOS_SINTETICOS_A_NORMALIZAR", set())
                verbo_acotacion = "dijo" if verbo_intro in verbos_norm else verbo_intro
                linea_reconstruida = self._adjuntar_badge_hablante(personaje_final, tokens, linea_reconstruida, verbo=verbo_acotacion)

        if (not personaje_final or (personaje_final == "__ROL_ANONIMO__" and not es_tag_anonimo)) and autopresentacion_id:
            personaje_final = autopresentacion_id
            origen_atr = OrigenAtribucion.AUTOPRESENTACION
            linea_reconstruida = self._adjuntar_badge_hablante(personaje_final, tokens, linea_reconstruida)

        self.ctx._ultimo_veto_vocativo = False
        if personaje_final:
            if origen_atr is None:
                if personaje_final == "__ROL_ANONIMO__":
                    origen_atr = OrigenAtribucion.ROL_ANONIMO
                elif hablante_override_id and personaje_final == hablante_override_id:
                    origen_atr = OrigenAtribucion.GEMINI_TAG
                else:
                    origen_atr = OrigenAtribucion.ACOTACION_EXPLICITA
            self.ctx.hablante_pendiente_intro = None
            self.ctx.ultimo_hablante_introducido = None
            self.ctx.registrar_hablante(personaje_final, texto_habla=linea_reconstruida)
            for t in tokens:
                if t.tipo == 'HABLA':
                    t.hablante_id = personaje_final
        else:
            linea_reconstruida, personaje_final = aplicar_fallback_atribucion(
                self.ctx,
                tokens,
                linea_reconstruida,
                linea_siguiente,
                self._adjuntar_badge_hablante,
                es_hablante_incierto=es_hablante_incierto,
            )
            origen_atr = getattr(self.ctx, "_ultimo_origen_fallback", None)

        linea_reconstruida, personaje_final = aplicar_veto_vocativo_y_eviccion(
            self.ctx,
            tokens,
            linea_reconstruida,
            personaje_final,
            autopresentacion_id,
            resuelto_por_acotacion,
            self._adjuntar_badge_hablante,
        )
        if getattr(self.ctx, "_ultimo_veto_vocativo", False):
            origen_atr = OrigenAtribucion.VETO_VOCATIVO
            if gemini_tag_resuelto and personaje_final != gemini_tag_resuelto and not gemini_tag_descartado_razon and not es_hablante_incierto:
                gemini_tag_descartado_razon = "veto_vocativo"
        elif (
            gemini_tag_resuelto
            and personaje_final != gemini_tag_resuelto
            and not gemini_tag_descartado_razon
            and not es_hablante_incierto
            and resuelto_por_acotacion
            and origen_atr == OrigenAtribucion.ACOTACION_EXPLICITA
        ):
            gemini_tag_descartado_razon = "sobrescrito_por_acotacion"
        if aud_on:
            self.ctx._ultimo_audit_dialogo = {
                "gemini_tag_raw": gemini_tag_raw,
                "gemini_tag_resuelto": gemini_tag_resuelto,
                "gemini_tag_descartado_razon": gemini_tag_descartado_razon,
                "origen_atribucion": origen_atr or (OrigenAtribucion.ROL_ANONIMO if personaje_final == "__ROL_ANONIMO__" else OrigenAtribucion.SIN_ATRIBUIR),
                "es_rol_anonimo": personaje_final == "__ROL_ANONIMO__",
            }

        self.ctx.ultimos_tokens = tokens
        return linea_reconstruida, personaje_final
