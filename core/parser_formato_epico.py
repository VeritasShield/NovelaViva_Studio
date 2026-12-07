"""
core/parser_formato_epico.py - Formateo tipográfico de impacto, auras, rangos, obras y portadas de libros.
"""

import re
from typing import Any, List, Optional

from core.parser_modelos import (
    ElementoTexto,
    PATRON_APODO_AMENAZA,
    PATRON_ARMA_MALDITA_UNIVERSAL,
    PATRON_CONTEXTO_GRABADO_MENTAL,
    PATRON_CONTEXTO_OBRA_LIBRO,
    PATRON_CONTEXTO_RECITACION_UNIVERSAL,
    PATRON_RANGO_PODER,
    PATRON_REGISTRO_DECLAMATORIO_UNIVERSAL,
)
from core.sanitizador_html_css import escapar_html, validar_identificador_css


class FormateadorEpico:
    """Gestiona transformaciones tipográficas de impacto estético y estructuración de bloques épicos."""

    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx

    def formatear_aura_tabu_y_reliquias(self, texto: str) -> str:
        """Formatea reliquias, auras tabú, armas malditas y apodos de amenaza."""
        if not texto:
            return texto
        partes = re.split(r'(<[^>]+>)', texto)
        resultado: List[str] = []
        for p in partes:
            if p.startswith('<') and p.endswith('>'):
                resultado.append(p)
            else:
                pat_rel = getattr(self.ctx, "patron_reliquia_universal", None)
                if pat_rel:
                    p = pat_rel.sub(r'<span class="fx-reliquia-item">\1</span>', p)
                pat_aura = getattr(self.ctx, "patron_aura_tabu_universal", None)
                if pat_aura:
                    p = pat_aura.sub(r'<span class="fx-aura-tabu">\1</span>', p)
                p = PATRON_ARMA_MALDITA_UNIVERSAL.sub(r'<span class="fx-arma-maldita">\1</span>', p)
                p = PATRON_APODO_AMENAZA.sub(r'<span class="fx-apodo-amenaza">«\1»</span>', p)
                resultado.append(p)
        return "".join(resultado)

    @staticmethod
    def renderizar_bloque_emocional_epico(
        texto: str,
        tipo_efecto: str = "revelacion",
        es_inline: bool = False
    ) -> str:
        """Renderiza un bloque HTML visual centrado de impacto (.fx-revelacion) o su versión inline."""
        t_strip = texto.strip()
        t_strip = re.sub(r'^(?:—|--)\s*', '', t_strip).strip()
        t_strip = re.sub(
            r'\s*(?:—|--)\s*(?:señal[oó]|dij[oó]|explic[oó]|añadi[oó]|exclam[oó]|grit[oó]|susurr[oó]|murmur[oó]|rugi[oó]|bram[oó]|pregunt[oó]|respondi[oó]|inquiri[oó])[^—\n]*$',
            '',
            t_strip,
            flags=re.IGNORECASE
        ).strip()
        if not (t_strip.startswith('«') or t_strip.startswith('“') or t_strip.startswith('"')):
            t_strip = f"«{t_strip}»"

        tipo_seguro = validar_identificador_css(tipo_efecto, "revelacion")
        if es_inline:
            return f'<span class="fx-{tipo_seguro}">{t_strip}</span>'

        palabras = t_strip.split()
        escala = "escala-grito escala-solemne" if len(palabras) >= 23 else "escala-grito"

        return (
            f'<div class="fx-impacto {escala}" style="margin: 1.8rem auto; text-align: center;">\n'
            f'    <span class="fx-{tipo_seguro}">{t_strip}</span>\n'
            f'</div>'
        )

    def formatear_titulos_obras(self, texto: str) -> str:
        """Detecta títulos de obras, libros o lenguas en itálica contextuales."""
        if not PATRON_CONTEXTO_OBRA_LIBRO.search(texto):
            return texto

        def _reemplazar_titulo(m: re.Match) -> str:
            t_cand = m.group(1).strip()
            palabras = t_cand.split()
            if 1 <= len(palabras) <= 9 and t_cand[0].isupper():
                if t_cand.endswith('.'):
                    return m.group(0)
                if re.match(r'^(?:Sin\s+duda|Quiz[aá]s|Tal\s+vez|Por\s+supuesto|Al\s+final|De\s+hecho|Efectivamente|Ciertamente|Obviamente)[,\s]', t_cand, re.IGNORECASE):
                    return m.group(0)
                if re.search(r'\b(?:estaba|estaban|era|eran|había|habían|tenía|tenían|fue|fueron|podía|podían|sabía|sabían)\b', t_cand, re.IGNORECASE):
                    return m.group(0)
                if not re.search(r'[¿?¡!]', t_cand) and not re.search(r'\b(?:sé|pienso|siento|debo|tengo|vi|fui|hice|estoy|creo)\b', t_cand, re.IGNORECASE):
                    return f'<span class="fx-titulo-obra">«{t_cand}»</span>'
            return m.group(0)

        texto_mod = re.sub(r'<em>([A-ZÁÉÍÓÚ][^<>\n*«»]{1,80}?)</em>', _reemplazar_titulo, texto)
        texto_mod = re.sub(r'(?<!class="fx-titulo-obra">)«([A-ZÁÉÍÓÚ][^<>\n*«»]{1,80}?)»', _reemplazar_titulo, texto_mod)
        return re.sub(r'(?<!\*)\*([A-ZÁÉÍÓÚ][^*\n«»]{1,80}?)\*(?!\*)', _reemplazar_titulo, texto_mod)

    @staticmethod
    def formatear_rangos_poder(texto: str) -> str:
        """Formatea rangos de poder con la clase .fx-rango-poder."""
        return PATRON_RANGO_PODER.sub(r'<span class="fx-rango-poder">\1</span>', texto)

    def es_revelacion_epica_determinista(
        self,
        linea: str,
        contexto_previo: str,
        contexto_posterior: str = ""
    ) -> Optional[str]:
        """Determina de forma determinista si una línea califica como bloque emocional o revelación sin IA."""
        l_clean = re.sub(r'^(?:—|--|[“"”«»])\s*', '', linea).rstrip('”"»\n').strip()
        if not l_clean or '<em>' in linea or '</em>' in linea:
            return None
        if PATRON_REGISTRO_DECLAMATORIO_UNIVERSAL.search(l_clean) and len(l_clean.split()) >= 23:
            return "revelacion"
        if linea.strip().startswith('—¡'):
            habla_puro = re.sub(r'\s*—[^—]+$', '', l_clean).strip()
            ctx_grabado = f"{contexto_previo} {contexto_posterior}".strip()
            if (
                len(habla_puro.split()) <= 5
                and ctx_grabado
                and PATRON_CONTEXTO_GRABADO_MENTAL.search(ctx_grabado)
                and not re.search(r'\bninguna\s+parte\b', ctx_grabado, re.IGNORECASE)
            ):
                return "sangre"
        return None

    def normalizar_guiones(self, texto: str) -> str:
        """Estandariza los guiones en em-dash (—) preservando listas."""
        lineas = texto.splitlines()
        lineas_normalizadas: List[str] = []
        for linea in lineas:
            linea_limpia = linea.strip()
            if re.match(r'^(?:——|--|\*\*\*|---)\s*$', linea_limpia):
                lineas_normalizadas.append('***')
                continue
            if re.match(r'^-\s+[^:\n]+:\s+', linea_limpia):
                lineas_normalizadas.append(linea)
                continue
            if re.match(r'^(?:--|–)\s*', linea_limpia):
                lineas_normalizadas.append(re.sub(r'^(?:--|–)\s*', '—', linea_limpia))
            elif re.match(r'^—\s*', linea_limpia):
                lineas_normalizadas.append(re.sub(r'^—\s*', '—', linea_limpia))
            elif re.match(r'^-\s*(?:\.\.\.|[¡¿A-ZÁÉÍÓÚ«"\'])', linea_limpia) and not re.search(r':\s+', linea_limpia):
                lineas_normalizadas.append(re.sub(r'^-\s*', '—', linea_limpia))
            else:
                lineas_normalizadas.append(linea)

        resultado = "\n".join(lineas_normalizadas)
        return re.sub(r'[ \t]+[–\-]{1,2}[ \t]+', ' — ', resultado)

    def estructurar_portadas_libro(self, elementos: List[ElementoTexto]) -> List[ElementoTexto]:
        """Detecta revelaciones de portadas de libros y firmas de autor al cierre de escena."""
        if len(elementos) < 2:
            return elementos

        resultado: List[ElementoTexto] = []
        i = 0
        n = len(elementos)
        patron_gatillo = re.compile(
            r'\b(?:portada|cubierta|t[ií]tulo\s+y\s+(?:el\s+)?autor\s+impresos?|mirada\s+hacia\s+el\s+t[ií]tulo|title\s+and\s+author)\b',
            re.IGNORECASE
        )

        while i < n:
            elem = elementos[i]
            if elem.tipo == "parrafo" and not elem.metadata.get("es_dialogo"):
                txt_titulo = re.sub(r'<[^>]+>', '', elem.contenido_html).strip()
                palabras_titulo = txt_titulo.split()
                if 1 <= len(palabras_titulo) <= 6 and not re.search(r'[.!?—:;,]', txt_titulo):
                    if i + 1 < n and elementos[i + 1].tipo == "parrafo" and not elementos[i + 1].metadata.get("es_dialogo"):
                        txt_autor = re.sub(r'<[^>]+>', '', elementos[i + 1].contenido_html).strip()
                        palabras_autor = txt_autor.split()
                        if 1 <= len(palabras_autor) <= 4 and not re.search(r'[.!?—:;,]', txt_autor):
                            hay_gatillo = False
                            for k in range(len(resultado) - 1, -1, -1):
                                e_prev = resultado[k]
                                if "editor-note" in e_prev.contenido_html or "vineta-escena" in e_prev.contenido_html:
                                    continue
                                if e_prev.tipo == "parrafo":
                                    if patron_gatillo.search(e_prev.contenido_raw):
                                        hay_gatillo = True
                                    break

                            if hay_gatillo:
                                html_portada = (
                                    '<div class="fx-portada-libro">\n'
                                    '  <div class="portada-ornamento">─── ✦ ───</div>\n'
                                    f'  <div class="portada-titulo fx-titulo-obra">{escapar_html(txt_titulo)}</div>\n'
                                    f'  <div class="portada-autor">Autor: {escapar_html(txt_autor)}</div>\n'
                                    '  <div class="portada-ornamento">─────────</div>\n'
                                    '</div>'
                                )
                                resultado.append(ElementoTexto(
                                    tipo="html_bloque",
                                    contenido_raw=f"{elem.contenido_raw}\n{elementos[i+1].contenido_raw}",
                                    contenido_html=html_portada,
                                    metadata={"es_portada_libro": True}
                                ))
                                i += 2
                                continue

            resultado.append(elem)
            i += 1

        return resultado

    def procesar_bloque_epico_marcador(
        self,
        linea: str,
        idx: int,
        lineas: List[str],
        total_lineas: int,
        elementos: List[ElementoTexto],
        estado: Any,
        m_epico_ini: re.Match
    ) -> int:
        """Procesa y renderiza bloques emocionales épicos (⟦E:...⟧) separando prosa metanarrativa."""
        self.ctx.reiniciar_cola_ping_pong(reset_interlocutores=True)
        tipo_efecto = m_epico_ini.group(1).lower()
        bloque_epico_lineas = [linea]
        curr = idx
        if "⟦/E⟧" not in linea:
            curr = idx + 1
            while curr < total_lineas:
                siguiente = lineas[curr]
                bloque_epico_lineas.append(siguiente)
                curr += 1
                if "⟦/E⟧" in siguiente:
                    break
        raw_epico = "\n".join(bloque_epico_lineas)
        texto_interior = re.sub(r'^⟦E:[^⟧]+⟧\s*', '', raw_epico)
        texto_interior = re.sub(r'\s*⟦/E⟧$', '', texto_interior).strip()

        # Ley 4: Respeto contexto acústico en revelación
        patron_acustica_calma = re.compile(r'\b(tono\s+bajo|voz\s+baja|voz\s+pausada|susurr[oó]|murmur[oó]|con\s+calma|tono\s+suave)\b', re.IGNORECASE)
        lineas_futuras_ep = [lineas[k].strip() for k in range(curr, min(total_lineas, curr + 3)) if lineas[k].strip()]
        if (patron_acustica_calma.search(estado.ultimo_parrafo_narrativo or "") or patron_acustica_calma.search(" ".join(lineas_futuras_ep))) and not PATRON_REGISTRO_DECLAMATORIO_UNIVERSAL.search(texto_interior):
            texto_interior_limpio = texto_interior.strip('«»').strip()
            pid_h = self.ctx.pov_actual_id or getattr(self.ctx.dialogo_nlp, "ultimo_hablante", None)
            alias_h = self.ctx._obtener_clase_css_personaje(pid_h) if pid_h else None
            clase_h = f"dialogo-habla c-texto-{alias_h}" if alias_h else "dialogo-habla"
            elementos.append(ElementoTexto(
                tipo="dialogo",
                contenido_raw=raw_epico,
                contenido_html=f'<p class="linea-dialogo">—<span class="{clase_h}">{texto_interior_limpio}</span></p>',
                personaje_id=pid_h,
                metadata={"es_dialogo": True}
            ))
            estado.ultimo_parrafo_narrativo = texto_interior_limpio
            estado.total_parrafos_emitidos += 1
            return curr if "⟦/E⟧" not in linea else idx + 1

        prosa_metanarrativa: Optional[str] = None
        patron_meta = re.compile(r'\b(?:lo\s+que|narr[oó]|declam[oó]|recit[oó]|dijo|explic[oó]|extracto|texto\s+original|mir[oó]\s+a)\b', re.IGNORECASE)
        bloques_citas = re.findall(r'«([^»]+)»', texto_interior)
        if len(bloques_citas) >= 2 and patron_meta.search(bloques_citas[1]):
            texto_interior = f"«{bloques_citas[0].strip()}»"
            prosa_metanarrativa = bloques_citas[1].strip()
        elif len(bloques_citas) == 1 and patron_meta.search(texto_interior):
            partes_epicas = [p.strip() for p in texto_interior.splitlines() if p.strip()]
            if len(partes_epicas) >= 2:
                idx_cita = next((i for i, p in enumerate(partes_epicas) if '«' in p), 0)
                texto_interior = partes_epicas[idx_cita]
                prosa_metanarrativa = " ".join([p for i, p in enumerate(partes_epicas) if i != idx_cita]).strip('«»').strip()

        html_bloque = self.renderizar_bloque_emocional_epico(texto_interior, tipo_efecto)
        elementos.append(ElementoTexto(
            tipo="parrafo",
            contenido_raw=raw_epico,
            contenido_html=html_bloque,
            metadata={"es_bloque_epico": True, "tipo_epico": tipo_efecto}
        ))
        estado.total_parrafos_emitidos += 1
        if prosa_metanarrativa:
            intro_meta = self.ctx.dialogo_nlp.detectar_introduccion_habla(prosa_metanarrativa, pov_actual_id=self.ctx.pov_actual_id)
            if intro_meta:
                self.ctx.hablante_pendiente_intro = intro_meta
                self.ctx.ultimo_hablante_introducido = intro_meta
            elementos.append(ElementoTexto(tipo="parrafo", contenido_raw=prosa_metanarrativa, contenido_html=f'<p>{prosa_metanarrativa}</p>', metadata={"es_narracion": True}))
            estado.total_parrafos_emitidos += 1
            estado.ultimo_parrafo_narrativo = prosa_metanarrativa
        else:
            estado.ultimo_parrafo_narrativo = raw_epico
        return curr if "⟦/E⟧" not in linea else idx + 1

