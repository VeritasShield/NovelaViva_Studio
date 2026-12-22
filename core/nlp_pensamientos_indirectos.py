"""
core/nlp_pensamientos_indirectos.py - Submódulo NLP de desacoplamiento de narrador y discurso indirecto libre (<= 350 LOC).
Responsabilidad: Separar cláusulas de narrador omnisciente atrapadas en <em>...</em> y evaluar oraciones de monólogo interior.
"""

import logging
import re
from typing import List, Optional

logger = logging.getLogger("NovelaViva.NLPPensamientosIndirectos")


class ProcesadorPensamientosIndirectos:
    """Separa oraciones del narrador en 3ra persona respecto a bloques <em> y evalúa estilo indirecto libre."""

    def __init__(self) -> None:
        self._compilar_patrones()

    def _compilar_patrones(self) -> None:
        self.patron_1ra_persona = re.compile(
            r'\b(?:yo|mí|mi|me|mis|conmigo|quiero decir|asumiré|asumo|acabo de|¿a mí\?|creo que|'
            r'supongo que|necesito|debo|puedo|quise|quiero|quería|pensé|espero|'
            r'sé|siento|soy|estoy|para mis adentros)\b',
            re.IGNORECASE
        )
        self.patron_interjeccion = re.compile(
            r'^(?:¿\s*)?(?:oh|ah|eh|uh|hmm+|haa+|tsk|bah|vaya|caramba|maldición|cielos|dios(?:\s+mío)?|imposible|no\s+puede\s+ser)\b',
            re.IGNORECASE
        )
        self.patron_epifania_fid = re.compile(
            r'^(?:esto|eso|aquello)\s+(?:es|era|son|eran)\s*\.\.\.\s*[¡¿]?[^!?\n]+[!?]$',
            re.IGNORECASE
        )
        self.patron_introspectivo = re.compile(
            r'\b(?:acaso|demonios|rayos|por favor|maldición|maldicion|loco|imposible|'
            r'realmente|de verdad|para mis adentros|simbólico|simbolico)\b',
            re.IGNORECASE
        )
        self.patron_oracion_exclamativa_interrogativa = re.compile(
            r'^(?:¿|¡|\?|!)[^.!?]+(?:[!?])$'
        )
        self.patron_narrador_tercera = re.compile(
            r'\b(?:la\s+impresión\s+que\s+tuvo|sintió\s+que|dedujo\s+que|creía\s+que|supuso\s+que|supon[íi]a\s+que|imagin[oó]\s+que|'
            r'ya\s+hab[íi]a\s+preparado|hab[íi]a\s+preparado|para\s+ella|para\s+él|'
            r'para\s+ellos|para\s+ellas|el\s+destino|'
            r'quería\s+ayudarla|su\s+rostro\s+estaba|tuvo\s+de\s+él|fue\s+que\s+él|'
            r'mientras\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+|contempl[oó]|miraba\s+hacia|pensaba\s+en\s+el\s+pasado)\b',
            re.IGNORECASE
        )
        self.patron_clausula_reaccion = re.compile(
            r'\b(?:arque[oó]|sinti[oó]|frunci[oó]|mir[oó]|observ[oó]|suspir[oó]|sonri[oó]|pens[oó]|'
            r'abri[oó]|cerr[oó]|dio|tom[oó]|asinti[oó]|neg[oó]|frowned|sighed|smiled|looked|nodded)\b',
            re.IGNORECASE
        )
        self.patron_condicional_paralelo = re.compile(
            r'^(?:si\s+(?:él\s+|ella\s+)?fuera\s+|si\s+fuese\s+|si\s+hubiera\s+|si\s+hubiese\s+)',
            re.IGNORECASE
        )
        self.patron_autocorreccion_y_apertura_mental = re.compile(
            r'\b(?:quiero decir|a ver|espera|no,\s+eso\s+no|mejor dicho|es decir)\b',
            re.IGNORECASE
        )
        self.patron_presente_evaluativo_fid = re.compile(
            r'\b(?:es imposible|parece que|sin duda|no cabe duda|resulta evidente|está claro que|es obvio que|no tiene sentido|sería mejor|'
            r'ser[íi]a\s+(?:a[uú]n\s+|mucho\s+)?mejor\s+si|habr[íi]a\s+sido\s+mejor\s+si|no\s+estar[íi]a\s+mal\s+si|ojal[aá]|si\s+tan\s+solo)\b',
            re.IGNORECASE
        )
        self.patron_deduccion_modal_fid = re.compile(
            r'\b(?:debe de haber|podría ser|debería ser|tal vez sea|quizás sea)\b',
            re.IGNORECASE
        )
        self.patron_conclusion_deductiva_fid = re.compile(
            r'\b(?:así\s+que\s+(?:es|era|fue)\s+así|conque\s+(?:es|era)\s+así|ya\s+veo|así\s+que\s+eso\s+era|'
            r'por\s+lo\s+tanto,\s+es\s+así|so\s+it(?:\'s|\s+is)\s+like\s+this|now\s+i\s+see)\b',
            re.IGNORECASE
        )
        self.patron_verbos_accion_ext = re.compile(
            r'\b(?:camin[oó]|avanz[oó]|mir[oó]|observ[oó]|sac[oó]|tom[oó]|guard[oó]|'
            r'abri[oó]|cerr[oó]|empuj[oó]|sonri[oó]|asinti[oó]|dijo|pregunt[oó]|'
            r'respondi[oó]|exclam[oó]|grit[oó]|frunci[oó]|suspir[oó]|dio\s+un\s+paso|'
            r'se\s+levant[oó]|se\s+sent[oó]|puso|coloc[oó]|agarr[oó]|'
            r'confiaba\s+en|se\s+rasc[oó]\s+(?:la\s+cabeza|la\s+nuca)|estaba\s+segur[oó]|'
            r'sabía\s+que|asumi[oó]\s+que|mir[oó]\s+el\s+nombre|guard[oó]\s+el\s+registro|'
            r'no\s+tenía\s+ninguna\s+duda|elegía|elegia|contempló|contemplo|había\s+vuelto|habia\s+vuelto|'
            r'comenz[oó]|empez[oó]|no\s+ha\s+habido|no\s+hab[ií]a|no\s+volvi[oó]|volvi[oó]\s+a|reapareci[oó]|'
            r'se\s+sinti[oó]|sinti[oó]|mostr[oó]|continuaba|continu[oó])\b',
            re.IGNORECASE
        )
        self.patron_prefacio_indirecto_tercera = re.compile(
            r'^([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?\s+'
            r'(?:no\s+sab[íi]a|se\s+preguntaba|sinti[oó]|parec[íi]a|no\s+pudo\s+evitar|cre[íi]a|asumi[oó]|pens[oó]\s+que|not[oó]|se\s+dio\s+cuenta)\b'
            r'[^.!?…]+?(?:\.\.\.|…|[.!?]))\s+([¡¿]?[A-ZÁÉÍÓÚ][\s\S]+)$',
            re.IGNORECASE
        )
        self.patron_rafaga_retorica_inicial = re.compile(
            r'^(¿[^?\n]{2,40}\?\s*¡¿[^?!\n]{2,40}\?!(?:\s+Si\s+[^?\n]+\?)?)\s+([A-ZÁÉÍÓÚ][\s\S]+)$'
        )

    def es_accion_narrador_externo(self, oracion: str) -> bool:
        """Determina si la oración describe una acción física externa o estado narrador en 3ra persona."""
        o_clean = oracion.strip()
        if re.search(r'\b(?:mientras\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+|contempl[oó]|miraba\s+hacia|pensaba\s+en\s+el\s+pasado|había\s+vuelto\s+a\s+ver|habia\s+vuelto\s+a\s+ver)\b', o_clean, re.IGNORECASE):
            return True
        if self.patron_1ra_persona.search(o_clean):
            if not re.search(r'\b(?:[eé]l|ella|[A-ZÁÉÍÓÚ][a-záéíóúñ]+)\s+(?:quer[ií]a|pensaba|sab[ií]a|dec[ií]a)\b', o_clean, re.IGNORECASE):
                return False
        return bool(self.patron_verbos_accion_ext.search(o_clean))

    @staticmethod
    def _normalizar_etiquetas_em(texto: str) -> str:
        """Colapsa etiquetas <em> anidadas o duplicadas en O(N) lineal sin backtracking."""
        out: List[str] = []
        depth = 0
        pos = 0
        for m in re.finditer(r'</?em>', texto):
            out.append(texto[pos:m.start()])
            tag = m.group(0)
            if tag == "<em>":
                if depth == 0:
                    out.append("<em>")
                depth += 1
            else:
                if depth > 0:
                    depth -= 1
                    if depth == 0:
                        out.append("</em>")
                else:
                    out.append("</em>")
            pos = m.end()
        out.append(texto[pos:])
        return "".join(out)

    def desacoplar_narrador_de_em(self, texto: str) -> str:
        """Desacopla oraciones en tercera persona del narrador atrapadas al inicio o final de <em>...</em>."""
        texto = self._normalizar_etiquetas_em(texto)

        # 0.5. Si el párrafo no tiene <em> pero inicia con ráfaga retórica "¡¿...?!", envolver la ráfaga en <em>
        if "<em>" not in texto:
            m_raf = self.patron_rafaga_retorica_inicial.match(texto.strip())
            if m_raf:
                return f"<em>{m_raf.group(1).strip()}</em> {m_raf.group(2).strip()}"

        # 1. Desacoplar prefacio indirecto en 3ra persona con puntos suspensivos o punto antes del pensamiento directo
        def _sub_ini(m: re.Match) -> str:
            interior = m.group(1).strip()
            m_pref = self.patron_prefacio_indirecto_tercera.match(interior)
            if m_pref:
                pref_narr = m_pref.group(1).strip()
                resto_pens = m_pref.group(2).strip()
                if pref_narr.count("¡") > pref_narr.count("!"):
                    pref_narr = re.sub(r'([,;]\s*)¡', r'\1', pref_narr)
                if "!" in resto_pens and "¡" not in resto_pens and "¡" in pref_narr and "!" not in pref_narr:
                    pref_narr = pref_narr.replace("¡", "")
                    resto_pens = f"¡{resto_pens}"
                return f"{pref_narr} <em>{resto_pens}</em>"

            m_oracion = re.match(
                r'^((?:(?:Desde\s+entonces|Después|Luego|En\s+ese\s+momento|Mientras\s+tanto)[,\s]+)?'
                r'[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?\s+[^.!?]+[.!?])\s+(.+)$',
                interior,
                re.IGNORECASE
            )
            if m_oracion:
                o_primera = m_oracion.group(1).strip()
                o_resto = m_oracion.group(2).strip()
                if self.es_accion_narrador_externo(o_primera) or self.patron_narrador_tercera.search(o_primera):
                    return f"{o_primera} <em>{o_resto}</em>"
            return m.group(0)

        texto_out = re.sub(r'<em>([^<>\n]+)</em>', _sub_ini, texto)

        # 2. Desacoplar oraciones de narrador al final de <em>...</em>
        def _sub_fin(m: re.Match) -> str:
            interior = m.group(1).strip()
            fronteras = list(re.finditer(r'([.!?])\s+(?=[¡¿]?[A-ZÁÉÍÓÚ])', interior))
            if not fronteras:
                return m.group(0)

            corte_idx = -1
            fin_actual = len(interior)
            for idx_f in range(len(fronteras) - 1, -1, -1):
                f_match = fronteras[idx_f]
                cand_oracion = interior[f_match.end():fin_actual].strip()
                cand_pens = interior[:f_match.start() + 1].strip()
                if not cand_pens or not cand_oracion:
                    continue
                if self.patron_1ra_persona.search(cand_oracion):
                    break
                if self.es_accion_narrador_externo(cand_oracion) or self.patron_narrador_tercera.search(cand_oracion):
                    corte_idx = idx_f
                    fin_actual = f_match.start() + 1
                else:
                    break

            if corte_idx >= 0:
                f_sel = fronteras[corte_idx]
                cand_pens = interior[:f_sel.start() + 1].strip()
                cand_narr = interior[f_sel.end():].strip()
                if cand_pens and cand_narr:
                    return f"<em>{cand_pens}</em> {cand_narr}"
            return m.group(0)

        texto_out = re.sub(r'<em>([^<>\n]+)</em>', _sub_fin, texto_out)

        # 3. Desenvolver falsos pensamientos en 3ra persona SOLO si no tienen atribución cognitiva explícita tras </em>
        def _desenvolver_estilo_indirecto(m: re.Match) -> str:
            interior = m.group(1).strip()
            cola_post = texto_out[m.end():m.end() + 45]
            if re.match(r'^\s*[,;:.—\-\s]*(?:pens[oó]|pensaba|reflexion[oó]|medit[oó]|cavil[oó]|se\s+dijo|se\s+pregunt[oó])\b', cola_post, re.IGNORECASE):
                return m.group(0)
            if self.patron_1ra_persona.search(interior) or self.patron_interjeccion.search(interior) or re.search(r'^(?:[¿¡]|«|"|“)', interior):
                return m.group(0)
            if re.match(
                r'^(?!(?i:No|Si|Tal\s+vez|Quiz[aá]s|Pero|Sin\s+embargo)\b)'
                r'[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?\s+'
                r'(?:no\s+sab[íi]a|se\s+preguntaba|sinti[oó]|parec[íi]a|no\s+pudo\s+evitar|cre[íi]a|asumi[oó]|pens[oó]\s+que|not[oó]|se\s+dio\s+cuenta)\b',
                interior,
                re.IGNORECASE
            ):
                return interior
            return m.group(0)

        return re.sub(r'<em>([^<>\n]+)</em>', _desenvolver_estilo_indirecto, texto_out)
