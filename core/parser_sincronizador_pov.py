"""
core/parser_sincronizador_pov.py - Sincronización morfosintáctica de punto de vista (POV) y pensador.
"""

import logging
import re
from typing import Any, List, Optional

from core.parser_modelos import PATRON_INTRO_COGNITIVA_PARRAFO

logger = logging.getLogger("NovelaViva.ParserSincronizadorPOV")


class SincronizadorCognitivoPOV:
    """Resuelve deterministamente el sujeto experimentador, leyes cognitivas y sincronización de POV."""

    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx

    def _notificar_cambio_pov(self, regla_id: str, pov_prev: Optional[str], pov_nuevo: Optional[str], idx_linea: int = 0) -> None:
        aud = getattr(self.ctx, "audit", None)
        if pov_nuevo != pov_prev and aud and getattr(aud, "habilitado", False):
            aud.registrar_decision_validador(
                "sincronizador_pov", regla_id, idx_linea, "modificado",
                str(pov_prev), str(pov_nuevo), f"Cambio POV por {regla_id}",
            )

    def sanar_alucinacion_percepcion(self, linea: str) -> str:
        """Sana alucinaciones de traducción donde un sujeto perceptor se percibe a sí mismo en un rol de otro."""
        if not self.ctx.pov_actual_id:
            return linea
        pat_perc = re.compile(
            r'\b(?:vio|mir[oó]|observ[oó]|contempl[oó])\s+a\s+([A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?)\b',
            re.IGNORECASE
        )
        m = pat_perc.search(linea)
        if m:
            nom_perc = m.group(1).strip()
            pid_perc = self.ctx.resolver_entidad_por_nombre_o_fuzzy(nom_perc)
            if pid_perc and pid_perc == self.ctx.pov_actual_id:
                for pid_cand, pdata in self.ctx.db_personajes.items():
                    if not isinstance(pdata, dict) or pid_cand == self.ctx.pov_actual_id:
                        continue
                    pers = str(pdata.get("personalidad", "")).lower()
                    alias = " ".join(pdata.get("alias", [])).lower()
                    emoji = str(pdata.get("emoji", ""))
                    es_interaccion_ajena = bool(re.search(r'\b(?:con|hacia|del|para)\s+el\s+(?:librero|dueño|posadero|tabernero)\b', pers))
                    es_anfitrion = emoji in ("☕", "🍵", "🏠", "🍺", "📖") or bool(pdata.get("es_protagonista_1ra_persona")) or bool(pdata.get("es_protagonista")) or (any(k in pers or k in alias for k in ("dueño", "librer", "posader", "taberner", "host", "owner")) and not es_interaccion_ajena)
                    if es_anfitrion:
                        nom_real = pdata.get("nombre_mostrar", pid_cand)
                        return linea[:m.start(1)] + nom_real + linea[m.end(1):]
        return linea

    def resolver_pensador_y_actualizar_pov(
        self,
        linea: str,
        idx: int,
        lineas: List[str],
        total_parrafos_emitidos: int
    ) -> Optional[str]:
        """Aplica leyes cognitivas, reglas pronominales y vetos para resolver el pensador del párrafo."""
        total_lineas = len(lineas)

        linea_narr_limpia = re.sub(
            r'<span[^>]*class="[^"]*thought-badge[^"]*"[^>]*>[\s\S]*?</span>|—[^—\n]+|«[^»]+»|[“"][^”"]+[”"]|<em>.*?</em>',
            '',
            linea,
        )
        pat_incap = re.compile(
            r'\b(?:fallecid[oa]s?|muert[oa]s?|cad[aá]ver(?:es)?|difunt[oa]s?|'
            r'desmay[a-záéíóúñ]+|inconscientes?|perdi[oóí]\w*\s+el\s+conocimiento|cay[oóí]\w*\s+al\s+suelo|'
            r'tumbad[oa]s?\s+en\s+el\s+suelo|se\s+desplom[a-záéíóúñ]+|desplomarse)\b',
            re.IGNORECASE
        )
        pat_desvanecio_refl = re.compile(r'\bse\s+desvaneci[oó]\b', re.IGNORECASE)
        pat_suj_no_humano_desv = re.compile(
            r'\b(?:sonrisa|mirada|sombra|niebla|bruma|aura|rastro|miedo|duda|sensaci[oó]n|'
            r'tensi[oó]n|eco|luz|voz|silueta|somnolencia|indiferencia)\s+(?:\w+\s+){0,2}se\s+desvaneci[oó]\b',
            re.IGNORECASE,
        )
        pat_idiom_muerto = re.compile(
            r'\bmuert[oa]s?\s+de\s+(?:risa|miedo|hambre|sue[ñn]o|fr[íi]o|cansancio|verg[üu]enza|susto|envidia|curiosidad)\b',
            re.IGNORECASE,
        )
        pat_neg_hip_prev = re.compile(r'\b(?:no|nunca|jam[aá]s|apenas|casi|si|como\s+si|sin|ni)\b(?:\s+\w+){0,2}\s*$', re.IGNORECASE)
        pat_recup = re.compile(
            r'\b(?:despert[oó]|abri[oó]\s+los\s+ojos|se\s+levant[oó]|se\s+incorpor[oó]|recuper[oó]\s+el\s+conocimiento)\b',
            re.IGNORECASE
        )
        clausulas_incap_hit = False
        for clausula in (c.strip() for c in re.split(r'[.;!?]+', linea_narr_limpia) if c.strip()):
            clausula_sin_idiom = pat_idiom_muerto.sub("", clausula)
            m_inc = pat_incap.search(clausula_sin_idiom)
            es_incap_real = bool(m_inc and not pat_neg_hip_prev.search(clausula_sin_idiom[:m_inc.start()]))
            if not es_incap_real:
                m_desv = pat_desvanecio_refl.search(clausula_sin_idiom)
                if m_desv and not pat_neg_hip_prev.search(clausula_sin_idiom[:m_desv.start()]) and not pat_suj_no_humano_desv.search(clausula_sin_idiom):
                    es_incap_real = True
            if es_incap_real:
                clausulas_incap_hit = True
                for _, _, _, pid_m, es_o in self.ctx.dialogo_nlp.buscar_menciones_personajes(clausula):
                    if not es_o:
                        getattr(self.ctx, "personajes_incapacitados_escena", set()).add(pid_m)
            if pat_recup.search(clausula):
                for _, _, _, pid_m, es_o in self.ctx.dialogo_nlp.buscar_menciones_personajes(clausula):
                    if not es_o:
                        getattr(self.ctx, "personajes_incapacitados_escena", set()).discard(pid_m)

        # Directiva 2: Sincronización morfosintáctica previa de pronombres sujeto (Ella / Él)
        pov_pre_pron = self.ctx.pov_actual_id
        if re.match(r'^Ella\s+[a-záéíóúñ]+', linea, re.IGNORECASE):
            for p in reversed(self.ctx.dialogo_nlp.interlocutores_activos):
                if (self.ctx.db_personajes.get(p) or {}).get("genero") == "F":
                    self.ctx.pov_actual_id = p
                    break
            if not self.ctx.pov_actual_id or (self.ctx.db_personajes.get(self.ctx.pov_actual_id) or {}).get("genero") != "F":
                for p in self.ctx.personajes_en_escena_actual:
                    if (self.ctx.db_personajes.get(p) or {}).get("genero") == "F":
                        self.ctx.pov_actual_id = p
                        break
        elif re.match(r'^Él\s+[a-záéíóúñ]+', linea, re.IGNORECASE):
            for p in reversed(self.ctx.dialogo_nlp.interlocutores_activos):
                if (self.ctx.db_personajes.get(p) or {}).get("genero") == "M":
                    self.ctx.pov_actual_id = p
                    break
        self._notificar_cambio_pov("pronombre_sujeto_ella_el", pov_pre_pron, self.ctx.pov_actual_id, idx)

        # Evicción de escena al salir en narrativa (solo cláusulas con sujeto fuera de diálogo)
        pat_salida_escena = re.compile(
            r'\b(?:salir|sali[oó]|se\s+march[oó]|abandon[oó]|abandonar|marcharse|desapareci[oó]\s+bajo)\s+(?:de\s+)?(?:la\s+(?:librer[íi]a|tienda|habitaci[oó]n|sala)|la\s+lluvia|el\s+lugar)\b',
            re.IGNORECASE,
        )
        for clausula in (c.strip() for c in re.split(r'[.;!?]+', linea_narr_limpia) if c.strip()):
            if pat_salida_escena.search(clausula):
                for _, _, _, pid_sal, es_o in self.ctx.dialogo_nlp.buscar_menciones_personajes(clausula):
                    if es_o:
                        continue
                    self.ctx.personajes_en_escena_actual.discard(pid_sal)
                    getattr(self.ctx, "personajes_con_accion_fisica_escena", set()).discard(pid_sal)
                    if pid_sal in self.ctx.dialogo_nlp.interlocutores_activos:
                        self.ctx.dialogo_nlp.interlocutores_activos.remove(pid_sal)
                    if self.ctx.dialogo_nlp.ultimo_hablante == pid_sal:
                        self.ctx.dialogo_nlp.ultimo_hablante = None
                    if self.ctx.pov_actual_id == pid_sal:
                        pov_pre_ev = self.ctx.pov_actual_id
                        self.ctx.pov_actual_id = self.ctx.dialogo_nlp.interlocutores_activos[-1] if self.ctx.dialogo_nlp.interlocutores_activos else None
                        self._notificar_cambio_pov("eviccion_salida_escena", pov_pre_ev, self.ctx.pov_actual_id, idx)

        # Sincronización de POV y sujetos de párrafo (excluyendo menciones en diálogo hablado o pensamientos)
        linea_sin_dialogo = linea_narr_limpia
        menciones_narracion = self.ctx.dialogo_nlp.buscar_menciones_personajes(linea_sin_dialogo)
        for _, _, _, m_pid_esc, _ in menciones_narracion:
            if not re.search(r'\b(?:silueta|figura)\s+de\b', linea, re.IGNORECASE):
                self.ctx.personajes_en_escena_actual.add(m_pid_esc)
                self.ctx.ultimo_parrafo_mencion[m_pid_esc] = total_parrafos_emitidos

        incapacitados = getattr(self.ctx, "personajes_incapacitados_escena", set())
        pat_accion = re.compile(
            r'\b(?:camin|entr|avanz|acerc|mir|observ|sac|tom|dio|sent|levant|asinti|sonri|frunci|suspir|empuj|avanz|cerr|abri|detuv|qued|apoy|examin)\w*',
            re.IGNORECASE
        )
        if pat_accion.search(linea_sin_dialogo) and not clausulas_incap_hit:
            for _, _, _, m_pid_act, es_obj in menciones_narracion:
                if not es_obj:
                    incapacitados.discard(m_pid_act)

        sujetos_narracion = [s_pid for _, _, _, s_pid, es_obj in menciones_narracion if not es_obj and s_pid not in incapacitados]
        if pat_accion.search(linea_sin_dialogo):
            for s_pid in sujetos_narracion:
                getattr(self.ctx, "personajes_con_accion_fisica_escena", set()).add(s_pid)

        pov_pre_suj = self.ctx.pov_actual_id
        if len(set(sujetos_narracion)) == 1:
            self.ctx.pov_actual_id = sujetos_narracion[0]
            self._notificar_cambio_pov("sujeto_narrativo_unico", pov_pre_suj, self.ctx.pov_actual_id, idx)
        elif sujetos_narracion and self.ctx._regex_verbos_percepcion.search(linea):
            self.ctx.pov_actual_id = sujetos_narracion[0]
            self._notificar_cambio_pov("verbo_percepcion", pov_pre_suj, self.ctx.pov_actual_id, idx)
        elif sujetos_narracion and not self.ctx.pov_actual_id:
            self.ctx.pov_actual_id = sujetos_narracion[0]
            self._notificar_cambio_pov("sujeto_narrativo_inicial", pov_pre_suj, self.ctx.pov_actual_id, idx)
        elif not sujetos_narracion and self.ctx.dialogo_nlp.ultimo_hablante and self.ctx.consecutivos_narracion <= 1:
            hablante_data = self.ctx.db_personajes.get(self.ctx.dialogo_nlp.ultimo_hablante) or {}
            gen_hablante = hablante_data.get("genero")
            conflicto_genero = False
            if gen_hablante == "M" and re.search(r'\b(?:ella|la\s+joven|la\s+chica|la\s+dama)\b', linea, re.IGNORECASE):
                conflicto_genero = True
            elif gen_hablante == "F" and re.search(r'\b(?:él|el\s+joven|el\s+hombre|el\s+dueño)\b', linea, re.IGNORECASE):
                conflicto_genero = True
            if not conflicto_genero and self.ctx.dialogo_nlp.ultimo_hablante not in incapacitados:
                self.ctx.pov_actual_id = self.ctx.dialogo_nlp.ultimo_hablante
                self._notificar_cambio_pov("inercia_ultimo_hablante", pov_pre_suj, self.ctx.pov_actual_id, idx)

        if sujetos_narracion and PATRON_INTRO_COGNITIVA_PARRAFO.search(linea):
            self.ctx.pensador_pendiente_intro = sujetos_narracion[0]

        # Directiva 2: Resolución del pensador ANTES del split
        if "<em>" in linea or "*" in linea:
            linea_sin_em = re.sub(r'<em>.*?</em>|\*[^*]+\*', '', linea).strip()
            menciones_fuera = self.ctx.dialogo_nlp.buscar_menciones_personajes(linea_sin_em)
            sujetos_fuera = [s_pid for _, _, _, s_pid, es_obj in menciones_fuera if not es_obj and s_pid not in incapacitados]
            comienza_con_pensamiento = bool(re.match(r'^(?:<em>|\*)[^*<]+(?:</em>|\*)', linea.strip()))
            if comienza_con_pensamiento and self.ctx.pov_actual_id and self.ctx.pov_actual_id not in incapacitados:
                pensador_parrafo = self.ctx.pov_actual_id
            elif len(set(sujetos_fuera)) == 1:
                pensador_parrafo = sujetos_fuera[0]
                self.ctx.pov_actual_id = sujetos_fuera[0]
            elif self.ctx.pensador_pendiente_intro:
                pensador_parrafo = self.ctx.pensador_pendiente_intro
                self.ctx.pensador_pendiente_intro = None
            else:
                pensador_parrafo = sujetos_narracion[0] if sujetos_narracion else self.ctx.pov_actual_id
        else:
            pensador_parrafo = sujetos_narracion[0] if sujetos_narracion else self.ctx.pov_actual_id

        if pensador_parrafo in incapacitados:
            interlocutores = getattr(self.ctx.dialogo_nlp, "interlocutores_activos", [])
            consciente = next((p for p in reversed(interlocutores) if p not in incapacitados), None)
            if not consciente:
                consciente = next((p for p in getattr(self.ctx, "personajes_en_escena_actual", set()) if p not in incapacitados), None)
            if consciente:
                pov_pre_inc = self.ctx.pov_actual_id
                pensador_parrafo = self.ctx.pov_actual_id = consciente
                self._notificar_cambio_pov("incapacitacion_override", pov_pre_inc, consciente, idx)

        # Echo-Question Law & Cognitive Lookahead
        palabras_em = re.findall(r'[a-zA-ZáéíóúñÁÉÍÓÚÑ]+', linea)
        menciones_en_linea = self.ctx.dialogo_nlp.buscar_menciones_personajes(linea)
        if ("<em>" in linea or linea.startswith("*")) and len(palabras_em) <= 14 and not menciones_en_linea:
            curr_ahead = idx + 1
            if curr_ahead < total_lineas:
                linea_sig_cog = lineas[curr_ahead].strip()
                m_conector_cambio = re.match(r'^(?:Por\s+otro\s+lado|Por\s+otra\s+parte|Mientras\s+tanto|Por\s+su\s+parte|En\s+cambio)\b', linea_sig_cog, re.IGNORECASE)
                m_cog = re.search(r'\b(?:surgi[oó]\s+en\s+la\s+mente\s+de|apareci[oó]\s+en\s+la\s+mente\s+de|en\s+el\s+coraz[oó]n\s+de|cruz[oó]\s+la\s+mente\s+de|sacudi[oó]\s+la\s+cabeza|frunci[oó]\s+el\s+ceño)\s+([A-ZÁÉÍÓÚ][a-záéíóúñ]+)', linea_sig_cog, re.IGNORECASE)
                if not m_conector_cambio and m_cog:
                    pid_cog = self.ctx.resolver_entidad_por_nombre_o_fuzzy(m_cog.group(1))
                    if pid_cog:
                        pov_pre_cog = self.ctx.pov_actual_id
                        pensador_parrafo = pid_cog
                        self.ctx.pov_actual_id = pid_cog
                        self._notificar_cambio_pov("lookahead_cognitivo", pov_pre_cog, pid_cog, idx)

            if self.ctx.dialogo_nlp.ultimo_hablante and getattr(self.ctx.dialogo_nlp, "ultimo_texto_hablado", None):
                linea_prev = lineas[idx - 1].strip() if idx > 0 else ""
                fue_dialogo_previo = bool(re.match(r'^(?:—|--|⟦H:[^⟧]+⟧)', linea_prev)) or (idx == 0 and self.ctx.consecutivos_narracion <= 1)
                if fue_dialogo_previo and ('¿' in linea or '?' in linea):
                    palabras_eco = [w.lower() for w in re.findall(r'[a-zA-ZáéíóúñÁÉÍÓÚÑ]{4,}', linea)]
                    habla_prev_lower = self.ctx.dialogo_nlp.ultimo_texto_hablado.lower()
                    if sum(1 for w in palabras_eco if w in habla_prev_lower) >= 1 and len(palabras_eco) <= 8:
                        hablante_s = self.ctx.dialogo_nlp.ultimo_hablante
                        otro = next((p for p in self.ctx.dialogo_nlp.interlocutores_activos if p != hablante_s and p not in incapacitados), None)
                        if otro:
                            pov_pre_eco = self.ctx.pov_actual_id
                            pensador_parrafo = otro
                            self.ctx.pov_actual_id = otro
                            self._notificar_cambio_pov("pregunta_eco", pov_pre_eco, otro, idx)

        # Discrepancia Pronominal y de Entidad
        pensamientos_en_linea = re.findall(r'<em>(.*?)</em>|\*([^*]+)\*', linea)
        txt_interior = " ".join(t[0] or t[1] for t in pensamientos_en_linea).strip()
        txt_discrepancia = txt_interior if txt_interior else linea

        m_1ra_explicita = bool(re.search(r'\b(?:yo|mí|mi|mis|me|conmigo|asumiré|daré|estoy|soy)\b', txt_discrepancia, re.IGNORECASE))
        otro_interlocutor = None
        if len(self.ctx.dialogo_nlp.interlocutores_activos) == 2 and pensador_parrafo in self.ctx.dialogo_nlp.interlocutores_activos:
            otro_interlocutor = next((p for p in self.ctx.dialogo_nlp.interlocutores_activos if p != pensador_parrafo), None)
        elif self.ctx.dialogo_nlp.interlocutores_activos:
            otro_interlocutor = next((p for p in reversed(self.ctx.dialogo_nlp.interlocutores_activos) if p != pensador_parrafo), None)
        elif self.ctx.pov_actual_id and self.ctx.pov_actual_id != pensador_parrafo:
            otro_interlocutor = self.ctx.pov_actual_id

        if m_1ra_explicita and pensador_parrafo and otro_interlocutor:
            pdata_curr = self.ctx.db_personajes.get(pensador_parrafo) or {}
            pdata_otro = self.ctx.db_personajes.get(otro_interlocutor) or {}
            gen_curr = pdata_curr.get("genero")
            gen_otro = pdata_otro.get("genero")
            if gen_curr and gen_otro and gen_curr != gen_otro:
                tiene_ref_fem = bool(re.search(r'\b(?:ella|la\s+chica|la\s+joven|la\s+dama|la\s+clienta)\b', txt_discrepancia, re.IGNORECASE))
                tiene_ref_masc = bool(re.search(r'\b(?:él|el\s+joven|el\s+hombre|el\s+dueño|el\s+librero)\b', txt_discrepancia, re.IGNORECASE))
                if not (tiene_ref_fem and tiene_ref_masc):
                    if (tiene_ref_fem and gen_curr == "F") or (tiene_ref_masc and gen_curr == "M"):
                        pov_pre_disc = self.ctx.pov_actual_id
                        pensador_parrafo = otro_interlocutor
                        self.ctx.pov_actual_id = otro_interlocutor
                        self._notificar_cambio_pov("discrepancia_genero_1ra", pov_pre_disc, otro_interlocutor, idx)

        # Veto de Autorreferencia en 3ra Persona
        if pensador_parrafo and otro_interlocutor and not m_1ra_explicita:
            pdata_pens = self.ctx.db_personajes.get(pensador_parrafo) or {}
            nom_pensador = pdata_pens.get("nombre_mostrar", pensador_parrafo)
            alias_pensador = pdata_pens.get("alias", [])
            nombres_pensador = [nom_pensador] + [a for a in alias_pensador if len(a) > 2]
            patron_nom_pensador = r'\b(?:' + "|".join(re.escape(n) for n in nombres_pensador if n) + r')\b'

            pdata_otro = self.ctx.db_personajes.get(otro_interlocutor) or {}
            nombres_otro = [pdata_otro.get("nombre_mostrar", otro_interlocutor)] + [a for a in pdata_otro.get("alias", []) if len(a) > 2]
            patron_nom_otro = r'\b(?:' + "|".join(re.escape(n) for n in nombres_otro if n) + r')\b'

            es_focalizador = bool(re.search(
                r'(?:^|[.!?¡¿]\s*)(?:Aunque\s+|Cuando\s+|Si\s+)?' + patron_nom_pensador + r'\s+(?:no\s+)?(?:sintió|pensó|creyó|miró|vio|estaba|tenía|podía|avanzó|dio)\b',
                txt_interior, re.IGNORECASE
            ))
            if txt_interior and re.search(patron_nom_pensador, txt_interior, re.IGNORECASE) and not re.search(patron_nom_otro, txt_interior, re.IGNORECASE) and not es_focalizador:
                pov_pre_veto = self.ctx.pov_actual_id
                pensador_parrafo = otro_interlocutor
                self.ctx.pov_actual_id = otro_interlocutor
                self._notificar_cambio_pov("veto_autorreferencia_3ra", pov_pre_veto, otro_interlocutor, idx)

            if bool(re.search(r'\b(?:farsante|charlat[aá]n|impostor|embaucador|mentiroso|fraude|liar|fraud|fake)\b', txt_interior, re.IGNORECASE)) and pensador_parrafo:
                if (self.ctx.db_personajes.get(pensador_parrafo) or {}).get("es_protagonista"):
                    for p_cand in self.ctx.dialogo_nlp.interlocutores_activos:
                        if not (self.ctx.db_personajes.get(p_cand) or {}).get("es_protagonista") and p_cand not in incapacitados:
                            pov_pre_f = self.ctx.pov_actual_id
                            pensador_parrafo = self.ctx.pov_actual_id = p_cand
                            self._notificar_cambio_pov("veto_epíteto_protagonista", pov_pre_f, p_cand, idx)
                            break

        return pensador_parrafo

