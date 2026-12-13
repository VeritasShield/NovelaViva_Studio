"""
core/parser_bloques_estructurales.py - Despacho de etiquetas HTML, títulos, separadores, cajas de sistema y dogmas.
"""

import logging
import re
from dataclasses import dataclass, field
from typing import Any, List, Optional, Set

from core.parser_modelos import (
    ElementoTexto,
    PATRON_INSTITUCION_UNIVERSAL,
    PATRON_REGISTRO_DECLAMATORIO_UNIVERSAL
)
from core.caja_especial_formato import normalizar_html_caja_especial
from core.fx_bloque_climax import es_linea_fx_bloque
from core.nota_editor_formato import construir_html_nota_editor, extraer_cabecera_nota_editor
from core.sanitizador_html_css import escapar_html

logger = logging.getLogger("NovelaViva.ParserBloquesEstructurales")


@dataclass
class EstadoLoopCapitulo:
    """Estado mutable del bucle de parseo de capítulos."""
    ultimo_parrafo_narrativo: str = ""
    contador_notas_editor: int = 0
    indice_ultimo_parrafo_editor_note: int = -999
    total_parrafos_emitidos: int = 0
    sitios_subtitulados: Set[str] = field(default_factory=set)
    sitios_ya_presentados_en_escena: Set[str] = field(default_factory=set)


