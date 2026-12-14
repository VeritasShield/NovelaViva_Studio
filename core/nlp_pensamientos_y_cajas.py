"""
nlp_pensamientos_y_cajas.py - Submódulo NLP de detección de pensamientos y cajas de lore (<= 350 LOC).
SRP: Orquestación de Discurso Indirecto Libre (delegando desacoplamiento a nlp_pensamientos_indirectos)
y extracción estructural universal de cajas de sistemas y enumeraciones.
"""

import logging
from pathlib import Path
import re
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from core.nlp_pensamientos_indirectos import ProcesadorPensamientosIndirectos
from core.parser_pre_sanitizador_patrones import convertir_asteriscos_markdown_seguro
from core.sanitizador_html_css import escapar_html, validar_fuente_css, validar_lista_clases_css

logger = logging.getLogger("NovelaViva.NLPPensamientosCajas")

_FALLBACK_ONOMATOPEYAS: FrozenSet[str] = frozenset({
    "toc", "pum", "tum", "tic", "tac", "clinc", "clanc", "bum", "bang", "crack",
    "thump", "thud", "knock", "ding", "dong", "ring", "clic", "clac", "zas",
    "plaf", "puf", "cras", "slam", "bam", "campanada", "campanilleo", "tintineo",
})
_CACHE_ONOMATOPEYAS_SSOT: Dict[str, Any] = {"ruta": None, "mtime_ns": None, "palabras": _FALLBACK_ONOMATOPEYAS}


def _cargar_palabras_onomatopeya_ssot(ruta_lexico: Optional[Path] = None) -> FrozenSet[str]:
    """Carga onomatopeyas desde lexico_efectos.json con invalidación automática por mtime."""
    import json

    ruta = ruta_lexico or (Path(__file__).resolve().parent.parent / "global_db" / "lexico_efectos.json")
    try:
        mtime_ns = ruta.stat().st_mtime_ns
    except OSError:
        return _FALLBACK_ONOMATOPEYAS

    if _CACHE_ONOMATOPEYAS_SSOT["ruta"] == str(ruta) and _CACHE_ONOMATOPEYAS_SSOT["mtime_ns"] == mtime_ns:
        return _CACHE_ONOMATOPEYAS_SSOT["palabras"]

    try:
        data = json.loads(ruta.read_text(encoding="utf-8"))
        onos = data.get("onomatopeyas", {}) if isinstance(data, dict) else {}
        palabras = {
            str(w).strip().lower()
            for cfg in onos.values()
            if isinstance(cfg, dict)
            for w in cfg.get("palabras", [])
            if str(w).strip()
        }
        conjunto = frozenset(palabras) if palabras else _FALLBACK_ONOMATOPEYAS
        _CACHE_ONOMATOPEYAS_SSOT.update({"ruta": str(ruta), "mtime_ns": mtime_ns, "palabras": conjunto})
        return conjunto
    except (OSError, ValueError) as err:
        logger.warning(f"No se pudo recargar onomatopeyas SSOT desde {ruta}: {err}")
        return _FALLBACK_ONOMATOPEYAS


