"""
core/parser_texto.py - Fachada Orquestadora de Parseo Léxico-Literario (<= 350 LOC).
"""

import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from core.auditoria_hooks import marcar_audit_elem
from core.nlp_dialogo import GestorDialogoNLP, TokenDialogo
from core.nlp_pensamientos_y_cajas import GestorPensamientosYCajasNLP

from core.parser_bloques_estructurales import EstadoLoopCapitulo, ProcesadorBloquesEstructurales
from core.parser_dialogo_acotacion import ResolvedorAcotaciones
from core.parser_dialogo_atribucion import es_item_lista_no_dialogo, normalizar_linea_dialogo_comillas
from core.parser_dialogo_linea import ProcesadorLineaDialogo
from core.parser_entidades_badges import GestorEntidadesBadges
from core.parser_formato_epico import FormateadorEpico
from core.parser_narrativa_pensamientos import ProcesadorNarrativaPensamientos
from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos
from core.repositorio_io import leer_json_sin_lock
from core.sanitizador_html_css import validar_tema_caja_especial
from core.seguridad_rutas import RutaInseguraError, resolver_directorio_novela, sanitizar_slug
from core.parser_preprocesador import (
    compilar_patrones_lexico_parser,
    preprocesar_texto_capitulo,
    resetear_estado_parser,
)

# Re-exportar modelos y constantes para consumidores externos
from core.parser_modelos import *

logger = logging.getLogger("NovelaViva.ParserTexto")


def _resolver_tema_cajas_novela(
    db_sitios_y_sistemas: Optional[Dict[str, Any]],
    slug: Optional[str],
    biblioteca_path: Optional[Path],
) -> str:
    """Resuelve tema_cajas desde el dict en memoria o leyendo metadata.json sin mutar db_sitios."""
    if isinstance(db_sitios_y_sistemas, dict) and db_sitios_y_sistemas.get("tema_cajas"):
        return validar_tema_caja_especial(db_sitios_y_sistemas.get("tema_cajas"), defecto="default")
    if slug and biblioteca_path:
        try:
            novel_dir = resolver_directorio_novela(Path(biblioteca_path), sanitizar_slug(slug), debe_existir=False)
            meta_file = novel_dir / "metadata.json"
            if meta_file.exists():
                meta = leer_json_sin_lock(meta_file, default={})
                if isinstance(meta, dict):
                    return validar_tema_caja_especial(meta.get("tema_cajas"), defecto="default")
        except (RutaInseguraError, OSError, ValueError) as err:
            logger.debug("No se pudo resolver tema_cajas desde metadata (%s): %s", slug, err)
    return "default"