class ProcesadorBloquesEstructurales:
    """Extrae y estructura bloques contenedores HTML, separadores, encabezados y cajas de lore."""

    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx

    def intentar_procesar_bloque(
        self,
        linea: str,
        idx: int,
        lineas: List[str],
        elementos: List[ElementoTexto],
        estado: EstadoLoopCapitulo
    ) -> Optional[int]:
        """
        Intenta procesar la línea como un bloque estructural o contenedor.
        Si coincide, agrega el ElementoTexto a 'elementos' y retorna el siguiente índice (idx).
        Si no coincide, retorna None para continuar el flujo normal.
        """
        total_lineas = len(lineas)

        # 1. Elementos HTML ya estructurados
        if linea.startswith("<h1"):
            self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
            if any(e.tipo == "h1" for e in elementos):
                return idx + 1
            tit_limpio = re.sub(r'<[^>]+>', '', linea).strip()
            elementos.append(ElementoTexto(tipo="h1", contenido_raw=linea, contenido_html=linea, metadata={"titulo": tit_limpio}))
            return idx + 1

        if linea.startswith("<h2") or linea.startswith("<h3"):
            self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
            elementos.append(ElementoTexto(tipo="h2" if linea.startswith("<h2") else "h3", contenido_raw=linea, contenido_html=linea))
            return idx + 1

        if es_linea_fx_bloque(linea):
            self.ctx.consecutivos_narracion += 1
            elementos.append(ElementoTexto(tipo="html_bloque", contenido_raw=linea, contenido_html=linea))
            return idx + 1

        if linea.startswith("<div") or linea.startswith("<figure"):
            if "separador-escena" in linea:
                self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
            else:
                self.ctx.consecutivos_narracion += 1
            tag_nombre = "div" if linea.startswith("<div") else "figure"
            tag_cierre = f"</{tag_nombre}>"
            re_open = re.compile(rf'<{tag_nombre}\b', re.IGNORECASE)
            re_close = re.compile(rf'</{tag_nombre}>', re.IGNORECASE)
            bloque_html_lineas = [linea]
            profundidad = len(re_open.findall(linea)) - len(re_close.findall(linea))
            curr = idx + 1
            while profundidad > 0 and curr < total_lineas:
                siguiente = lineas[curr]
                bloque_html_lineas.append(siguiente)
                profundidad += len(re_open.findall(siguiente)) - len(re_close.findall(siguiente))
                curr += 1
            html_completo = "\n".join(bloque_html_lineas)

            m_acot_colosal = re.search(r'</(?:div|figure)>\s*—([^<\n]+)$', html_completo)
            if m_acot_colosal:
                texto_acot_colosal = m_acot_colosal.group(1).strip()
                html_completo = re.sub(r'(</(?:div|figure)>)\s*—[^<\n]+$', r'\1', html_completo)
                menciones_acot = self.ctx.dialogo_nlp.buscar_menciones_personajes(texto_acot_colosal)
                if menciones_acot:
                    self.ctx.dialogo_nlp.ultimo_hablante = menciones_acot[0][3]
                    self.ctx.pov_actual_id = menciones_acot[0][3]

            if linea.startswith("<figure") and "<figcaption>" not in html_completo and "vineta-solo-imagen" not in html_completo:
                sig_post_fig = next((lineas[k].strip() for k in range(curr, total_lineas) if lineas[k].strip()), "")
                if re.match(
                    r'^(?:Poco\s+despu[eé]s\s+de\s+que\s+la\s+(?:silueta|figura)\s+de\b|Mientras\s+tanto\b|Al\s+mismo\s+tiempo\b|En\s+otro\s+lugar\b)',
                    sig_post_fig,
                    re.IGNORECASE
                ):
                    self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
                    elementos.append(ElementoTexto(
                        tipo="separador",
                        contenido_raw="***",
                        contenido_html='<div class="separador-escena">✦ ✦ ✦</div>'
                    ))
                return curr

            if "editor-note" in html_completo:
                max_notas = 2
                if hasattr(self.ctx, "gestor_ia") and self.ctx.gestor_ia:
                    cfg_ia = getattr(self.ctx.gestor_ia, "config", None) or getattr(self.ctx.gestor_ia, "ia_config", None)
                    if isinstance(cfg_ia, dict):
                        max_notas = cfg_ia.get("compilador", {}).get("max_notas_editor_por_capitulo", 2)

                distancia = estado.total_parrafos_emitidos - estado.indice_ultimo_parrafo_editor_note
                if estado.contador_notas_editor >= max_notas or distancia < 8:
                    return curr

                emoji_nota, texto_nota = extraer_cabecera_nota_editor(html_completo)

                oraciones_nota = [o.strip() for o in re.split(r'(?<=[.!?])\s+', texto_nota) if o.strip()]
                if len(oraciones_nota) > 1:
                    primera = oraciones_nota[0]
                    texto_nota_puro = f"{primera} {oraciones_nota[1]}" if len(primera.split()) <= 3 else primera
                else:
                    texto_nota_puro = texto_nota
                if not texto_nota_puro:
                    return curr

                if re.search(r'\b(?:¡?no\s+se\s+pierdan|qu[eé]\s+pasar[aá]|desc[uú]brelo|en\s+el\s+pr[oó]ximo\s+cap[íi]tulo|stay\s+tuned)\b', texto_nota_puro, re.IGNORECASE):
                    return curr

                html_completo = construir_html_nota_editor(emoji_nota, texto_nota_puro)
                estado.contador_notas_editor += 1
                estado.indice_ultimo_parrafo_editor_note = estado.total_parrafos_emitidos

            # Leyes de Escala Tipográfica y Filtros Anti-Eco en bloques de impacto crudos
            if "fx-impacto" in html_completo:
                texto_puro_impacto = re.sub(r'<[^>]+>', '', html_completo).strip()
                tokens_echo = re.findall(r'[a-zA-ZáéíóúñÁÉÍÓÚÑ]+', texto_puro_impacto.lower())
                texto_previo = estado.ultimo_parrafo_narrativo or ""
                tokens_previos = re.findall(r'[a-zA-ZáéíóúñÁÉÍÓÚÑ]+', texto_previo.lower())

                # Ley 3: Filtro Anti-Eco
                if len(tokens_echo) >= 2 and tokens_previos and " ".join(tokens_echo) in " ".join(tokens_previos):
                    return curr

                # Ley 1: Prohibición absoluta de escalas gigantes en pensamientos internos
                es_pensamiento_interno = (
                    "<em>" in html_completo or
                    bool(re.search(r'\b(?:quiero\s+decir|es\s+decir|para\s+(?:sus|mis)\s+adentros)\b', texto_puro_impacto, re.IGNORECASE))
                )
                if es_pensamiento_interno:
                    m_em = re.search(r'<em>([\s\S]*?)</em>', html_completo)
                    texto_pensamiento = m_em.group(1).strip() if m_em else texto_puro_impacto
                    inline_efecto = "fx-grito" if ("fx-grito" in html_completo or "fx-temblor" in html_completo) else ("fx-luz" if "fx-luz" in html_completo else "")
                    cuerpo_em = f'<span class="{inline_efecto}">{texto_pensamiento}</span>' if inline_efecto else texto_pensamiento
                    pensador_id = self.ctx.pov_actual_id or self.ctx.ultimo_pensador_id
                    badge_html = self.ctx.generar_badge_pensamiento(pensador_id) if pensador_id else ""
                    prefix = f"{badge_html} " if badge_html else ""
                    elementos.append(ElementoTexto(
                        tipo="parrafo",
                        contenido_raw=texto_puro_impacto,
                        contenido_html=f'<p>{prefix}<em>{cuerpo_em}</em></p>',
                        metadata={"es_narracion": True, "pensador_id": pensador_id}
                    ))
                    estado.total_parrafos_emitidos += 1
                    self.ctx.ultimo_pensador_id = pensador_id
                    estado.ultimo_parrafo_narrativo = texto_puro_impacto
                    return curr

                palabras_impacto = texto_puro_impacto.split()
                if len(palabras_impacto) >= 23:
                    if "escala-solemne" not in html_completo:
                        html_completo = re.sub(r'class="([^"]*fx-impacto[^"]*)"', r'class="\1 escala-solemne"', html_completo)
                    elementos.append(ElementoTexto(tipo="html_bloque", contenido_raw=html_completo, contenido_html=html_completo))
                    estado.total_parrafos_emitidos += 1
                    estado.ultimo_parrafo_narrativo = texto_puro_impacto
                    return curr

                # Ley 2: Límites de longitud para .escala-colosal y .escala-rugido
                if ("escala-colosal" in html_completo or "escala-rugido" in html_completo) and (len(palabras_impacto) > 5 or len(texto_puro_impacto) > 35):
                    elementos.append(ElementoTexto(tipo="parrafo", contenido_raw=html_completo, contenido_html=f'<p>{texto_puro_impacto}</p>', metadata={"es_narracion": True}))
                    estado.total_parrafos_emitidos += 1
                    estado.ultimo_parrafo_narrativo = texto_puro_impacto
                    return curr

                # Ley 4: Respeto al contexto acústico de calma / voz baja
                patron_acustica_calma = re.compile(r'\b(tono\s+bajo|voz\s+baja|voz\s+pausada|susurr[oó]|murmur[oó]|con\s+calma|tono\s+suave)\b', re.IGNORECASE)
                lineas_proximas = [lineas[k].strip() for k in range(curr, min(total_lineas, curr + 3)) if lineas[k].strip()]
                if (patron_acustica_calma.search(texto_previo) or patron_acustica_calma.search(" ".join(lineas_proximas))) and not PATRON_REGISTRO_DECLAMATORIO_UNIVERSAL.search(texto_puro_impacto):
                    elementos.append(ElementoTexto(tipo="parrafo", contenido_raw=html_completo, contenido_html=f'<p>{texto_puro_impacto}</p>', metadata={"es_narracion": True}))
                    estado.total_parrafos_emitidos += 1
                    estado.ultimo_parrafo_narrativo = texto_puro_impacto
                    return curr

            html_completo = normalizar_html_caja_especial(
                html_completo,
                tema_novela=getattr(self.ctx, "tema_cajas", "default"),
            )
            elementos.append(ElementoTexto(tipo="html_bloque", contenido_raw="\n".join(bloque_html_lineas), contenido_html=html_completo))
            return curr

        # 1.5. Bloques de clímax emocional con marcadores IA
        m_epico_ini = re.match(r'^⟦E:(Revelacion|Sangre|Locura)⟧\s*(.*)$', linea, re.IGNORECASE)
        if m_epico_ini:
            return self.ctx.epico.procesar_bloque_epico_marcador(
                linea, idx, lineas, total_lineas, elementos, estado, m_epico_ini
            )

        # 2. Separador de escena
        if re.match(r'^(?:\*\*\*|\-\-\-|\*\s\*\s\*|\=\=\=|——|<hr\s*/?>|\.{3,}|\.\s\.\s\.|…)$', linea, re.IGNORECASE):
            self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
            sitios_cfg = self.ctx.db_sitios_y_sistemas.get("sitios", {})
            subtitulo_encontrado: Optional[str] = None
            parrafos_narrativos_proximos: List[str] = []
            for k in range(idx + 1, min(total_lineas, idx + 8)):
                cand = lineas[k].strip()
                if not cand or cand.startswith(('—', '--', '***', '——', '---', '...', '…', '<h', '<div')):
                    continue
                cand_sin_marcador = re.sub(r'^(?:⟦[HP]:[^⟧]+⟧\s*)+', '', cand).strip()
                if cand_sin_marcador.startswith(('—', '--')):
                    continue
                parrafos_narrativos_proximos.append(cand)
                if len(parrafos_narrativos_proximos) >= 2:
                    break
            contexto_proximo = " ".join(parrafos_narrativos_proximos).lower()
            for sid, sdata in sitios_cfg.items():
                subt = sdata.get("subtitulo_escena")
                if not subt:
                    continue
                nombres = sdata.get("nombres_clave", [])
                if any(re.search(rf'(?<!\buna\s)(?<!\bun\s)\b{re.escape(k.lower())}\b', contexto_proximo) for k in nombres):
                    subtitulo_encontrado = subt
                    estado.sitios_subtitulados.add(sid)
                    break

            if subtitulo_encontrado:
                html_separador = f'<h2>{escapar_html(subtitulo_encontrado)}</h2>\n\n<hr style="border-color: rgba(255,255,255,0.1); margin: 2rem 0;">'
            else:
                html_separador = '<div class="separador-escena">✦ ✦ ✦</div>'

            estado.sitios_ya_presentados_en_escena.clear()
            elementos.append(ElementoTexto(tipo="separador", contenido_raw=linea, contenido_html=html_separador))
            return idx + 1

        # 3. Títulos principales y subtítulos
        patron_cap = r'^(?:(?:#{1,6}\s*)?(?:CAP[ÍI]TULO|Cap[íi]tulo)\s+\d+.*|#\s+(.+))$'
        if re.match(patron_cap, linea, re.IGNORECASE):
            self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
            estado.sitios_ya_presentados_en_escena.clear()
            if any(e.tipo == "h1" for e in elementos):
                return idx + 1
            titulo_texto = re.sub(r'^#{1,6}\s*', '', linea).strip()
            elementos.append(ElementoTexto(tipo="h1", contenido_raw=linea, contenido_html=f'<h1>{escapar_html(titulo_texto)}</h1>', metadata={"titulo": titulo_texto}))
            return idx + 1

        if linea.startswith("## ") or linea.startswith("### "):
            self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
            estado.sitios_ya_presentados_en_escena.clear()
            es_h2 = linea.startswith("## ")
            t_tag = "h2" if es_h2 else "h3"
            t_txt = linea[3 if es_h2 else 4:].strip()
            elementos.append(ElementoTexto(tipo=t_tag, contenido_raw=linea, contenido_html=f'<{t_tag}>{escapar_html(t_txt)}</{t_tag}>'))
            return idx + 1

        # 4. Extracción de cajas especiales configuradas
        caja_detectada = self.ctx.detectar_caja_especial(linea)
        if caja_detectada:
            self.ctx.consecutivos_narracion += 1
            tipo_caja, html_caja = caja_detectada
            html_caja = normalizar_html_caja_especial(
                html_caja,
                tema_novela=getattr(self.ctx, "tema_cajas", "default"),
            )
            elementos.append(ElementoTexto(tipo="caja_sistema", contenido_raw=linea, contenido_html=html_caja))
            return idx + 1

        # 5. Extracción estructural universal de cajas de lore / enumeraciones (.special-box)
        caja_estructural = self.ctx._detectar_caja_estructural_universal(linea, lineas[idx + 1:min(total_lineas, idx + 10)])
        if caja_estructural:
            self.ctx.consecutivos_narracion += 1
            html_caja, lineas_consumidas = caja_estructural
            html_caja = normalizar_html_caja_especial(
                html_caja,
                tema_novela=getattr(self.ctx, "tema_cajas", "default"),
            )
            elementos.append(ElementoTexto(tipo="caja_sistema", contenido_raw=linea, contenido_html=html_caja))
            return idx + 1 + lineas_consumidas

        # 5.5. Revelación épica determinista sin marcador IA
        lineas_lookahead_epico = [lineas[k].strip() for k in range(idx + 1, min(total_lineas, idx + 4)) if lineas[k].strip()]
        ctx_posterior_epico = " ".join(lineas_lookahead_epico)
        tipo_epico_det = self.ctx._es_revelacion_epica_determinista(linea, estado.ultimo_parrafo_narrativo, contexto_posterior=ctx_posterior_epico)
        if tipo_epico_det:
            self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
            html_epico = self.ctx._renderizar_bloque_emocional_epico(linea, tipo_epico_det)
            elementos.append(ElementoTexto(
                tipo="parrafo",
                contenido_raw=linea,
                contenido_html=html_epico,
                metadata={"es_bloque_epico": True, "tipo_epico": tipo_epico_det}
            ))
            estado.ultimo_parrafo_narrativo = linea
            return idx + 1

        # 5.6. Detección de Letanía / Dogma Litúrgico tras dos puntos
        linea_sin_em_tags = re.sub(r'</?em>', '', linea).strip()
        es_intro_manchas = bool(re.search(r'\b(?:manchas|gotas|humedad|water\s+stains)\b', linea_sin_em_tags, re.IGNORECASE))
        es_intro_habla = bool(re.search(r'\b(?:dijo|pregunt[oó]|respondi[oó]|musit[oó]|murmur(?:aba|[oó])|exclam[oó]|asinti[oó]|a[ñn]adi[oó]|agreg[oó]|grit[oó]|habl[oó]|susurr[oó]|despu[eé]s|mirando)\b', linea_sin_em_tags, re.IGNORECASE))
        if linea_sin_em_tags.endswith(":") and not es_intro_manchas and not es_intro_habla and not linea.startswith(("<div", "<figure", "<h", "—", "--", "#", "⟦")):
            curr_dogma = idx + 1
            versos_dogma: List[str] = []
            while curr_dogma < total_lineas and len(versos_dogma) < 5:
                l_cand = lineas[curr_dogma].strip()
                if not l_cand:
                    curr_dogma += 1
                    continue
                if "⟦H:" in l_cand or l_cand.startswith(("<div", "<figure", "<h", "—", "--", "#", "***", "“", '"', "«", "'")) or l_cand.endswith(":") or len(l_cand.split()) > 14:
                    break
                versos_dogma.append(l_cand)
                curr_dogma += 1

            if len(versos_dogma) >= 2:
                self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
                intro_html = f'<p>{linea}</p>'
                glifos = ["❖", "☽", "☣", "✦", "⚔", "✧"]
                html_v = [f'  <div class="dogma-verso"><span class="dogma-simbolo">{glifos[iv % len(glifos)]}</span> {self.ctx._formatear_aura_tabu_y_reliquias(PATRON_INSTITUCION_UNIVERSAL.sub(lambda m: f"<strong>{m.group(1)}</strong>", v))}</div>' for iv, v in enumerate(versos_dogma)]
                html_dogma = f'{intro_html}\n<div class="fx-letania-dogma">\n' + "\n".join(html_v) + '\n</div>'
                elementos.append(ElementoTexto(
                    tipo="html_bloque",
                    contenido_raw="\n".join([linea] + versos_dogma),
                    contenido_html=html_dogma,
                    metadata={"es_letania_dogma": True}
                ))
                return curr_dogma

        return None
