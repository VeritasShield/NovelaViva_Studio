"""core/parser_narrativa_pensamientos.py - Párrafos narrativos, monólogo interior y desacoplamiento Regla 5B."""

import logging
import re
from typing import Any, List, Optional

from core.auditoria_hooks import marcar_audit_elem, marcar_pov_elem
from core.auditoria_traza import OrigenAtribucion
from core.parser_bloques_estructurales import EstadoLoopCapitulo
from core.parser_modelos import (
    ElementoTexto, PATRON_ACCION_ANTES_EM, PATRON_CIERRE_PENSO_DUAL, PATRON_ESCRITURA_EFIMERA_NARRATIVA,
    PATRON_MODIFICADOR_INTERNO_TEXTO, PATRON_PENSAMIENTO_PUNTUADO, PATRON_SALIDA_SALA,
    PATRON_VERBOS_ACCION_NARRATIVA, PATRON_VOCAL_RESCUE, detectar_clase_elemental_escritura
)
from core.parser_pensamiento_cierre import procesar_cierre_penso_dual
from core.parser_sincronizador_pov import SincronizadorCognitivoPOV

logger = logging.getLogger("NovelaViva.ParserNarrativaPensamientos")

class ProcesadorNarrativaPensamientos:
    """Gestiona párrafos descriptivos, monólogos interiores y el desacoplamiento de la Regla 5B."""

    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx
        self.sincronizador_pov = SincronizadorCognitivoPOV(ctx)

    def procesar_parrafo_narrativo(
        self,
        linea: str,
        idx: int,
        lineas: List[str],
        elementos: List[ElementoTexto],
        estado: EstadoLoopCapitulo
    ) -> int:
        """Procesa un párrafo narrativo evaluando monólogos interiores, leyes cognitivas y Regla 5B."""
        aud = getattr(self.ctx, "audit", None)
        aud_on = bool(aud and getattr(aud, "habilitado", False))
        pov_antes = self.ctx.pov_actual_id
        p_tag_raw: Optional[str] = None
        p_tag_resuelto: Optional[str] = None

        # Priority 0: Transformación directa de etiquetado semántico ⟦P:id|texto⟧
        def _reemplazar_p_directo(m_p: re.Match) -> str:
            nonlocal p_tag_raw, p_tag_resuelto
            p_tag_raw = m_p.group(0)[:60]
            autor_raw, texto_p = m_p.group("autor").strip(), m_p.group("texto").strip()
            if texto_p.startswith("<em>") and texto_p.endswith("</em>"):
                texto_p = texto_p[4:-5].strip()
            texto_p = re.sub(r'<em>([^<]+)</em>', r'«\1»', texto_p)
            texto_p = re.sub(r'["“]([^"”]+)["”]', r'«\1»', texto_p)
            pid = self.ctx.resolver_entidad_por_nombre_o_fuzzy(autor_raw) or (autor_raw.lower() if autor_raw.lower() in self.ctx.db_personajes else None)
            p_tag_resuelto = pid
            incap = getattr(self.ctx, "personajes_incapacitados_escena", set())
            if pid and pid in incap:
                interlocs = getattr(self.ctx.dialogo_nlp, "interlocutores_activos", [])
                pid = next((p for p in reversed(interlocs) if p not in incap), None) or next((p for p in getattr(self.ctx, "personajes_en_escena_actual", set()) if p not in incap), None) or pid
            badge_html = "" if (pid and pid == self.ctx.ultimo_pensador_id) else (self.ctx.generar_badge_pensamiento(pid) if pid else "")
            if pid:
                self.ctx.pov_actual_id = self.ctx.ultimo_pensador_id = pid
            prefijo = f"{badge_html} " if badge_html else ""
            return f"{prefijo}<em>{texto_p}</em>"

        linea = re.sub(r'⟦P:(?P<autor>[^⟧|]+)\|(?P<texto>[^⟧]+)⟧', _reemplazar_p_directo, linea)

        m_pensador = re.search(r'⟦P:([^⟧|]+)⟧', linea)
        if m_pensador:
            p_tag_raw = m_pensador.group(0)
            nombre_p_hint = m_pensador.group(1).strip()
            p_tag_resuelto = self.ctx.resolver_entidad_por_nombre_o_fuzzy(nombre_p_hint) or (nombre_p_hint.lower() if nombre_p_hint.lower() in self.ctx.db_personajes else None)
            self.ctx.pov_actual_id = p_tag_resuelto or self.ctx.pov_actual_id
        linea = re.sub(r'⟦[HP]:[^⟧]+⟧\s*', '', linea)

        if re.match(r'^(?:Poco\s+despu[eé]s\s+de\s+que\s+la\s+(?:silueta|figura)\s+de\b|Mientras\s+tanto,\s+en\s+otro\s+lugar\b)', linea, re.IGNORECASE):
            if not elementos or elementos[-1].tipo != "separador":
                self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
                elementos.append(ElementoTexto(tipo="separador", contenido_raw="***", contenido_html='<div class="separador-escena">✦ ✦ ✦</div>'))

        contexto_8p = " ".join(e.contenido_raw for e in elementos[-8:]) if elementos else ""
        css_el, icono_el = detectar_clase_elemental_escritura(linea + " " + contexto_8p)

        es_intro_efim = bool(elementos and elementos[-1].tipo == "parrafo" and re.search(r'\b(?:manchas?|gotas?|humedad|sangre|tinta|cenizas?|runas?|stains?|drops?|moisture)\b[^:\n]*:\s*$', elementos[-1].contenido_raw, re.IGNORECASE))
        m_efimera_sola = re.match(r'^«([^»\n]+)»\.?$', linea.strip()) if es_intro_efim else re.match(r'^«(S[íi]\.?|Yes\.?|No\.?|\.\.\.|…)»\.?$', linea.strip(), re.IGNORECASE)
        if m_efimera_sola:
            cls_extra = f" {css_el}" if (css_el and css_el != "fx-escritura-agua") else ""
            html_efim = f'<div class="fx-escritura-efimera{cls_extra}"><span class="efimera-gota">{icono_el}</span> «{m_efimera_sola.group(1).strip()}»</div>'
            elementos.append(ElementoTexto(tipo="html_bloque", contenido_raw=linea, contenido_html=html_efim, metadata={"es_escritura_efimera": True}))
            self.ctx.hablante_pendiente_intro = self.ctx.ultimo_hablante_introducido = None
            estado.total_parrafos_emitidos += 1
            return idx + 1

        m_efimera_narr = PATRON_ESCRITURA_EFIMERA_NARRATIVA.match(linea)
        if m_efimera_narr:
            intro_efim, cita_efim, cola_efim = m_efimera_narr.group(1).strip(), m_efimera_narr.group(2).strip(), m_efimera_narr.group(3).strip()
            css_n, icono_n = detectar_clase_elemental_escritura(intro_efim + " " + contexto_8p)
            if intro_efim:
                intro_efim = re.sub(r'\b(formar(?:on)?|formaban)\s+(?:un|una)\s*$', r'\1:', intro_efim, flags=re.IGNORECASE)
                if not intro_efim.endswith((':', '.', '!', '?')): intro_efim += ':'
                elem_intro_ef = ElementoTexto(tipo="parrafo", contenido_raw=intro_efim, contenido_html=f'<p>{intro_efim}</p>', metadata={"es_narracion": True})
                elementos.append(elem_intro_ef)
                self.ctx.ultimo_elemento_narrativo = elem_intro_ef
                estado.total_parrafos_emitidos += 1

            cls_extra_n = f" {css_n}" if (css_n and css_n != "fx-escritura-agua") else ""
            html_efim_bloque = f'<div class="fx-escritura-efimera{cls_extra_n}"><span class="efimera-gota">{icono_n}</span> «{cita_efim}»</div>'
            elementos.append(ElementoTexto(tipo="html_bloque", contenido_raw=f"«{cita_efim}»", contenido_html=html_efim_bloque, metadata={"es_escritura_efimera": True}))
            estado.total_parrafos_emitidos += 1
            self.ctx.hablante_pendiente_intro = self.ctx.ultimo_hablante_introducido = None

            if cola_efim:
                elem_cola_ef = ElementoTexto(tipo="parrafo", contenido_raw=cola_efim, contenido_html=f'<p>{cola_efim}</p>', metadata={"es_narracion": True})
                elementos.append(elem_cola_ef)
                self.ctx.ultimo_elemento_narrativo = elem_cola_ef
                estado.total_parrafos_emitidos += 1
                estado.ultimo_parrafo_narrativo = cola_efim
            else:
                estado.ultimo_parrafo_narrativo = linea
            return idx + 1

        self.ctx.consecutivos_narracion += 1
        if self.ctx.consecutivos_narracion > 3:
            self.ctx.dialogo_nlp.reiniciar_cola_ping_pong()

        linea = self.sincronizador_pov.sanar_alucinacion_percepcion(linea)
        if linea.count("<em>") > linea.count("</em>"):
            linea = f"{linea}</em>"
        if "<em>" in linea:
            linea = self.ctx.pensamientos_cajas_nlp._desacoplar_narrador_de_em(linea)

        pensador_parrafo = self.sincronizador_pov.resolver_pensador_y_actualizar_pov(linea, idx, lineas, estado.total_parrafos_emitidos)
        intro_detectada = self.ctx.dialogo_nlp.detectar_introduccion_habla(linea, pov_actual_id=self.ctx.pov_actual_id)
        self.ctx.hablante_pendiente_intro = self.ctx.ultimo_hablante_introducido = intro_detectada

        if PATRON_SALIDA_SALA.search(linea):
            self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
            sujs_sal = [p for _, _, _, p, es_o in self.ctx.dialogo_nlp.buscar_menciones_personajes(linea) if not es_o]
            if sujs_sal:
                self.ctx.personajes_en_escena_actual = {sujs_sal[0]}
                self.ctx.pov_actual_id = sujs_sal[0]

        sitios_cfg = self.ctx.db_sitios_y_sistemas.get("sitios", {})
        subt_insertar: Optional[str] = None
        pat_entr = re.compile(r'\b(?:entr[oó]\s+en|lleg[oó]\s+a|se\s+adentr[oó]\s+en|camin[oó]\s+(?:[a-záéíóúñ]+\s+)?(?:hacia|penosamente)|empuj[oó]\s+la\s+puerta|avanz[oó]\s+(?:hacia|pesadamente|con\s+dificultad)|se\s+dirigi[oó]\s+a|se\s+refugi[oó]\s+en|busc[oó]\s+refugio\s+en|trudged|entered|stepped\s+into)\b', re.IGNORECASE)
        for sid, sdata in sitios_cfg.items():
            subt = sdata.get("subtitulo_escena")
            if subt and sid not in estado.sitios_subtitulados:
                nombres = [k.lower() for k in sdata.get("nombres_clave", [])]
                for orac in (s.strip().lower() for s in re.split(r'(?<=[.!?])\s+', linea) if s.strip()):
                    if any(re.search(rf'\b{re.escape(k)}\b', orac) for k in nombres) and (pat_entr.search(orac) or any(re.search(r'\b(?:pelea|batalla|salir|salido|fuera|huida|cacer[íi]a)\b', k) for k in nombres)):
                        estado.sitios_subtitulados.add(sid)
                        subt_insertar = subt
                        break
                if subt_insertar:
                    break

        if self.ctx.pensamientos_cajas_nlp.es_onomatopeya_o_sonido_puro(linea):
            linea_ono = re.sub(r'</?em>', '', linea).strip()
            elem_ono = ElementoTexto(tipo="parrafo", contenido_raw=linea_ono, contenido_html=f'<p>{linea_ono}</p>', metadata={"es_narracion": True})
            marcar_pov_elem(elem_ono, self.ctx, pov_antes, origen_atribucion=OrigenAtribucion.SIN_ATRIBUIR)
            elementos.append(elem_ono)
            estado.total_parrafos_emitidos += 1
            estado.ultimo_parrafo_narrativo = linea_ono
            return idx + 1

        linea = self.ctx._formatear_titulos_obras(linea)
        parrafo_em = self.ctx.procesar_pensamientos(linea, pov_actual_id=pensador_parrafo)
        parrafo_em = self.ctx._formatear_aura_tabu_y_reliquias(self.ctx._formatear_rangos_poder(self.ctx._formatear_titulos_obras(parrafo_em)))

        # Vocal Rescue
        m_vocal = PATRON_VOCAL_RESCUE.match(parrafo_em.strip())
        if m_vocal:
            acot_vocal = m_vocal.group("acotacion").strip()
            if not PATRON_MODIFICADOR_INTERNO_TEXTO.search(acot_vocal):
                linea_dial = f"—{m_vocal.group('texto').strip()} —{acot_vocal}"
                self.ctx._ultimo_audit_dialogo = {}
                _, pid_vocal = self.ctx.procesar_linea_dialogo(linea_dial, linea_siguiente=None)
                tokens_vocal = list(getattr(self.ctx, "ultimos_tokens", None) or self.ctx.tokenizar_linea_dialogo(linea_dial))
                html_dial = self.ctx.construir_html_dialogo(tokens_vocal, pid_vocal)
                alias_vocal = self.ctx._obtener_clase_css_personaje(pid_vocal) if (pid_vocal and pid_vocal != "__ROL_ANONIMO__") else ""
                elem_vocal = ElementoTexto(tipo="dialogo", contenido_raw=linea_dial, contenido_html=f'<p class="linea-dialogo">{html_dial}</p>', personaje_id=pid_vocal if pid_vocal != "__ROL_ANONIMO__" else None, metadata={"es_dialogo": True, "tokens": tokens_vocal, "css_alias": alias_vocal}, tokens=tokens_vocal)
                marcar_pov_elem(elem_vocal, self.ctx, pov_antes, **getattr(self.ctx, "_ultimo_audit_dialogo", {}))
                elementos.append(elem_vocal)
                estado.total_parrafos_emitidos += 1
                self.ctx.consecutivos_narracion = 0
                self.ctx.ultimo_pensador_id = None
                estado.ultimo_parrafo_narrativo = linea_dial
                return idx + 1

        # Conversión de cláusula de pensamiento trailing dual delegada al módulo compañero
        m_penso_final = PATRON_CIERRE_PENSO_DUAL.search(parrafo_em)
        if m_penso_final:
            return procesar_cierre_penso_dual(self.ctx, m_penso_final, linea, idx, estado, elementos, pov_antes=pov_antes)

        if not m_penso_final and "<em>" not in parrafo_em:
            m_punt = PATRON_PENSAMIENTO_PUNTUADO.match(parrafo_em.strip())
            if m_punt:
                pid_punt = self.ctx.resolver_entidad_por_nombre_o_fuzzy(m_punt.group(2).strip())
                if pid_punt:
                    badge_punt = self.ctx.generar_badge_pensamiento(pid_punt)
                    parrafo_em = f"{badge_punt} <em>{m_punt.group(1).strip()}</em>"
                    self.ctx.ultimo_pensador_id = pid_punt

        # Rule 5B (Pre-em): Desacoplar oración narrativa en 3ra persona ANTES de estampar badge de pensamiento
        m_antes = PATRON_ACCION_ANTES_EM.match(parrafo_em)
        if m_antes:
            p_ini = m_antes.group(1).strip()
            parrafo_em = m_antes.group(2).strip()
            menciones_ini = self.ctx.dialogo_nlp.buscar_menciones_personajes(p_ini)
            sujs_ini = [p for _, _, _, p, es_o in menciones_ini if not es_o] or [p for _, _, _, p, _ in menciones_ini]
            if sujs_ini:
                self.ctx.pov_actual_id = pensador_parrafo = sujs_ini[0]
            intro_ini = self.ctx.dialogo_nlp.detectar_introduccion_habla(p_ini, pov_actual_id=self.ctx.pov_actual_id)
            if intro_ini:
                self.ctx.hablante_pendiente_intro = self.ctx.ultimo_hablante_introducido = intro_ini
            elem_ini = ElementoTexto(tipo="parrafo", contenido_raw=p_ini, contenido_html=f'<p>{p_ini}</p>', metadata={"es_narracion": True})
            marcar_pov_elem(elem_ini, self.ctx, pov_antes, origen_atribucion=OrigenAtribucion.SIN_ATRIBUIR)
            elementos.append(elem_ini)
            self.ctx.ultimo_elemento_narrativo = elem_ini
            estado.total_parrafos_emitidos += 1

        # Anti-Saturación de Insignias de Pensamiento
        if "<em>" in parrafo_em and pensador_parrafo:
            incap = getattr(self.ctx, "personajes_incapacitados_escena", set())
            if pensador_parrafo in incap:
                interlocs = getattr(self.ctx.dialogo_nlp, "interlocutores_activos", [])
                pensador_parrafo = next((p for p in reversed(interlocs) if p not in incap), None) or next((p for p in getattr(self.ctx, "personajes_en_escena_actual", set()) if p not in incap), None) or pensador_parrafo
            es_distinto = (pensador_parrafo != self.ctx.ultimo_pensador_id)
            linea_sin_em = re.sub(r'<em>.*?</em>', '', parrafo_em).strip()
            tiene_atrib = bool(re.search(r'\b(pens[oó]|pensaba|reflexion[oó]|medit[oó]|se dijo|murmur[oó] para s[íi])\b', linea_sin_em, re.IGNORECASE))
            spans_em = re.findall(r'<em>(.*?)</em>', parrafo_em)
            es_enfasis = bool(spans_em and all(len(re.findall(r'[a-zA-ZáéíóúñÁÉÍÓÚÑ]+', s)) <= 2 and not s.strip().startswith(('«', '"', '“', '¡', '¿')) and (not s.strip() or s.strip()[0].islower()) for s in spans_em) and not parrafo_em.strip().startswith("<em>"))

            if not es_enfasis and not tiene_atrib and es_distinto and "thought-badge" not in parrafo_em:
                badge_p = self.ctx.generar_badge_pensamiento(pensador_parrafo)
                parrafo_em = re.sub(r'<em>', f'{badge_p} <em>', parrafo_em, count=1)
                self.ctx.ultimo_pensador_id = pensador_parrafo
            elif tiene_atrib or "thought-badge" in parrafo_em:
                self.ctx.ultimo_pensador_id = pensador_parrafo
        elif "<em>" not in parrafo_em:
            self.ctx.ultimo_pensador_id = None

        parrafo_em = re.sub(
            r'⟦E:(Revelacion|Sangre|Locura)⟧([\s\S]*?)⟦/E⟧',
            lambda m: self.ctx._renderizar_bloque_emocional_epico(m.group(2).strip(), m.group(1).lower(), es_inline=True),
            parrafo_em,
            flags=re.IGNORECASE
        )

        patron_accion_tras = re.compile(rf'(</em>)\s+([¡¿]?[A-ZÁÉÍÓÚ][^<>\n]*)$') if m_antes else re.compile(rf'(</em>)\s+([¡¿]?[A-ZÁÉÍÓÚ][^<>\n]*?(?:\b(?i:{PATRON_VERBOS_ACCION_NARRATIVA})\b[^<>\n]*|:\s*$))$')
        m_split = patron_accion_tras.search(parrafo_em)
        if m_split:
            txt_tras = parrafo_em[m_split.start(2):].strip()
            if not re.match(r'^(?:mientras|aunque|cuando|donde|antes\s+de|despu[eé]s\s+de|al\s+\w+(?:ar|er|ir))\b', txt_tras, re.IGNORECASE) and len(txt_tras.split()) >= 2:
                p_pens = parrafo_em[:m_split.start(2)].strip()
                elem_pens = ElementoTexto(tipo="parrafo", contenido_raw=linea, contenido_html=f'<p>{p_pens}</p>', metadata={"es_narracion": True, "pensador_id": pensador_parrafo})
                marcar_pov_elem(elem_pens, self.ctx, pov_antes, gemini_tag_raw=p_tag_raw, gemini_tag_resuelto=p_tag_resuelto, pensador_id_final=pensador_parrafo, origen_atribucion=OrigenAtribucion.GEMINI_TAG if p_tag_resuelto else (OrigenAtribucion.SOLILOQUIO_POV if pensador_parrafo else OrigenAtribucion.SIN_ATRIBUIR))
                elementos.append(elem_pens)
                self.ctx.ultimo_elemento_narrativo = elem_pens
                estado.total_parrafos_emitidos += 1

                sujs_tras = [p for _, _, _, p, es_o in self.ctx.dialogo_nlp.buscar_menciones_personajes(txt_tras) if not es_o]
                if sujs_tras and pensador_parrafo and sujs_tras[0] != pensador_parrafo:
                    elementos.append(ElementoTexto(tipo="separador", contenido_raw="***", contenido_html='<div class="separador-escena">✦ ✦ ✦</div>'))
                    self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
                if len(set(sujs_tras)) == 1:
                    self.ctx.pov_actual_id = sujs_tras[0]
                intro_acc = self.ctx.dialogo_nlp.detectar_introduccion_habla(txt_tras, pov_actual_id=self.ctx.pov_actual_id)
                if intro_acc:
                    self.ctx.hablante_pendiente_intro = self.ctx.ultimo_hablante_introducido = intro_acc
                elif txt_tras.endswith(":"):
                    m_subj = re.search(r'([A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?)', txt_tras)
                    if m_subj and (pid_res := self.ctx.resolver_entidad_por_nombre_o_fuzzy(m_subj.group(1).strip())):
                        self.ctx.hablante_pendiente_intro = self.ctx.ultimo_hablante_introducido = (pid_res, "dijo")
                elem_acc = ElementoTexto(tipo="parrafo", contenido_raw=txt_tras, contenido_html=f'<p>{txt_tras}</p>', metadata={"es_narracion": True})
                marcar_pov_elem(elem_acc, self.ctx, pov_antes, origen_atribucion=OrigenAtribucion.SIN_ATRIBUIR)
                elementos.append(elem_acc)
                self.ctx.ultimo_elemento_narrativo = elem_acc
                estado.total_parrafos_emitidos += 1
                if subt_insertar:
                    elementos.append(ElementoTexto(tipo="h2", contenido_raw=subt_insertar, contenido_html=f'<h2>{subt_insertar}</h2>'))
                    estado.sitios_ya_presentados_en_escena.clear()
                estado.ultimo_parrafo_narrativo = linea
                return idx + 1

        elem_narr = ElementoTexto(tipo="parrafo", contenido_raw=linea, contenido_html=f'<p>{parrafo_em}</p>', metadata={"es_narracion": True, "pensador_id": pensador_parrafo if "<em>" in parrafo_em else None})
        if aud_on:
            origen_p = OrigenAtribucion.GEMINI_TAG if p_tag_resuelto else (OrigenAtribucion.SOLILOQUIO_POV if ("<em>" in parrafo_em and pensador_parrafo) else OrigenAtribucion.SIN_ATRIBUIR)
            marcar_audit_elem(elem_narr, audit=aud, tipo_inicial="parrafo", pov_antes=pov_antes, pov_despues=self.ctx.pov_actual_id, gemini_tag_raw=p_tag_raw, gemini_tag_resuelto=p_tag_resuelto, pensador_id_final=pensador_parrafo if "<em>" in parrafo_em else None, origen_atribucion=origen_p, interlocutores_activos=tuple(self.ctx.dialogo_nlp.interlocutores_activos))
        elementos.append(elem_narr)
        self.ctx.ultimo_elemento_narrativo = elem_narr
        estado.total_parrafos_emitidos += 1

        if subt_insertar:
            elementos.append(ElementoTexto(tipo="h2", contenido_raw=subt_insertar, contenido_html=f'<h2>{subt_insertar}</h2>'))
            estado.sitios_ya_presentados_en_escena.clear()

        estado.ultimo_parrafo_narrativo = linea
        return idx + 1