class ParserTexto:
    """Fachada orquestadora del motor de parseo literario, diálogos y cajas estructurales."""

    def __init__(
        self, db_personajes: Dict[str, Any], db_sitios_y_sistemas: Dict[str, Any],
        verbos_dialogo: Dict[str, Any], gestor_ia: Optional[Any] = None,
        slug: Optional[str] = None, biblioteca_path: Optional[Path] = None,
        audit: Optional[Any] = None,
    ) -> None:
        self.db_personajes = db_personajes
        self.db_sitios_y_sistemas = db_sitios_y_sistemas
        self.tema_cajas: str = _resolver_tema_cajas_novela(db_sitios_y_sistemas, slug, biblioteca_path)
        self.verbos_dialogo = verbos_dialogo
        self.gestor_ia = gestor_ia
        self.slug = slug
        self.biblioteca_path = biblioteca_path
        self.audit = audit
        self._ultimo_audit_dialogo: Dict[str, Any] = {}
        self._ultimo_origen_fallback: Optional[Any] = None
        self._ultimo_veto_vocativo: bool = False

        self.dialogo_nlp = GestorDialogoNLP(self.db_personajes, self.verbos_dialogo)
        self.pensamientos_cajas_nlp = GestorPensamientosYCajasNLP(self.db_sitios_y_sistemas)

        self.protagonista_id: Optional[str] = next(
            (pid for pid, p in self.db_personajes.items() if p.get("es_protagonista_1ra_persona") is True), None
        )
        self.mapa_primera_a_tercera = dict(self.verbos_dialogo.get("conversion_primera_a_tercera", {})) or {
            "dije": "dijo", "pregunté": "preguntó", "exclamé": "exclamó",
            "murmuré": "murmuró", "susurré": "susurró", "grité": "gritó", "respondí": "respondió"
        }
        self.ultimo_hablante_por_genero: Dict[str, Optional[str]] = {"M": None, "F": None}

        (
            self._regex_verbos_acotacion,
            self._regex_pronombre_postpuesto,
            self._regex_enclitico_1ra,
            self._regex_verbos_percepcion,
            self.patron_reliquia_universal,
            self.patron_aura_tabu_universal,
        ) = compilar_patrones_lexico_parser(self.verbos_dialogo)

        self.pov_actual_id: Optional[str] = None
        self.hablante_pendiente_intro: Optional[Any] = None
        self.pensador_pendiente_intro: Optional[str] = None
        self.ultimo_hablante_introducido: Optional[Any] = None
        self.consecutivos_narracion: int = 0
        self.ultimo_elemento_narrativo: Optional[ElementoTexto] = None
        self.ultimo_pensador_id: Optional[str] = None
        self.ultimo_hablante_id: Optional[str] = None
        self.personajes_en_escena_actual: Set[str] = set()
        self.personajes_incapacitados_escena: Set[str] = set()
        self.personajes_con_accion_fisica_escena: Set[str] = set()
        self.ultimo_parrafo_mencion: Dict[str, int] = {}
        self.propuestas_fx_emitidas: List[Dict[str, Any]] = []
        self.propuestas_entidades_emitidas: List[Dict[str, Any]] = []
        self.alias_ordenados: List[Tuple[str, str, Dict[str, Any]]] = []
        self.ultimos_tokens: List[TokenDialogo] = []
        self.es_tier_gemini: bool = False
        self._capitulos_parseados: int = 0

        self.badger = GestorEntidadesBadges(self)
        self.epico = FormateadorEpico(self)
        self.acotaciones = ResolvedorAcotaciones(self)
        self.dialogo_linea = ProcesadorLineaDialogo(self)
        self.bloques = ProcesadorBloquesEstructurales(self)
        self.narrativa = ProcesadorNarrativaPensamientos(self)
        self._preparar_alias_personajes()

    # Delegaciones transparentes
    def _preparar_alias_personajes(self) -> None: self.badger.preparar_alias_personajes()
    def _esta_dentro_de_badge(self, texto: str, ini: int, fin: int) -> bool: return self.badger.esta_dentro_de_badge(texto, ini, fin)
    def _obtener_clase_css_personaje(self, pid: str) -> str: return self.badger.obtener_clase_css_personaje(pid)
    def generar_badge_personaje(self, pid: str) -> str: return self.badger.generar_badge_personaje(pid)
    def generar_badge_pensamiento(self, pid: str) -> str: return self.badger.generar_badge_pensamiento(pid)
    def resolver_entidad_por_nombre_o_fuzzy(self, n: str) -> Optional[str]: return self.badger.resolver_entidad_por_nombre_o_fuzzy(n)
    def _registrar_propuesta_fx(self, p: Dict[str, Any]) -> None: self.badger.registrar_propuesta_fx(p)
    def _registrar_propuesta_entidad(self, p: Dict[str, Any]) -> None: self.badger.registrar_propuesta_entidad(p)
    def _formatear_aura_tabu_y_reliquias(self, t: str) -> str: return self.epico.formatear_aura_tabu_y_reliquias(t)
    def _renderizar_bloque_emocional_epico(self, t: str, ef: str = "revelacion", es_inline: bool = False) -> str: return FormateadorEpico.renderizar_bloque_emocional_epico(t, ef, es_inline)
    def _formatear_titulos_obras(self, t: str) -> str: return self.epico.formatear_titulos_obras(t)
    def _formatear_rangos_poder(self, t: str) -> str: return FormateadorEpico.formatear_rangos_poder(t)
    def _es_revelacion_epica_determinista(self, linea: str, contexto_previo: str, contexto_posterior: str = "") -> Optional[str]: return self.epico.es_revelacion_epica_determinista(linea, contexto_previo, contexto_posterior)
    def normalizar_guiones(self, t: str) -> str: return self.epico.normalizar_guiones(t)
    def _estructurar_portadas_libro(self, elems: List[ElementoTexto]) -> List[ElementoTexto]: return self.epico.estructurar_portadas_libro(elems)
    def resolver_acotacion_dialogo(self, acot: str, hablante_previo: Optional[str] = None, hablante_override: Optional[str] = None) -> Tuple[str, Optional[str]]: return self.acotaciones.resolver_acotacion_dialogo(acot, hablante_previo, hablante_override=hablante_override)
    def _extraer_hablante_introduccion_dos_puntos(self, l: str) -> Optional[Tuple[str, str]]: return self.dialogo_linea.extraer_hablante_introduccion_dos_puntos(l)
    def construir_html_dialogo(self, toks: List[TokenDialogo], pid: Optional[str]) -> str: return self.dialogo_linea.construir_html_dialogo(toks, pid)
    def procesar_linea_dialogo(self, linea: str, linea_siguiente: Optional[str] = None) -> Tuple[str, Optional[str]]: return self.dialogo_linea.procesar_linea_dialogo(linea, linea_siguiente)
    def detectar_caja_especial(self, texto: str) -> Optional[Tuple[str, str]]: return self.pensamientos_cajas_nlp.detectar_caja_especial(texto, generador_badge_fn=self.generar_badge_personaje)
    def _detectar_caja_estructural_universal(self, la: str, ls: List[str]) -> Optional[Tuple[str, int]]: return self.pensamientos_cajas_nlp.detectar_caja_estructural_universal(la, ls)
    def tokenizar_linea_dialogo(self, l: str) -> List[TokenDialogo]: return self.dialogo_nlp.tokenizar_linea_dialogo(l)
    def procesar_pensamientos(self, t: str, pov_actual_id: Optional[str] = None) -> str: return self.pensamientos_cajas_nlp.procesar_pensamientos(t, pov_actual_id=pov_actual_id, es_tier_gemini=self.es_tier_gemini)
    def registrar_hablante(self, pid: str, texto_habla: Optional[str] = None) -> None: self.dialogo_nlp.registrar_hablante(pid, texto_habla=texto_habla)
    def resolver_hablante_ping_pong(self) -> Optional[str]: return self.dialogo_nlp.resolver_hablante_ping_pong()
    def _es_objeto_preposicional(self, t: str, ini: int, fin: Optional[int] = None) -> bool: return self.dialogo_nlp.es_objeto_preposicional(t, ini, fin)
    def _buscar_menciones_personajes(self, t: str) -> List[Tuple[int, int, str, str, bool]]: return self.dialogo_nlp.buscar_menciones_personajes(t)

    def reiniciar_cola_ping_pong(self, reset_interlocutores: bool = False) -> None:
        self.dialogo_nlp.reiniciar_cola_ping_pong(reset_interlocutores=reset_interlocutores)
        self.consecutivos_narracion = 0
        self.hablante_pendiente_intro = self.ultimo_hablante_introducido = None
        self.ultimo_pensador_id = self.ultimo_hablante_id = None
        if reset_interlocutores:
            self.pov_actual_id = None
            self.personajes_en_escena_actual.clear()
            self.personajes_incapacitados_escena.clear()
            self.personajes_con_accion_fisica_escena.clear()

    def _preprocesar_texto(self, texto_crudo: str) -> str:
        """Sanitiza ruido de OCR, traduce si es inglés y normaliza propuestas y guiones."""
        return preprocesar_texto_capitulo(self, texto_crudo)

    def parsear_capitulo(self, texto_crudo: str, es_tier_gemini: Optional[bool] = None) -> List[ElementoTexto]:
        """Analiza el capítulo completo garantizando 100% de preservación de texto."""
        if not texto_crudo or not texto_crudo.strip():
            return []

        resetear_estado_parser(self, preservar_contexto_inicial=(self._capitulos_parseados == 0))
        self._capitulos_parseados += 1

        if es_tier_gemini is not None:
            self.es_tier_gemini = es_tier_gemini
        elif any(k in texto_crudo for k in ("⟦PROPUESTA_", "⟦H:", "⟦FX:")):
            self.es_tier_gemini = True

        texto_segmentado = self._preprocesar_texto(texto_crudo)
        texto_normalizado = self.normalizar_guiones(texto_segmentado)

        lineas: List[str] = []
        for l in texto_normalizado.splitlines():
            l_strip = l.strip()
            if not l_strip:
                continue
            if re.match(r'^[.!?—,;:*]+$', l_strip) and l_strip not in ('***', '——', '---', '...', '…', '. . .') and not re.match(r'^—\s*[¿?¡!…\.]+\s*$', l_strip):
                continue
            if l_strip.startswith('—'):
                if l_strip.endswith('</em>') and l_strip.count('</em>') > l_strip.count('<em>'):
                    l = re.sub(r'</em>\s*$', '', l_strip)
                elif l_strip.endswith('*') and not l_strip.endswith('***'):
                    l = re.sub(r'(?<=\S)(?<!\*)\*(?!\*)\s*$', '', l_strip)
            lineas.append(l)

        elementos: List[ElementoTexto] = []
        estado = EstadoLoopCapitulo()
        idx, total_lineas = 0, len(lineas)

        while idx < total_lineas:
            linea = lineas[idx].strip()
            if not linea:
                idx += 1
                continue

            if linea.startswith('<p class="fx-onomatopeya">'):
                m_ono = re.match(r'^<p class="fx-onomatopeya">(.*?)</p>$', linea, re.DOTALL | re.IGNORECASE)
                if m_ono:
                    inner = m_ono.group(1).strip()
                    if inner.startswith(("—", "--")) or re.match(r'^(?:Gak|Gurk|Urgh|Ugh|Khh|Guh|Haa|Gasp)\b', inner, re.IGNORECASE):
                        linea = inner if inner.startswith(("—", "--")) else f"—{inner}"

            m_fx = re.match(r'^(?:—|--)\s*(?:Gurk|Crack|Shing|Gasp|¡CRACK!|¡SHING!|¡GASP!|Gasp\b|¡Ay!|Ugh|Oof)[\.!\?]*\s*$', linea, re.IGNORECASE)
            if m_fx:
                elementos.append(ElementoTexto(tipo="parrafo", contenido_raw=linea, contenido_html=f'<p class="fx-onomatopeya">{linea}</p>', metadata={"es_onomatopeya": True}))
                estado.ultimo_parrafo_narrativo = linea
                idx += 1
                continue

            nuevo_idx = self.bloques.intentar_procesar_bloque(linea, idx, lineas, elementos, estado)
            if nuevo_idx is not None:
                idx = nuevo_idx
                continue

            # Diálogos con em-dash (—) o con marcador IA inicial (⟦H:Personaje⟧ — o «/\"/“)
            m_tag_pre = re.match(r'^((?:⟦H:[^⟧]+⟧\s*)+)', linea)
            tag_pre = m_tag_pre.group(1).strip() if m_tag_pre else ""
            linea_sin_marc = re.sub(r'^(?:⟦[HP]:[^⟧]+⟧\s*)+', '', linea).strip()
            es_linea_dialogo = linea_sin_marc.startswith(('—', '--'))
            if es_linea_dialogo and not tag_pre and es_item_lista_no_dialogo(linea_sin_marc):
                es_linea_dialogo = False

            if not es_linea_dialogo:
                linea_q = normalizar_linea_dialogo_comillas(
                    linea_sin_marc,
                    tag_pre,
                    self._regex_verbos_acotacion,
                    self._regex_verbos_percepcion,
                    self.dialogo_nlp.es_texto_acotacion,
                )
                if linea_q is not None:
                    linea = linea_q
                    es_linea_dialogo = True
                else:
                    linea = re.sub(r'⟦H:[^⟧]+⟧\s*', '', linea)
            else:
                m_marcador_ini = re.match(r'^(⟦H:[^⟧]+⟧)\s*(?:—|--)\s*', linea)
                if m_marcador_ini:
                    linea = re.sub(r'^(⟦H:[^⟧]+⟧)\s*(?:—|--)\s*', r'—\1 ', linea)

            if es_linea_dialogo and (linea.startswith("—") or linea.startswith("--")):
                linea, idx = self.acotaciones.rescatar_acotacion_compuesta_desprendida(linea, idx, lineas, total_lineas)
                idx_coro = self.acotaciones.procesar_coro_transeuntes(linea, idx, lineas, total_lineas, estado, elementos)
                if idx_coro is not None:
                    idx = idx_coro
                    continue

                if "<em>" in linea:
                    m_dial_em = re.match(r'^(—[\s\S]+?(?:[.!?…»”"]|—\s*[a-záéíóúñA-ZÁÉÍÓÚÑ\s,]+[.!?]))\s+(<em>[\s\S]+?</em>)(?:\s+([\s\S]+))?$', linea)
                    if m_dial_em:
                        inner = re.sub(r'<[^>]+>', '', m_dial_em.group(2)).strip()
                        if len(inner.split()) >= 3 or any(p in inner for p in ('¿', '?', '¡', '!', '…')) or inner.endswith(('.', '!', '?')):
                            linea_dial, linea_em, linea_trail = m_dial_em.group(1).strip(), m_dial_em.group(2).strip(), (m_dial_em.group(3) or "").strip()
                            m_cog = re.match(r'^\s*,?\s*(?:pens[oó]|reflexion[oó]|medit[oó]|cavil[oó]|se\s+dijo|se\s+pregunt[oó])\s+[^.!?]+\.', linea_trail, re.IGNORECASE)
                            if m_cog:
                                linea_em = f"{linea_em} {m_cog.group(0).strip()}"
                                linea_trail = linea_trail[m_cog.end():].strip()
                            linea = linea_dial
                            lineas.insert(idx + 1, linea_em)
                            if linea_trail:
                                lineas.insert(idx + 2, linea_trail)
                            total_lineas = len(lineas)

                linea_sig_raw = next((lineas[k].strip() for k in range(idx + 1, total_lineas) if lineas[k].strip()), "")
                pov_antes_dial = self.pov_actual_id
                self._ultimo_audit_dialogo = {}
                linea_dialogo, hablante_id = self.procesar_linea_dialogo(linea, linea_siguiente=linea_sig_raw)
                tokens_linea = list(self.ultimos_tokens) if self.ultimos_tokens else self.tokenizar_linea_dialogo(linea)

                # Reacciones mudas y acotaciones puras
                t_hablas = [t.contenido for t in tokens_linea if t.tipo == 'HABLA']
                t_habla_limpio = "".join(t_hablas).strip()
                if not re.search(r'[a-zA-Z0-9]', t_habla_limpio):
                    if t_habla_limpio and re.match(r'^[¿?¡!…\.\s]+$', t_habla_limpio):
                        for t in tokens_linea:
                            if t.tipo == 'HABLA':
                                t.contenido = f'<span class="fx-reaccion-muda">{t.contenido}</span>'
                    elif not any(t.tipo == 'ACOTACION' for t in tokens_linea):
                        logger.debug(f"Omitiendo línea de diálogo sin contenido ni acotación: {linea[:60]}")
                        idx += 1
                        continue

                tokens_dialogo = [t for t in tokens_linea if t.tipo in ('HABLA', 'ACOTACION')]
                narraciones_continuas = [t.contenido for t in tokens_linea if t.tipo == 'NARRACION_CONTINUA']
                html_dialogo = self.construir_html_dialogo(tokens_dialogo, hablante_id)

                css_alias = self._obtener_clase_css_personaje(hablante_id) if (hablante_id and hablante_id != "__ROL_ANONIMO__") else ""
                meta_dial = {"es_dialogo": True, "tokens": tokens_dialogo, "css_alias": css_alias}
                if hablante_id == "__ROL_ANONIMO__":
                    meta_dial["es_rol_anonimo"] = True
                elem_dial = ElementoTexto(
                    tipo="dialogo",
                    contenido_raw=linea,
                    contenido_html=f'<p class="linea-dialogo">{html_dialogo}</p>',
                    personaje_id=hablante_id if hablante_id != "__ROL_ANONIMO__" else None,
                    metadata=meta_dial,
                    tokens=tokens_dialogo
                )
                if self.audit and getattr(self.audit, "habilitado", False):
                    marcar_audit_elem(elem_dial, audit=self.audit, tipo_inicial="dialogo", pov_antes=pov_antes_dial, pov_despues=self.pov_actual_id, interlocutores_activos=tuple(self.dialogo_nlp.interlocutores_activos), **self._ultimo_audit_dialogo)
                elementos.append(elem_dial)
                self.consecutivos_narracion = 0
                self.ultimo_pensador_id = self.hablante_pendiente_intro = self.ultimo_hablante_introducido = None
                estado.total_parrafos_emitidos += 1

                if narraciones_continuas:
                    pov_narr = hablante_id if (hablante_id and hablante_id != "__ROL_ANONIMO__") else self.pov_actual_id
                    for narr_texto in narraciones_continuas:
                        intro_narr = self.dialogo_nlp.detectar_introduccion_habla(narr_texto, pov_actual_id=pov_narr)
                        if intro_narr:
                            self.hablante_pendiente_intro = self.ultimo_hablante_introducido = intro_narr
                        narr_proc = self.procesar_pensamientos(narr_texto, pov_actual_id=pov_narr)
                        elementos.append(ElementoTexto(tipo="parrafo", contenido_raw=narr_texto, contenido_html=f'<p>{narr_proc}</p>', metadata={"es_narracion": True}))
                        estado.total_parrafos_emitidos += 1
                    self.consecutivos_narracion += len(narraciones_continuas)
                    estado.ultimo_parrafo_narrativo = narraciones_continuas[-1]
                else:
                    self.ultimo_elemento_narrativo = None
                    estado.ultimo_parrafo_narrativo = linea

                idx += 1
                continue

            idx = self.narrativa.procesar_parrafo_narrativo(linea, idx, lineas, elementos, estado)

        return self._estructurar_portadas_libro(elementos)
