"""
core/parser_dialogo_acotacion.py - Resolución y formateo morfosintáctico de acotaciones e incisos de diálogo.
"""

import logging
import re
from typing import Any, List, Optional, Set, Tuple

from core.parser_dialogo_tokens import resolver_token_unico_en_acotacion
from core.parser_modelos import (
    ElementoTexto,
    PATRON_ACOTACION_COMPUESTA_DESPRENDIDA,
    PATRON_CONECTORES_ACOTACION_MAYUS,
    PATRON_CONTEXTO_CORO_TRANSEUNTES,
)

logger = logging.getLogger("NovelaViva.ParserDialogoAcotacion")
_ENCLITICO_PRETERITO = {
    "dij": "dijo",
    "pregunt": "preguntó",
    "exclam": "exclamó",
    "respond": "respondió",
    "murmur": "murmuró",
    "susurr": "susurró",
}


class ResolvedorAcotaciones:
    """Resuelve el sujeto, verbos dicendi y pronombres en incisos de diálogo."""

    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx

    def _resolver_apelativo_descriptivo(self, acotacion: str) -> Optional[str]:
        """Resuelve contextual e in-situ apelativos descriptivos universales hacia entidades activas."""
        acot_low = acotacion.lower()
        if re.search(r'\b(?:el\s+dueño\s+de\s+la\s+(?:librería|tienda)|el\s+librero|the\s+bookstore\s+owner|bookstore\s+owner)\b', acot_low):
            for pid in self.ctx.db_personajes:
                pdata = self.ctx.db_personajes[pid]
                pers = str(pdata.get("personalidad", "")).lower()
                alias = " ".join(pdata.get("alias", [])).lower()
                if any(k in pers or k in alias for k in ("dueño", "librer", "librería", "bookstore", "owner", "shopkeeper")):
                    return pid
            return None
        if re.search(r'\b(?:el\s+anciano|el\s+viejo|old\s+man|the\s+elder)\b', acot_low):
            for pid_cand in reversed(self.ctx.dialogo_nlp.interlocutores_activos):
                pdata_c = self.ctx.db_personajes.get(pid_cand, {})
                alias_c = " ".join(pdata_c.get("alias", [])).lower()
                pers_c = str(pdata_c.get("personalidad", "")).lower()
                if any(k in alias_c or k in pers_c for k in ("old", "viejo", "anciano", "elder")):
                    return pid_cand
            for pid_cand, pdata_c in self.ctx.db_personajes.items():
                if not isinstance(pdata_c, dict):
                    continue
                alias_c = " ".join(pdata_c.get("alias", [])).lower()
                pers_c = str(pdata_c.get("personalidad", "")).lower()
                if any(k in alias_c or k in pers_c for k in ("old", "viejo", "anciano", "elder")):
                    return pid_cand
            if len(self.ctx.dialogo_nlp.interlocutores_activos) == 2:
                for pid_cand in self.ctx.dialogo_nlp.interlocutores_activos:
                    pers_c = str(self.ctx.db_personajes.get(pid_cand, {}).get("personalidad", "")).lower()
                    if "librer" not in pers_c and "dueño" not in pers_c:
                        return pid_cand
        return None

    def resolver_acotacion_dialogo(
        self,
        acotacion: str,
        hablante_previo: Optional[str] = None,
        hablante_override: Optional[str] = None,
        mutar_estado: bool = True
    ) -> Tuple[str, Optional[str]]:
        """
        Resuelve el sujeto y verbo de la acotación inyectando el badge del personaje.
        Aplica la Directiva 4: Límite estricto de UN solo badge .c-tag (exclusivo para el hablante).
        Cualquier otro personaje mencionado como objeto directo o preposicional permanece en texto plano.
        """
        personaje_detectado: Optional[str] = None
        acotacion_modificada = acotacion

        # 0. Normalización de enclíticos en 1ra persona
        if self.ctx.protagonista_id:
            if self.ctx._regex_enclitico_1ra.search(acotacion_modificada):
                badge_prota = self.ctx.generar_badge_personaje(self.ctx.protagonista_id)
                acotacion_modificada = self.ctx._regex_enclitico_1ra.sub(
                    lambda m: f"le {_ENCLITICO_PRETERITO.get(m.group(1).lower(), m.group(1) + 'ió')} {badge_prota}",
                    acotacion_modificada, count=1
                )
                personaje_detectado = self.ctx.protagonista_id

        # 1. Regla crítica de Primera Persona (+ soporte reflexivo)
        if self.ctx.protagonista_id and personaje_detectado is None:
            for v_primera, v_tercera in self.ctx.mapa_primera_a_tercera.items():
                patron_v1 = re.compile(
                    rf'\b(?:(me)\s+)?({re.escape(v_primera)})\b', re.IGNORECASE
                )
                match_v1 = patron_v1.search(acotacion_modificada)
                if match_v1:
                    fue_reflexivo = match_v1.group(1) is not None
                    badge_prota = self.ctx.generar_badge_personaje(self.ctx.protagonista_id)
                    prefijo = "se " if fue_reflexivo else ""
                    reemplazo = f"{prefijo}{v_tercera} {badge_prota}"
                    acotacion_modificada = patron_v1.sub(
                        reemplazo, acotacion_modificada, count=1
                    )
                    if fue_reflexivo:
                        acotacion_modificada = re.sub(
                            r'\ba m[íi] mism[oa]\b', 'para sus adentros',
                            acotacion_modificada, flags=re.IGNORECASE
                        )
                    personaje_detectado = self.ctx.protagonista_id
                    break

        # 2. Resolución de personajes en 3ra persona
        coincidencias: List[Tuple[int, int, str, str]] = []
        for alias_str, pid, _ in getattr(self.ctx, "alias_ordenados", []):
            patron_alias = re.compile(
                rf'\b{re.escape(alias_str)}\b',
                re.IGNORECASE
            )
            for m in patron_alias.finditer(acotacion_modificada):
                inicio, fin = m.span()
                solapado = any(
                    not (fin <= c_ini or inicio >= c_fin)
                    for c_ini, c_fin, _, _ in coincidencias
                )
                if not solapado and not self.ctx._esta_dentro_de_badge(acotacion_modificada, inicio, fin):
                    coincidencias.append((inicio, fin, pid, self.ctx.generar_badge_personaje(pid)))

        if coincidencias:
            coincidencias.sort(key=lambda x: x[0])
            if personaje_detectado is None:
                for c_ini, c_fin, c_pid, _ in coincidencias:
                    if not self.ctx.dialogo_nlp.es_objeto_preposicional(acotacion_modificada, c_ini, c_fin):
                        personaje_detectado = c_pid
                        break

            acciones_fisicas = getattr(self.ctx, "personajes_con_accion_fisica_escena", set())
            escena_act = getattr(self.ctx, "personajes_en_escena_actual", set())
            if acciones_fisicas and personaje_detectado not in acciones_fisicas and personaje_detectado not in escena_act and personaje_detectado != hablante_override:
                ult_mencion = getattr(self.ctx, "ultimo_parrafo_mencion", {})
                max_mencion = max(ult_mencion.values(), default=0) if ult_mencion else 0

                def _es_reciente(pid: str) -> bool:
                    return (not ult_mencion) or (pid not in ult_mencion) or ((max_mencion - ult_mencion[pid]) <= 10)

                c_intro = getattr(self.ctx, "hablante_pendiente_intro", None) or getattr(self.ctx, "ultimo_hablante_introducido", None)
                p_intro = c_intro[0] if isinstance(c_intro, (tuple, list)) else c_intro
                if p_intro and p_intro in acciones_fisicas and p_intro != hablante_previo and _es_reciente(p_intro):
                    candidatos = [p_intro]
                else:
                    candidatos = [
                        p for p in reversed(getattr(self.ctx.dialogo_nlp, "interlocutores_activos", []))
                        if p in acciones_fisicas and p != hablante_previo and _es_reciente(p)
                    ] or [
                        p for p in acciones_fisicas
                        if p in escena_act and p != hablante_previo and _es_reciente(p)
                    ] or [
                        p for p in acciones_fisicas if p != hablante_previo and _es_reciente(p)
                    ]
                if candidatos:
                    pid_orig = personaje_detectado
                    personaje_detectado = candidatos[0]
                    coincidencias = [
                        (c[0], c[1], personaje_detectado, self.ctx.generar_badge_personaje(personaje_detectado))
                        if c[2] == pid_orig else c
                        for c in coincidencias
                    ]

            # Directiva 4: Límite estricto de UN solo badge .c-tag por acotación (exclusivo para personaje_detectado en tier Gemini).
            pids_primer_badge: Set[str] = set()
            reemplazos: List[Tuple[int, int, str]] = []

            for inicio, fin, c_pid, badge in coincidencias:
                if c_pid == personaje_detectado:
                    if c_pid not in pids_primer_badge:
                        pids_primer_badge.add(c_pid)
                        prefijo_previo = acotacion_modificada[:inicio]
                        m_art = re.search(r'\b(?:el|la|los|las)\s+$', prefijo_previo, re.IGNORECASE)
                        if m_art:
                            inicio = m_art.start()
                        reemplazos.append((inicio, fin, badge))
                    else:
                        prefijo_previo = acotacion_modificada[:inicio]
                        m_art = re.search(r'\b(?:el|la|los|las)\s+$', prefijo_previo, re.IGNORECASE)
                        if m_art:
                            inicio = m_art.start()
                        reemplazos.append((inicio, fin, ""))
                elif not getattr(self.ctx, "es_tier_gemini", False):
                    # En modo estándar/offline (legacy), otros personajes también reciben badge
                    prefijo_previo = acotacion_modificada[:inicio]
                    m_art = re.search(r'\b(?:el|la|los|las)\s+$', prefijo_previo, re.IGNORECASE)
                    if m_art:
                        inicio = m_art.start()
                    reemplazos.append((inicio, fin, badge))

            reemplazos.sort(key=lambda x: x[0], reverse=True)
            for r_ini, r_fin, r_txt in reemplazos:
                acotacion_modificada = acotacion_modificada[:r_ini] + r_txt + acotacion_modificada[r_fin:]
            acotacion_modificada = re.sub(r'[ \t]{2,}', ' ', acotacion_modificada)
            acotacion_modificada = re.sub(r'(\.\s+)([a-zñáéíóú])', lambda m: f"{m.group(1)}{m.group(2).upper()}", acotacion_modificada)

        if personaje_detectado is None and hablante_override and hablante_override != "__ROL_ANONIMO__":
            acotacion_modificada, personaje_detectado = resolver_token_unico_en_acotacion(
                acotacion_modificada, hablante_override, self.ctx.db_personajes, self.ctx.generar_badge_personaje(hablante_override), self.ctx.dialogo_nlp, self.ctx._esta_dentro_de_badge,
            )

        # 3. Fallback de pronombres postpuestos (él / ella)
        if personaje_detectado is None:
            m_pron = self.ctx._regex_pronombre_postpuesto.search(acotacion_modificada)
            if m_pron:
                verbo, pron = m_pron.group(1), m_pron.group(2).lower()
                genero = "M" if pron == "él" else "F"
                pid_fb = self.ctx.ultimo_hablante_por_genero.get(genero)
                if pid_fb:
                    badge_fb = self.ctx.generar_badge_personaje(pid_fb)
                    acotacion_modificada = self.ctx._regex_pronombre_postpuesto.sub(
                        f"{verbo} {badge_fb}", acotacion_modificada, count=1
                    )
                    personaje_detectado = pid_fb

        # 3.5. Apelativos descriptivos universales ("el anciano", "the old man", "la joven", "el dueño")
        if personaje_detectado is None:
            m_apel = re.search(r'\b(el\s+anciano|el\s+viejo|la\s+joven|la\s+chica|the\s+old\s+man|el\s+mago\s+negro|el\s+dueño(?:\s+de\s+la\s+(?:librería|tienda))?|el\s+librero|el\s+cliente)\b', acotacion_modificada, re.IGNORECASE)
            if m_apel:
                pid_apel = hablante_override or self._resolver_apelativo_descriptivo(acotacion_modificada)
                if pid_apel and pid_apel != "__ROL_ANONIMO__":
                    badge_apel = self.ctx.generar_badge_personaje(pid_apel)
                    if badge_apel:
                        acotacion_modificada = (
                            acotacion_modificada[:m_apel.start()] + badge_apel + acotacion_modificada[m_apel.end():]
                        )
                        personaje_detectado = pid_apel

        # 3.6 Interlocutor con rol genérico no registrado
        if personaje_detectado is None:
            from core.nlp_dialogo import PATRON_SUJETO_ROL_GENERICO
            m_rol = PATRON_SUJETO_ROL_GENERICO.search(acotacion_modificada)
            if m_rol:
                prefijo = acotacion_modificada[:m_rol.start()].rstrip().lower()
                palabras_pre = re.split(r'[\s,]+', prefijo)
                es_obj = bool(palabras_pre and palabras_pre[-1] in self.ctx.dialogo_nlp.PREPOSICIONES_OBJETO)
                if not es_obj:
                    personaje_detectado = "__ROL_ANONIMO__"

        # 4. Fallback a hablante previo si hubo verbo dicendi pero sin sujeto explícito
        if personaje_detectado is None and hablante_previo and not hablante_override:
            if self.ctx._regex_verbos_acotacion.search(acotacion_modificada):
                personaje_detectado = hablante_previo

        # 5. Actualizar memoria contextual por género
        if mutar_estado and personaje_detectado and personaje_detectado != "__ROL_ANONIMO__":
            pdata = self.ctx.db_personajes.get(personaje_detectado, {})
            gen = pdata.get("genero", "M")
            self.ctx.ultimo_hablante_por_genero[gen] = personaje_detectado

        # Normalizar conectores tras verbo de habla
        acotacion_modificada = PATRON_CONECTORES_ACOTACION_MAYUS.sub(
            lambda m: m.group(1) + m.group(2).lower(),
            acotacion_modificada
        )

        return acotacion_modificada, personaje_detectado

    def rescatar_acotacion_compuesta_desprendida(
        self,
        linea: str,
        idx: int,
        lineas: List[str],
        total_lineas: int
    ) -> Tuple[str, int]:
        """Rescata cláusulas de acción física compuestas desprendidas en la siguiente línea."""
        idx_sig = next((k for k in range(idx + 1, total_lineas) if lineas[k].strip()), None)
        if idx_sig is None:
            return linea, idx

        m_desp = PATRON_ACOTACION_COMPUESTA_DESPRENDIDA.match(lineas[idx_sig].strip())
        if not m_desp or any(t.tipo == 'ACOTACION' for t in self.ctx.tokenizar_linea_dialogo(linea)):
            return linea, idx

        s_acc = m_desp.group(1).strip()
        m_sp = re.search(r'^(.*?)\s+y\s+([a-záéíóúñ]+)$', s_acc, re.IGNORECASE)
        if m_sp:
            s_pre, v_hab = m_sp.group(1).strip(), m_sp.group(2).strip()
            menc = self.ctx.dialogo_nlp.buscar_menciones_personajes(s_pre)
            if menc:
                mi, mf, mnom, mpid, _ = menc[0]
                rest = (s_pre[:mi] + s_pre[mf:]).strip(", ").strip()
                acot_u = f"—{v_hab} {mnom}, {rest}." if rest else f"—{v_hab} {mnom}."
            else:
                acot_u = f"—{v_hab} {s_pre}."
            return f"{linea.rstrip()} {acot_u}", idx_sig

        return linea, idx

    def procesar_coro_transeuntes(
        self,
        linea: str,
        idx: int,
        lineas: List[str],
        total_lineas: int,
        estado: Any,
        elementos: List[ElementoTexto]
    ) -> Optional[int]:
        """Detecta y agrupa coros de voces al pasar según el contexto previo."""
        if not (estado.ultimo_parrafo_narrativo and PATRON_CONTEXTO_CORO_TRANSEUNTES.search(estado.ultimo_parrafo_narrativo)):
            return None

        toks_c = self.ctx.tokenizar_linea_dialogo(linea)
        if any(t.tipo == 'ACOTACION' and self.resolver_acotacion_dialogo(t.contenido)[1] for t in toks_c) or '⟦H:' in linea or len(linea) > 80:
            return None

        v_coro = [linea.strip()]
        k_c = idx + 1
        while k_c < total_lineas:
            ls = lineas[k_c].strip()
            if not ls:
                k_c += 1
                continue
            if not ls.startswith(("—", "--")) or '⟦H:' in ls or len(ls) > 80:
                break
            if any(t.tipo == 'ACOTACION' and self.resolver_acotacion_dialogo(t.contenido)[1] for t in self.ctx.tokenizar_linea_dialogo(ls)):
                break
            v_coro.append(ls)
            k_c += 1

        if len(v_coro) >= 2:
            lineas_v_html = "\n".join(f'    <p class="coro-voz">{v}</p>' for v in v_coro)
            html_coro = f'<div class="fx-coro-voces">\n    <div class="coro-etiqueta">Voces al pasar</div>\n{lineas_v_html}\n</div>'
            elementos.append(ElementoTexto(tipo="coro_voces", contenido_raw="\n".join(v_coro), contenido_html=html_coro, metadata={"es_coro_voces": True}))
            estado.ultimo_parrafo_narrativo = html_coro
            return k_c

        return None

