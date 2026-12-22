"""
NovelaViva Studio - Semantic Trigger & Effects Engine
=====================================================
Applies 3-layer combinable visual and auditory physics to narrative dialogue:
- Layer A: Proportional Free Scale (.escala-susurro, .escala-fuerte, .escala-rugido, .escala-colosal)
- Layer B: Voice Physics & Movement (.fx-grito, .fx-terror, .fx-impacto, .fx-susurro)
- Layer C: Visceral Matter & Elements (.fx-sangre, .fx-hielo, .fx-fuego, .fx-corte, .fx-veneno, etc.)
"""

from dataclasses import dataclass, field
import re
from typing import Any, Dict, List, Optional, Tuple

from core.auditoria_hooks import marcar_audit_elem
from core.motor_efectos_html import (
    aplicar_clase_ejecucion_bestial,
    reconstruir_html_dialogo_con_efectos,
)
from core.motor_vinetas_onomatopeyas import (
    evaluar_onomatopeya,
    generar_vineta_escena,
    seleccionar_vinetas_automaticas,
)
from core.parser_texto import ElementoTexto, TokenDialogo

PATRON_HABLA_AGONIA = re.compile(
    r'^(?:[¿?¡!]*\s*)?(?:(?:Urgh|Ugh|Gak|Gurk|Khh|Guh|Ahg|Guhh|Gasp)(?:[\s\.,…–—!¡?]+(?:Urgh|Ugh|Gak|Gurk|Khh|Guh|Haa|Haaa|Ahg|Guhh|Gasp|[a-záéíóúñ]+))*|(?:Haa|Haaa)(?:[\s\.,…–—!¡?]+(?:Haa|Haaa|Urgh|Ugh|Gak|Gurk|Khh|Guh|Gasp))*?)[\.!\?…\s]*$',
    re.IGNORECASE
)
_RE_FX_DINAMICO_CAPA_AB = re.compile(
    r'class="[^"]*\bfx-dinamico\b[^"]*\b(?:escala-[a-z0-9_-]+|fx-(?:grito|susurro|impacto|terror|agonia))\b'
)


class MotorEfectosError(Exception):
    """Excepción para fallos en la resolución y aplicación de efectos semánticos."""
    pass


@dataclass
class ResultadoEfecto:
    """Resultado del análisis semántico para una frase o diálogo."""
    clases_capa_ab: List[str] = field(default_factory=list)
    clases_capa_c: List[str] = field(default_factory=list)
    es_grito: bool = False
    es_susurro: bool = False