class GestorPensamientosYCajasNLP:
    """Gestiona el formateo de pensamientos interiores y la extracción estructural de .special-box."""

    def __init__(self, db_sitios_y_sistemas: Dict[str, Any]) -> None:
        self.db_sitios_y_sistemas = db_sitios_y_sistemas
        self.indirectos = ProcesadorPensamientosIndirectos()
        self._vincular_patrones()

    def _vincular_patrones(self) -> None:
        self.patron_1ra_persona = self.indirectos.patron_1ra_persona
        self.patron_interjeccion = self.indirectos.patron_interjeccion
        self.patron_epifania_fid = self.indirectos.patron_epifania_fid
        self.patron_introspectivo = self.indirectos.patron_introspectivo
        self.patron_oracion_exclamativa_interrogativa = self.indirectos.patron_oracion_exclamativa_interrogativa
        self.patron_narrador_tercera = self.indirectos.patron_narrador_tercera
        self.patron_clausula_reaccion = self.indirectos.patron_clausula_reaccion
        self.patron_condicional_paralelo = self.indirectos.patron_condicional_paralelo
        self.patron_autocorreccion_y_apertura_mental = self.indirectos.patron_autocorreccion_y_apertura_mental
        self.patron_presente_evaluativo_fid = self.indirectos.patron_presente_evaluativo_fid
        self.patron_deduccion_modal_fid = self.indirectos.patron_deduccion_modal_fid
        self.patron_conclusion_deductiva_fid = self.indirectos.patron_conclusion_deductiva_fid

    def _es_accion_narrador_externo(self, oracion: str) -> bool:
        return self.indirectos.es_accion_narrador_externo(oracion)

    def _desacoplar_narrador_de_em(self, texto: str) -> str:
        return self.indirectos.desacoplar_narrador_de_em(texto)

    @staticmethod
    def es_onomatopeya_o_sonido_puro(texto: str, ruta_lexico: Optional[Path] = None) -> bool:
        """Detecta sonidos/onomatopeyas puras usando SSOT global_db/lexico_efectos.json (cache mtime)."""
        t_limpio = re.sub(r'</?(?:em|strong|b|i)\b[^>]*>', '', texto or "", flags=re.IGNORECASE).strip()
        if not t_limpio or len(t_limpio) > 40 or "—" in t_limpio or "--" in t_limpio or "<" in t_limpio:
            return False
        if not re.fullmatch(r'[a-zA-ZáéíóúÁÉÍÓÚñÑ\s,.\-!¡?¿…]+', t_limpio):
            return False
        tokens = re.findall(r'[a-zA-ZáéíóúÁÉÍÓÚñÑ]+', t_limpio.lower())
        if not tokens:
            return False
        palabras_ssot = _cargar_palabras_onomatopeya_ssot(ruta_lexico=ruta_lexico)
        return all(tok in palabras_ssot for tok in tokens)

    def procesar_pensamientos(
        self,
        texto: str,
        pov_actual_id: Optional[str] = None,
        es_tier_gemini: bool = False
    ) -> str:
        """Detecta y formatea monólogos y pensamientos interiores en 1ra persona o estilo indirecto libre."""
        if not texto:
            return ""
        if self.es_onomatopeya_o_sonido_puro(texto):
            return re.sub(r'</?em>', '', texto).strip()

        texto_mod = convertir_asteriscos_markdown_seguro(texto, marcar_enfasis_lexico=True)
        if texto_mod.startswith("—") or texto_mod.startswith("<"):
            return texto_mod

        if es_tier_gemini:
            return self._desacoplar_narrador_de_em(texto_mod)

        texto_mod = re.sub(
            r'\b((?:esto|eso|aquello)\s+(?:es|era|son|eran)\s*\.\.\.\s*)([¡¿]?[^!?\n]+[!?])',
            r'\1<em>\2</em>',
            texto_mod,
            flags=re.IGNORECASE
        )
        texto_mod = self._desacoplar_narrador_de_em(texto_mod)
        partes = [p.strip() for p in re.split(r'(?<=[.!?])\s+|(?<=\.\.\.)\s+(?=[¿¡A-ZÁÉÍÓÚ])', texto_mod) if p.strip()]

        if pov_actual_id and not re.search(r'\b(dijo|preguntó|exclamó|respondió|explicó|comentó)\b', texto_mod, re.IGNORECASE):
            todas_preguntas = bool(re.match(r'^(?:¿[^?]+?\?\s*)+$', texto_mod.strip()))
            condicionales_paralelos = bool(
                self.patron_condicional_paralelo.search(texto_mod)
                and ("si fuera" in texto_mod.lower() or "si él fuera" in texto_mod.lower() or "si ella fuera" in texto_mod.lower())
                and not self.patron_narrador_tercera.search(texto_mod)
            )
            if todas_preguntas or condicionales_paralelos:
                return f"<em>{texto_mod}</em>"

        if len(partes) >= 2:
            primera_oracion, ultima_oracion = partes[0], partes[-1]
            es_inicio_pensamiento = bool(
                self.patron_interjeccion.search(primera_oracion)
                or self.patron_1ra_persona.search(primera_oracion)
                or self.patron_epifania_fid.search(primera_oracion)
                or primera_oracion.startswith("¿")
                or primera_oracion.endswith("...")
            )
            es_fin_reaccion = bool(
                self.patron_clausula_reaccion.search(ultima_oracion)
                and not primera_oracion.startswith("—")
                and not self.patron_interjeccion.search(ultima_oracion)
                and not self.patron_1ra_persona.search(ultima_oracion)
            )
            if es_inicio_pensamiento and es_fin_reaccion:
                cuerpo_pensamiento = " ".join(partes[:-1]).replace("<em>", "").replace("</em>", "")
                return f"<em>{cuerpo_pensamiento}</em> {ultima_oracion}"

        parrafo_tiene_primera_persona = bool(
            self.patron_1ra_persona.search(texto_mod)
            or self.patron_interjeccion.search(texto_mod)
            or self.patron_epifania_fid.search(texto_mod)
            or self.patron_autocorreccion_y_apertura_mental.search(texto_mod)
            or self.patron_presente_evaluativo_fid.search(texto_mod)
            or self.patron_deduccion_modal_fid.search(texto_mod)
            or self.patron_conclusion_deductiva_fid.search(texto_mod)
        )

        es_pensamiento = [False] * len(partes)
        for idx, oracion in enumerate(partes):
            o_strip = oracion.strip()
            if "<em>" in o_strip:
                es_pensamiento[idx] = True
                continue
            if "<span" in o_strip or "<div" in o_strip or self.patron_narrador_tercera.search(o_strip):
                continue

            if (
                self.patron_interjeccion.search(o_strip)
                or self.patron_epifania_fid.search(o_strip)
                or self.patron_1ra_persona.search(o_strip)
                or self.patron_autocorreccion_y_apertura_mental.search(o_strip)
                or self.patron_presente_evaluativo_fid.search(o_strip)
                or self.patron_deduccion_modal_fid.search(o_strip)
                or self.patron_conclusion_deductiva_fid.search(o_strip)
            ):
                es_pensamiento[idx] = True
            elif self.patron_oracion_exclamativa_interrogativa.search(o_strip):
                if (
                    self.patron_1ra_persona.search(o_strip)
                    or self.patron_interjeccion.search(o_strip)
                    or self.patron_epifania_fid.search(o_strip)
                    or self.patron_introspectivo.search(o_strip)
                    or self.patron_autocorreccion_y_apertura_mental.search(o_strip)
                    or self.patron_presente_evaluativo_fid.search(o_strip)
                    or self.patron_deduccion_modal_fid.search(o_strip)
                    or parrafo_tiene_primera_persona
                    or (pov_actual_id and re.search(r'^\s*¿\s*(?:soy|será|acaso|habrá|debería|podría|estaré|tendré)\b', o_strip, re.IGNORECASE))
                ):
                    es_pensamiento[idx] = True

        indices_pensamiento = [i for i, es_p in enumerate(es_pensamiento) if es_p]
        if len(indices_pensamiento) >= 2:
            for p_idx in range(len(indices_pensamiento) - 1):
                idx_a, idx_b = indices_pensamiento[p_idx], indices_pensamiento[p_idx + 1]
                if idx_b - idx_a > 1:
                    puente_valido = all(
                        not (self._es_accion_narrador_externo(partes[k]) or self.patron_narrador_tercera.search(partes[k]) or partes[k].startswith("—"))
                        for k in range(idx_a + 1, idx_b)
                    )
                    if puente_valido:
                        for k in range(idx_a + 1, idx_b):
                            es_pensamiento[k] = True

        oraciones_procesadas = [
            (oracion if "<em>" in oracion else f"<em>{oracion}</em>") if es_pensamiento[idx] else oracion
            for idx, oracion in enumerate(partes)
        ]
        resultado = re.sub(r'</em>\s+<em>', ' ', " ".join(oraciones_procesadas))
        return self._desacoplar_narrador_de_em(resultado)

    def detectar_caja_especial(
        self,
        parrafo: str,
        generador_badge_fn=None
    ) -> Optional[Tuple[str, str]]:
        """Detecta si un párrafo activa una caja especial configurada en db_sitios_y_sistemas.json."""
        cajas = self.db_sitios_y_sistemas.get("cajas_especiales", {})
        parrafo_lower = parrafo.lower()

        for cid, cdata in cajas.items():
            for gatillo in cdata.get("palabras_gatillo", []):
                if re.search(rf'\b{re.escape(gatillo.lower())}\b', parrafo_lower):
                    clase_css = validar_lista_clases_css(cdata.get("clase_css", "special-box"), "special-box")
                    icono = escapar_html(cdata.get("icono", "ℹ️"))
                    titulo = escapar_html(cdata.get("titulo_caja", ""))
                    raw_fuente = cdata.get("fuente", "")
                    fuente = validar_fuente_css(raw_fuente, "") if raw_fuente else ""
                    estilo_inline = f' style="font-family: \'{fuente}\', monospace;"' if fuente else ""
                    badge_id = cdata.get("badge_personaje")
                    badge_html = f" {generador_badge_fn(badge_id)}" if (badge_id and generador_badge_fn) else ""
                    html = (
                        f'<div class="{clase_css}">\n'
                        f'  <div class="caja-header">\n'
                        f'    <span class="caja-icono">{icono}</span>\n'
                        f'    <strong class="caja-titulo">{titulo}</strong>{badge_html}\n'
                        f'  </div>\n'
                        f'  <p class="caja-contenido"{estilo_inline}>{parrafo}</p>\n'
                        f'</div>'
                    )
                    return cid, html
        return None

    def detectar_caja_estructural_universal(
        self,
        parrafo: str,
        lineas_siguientes: Optional[List[str]] = None
    ) -> Optional[Tuple[str, int]]:
        """Detector universal de cajas de lore (.special-box) para enumeraciones y definiciones."""
        p_strip = parrafo.strip()
        if not p_strip or p_strip.startswith("—") or p_strip.startswith("<"):
            return None
        if re.search(r'\b(dijo|preguntó|exclamó|respondió|sonrió|continuó|añadió|inquirió):\s*$', p_strip, re.IGNORECASE):
            return None

        patron_intro_enum = r'(?:(?:dos|tres|cuatro|cinco|\d+)\s+(?:posibilidades|etapas|fases|condiciones|reglas)|(?:posibilidades|etapas|fases|condiciones):)'
        tiene_intro_enum = bool(re.search(patron_intro_enum, p_strip, re.IGNORECASE))
        patron_items_inline = r'(?:Primero[,:]|Segundo[,:]|Tercero[,:]|1[\).]|2[\).]|etapa:)'
        coincidencias_items = list(re.finditer(patron_items_inline, p_strip, re.IGNORECASE))

        if tiene_intro_enum and len(coincidencias_items) >= 2:
            primer_item_idx = coincidencias_items[0].start()
            encabezado = p_strip[:primer_item_idx].strip()
            cuerpo_items = p_strip[primer_item_idx:].strip()
            items = [it.strip() for it in re.split(r'(?=(?:Primero[,:]|Segundo[,:]|Tercero[,:]|1[\).]|2[\).]))', cuerpo_items, flags=re.IGNORECASE) if it.strip()]
            if len(items) >= 2:
                items_html = "\n".join([f"    <li>{it}</li>" for it in items])
                return f'<div class="special-box">\n  <strong>{encabezado}</strong>\n  <ul>\n{items_html}\n  </ul>\n</div>', 0

        m_lore = re.match(r'^([A-ZÁÉÍÓÚ][a-záéíóúñA-ZÁÉÍÓÚ\s]{3,40}):\s+([^\n]+)', p_strip)
        if m_lore:
            titulo, explicacion = m_lore.group(1).strip(), m_lore.group(2).strip()
            if any(w in explicacion.lower() for w in ["etapas", "fases", "niveles", "clasificación", "categorías"]):
                m_partes = re.split(r':\s*', explicacion, maxsplit=1)
                encabezado = f"{titulo}: {m_partes[0].strip()}"
                if len(m_partes) > 1:
                    subitems = [s.strip() for s in re.split(r'[,;]|\s+y\s+', m_partes[1]) if s.strip()]
                    if len(subitems) >= 2:
                        items_html = "\n".join([f"    <li><strong>Etapa {i+1}:</strong> {s.capitalize()}</li>" for i, s in enumerate(subitems)])
                        return f'<div class="special-box">\n  <strong>{encabezado}:</strong>\n  <ul>\n{items_html}\n  </ul>\n</div>', 0

            if lineas_siguientes:
                sig = lineas_siguientes[0].strip()
                if any(w in sig.lower() for w in ["etapas:", "fases:", "niveles:"]):
                    m_sig = re.split(r':\s*', sig, maxsplit=1)
                    if len(m_sig) > 1:
                        subitems = [s.strip() for s in re.split(r'[,;]|\s+y\s+', m_sig[1]) if s.strip()]
                        if len(subitems) >= 2:
                            items_html = "\n".join([f"    <li><strong>Etapa {i+1}:</strong> {s.capitalize()}</li>" for i, s in enumerate(subitems)])
                            return f'<div class="special-box">\n  <strong>{p_strip}</strong>\n  <p>{m_sig[0].strip()}:</p>\n  <ul>\n{items_html}\n  </ul>\n</div>', 1

        if p_strip.endswith(":") and tiene_intro_enum and lineas_siguientes:
            items_consumidos: List[str] = []
            for sig in lineas_siguientes:
                s_strip = sig.strip()
                if not s_strip or s_strip.startswith("—") or s_strip.startswith("<"):
                    break
                items_consumidos.append(s_strip)
            if len(items_consumidos) >= 2:
                items_html = "\n".join([f"    <li>{it}</li>" for it in items_consumidos])
                return f'<div class="special-box">\n  <strong>{p_strip}</strong>\n  <ul>\n{items_html}\n  </ul>\n</div>', len(items_consumidos)

        return None
