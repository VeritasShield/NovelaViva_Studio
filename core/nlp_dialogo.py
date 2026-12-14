"""
core/nlp_dialogo.py - Fachada unificada de tokenización de diálogos y atribución (<= 350 LOC).
Responsabilidad: Orquestación delegada de léxico, menciones de entidades, introducción y ping-pong.
"""

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from core.nlp_entidades_menciones import (
    buscar_menciones_personajes,
    distancia_edicion_levenshtein,
    es_objeto_preposicional,
    resolver_identidad_difusa_universal,
)
from core.nlp_hablante_intro import (
    detectar_introduccion_habla,
    extraer_hablante_introduccion_dos_puntos,
)
from core.nlp_lexico_dialogo import (
    PATRON_IDIOMAS_SOMATICOS_BLOQUEADOS,
    PATRON_SUJETO_ROL_GENERICO,
    PREPOSICIONES_OBJETO,
    TokenDialogo,
    VERBOS_GESTO_REACCION,
    VERBOS_SINTETICOS_A_NORMALIZAR,
    compilar_lexico_verbos,
    construir_mapeo_alias_personajes,
)

logger = logging.getLogger("NovelaViva.NLPDialogo")


class GestorDialogoNLP:
    """Maneja la tokenización de diálogos en raya (—), resolución de acotaciones y cola ping-pong."""

    PREPOSICIONES_OBJETO = PREPOSICIONES_OBJETO
    VERBOS_GESTO_REACCION = VERBOS_GESTO_REACCION
    VERBOS_SINTETICOS_A_NORMALIZAR = VERBOS_SINTETICOS_A_NORMALIZAR

    def __init__(
        self,
        db_personajes: Dict[str, Any],
        verbos_dialogo: Dict[str, Any]
    ) -> None:
        self.db_personajes = db_personajes
        self.verbos_dialogo = verbos_dialogo
        self.cola_ping_pong: List[str] = []
        self.interlocutores_activos: List[str] = []
        self.ultimo_hablante: Optional[str] = None
        self.ultimo_texto_hablado: Optional[str] = None
        self._mapeo_alias: List[Tuple[str, str]] = []
        self._compilar_reglas()

    def _compilar_reglas(self) -> None:
        (
            self.verbos_habla_set,
            self.re_verbo_habla,
            self.re_somatico_preposicional,
            self.patron_raices_somaticas_str,
            self.re_somatico_acotacion_voz
        ) = compilar_lexico_verbos(self.verbos_dialogo)
        raices_som = getattr(self, "patron_raices_somaticas_str", "apag|quebr|desvanec|suaviz|entrecort|ahog|alz")
        self._re_acotacion_verbos = re.compile(
            r'\b(?:(?:me|te|se|le|les|nos)\s+)?'
            r'(?:'
            r'(d[ií]j|pregunt|exclam|murmur|grit|susurr|respond|contest|añad|agreg|mint|mient|ment[ií]|fing|'
            r'sonri|pens|inquir|orden|bram|rug|clam|aull|chill|solloz|gim|suplic|'
            r'jade|mascull|sise|musit|sonde|indag|interrog|cuestion|espet|reproch|'
            r'increp|rezong|gruñ|brom|ironiz|burl|tartamud|titube|vacil|interrump|balbuc|'
            r'ataj|repus|replic|declar|afirm|mencion|expres|aclar|asegur|'
            r'advert|explic|sostuv|demand|vocifer|mof|carcaj|prosigui|'
            r'continu|propus|ofrec|present|invit|brind|salud|felicit|asinti?|'
            r'remarc|refunfuñ|refunfun|report|inform|reprend|regañ|amonest|'
            r'pid|ped|consol|disculp|ley|le[ií]|anim|frunci?|mir[oó]|mirab|observ|levant|puso|abr|cerr|avanz|retrocedi|retir|extend|'
            r'reflexion|confes|amenaz|maldij|maldec|consider|conclu|cavil|deduj|supus|revel|protest|objet|'
            r'proclam|profir|profer|articul|escup|buf|averigu|confirm|quej|relat|recrimin|puntualiz|apostill|sentenci|narr|'
            rf'neg|despidi?|reconoc|admit|concluy|sugiri?|instru(?:y[oó]|ir)?|exhal|resopl|{raices_som})'
            r'(?:i[oó]|i[eé]ron|[oóeéia]|ieron|aron|ía|aba)?'
            r'|(?:promet|exig)(?:i[oó]|i[eé]ron|ía|ían)'
            r')'
            r'(?:me|te|se|le|les|la|lo|nos|os)?\b'
        )
        self._re_acotacion_inquit_cap = re.compile(r'^[a-záéíóúñ]+(?:[oó]|i[oó]|aba|[íi]a|aron|ieron)\s+[A-ZÁÉÍÓÚ]')
        self._re_acotacion_gerundio_pref = re.compile(
            r'^(?:me\s+dije|para\s+sus\s+adentros|con\s+voz|mirando|al\s+ver|mientras|'
            r'[a-zñáéíóú]+(?:\s+[a-zñáéíóú]+)?\s+(?:frunci[oó]|asinti[oó]|sonri[oó]|mir[oó]|observ[oó]|dio|tom[oó]|levant[oó]|suspir[oó]|abri[oó]|cerr[oó]|se\s+[a-zñáéíóú]+))'
        )

    def preparar_alias_personajes(self) -> None:
        """Prepara el mapeo de alias ordenado por longitud descendente."""
        self._mapeo_alias = construir_mapeo_alias_personajes(self.db_personajes)

    def es_objeto_preposicional(self, texto: str, inicio: int, fin: Optional[int] = None) -> bool:
        """Determina si el antropónimo es objeto preposicional o mención referencial."""
        return es_objeto_preposicional(
            texto, inicio, fin, self.re_somatico_preposicional, self.PREPOSICIONES_OBJETO
        )

    def buscar_menciones_personajes(self, texto: str) -> List[Tuple[int, int, str, str, bool]]:
        """Encuentra menciones de personajes retornando (inicio, fin, texto_coincidencia, personaje_id, es_objeto)."""
        if not self._mapeo_alias:
            self.preparar_alias_personajes()
        return buscar_menciones_personajes(
            texto, self._mapeo_alias, self.db_personajes, self.re_somatico_preposicional, self.PREPOSICIONES_OBJETO
        )

    @staticmethod
    def _distancia_edicion_levenshtein(s1: str, s2: str) -> int:
        return distancia_edicion_levenshtein(s1, s2)

    def resolver_identidad_difusa_universal(
        self,
        nombre_candidato: str,
        entidades_conocidas: Optional[Dict[str, Any]] = None
    ) -> Optional[str]:
        db = entidades_conocidas if entidades_conocidas is not None else self.db_personajes
        return resolver_identidad_difusa_universal(nombre_candidato, db)

    def registrar_hablante(self, personaje_id: Optional[str], texto_habla: Optional[str] = None) -> None:
        """Registra al hablante en la cola Ping-Pong y mantiene la ventana deslizante exacta de 2 interlocutores."""
        if not personaje_id:
            return
        if texto_habla:
            self.ultimo_texto_hablado = texto_habla
        if personaje_id == "__ROL_ANONIMO__":
            return
        self.ultimo_hablante = personaje_id
        if not self.cola_ping_pong or self.cola_ping_pong[-1] != personaje_id:
            self.cola_ping_pong.append(personaje_id)
        if len(self.cola_ping_pong) > 4:
            self.cola_ping_pong.pop(0)

        if personaje_id in self.interlocutores_activos:
            self.interlocutores_activos.remove(personaje_id)
        self.interlocutores_activos.append(personaje_id)
        if len(self.interlocutores_activos) > 2:
            self.interlocutores_activos = self.interlocutores_activos[-2:]

    def resolver_hablante_ping_pong(self) -> Optional[str]:
        """Alterna el interlocutor en una conversación directa de dos personajes."""
        if len(self.interlocutores_activos) == 2 and self.ultimo_hablante:
            for p in self.interlocutores_activos:
                if p != self.ultimo_hablante:
                    return p
        if len(self.cola_ping_pong) >= 2:
            return self.cola_ping_pong[-2]
        return None

    def reiniciar_cola_ping_pong(self, reset_interlocutores: bool = False) -> None:
        self.cola_ping_pong.clear()
        self.ultimo_texto_hablado = None
        if reset_interlocutores:
            self.interlocutores_activos.clear()
            self.ultimo_hablante = None

    def detectar_introduccion_habla(
        self,
        parrafo: str,
        pov_actual_id: Optional[str] = None
    ) -> Optional[Tuple[str, str]]:
        return detectar_introduccion_habla(parrafo, pov_actual_id, self)

    def extraer_hablante_introduccion_dos_puntos(
        self,
        texto_previo: str,
        pov_actual_id: Optional[str] = None
    ) -> Optional[str]:
        return extraer_hablante_introduccion_dos_puntos(texto_previo, pov_actual_id, self)

    def es_texto_acotacion(self, texto: str) -> bool:
        """Determina si un fragmento entre rayas es una acotación narrativa vs parte de habla."""
        texto_plano = re.sub(r'<[^>]+>', '', texto or '').strip()
        t = texto_plano.lower()
        if not t:
            return False
        if self._re_acotacion_verbos.search(t):
            return True
        if self.re_verbo_habla.search(t):
            return True
        if hasattr(self, "re_somatico_acotacion_voz") and self.re_somatico_acotacion_voz.search(t):
            return True
        if self._re_acotacion_inquit_cap.match(texto_plano) and self.buscar_menciones_personajes(texto_plano):
            return True
        if self._re_acotacion_gerundio_pref.match(t):
            return True
        return False

    def resolver_acotacion_dialogo(
        self,
        acotacion: str,
        hablante_previo: Optional[str] = None
    ) -> Tuple[Optional[str], Optional[str]]:
        """Analiza la acotación para identificar el verbo dicendi y el sujeto que lo emite."""
        verbo_match = self.re_verbo_habla.search(acotacion)
        verbo = verbo_match.group(1).lower() if verbo_match else None
        if verbo and PATRON_IDIOMAS_SOMATICOS_BLOQUEADOS.search(acotacion):
            verbo = None

        menciones = self.buscar_menciones_personajes(acotacion)
        if menciones:
            for _, _, _, pid, es_obj in menciones:
                if not es_obj:
                    return pid, verbo
            return None, verbo

        m_rol = PATRON_SUJETO_ROL_GENERICO.search(acotacion)
        if m_rol:
            prefijo = acotacion[:m_rol.start()].rstrip().lower()
            palabras_pre = re.split(r'[\s,]+', prefijo)
            es_obj = bool(palabras_pre and palabras_pre[-1] in self.PREPOSICIONES_OBJETO)
            if not es_obj:
                return "__ROL_ANONIMO__", verbo

        if verbo and hablante_previo:
            return hablante_previo, verbo

        return None, verbo

    def tokenizar_linea_dialogo(self, linea: str) -> List[TokenDialogo]:
        """Divide una línea que comienza con raya (—) en tokens alternados de habla y acotaciones."""
        linea_limpia = linea.strip()
        if not linea_limpia.startswith('—') and not linea_limpia.startswith('--'):
            return [TokenDialogo(tipo='HABLA', contenido=linea)]

        resto = re.sub(r'^(?:⟦[HP]:[^⟧]+⟧\s*)?(?:—|--)\s*', '', linea)
        if not resto:
            return [TokenDialogo(tipo='HABLA', contenido='')]

        cierre_inicial = resto.endswith('—')
        resto_sin_cierre = resto[:-1] if cierre_inicial else resto
        resto_plano = re.sub(r'<[^>]+>', '', resto_sin_cierre).strip()
        palabras_resto = resto_plano.split()
        es_habla_evidente = (
            len(palabras_resto) > 7 or
            resto_plano.startswith(("¡", "¿")) or
            resto_plano.endswith(("!", "?")) or
            (palabras_resto and palabras_resto[0].strip("¡¿,.\"\'—").lower() in {
                "sí", "si", "no", "pero", "qué", "que", "cómo", "como", "por", "cuándo", "donde",
                "hola", "bienvenido", "bienvenida", "buenos", "buenas", "oye", "mira", "espera", "gracias"
            })
        )
        if not es_habla_evidente and self.es_texto_acotacion(resto_plano) and '—' not in resto_plano:
            return [TokenDialogo(tipo='ACOTACION', contenido=resto_sin_cierre, guion_cierre=cierre_inicial)]

        tokens: List[TokenDialogo] = []
        patron_inciso = re.compile(r'(?:\s+|^)—\s*([^—\n]+?)(?:\s*—\.?|$)')

        ultimo_fin = 0
        for match in patron_inciso.finditer(resto):
            inicio_m, fin_m = match.span()
            texto_candidato = match.group(1).strip()

            if self.es_texto_acotacion(texto_candidato):
                if inicio_m > ultimo_fin:
                    texto_habla = resto[ultimo_fin:inicio_m].strip()
                    if texto_habla:
                        tokens.append(TokenDialogo(tipo='HABLA', contenido=texto_habla))

                tiene_cierre = bool(re.search(r'—\.?$', match.group(0).rstrip()))
                narracion_extra: Optional[str] = None
                habla_continuacion: Optional[str] = None
                if not tiene_cierre and '. ' in texto_candidato:
                    partes_punto = texto_candidato.split('. ', 1)
                    candidato_acotacion = partes_punto[0].strip() + '.'
                    candidato_narracion = partes_punto[1].strip()
                    if self.es_texto_acotacion(candidato_acotacion):
                        es_habla_cont = (
                            candidato_narracion.startswith(("¿", "¡", "«", "“", '"', "—"))
                            or candidato_narracion.endswith(("?", "!"))
                        )
                        if es_habla_cont:
                            texto_candidato = candidato_acotacion
                            habla_continuacion = f" {candidato_narracion}"
                        elif len(candidato_narracion.split()) > 7 or candidato_narracion.endswith(':'):
                            texto_candidato = candidato_acotacion
                            narracion_extra = candidato_narracion

                tokens.append(TokenDialogo(
                    tipo='ACOTACION',
                    contenido=texto_candidato,
                    guion_cierre=tiene_cierre
                ))
                if habla_continuacion:
                    tokens.append(TokenDialogo(
                        tipo='HABLA',
                        contenido=habla_continuacion
                    ))
                elif narracion_extra:
                    tokens.append(TokenDialogo(
                        tipo='NARRACION_CONTINUA',
                        contenido=narracion_extra
                    ))
                ultimo_fin = fin_m

        if ultimo_fin < len(resto):
            texto_habla_final = resto[ultimo_fin:].strip()
            if texto_habla_final:
                tokens.append(TokenDialogo(tipo='HABLA', contenido=texto_habla_final))

        if not tokens:
            tokens.append(TokenDialogo(tipo='HABLA', contenido=resto))

        return tokens