class MotorEfectos:
    """Motor de efectos de 3 capas determinista basado en reglas combinadas."""

    def __init__(
        self,
        lexico_efectos: Dict[str, Any],
        verbos_dialogo: Dict[str, Any],
        banco_vinetas: Dict[str, Any],
        db_sitios_y_sistemas: Dict[str, Any]
    ) -> None:
        self.lexico_efectos = lexico_efectos
        self.verbos_dialogo = verbos_dialogo
        self.banco_vinetas = banco_vinetas
        self.db_sitios_y_sistemas = db_sitios_y_sistemas
        self.reglas_combinadas: List[Dict[str, Any]] = self.lexico_efectos.get("reglas_combinadas", [])
        self.escalas_grito: Dict[str, Any] = self.lexico_efectos.get("escalas_grito", {})
        self.categorias_verbos: Dict[str, List[str]] = self.verbos_dialogo.get("categorias", {})
        self.reliquias_cfg: Dict[str, Any] = self.lexico_efectos.get("reliquias", {})
        self.aura_tabu_cfg: Dict[str, Any] = self.lexico_efectos.get("aura_tabu", {})

        verbos_ent = "|".join(re.escape(v) for v in self.reliquias_cfg.get("verbos_entrega_extracto", [])) or r"sacar|sacó|extraer|extrajo|entregó|tendió|colocó sobre|puso sobre|depositó sobre"
        sust_art = "|".join(re.escape(s) for s in self.reliquias_cfg.get("sustantivos_artefactos", [])) or r"escultura|estatuilla|estatua|figura|talla|ídolo|efigie|anillo|amuleto|medallón|pergamino|reliquia|llave|cáliz|sello|moneda|orbe|cristal|daga|caja|piedra"
        mat_nob = "|".join(re.escape(m) for m in self.reliquias_cfg.get("materiales_nobles", [])) or r"piedra|jade|oro|plata|bronce|hueso|obsidiana|hierro|madera|cristal|marfil|sangre"
        atr_rel = "|".join(re.escape(a) for a in self.reliquias_cfg.get("atributos_reliquia", [])) or r"azabache|antiguo|antigua|negro|negra|carmesí|dorado|dorada|plateado|plateada"

        self.PATRON_VERBO_ENTREGA_EXTRACTO = re.compile(rf'\b(?:{verbos_ent})\b', re.IGNORECASE)
        self.PATRON_SINTAGMA_RELIQUIA_UNIVERSAL = re.compile(
            rf'\b((?:una?\s+)?(?:{sust_art})\s+(?:de\s+(?:{mat_nob})\s*)?(?:(?:de\s+)?color\s+[a-záéíóúñ]+(?:\s+(?!\b(?:de|del|en|a|al|con|por|para|sin|sobre|tras|y|o|que|su|sus|mi|mis|el|la|los|las|un|una)\b)[a-záéíóúñ]+)?|[a-záéíóúñ]+\s+(?:{atr_rel})|(?:{atr_rel})))\b',
            re.IGNORECASE
        )

        conc_tabu = "|".join(re.escape(c) for c in self.aura_tabu_cfg.get("sustantivos_conceptos", [])) or r"aura|energía|presencia|vibra|poder|magia|rito|ritual|tribu|secta|tema|asunto|conocimiento|maldición|consecuencia|origen"
        adj_tabu = "|".join(re.escape(a) for a in self.aura_tabu_cfg.get("adjetivos_prohibicion", [])) or r"siniestro|siniestra|tabú|demoníaco|demoníaca|prohibido|prohibida|maldito|maldita|inimaginable|profano|profana|abismal"
        mod_tabu = "|".join(re.escape(m) for m in self.aura_tabu_cfg.get("modismos_mal", [])) or r"alinead[oa]s?\s+con\s+el\s+mal"

        self.PATRON_AURA_TABU_UNIVERSAL = re.compile(
            rf'\b((?:(?:{conc_tabu})s?\s+(?:{adj_tabu})s?|(?:{mod_tabu})))\b',
            re.IGNORECASE
        )

    def _evaluar_capas_a_b(
        self, texto_dialogo: str, acotacion: str
    ) -> Tuple[List[str], bool, bool]:
        """Calcula clases de Capa A (Escala libre) y Capa B (Física de movimiento)."""
        clases_ab: List[str] = []
        acotacion_lower = acotacion.lower()
        texto_limpio = texto_dialogo.strip()

        if "<em>" in texto_dialogo or _RE_FX_DINAMICO_CAPA_AB.search(texto_dialogo):
            return clases_ab, False, False

        es_habla_agonia = bool(PATRON_HABLA_AGONIA.match(texto_limpio))
        es_verbo_agonia = bool(re.search(
            r'\b(ahog[oó]|asfixi[oó]|atragant[oó]|jade[oó]|agoniz[oó]|gimi[oó]|gimiendo|jadeando|con\s+dificultad|sin\s+aliento)\b',
            acotacion_lower
        ))
        if es_habla_agonia or es_verbo_agonia:
            clases_ab.append("fx-agonia")
            if re.search(r'\b(gak|gurk|urgh|khh|ahog|asfixi|atragant)\b', (texto_limpio + " " + acotacion_lower), re.IGNORECASE):
                clases_ab.append("fx-temblor")
            return clases_ab, False, False

        palabras = texto_limpio.split()
        if len(palabras) <= 5 and len(texto_limpio) <= 35:
            es_triple_exclamacion = bool(re.search(r'[!¡]{2,}', texto_dialogo))
            letras = re.findall(r'[a-zA-ZáéíóúÁÉÍÓÚñÑ]', texto_limpio)
            es_todo_mayusculas = len(letras) >= 4 and all(c.isupper() for c in letras)
            if es_todo_mayusculas or es_triple_exclamacion:
                clases_ab.extend(["fx-grito", "escala-colosal"])
                return clases_ab, True, False

        verbos_grito_cfg = (
            self.escalas_grito.get("nivel_2_rugido", {}).get("verbos", []) +
            self.categorias_verbos.get("gritos", [])
        )
        for v in verbos_grito_cfg:
            if re.search(rf'\b{re.escape(v)}\b', acotacion_lower):
                escala = "escala-rugido" if len(palabras) <= 7 and len(texto_limpio) <= 50 else "escala-fuerte"
                clases_ab.extend(["fx-grito", escala])
                return clases_ab, True, False

        oraciones_habla = [s.strip() for s in re.split(r'(?<=[.!?])\s+', texto_limpio) if s.strip()]
        verbos_susurro_cfg = self.categorias_verbos.get("susurros", [])
        tiene_v_sus = any(re.search(rf'\b{re.escape(v)}\b', acotacion_lower) for v in verbos_susurro_cfg)
        if tiene_v_sus or (texto_limpio.startswith(("...", "…")) and "!" not in texto_limpio and "¡" not in texto_limpio and len(palabras) <= 18 and len(oraciones_habla) <= 2):
            clases_ab.extend(["fx-susurro", "escala-susurro"])
            return clases_ab, False, True

        verbos_fuerte_cfg = (
            self.escalas_grito.get("nivel_1_fuerte", {}).get("verbos", []) +
            self.categorias_verbos.get("fuerte", [])
        )
        en_rango_fuerte = len(palabras) <= 24 and len(oraciones_habla) <= 2
        tiene_excl_mixta = en_rango_fuerte and len(oraciones_habla) > 1 and any(s.startswith("¡") and s.endswith("!") for s in oraciones_habla)
        tiene_v_fuerte = any(re.search(rf'\b{re.escape(v)}\b', acotacion_lower) for v in verbos_fuerte_cfg)
        if tiene_v_fuerte or (en_rango_fuerte and texto_limpio.startswith("¡") and texto_limpio.endswith("!")):
            clases_ab.append("escala-fuerte")
            return clases_ab, True, False
        if tiene_excl_mixta:
            clases_ab.extend(["fx-impacto", "escala-fuerte"])
            return clases_ab, True, False

        verbos_mando = self.categorias_verbos.get("mando", [])
        if any(re.search(rf'\b{re.escape(v)}\b', acotacion_lower) for v in verbos_mando):
            clases_ab.extend(["fx-impacto", "escala-fuerte"])
            return clases_ab, True, False

        return clases_ab, False, False

    def _evaluar_capa_c_con_disparo(self, texto_dialogo: str, contexto_previo: str) -> Tuple[List[str], bool]:
        """Calcula clases de Capa C e indica si una regla coincidente exige reforzar con grito."""
        clases_c: List[str] = []
        activar_grito_por_regla = False
        dialogo_lower = texto_dialogo.lower()
        contexto_lower = contexto_previo.lower()

        for regla in self.reglas_combinadas:
            clases_aplicar = regla.get("clases_aplicar", [])
            contextos_req = regla.get("contexto_previo_requerido", [])
            gatillos_dialogo = regla.get("frases_o_palabras_dialogo", [])

            coincide_contexto = any(palabra in contexto_lower for palabra in contextos_req)
            coincide_dialogo = any(frase in dialogo_lower for frase in gatillos_dialogo)

            if coincide_contexto and coincide_dialogo:
                for c in clases_aplicar:
                    if c not in clases_c:
                        clases_c.append(c)
                if regla.get("sumar_grito_si_exclamacion"):
                    activar_grito_por_regla = True

        return clases_c, activar_grito_por_regla

    def _evaluar_capa_c(self, texto_dialogo: str, contexto_previo: str) -> List[str]:
        """Calcula clases de Capa C (Materia Visceral y Elementos)."""
        clases_c, _ = self._evaluar_capa_c_con_disparo(texto_dialogo, contexto_previo)
        return clases_c

    def envolver_en_3_capas(self, frase: str, clases_ab: List[str], clases_c: List[str]) -> str:
        """Estructura las 3 capas: exterior para Capas A & B y span interior para Capa C."""
        contenido = frase
        if clases_c:
            contenido = f'<span class="{" ".join(clases_c)}">{contenido}</span>'
        if clases_ab:
            contenido = f'<span class="{" ".join(clases_ab)}">{contenido}</span>'
        return contenido

    def _envolver_segmentos_habla(self, frase: str, clases_ab: List[str], clases_c: List[str]) -> str:
        """Envuelve oraciones aplicando efectos solo a las exclamativas si hay mezcla."""
        frase_limpia = frase.strip()
        partes_oracion = re.split(r'(?<=[.!?])\s+(?=¡|[A-ZÁÉÍÓÚ])', frase_limpia)
        if len(partes_oracion) > 1 and any(p.startswith('¡') or p.endswith('!') for p in partes_oracion):
            procesadas = [
                self.envolver_en_3_capas(p, clases_ab, clases_c) if ('!' in p or '¡' in p) else p
                for p in partes_oracion
            ]
            return " ".join(procesadas)
        return self.envolver_en_3_capas(frase_limpia, clases_ab, clases_c)

    def evaluar_onomatopeya(self, texto: str) -> Optional[str]:
        """Evalúa párrafos breves contra el diccionario de onomatopeyas."""
        return evaluar_onomatopeya(texto, self.lexico_efectos)

    def generar_vineta_escena(
        self,
        svg_id: str,
        titulo_ornamental: str,
        cita_impacto: str,
        clase_extra: str = ""
    ) -> Optional[str]:
        """Genera el bloque HTML de viñeta escénica pura con SVG vectorial."""
        return generar_vineta_escena(
            self.banco_vinetas, svg_id, titulo_ornamental, cita_impacto, clase_extra
        )

    def seleccionar_vinetas_automaticas(
        self,
        elementos: List[ElementoTexto],
        max_vinetas: int = 3,
        permitir_fallback_generico: bool = True
    ) -> List[Tuple[int, str]]:
        """Selecciona hasta max_vinetas posiciones climáticas con citas dinámicas auténticas."""
        return seleccionar_vinetas_automaticas(
            elementos,
            self.banco_vinetas,
            self.db_sitios_y_sistemas,
            max_vinetas=max_vinetas,
            permitir_fallback_generico=permitir_fallback_generico
        )

    def procesar_elementos_capitulo(
        self, elementos: List[ElementoTexto], audit: Optional[Any] = None,
    ) -> List[ElementoTexto]:
        """Aplica el motor de efectos recorriendo los párrafos y diálogos secuencialmente."""
        elementos_actualizados: List[ElementoTexto] = []
        contexto_previo_acumulado: str = ""
        aud_on = bool(audit and getattr(audit, "habilitado", False))

        for elem in elementos:
            if elem.tipo in ("parrafo", "dialogo"):
                texto_eval = elem.contenido_raw
                if elem.tipo == "dialogo" and getattr(elem, "tokens", None):
                    primer_token = elem.tokens[0].contenido.strip() if elem.tokens else ""
                    if primer_token and len(primer_token) < 25:
                        tokens_pt = re.findall(r'[a-zA-ZáéíóúÁÉÍÓÚñÑ]+', primer_token.lower())
                        if tokens_pt and any(tokens_pt[0] in cat_cfg.get("palabras", []) for cat_cfg in self.lexico_efectos.get("onomatopeyas", {}).values()):
                            texto_eval = primer_token
                html_on = self.evaluar_onomatopeya(texto_eval)
                if html_on:
                    elem.contenido_html = html_on
                    elem.tipo = "html_bloque"
                    if aud_on:
                        marcar_audit_elem(elem, audit=audit, onomatopeya_aplicada=texto_eval[:60])
                    elementos_actualizados.append(elem)
                    continue

            if elem.tipo == "parrafo":
                contexto_previo_acumulado = elem.contenido_raw
                aplicar_clase_ejecucion_bestial(elem, self.lexico_efectos)
                elementos_actualizados.append(elem)
                continue

            if elem.tipo != "dialogo":
                elementos_actualizados.append(elem)
                continue

            raw_dialogo = elem.contenido_raw
            tokens: List[TokenDialogo] = getattr(elem, "tokens", None) or elem.metadata.get("tokens", [])

            if tokens:
                habla_tokens = [t for t in tokens if getattr(t, "tipo", "").lower() == "habla"]
                acotacion_tokens = [t for t in tokens if getattr(t, "tipo", "").lower() == "acotacion"]
                frases_habladas = [t.contenido.strip() for t in habla_tokens if t.contenido.strip()]
                frase_hablada = " ".join(frases_habladas)
                acotacion_texto = " ".join(t.contenido for t in acotacion_tokens).strip()
            else:
                resto = re.sub(r'^—\s*', '', raw_dialogo)
                patron_inciso = re.compile(r'—([^—\n]+)(?:—|$)')
                acotaciones: List[str] = []
                frases_habladas = []
                ultimo_fin = 0
                for m in patron_inciso.finditer(resto):
                    if m.start() > ultimo_fin:
                        t_habla = resto[ultimo_fin:m.start()].strip()
                        if t_habla:
                            frases_habladas.append(t_habla)
                    acotaciones.append(m.group(1).strip())
                    ultimo_fin = m.end()
                if ultimo_fin < len(resto):
                    t_final = resto[ultimo_fin:].strip()
                    if t_final:
                        frases_habladas.append(t_final)
                acotacion_texto = " ".join(acotaciones)
                frase_hablada = " ".join(frases_habladas)

            clases_ab, _, _ = self._evaluar_capas_a_b(frase_hablada, acotacion_texto)
            clases_c, activar_grito_por_regla = self._evaluar_capa_c_con_disparo(frase_hablada, contexto_previo_acumulado)
            if clases_c and "fx-dinamico" in frase_hablada:
                clases_c = [c for c in clases_c if not re.search(rf'class="[^"]*\b{re.escape(c)}\b', frase_hablada)]

            if (
                activar_grito_por_regla
                and ("¡" in frase_hablada or "!" in frase_hablada)
                and not _RE_FX_DINAMICO_CAPA_AB.search(frase_hablada)
            ):
                if "fx-grito" not in clases_ab:
                    clases_ab.append("fx-grito")
                if not any(e.startswith("escala-") for e in clases_ab):
                    clases_ab.append("escala-fuerte")

            if clases_ab or clases_c:
                reconstruir_html_dialogo_con_efectos(
                    elem,
                    tokens,
                    frases_habladas,
                    clases_ab,
                    clases_c,
                    self._envolver_segmentos_habla,
                )
                if aud_on:
                    marcar_audit_elem(elem, audit=audit, efectos_capa_ab=tuple(clases_ab), efectos_capa_c=tuple(clases_c), reglas_fx_disparadas=("grito_regla",) if activar_grito_por_regla else ())

            elementos_actualizados.append(elem)
            contexto_previo_acumulado = raw_dialogo

        return elementos_actualizados
