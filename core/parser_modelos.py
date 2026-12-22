"""
core/parser_modelos.py - Modelos de datos, excepciones y expresiones regulares morfosintácticas.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.nlp_dialogo import TokenDialogo


PATRON_INSCRIPCION_O_MENSAJE_MENTAL = re.compile(
    r'\b(?:un\s+mensaje|mensaje\s+.*\s+grabado|grabado\s+dentro\s+de\s+su\s+.*mente|escrito\s+en\s+la\s+portada|tres\s+palabras\s+escritas|la\s+página\s+decía|las\s+palabras\s+decían|un\s+letrero|una\s+frase)\b',
    re.IGNORECASE
)
PATRON_CONTEXTO_RECITACION_UNIVERSAL = re.compile(
    r'\b(recit[oó]|proclam[oó]|declam[oó]|ley[oó]\s+en\s+voz\s+alta|jur[oó]|enton[oó]|antigua\s+profec[íi]a|libro\s+en\s+la\s+mano|tomo\s+en\s+la\s+mano)\b',
    re.IGNORECASE
)
PATRON_REGISTRO_DECLAMATORIO_UNIVERSAL = re.compile(
    r'\b(juez\s+supremo|última\s+trompeta|juicio\s+final|juramento\s+sagrado|antigua\s+profec[íi]a|alfa\s+y\s+el\s+omega|decreto\s+divino|lo\s+más\s+íntimo\s+de\s+mi\s+alma)\b',
    re.IGNORECASE
)
PATRON_CONTEXTO_GRABADO_MENTAL = re.compile(
    r'\b(grabad[oas]+\s+en|inscripci[oó]n|palabras\s+de\s+sangre|mensaje\s+grabado|escrito\s+con\s+sangre|marcad[oas]+\s+(?:a\s+fuego|con\s+hierro))\b',
    re.IGNORECASE
)
PATRON_AUTOPRESENTACION = re.compile(
    r'\b(?:'
    r'(?:yo\s+soy|soy\s+yo,?\s*|mi\s+nombre\s+es|soy|me\s+llamo|it\'?s\s+me,?\s*|i\s+am|my\s+name\s+is)\s+([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)'
    r'|(?:aqu[íi]|habla)\s+([A-ZÁÉÍÓÚ][a-záéíóúñ]{2,})\s+(?:informando|reportando|al\s+habla)'
    r'|this\s+is\s+([A-Z][a-z]{2,})\s+reporting'
    r')\b',
    re.IGNORECASE
)
PATRON_CONTEXTO_OBRA_LIBRO = re.compile(
    r'\b(?:libro|libros|cubierta|portada|titul(?:ad[oa]|a|ó|an)?|obra|obras|tomo|volumen|manuscrito|novela|'
    r'cuento|cuentos|relato|relatos|poema|poemas|cr[oó]nica|cr[oó]nicas|'
    r'idioma|idiomas|dialecto|lengua|lenguaje|prestaste|prest[oó]|devolvi[oó]|recomend[oó]|'
    r'extracto|texto\s+original|pasaje|cita|'
    r'investigaci[oó]n|diccionario|grimorio|le[ií]a|ley[oó]|t[ií]tulo|c[oó]digo|manual|m[eé]todo|t[eé]cnica|arte|pergamino|escritura|sutra|code)\b',
    re.IGNORECASE
)
PATRON_INTRO_COGNITIVA_PARRAFO = re.compile(
    r'\b(?:'
    r'respuesta\s+en\s+su\s+(?:coraz[oó]n|mente|interior)'
    r'|pensaba\s+en\s+el\s+pasado|recordaba\s+el\s+pasado'
    r'|idea\s+en\s+su\s+mente|sus\s+primeros\s+pensamientos'
    r'|pens[oó]\s+para\s+s[ií]|se\s+dijo\s+en\s+silencio'
    r'|proceso\s+de\s+pensamiento|l[íi]nea\s+de\s+pensamiento|pensamientos\s+ansiosos'
    r'|tren\s+de\s+pensamiento|thought\s+process|train\s+of\s+thought'
    r')\b',
    re.IGNORECASE
)
PATRON_RANGO_PODER = re.compile(
    r'\b((?i:rango|grado|nivel|categor[ií]a)\s+(?!(?i:de|del|en|a|al|con|por|para|que|y|o|su|sus|mi|mis|el|la|los|las|un|una|alto|bajo)\b)([A-ZÁÉÍÓÚ][a-záéíóúñ]{2,}|[SABCDEF]+|(?i:supremo|ancestral|primordial|abisal|celestial|santo|divino|mortal|legendario|épico|epico|mítico|mitico)))\b'
)
PATRON_APODO_AMENAZA = re.compile(
    r"(?<![a-zA-ZáéíóúñÁÉÍÓÚÑ])['‘’]([A-ZÁÉÍÓÚ][a-záéíóúñA-ZÁÉÍÓÚÑ\-]+(?:\s+[a-záéíóúñA-ZÁÉÍÓÚÑ\-]+){1,7})['‘’](?![a-zA-ZáéíóúñÁÉÍÓÚÑ])"
)
PATRON_ESCRITURA_EFIMERA_NARRATIVA = re.compile(
    r'^([^\n«"]*?\b(?:(?:(?:manchas|gotas|rastros?|trazos?|hilillos?|runas?)\s+(?:de\s+(?:humedad|agua|sangre|tinta|ceniza|humo|polvo)|h[uú]medas?)|humedad\s+sobre\s+[^\n«"]{1,25}|vaho\s+en\s+[^\n«"]{1,25})\b[^\n«"]*?(?:formar(?:on)?|formaban|formando)|(?:formar(?:on)?|formaban|formando)\s+(?:las\s+manchas|manchas|gotas|rastros?|trazos?|runas?)\s+de\s+(?:agua|humedad|sangre|tinta|ceniza|humo|polvo))\b[^\n«"]*?)(?:[ \t]+\b(?:las\s+palabras|una?)\b)?[ \t]*:?[ \t]*(?:<em>|\*)?«([^»\n]+)»(?:</em>|\*)?\.?[ \t]*([\s\S]*)$',
    re.IGNORECASE
)
MAPA_ELEMENTAL_ESCRITURA = [
    (re.compile(r'\b(?:sangre|gotas\s+de\s+sangre|manchas\s+de\s+sangre|rastros?\s+de\s+sangre)\b', re.IGNORECASE), "fx-escritura-sangre", "🩸"),
    (re.compile(r'\b(?:humo|neblina|vaho|niebla|aliento\s+helado)\b', re.IGNORECASE), "fx-escritura-vaho", "💨"),
    (re.compile(r'\b(?:fuego|cenizas?|brasas?|quemaduras?|llamas?)\b', re.IGNORECASE), "fx-escritura-fuego", "🔥"),
    (re.compile(r'\b(?:polvo|tierra|marcas?\s+en\s+la\s+piedra|grietas?|arena)\b', re.IGNORECASE), "fx-escritura-tierra", "🪨"),
    (re.compile(r'\b(?:agua|humedad|gotas\s+de\s+agua|manchas\s+de\s+(?:agua|humedad)|cristal\s+empañado)\b', re.IGNORECASE), "fx-escritura-agua", "💧"),
]

def detectar_clase_elemental_escritura(contexto: str) -> Tuple[str, str]:
    """Detecta clase CSS e ícono elemental para fenómenos de escritura efímera o sobrenatural."""
    for patron, css_cls, icono in MAPA_ELEMENTAL_ESCRITURA:
        if patron.search(contexto):
            return css_cls, icono
    return "fx-escritura-agua", "💧"

PATRON_CIERRE_PENSO_DUAL = re.compile(
    r'^(?:(?P<pre_narrativa>.+?[.!?])\s+)?'
    r'(?P<badge_prev><span[^>]*class="[^"]*thought-badge[^"]*"[^>]*>[\s\S]*?</span>\s*)?'
    r'<em>(?P<pensamiento>(?:<span[^>]*>.*?</span>|[^<])+?)</em>\s*[,;:.—\-\s]*'
    r'(?:'
    r'(?:(?:frunci[oó]\s+el\s+ceño|suspir[oó]|asinti[oó]|sonri[oó])\s+)?'
    r'(?:pens[oó]|pensaba|reflexion[oó]|reflexionaba|medit[oó]|meditaba|cavil[oó]|cavilaba|se\s+dijo|se\s+pregunt[oó]|se\s+quej[oó]|se\s+autoconvenci[oó]|refunfuñ[oó]|rezong[oó]|rezongaba|murmur[oó])\s+'
    r'(?P<autor1>(?!(?i:mientras|cuando|al|antes|tras|para|en|con|de|el|la|los|las|un|una)\b)[A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+(?!(?i:mientras|cuando|al|antes|tras|para|en|con|de|el|la|los|las|un|una|por|durante|brevemente|interiormente|internamente|mentalmente)\b)[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?)'
    r'|'
    r'(?:(?:frunci[oó]\s+el\s+ceño|suspir[oó]|asinti[oó]|sonri[oó])\s+)?'
    r'(?P<autor2>(?!(?i:mientras|cuando|al|antes|tras|para|en|con|de|el|la|los|las|un|una)\b)[A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+(?!(?i:mientras|cuando|al|antes|tras|para|en|con|de|el|la|los|las|un|una|por|durante|brevemente|interiormente|internamente|mentalmente|pens[oó]|pensaba|reflexion[oó]|reflexionaba|medit[oó]|meditaba|cavil[oó]|cavilaba|se|frunci[oó]|suspir[oó]|asinti[oó]|sonri[oó]|murmur[oó]|refunfuñ[oó]|rezong[oó])\b)[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?)\s+'
    r'(?:frunci[oó]\s+el\s+ceño\s+)?(?:mientras\s+)?'
    r'(?:pens[oó]|pensaba|reflexion[oó]|reflexionaba|medit[oó]|meditaba|cavil[oó]|cavilaba|se\s+dijo|se\s+pregunt[oó]|se\s+quej[oó]|se\s+autoconvenci[oó]|refunfuñ[oó]|rezong[oó]|rezongaba|murmur[oó])'
    r')'
    r'(?:\s+(?:(?!(?:mientras|cuando|al\s+[a-záéíóúñ]+|antes\s+de|tras)\b)[^.!?\s]+\s*){1,7})?'
    r'(?P<subordinada>\s*(?:mientras|cuando|al\s+[a-záéíóúñ]+|antes\s+de|tras)\s+[^.!?]+)?'
    r'\s*(?:\.|$)\s*(?P<resto>.*)$',
    re.IGNORECASE
)
PATRON_VERBOS_ACCION_NARRATIVA = (
    r'dej[oó]|puso|mir[oó]|observ[oó]|sac[oó]|parpade[oó]|dio|tom[oó]|avanz[oó]|camin[oó]|frunci[oó]|fruncieron|'
    r'estrech[oó]|estrecharon|entrecerr[oó]|entrecerraron|sonri[oó]|suspir[oó]|asinti[oó]|neg[oó]|exhal[oó]|sali[oó]|'
    r'retrocedi[oó]|inclin[oó]|abri[oó]|abrieron|cerr[oó]|cerraron|se\s+rasc[oó]|confiaba|estaba\s+segur[oó]|'
    r'sabía|asumi[oó]|levant[oó]|levantaron|alz[oó]|alzaron|sent[oó]|guard[oó]|acerc[oó]|escribi[oó]|escribía|'
    r'recorri[oó]|volvi[oó]|tomaba|miraba|pensaba|cre[íi]a|era|eran|estaba|estaban|ten[íi]a|hab[íi]a|hizo|hac[íi]a|'
    r'conoc[íi]a|segu[íi]a|parec[íi]a|pod[íi]a|quer[íi]a|fue|sinti[oó]|brillaron|temblaron|contrajeron|curvaron|arquearon|'
    r'inundaron|arremolinaron|cruzaron|surgieron|brotaron|envolvi[oó]|desvaneci[oó]|record[oó]|decidi[oó]|comprendi[oó]|entendi[oó]|supo|sintieron|quedaron'
)
PATRON_ACCION_ANTES_EM = re.compile(
    rf'^((?:[^<\n]+?\b(?:{PATRON_VERBOS_ACCION_NARRATIVA})\b)(?:[^<.\n!?]|\.(?=\S))*[.!?])[ \t]+'
    r'((?:<span[^>]*class="[^"]*thought-badge[^"]*"[^>]*>[^<]*</span>[ \t]+)?<em>[\s\S]+)$',
    re.IGNORECASE
)
PATRON_VOCAL_RESCUE = re.compile(
    r'^<em>(?P<texto>[^<]+?)(?:,\s*)?</em>\s*(?P<acotacion>(?:murmur[oó]|susurr[oó]|suspir[oó]|dijo|pregunt[oó]|exclam[oó])\s+[^<]+)$',
    re.IGNORECASE
)
PATRON_MODIFICADOR_INTERNO_TEXTO = re.compile(
    r'\b(?:to\s+(?:himself|herself|themselves|oneself)|internally|silently|'
    r'para\s+s[ií](?:\s+mism[oa])?|para\s+sus\s+adentros|interiormente|en\s+silencio)\b',
    re.IGNORECASE
)
PATRON_PENSAMIENTO_PUNTUADO = re.compile(
    r'^([\s\S]+?\.)\s*([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)\s+'
    r'(reflexionaba|reflexion[oó]|pensaba|pens[oó]|cavilaba|cavil[oó]|meditaba|medit[oó])'
    r'(?:\s+(?:para\s+s[ií](?:\s+mism[oa])?|para\s+sus\s+adentros|en\s+silencio|interiormente))?\.?\s*$',
    re.IGNORECASE
)
PATRON_FX_DINAMICO = re.compile(
    r'⟦FX:(?P<style>[a-zA-Z0-9_+ \t-]+)\|(?P<text>[^⟧]+)⟧'
)
PATRON_VINETA_SVG = re.compile(
    r'⟦VINETA_SVG:\s*(?P<svg><svg\b[\s\S]*?</svg>)\s*⟧',
    re.IGNORECASE,
)
PATRON_ILUSTRACION_EDITORIAL = re.compile(
    r'⟦ILUSTRACION\s*:[^⟧]*⟧',
    re.IGNORECASE,
)
PATRON_PROPUESTA_FX = re.compile(
    r'⟦PROPUESTA_FX:\s*(?P<propuesta>\{[^⟧]+\})\s*⟧'
)
PATRON_PROPUESTA_ENTIDAD = re.compile(
    r'⟦PROPUESTA_ENTIDAD:\s*(?P<propuesta>\{[^⟧]+\})\s*⟧'
)
PATRON_INSTITUCION_UNIVERSAL = re.compile(
    r'\b((?:la\s+|el\s+)?(?:Iglesia|Orden|Culto|Templo|Secta|Unión|Gremio|Santuario|Hermandad|Cónclave|Tribunal)\s+(?:de\s+(?:la\s+|el\s+|los\s+|las\s+)?)?[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)\b',
    re.IGNORECASE
)
PATRON_ARMA_MALDITA_UNIVERSAL = re.compile(
    r'\b((?:la\s+|el\s+)?(?:espada|daga|arco|lanza|hoja|guadaña|hacha|maza|escudo|bastón)\s+(?:maldit[oa]|demoníac[oa]|profan[oa]|devorador[a]?|abismal|sangrient[oa]|espectral|oscur[oa]|hechizad[oa]|ancestral|sellad[oa])(?:,\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+|(?:\s+de\s+(?:los\s+|las\s+|la\s+|el\s+)?[A-ZÁÉÍÓÚ][a-záéíóúñ]+|\s+de\s+[a-záéíóúñ]+|\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)*)'
    r'|(?i:el|la|su|un|una)\s+(?:Espejo|C[áa]liz|Sello|Orbe|Grimorio|Altar|Trono|Corona|Reliquia)\s+(?:del?|de\s+la)\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+(?:de\s+|del\s+)?[A-ZÁÉÍÓÚ][a-záéíóúñ]+)*)\b'
)
PATRON_CONTEXTO_CORO_TRANSEUNTES = re.compile(
    r'\b(?:la\s+gente\s+que\s+pasaba|los\s+transe[uú]ntes|la\s+multitud|los\s+presentes|quienes\s+pasaban|los\s+colegas|los\s+subordinados|los\s+empleados|el\s+personal|la\s+guardia|los\s+guardias)\b[^.!?]*?\b(?:saludaba[n]?|saludaron|murmuraba[n]?|hablaba[n]?|dec[ií]a[n]?|comentaba[n]?|inclinaba[n]?|hicieron\s+una\s+reverencia)\b'
    r'|\b(?:mientras\s+caminaba|a\s+su\s+paso|por\s+el\s+pasillo|en\s+el\s+corredor)\b[^.!?]*?\b(?:salud(?:os?|aban?)|murmullos?|voces)\b',
    re.IGNORECASE
)
PATRON_ACOTACION_COMPUESTA_DESPRENDIDA = re.compile(
    r'^(?:—|--)?\s*([A-ZÁÉÍÓÚ][^—"\n«»]+?\by\s+'
    r'(?:grit[oó]|exclam[oó]|pregunt[oó]|dijo|rugi[oó]|bram[oó]|susurr[oó]|murmur[oó]|'
    r'a[ñn]adi[oó]|proclam[oó]|profiri[oó]|inquir[ií][oó]|respondi[oó]|orden[oó]))\.?\s*$',
    re.IGNORECASE
)
PATRON_SALIDA_SALA = re.compile(
    r'\b(?:sali[oó]\s+a\s+zancadas\s+por\s+la\s+puerta|sali[oó]\s+de\s+la\s+oficina|sali[oó]\s+de\s+la\s+habitaci[oó]n|se\s+dirigi[oó]\s+a\s+los\s+ascensores|cerr[oó]\s+la\s+puerta\s+tras\s+de\s+s[ií])\b',
    re.IGNORECASE
)
PATRON_CONECTORES_ACOTACION_MAYUS = re.compile(
    r'(\b[a-záéíóúñ]+(?:[oó]|i[oó]|ba|aron|óse|iose)\b\s+)(Con|Sin|En|Por|Para|Tras|Bajo|Sobre|Entre|Hacia|Desde|Mientras|Al|Como|Casi|Apenas|Luego|Después|Despues|Antes|Dando|Mirando|Haciendo|Sintiendo|Tratando)\b'
)
PATRON_SEPARADOR_ESCENA_LINEA = re.compile(
    r'^(?:\*{3,}|(?:\*\s+){2,}\*|-{3,}|(?:-\s+){2,}-|={3,}|~{3,}|——+|(?:—\s+){2,}—|<hr\b[^>]*\/?>|\.{3,}|(?:\.\s+){2,}\.|…+|(?:…\s+)+…)$',
    re.IGNORECASE,
)


def es_linea_separador_escena(linea: str) -> bool:
    """Retorna True solo cuando la línea completa es un divisor de escena aislado (……, ..., ***, ---, etc.)."""
    if not linea:
        return False
    return bool(PATRON_SEPARADOR_ESCENA_LINEA.match(linea.strip()))


class TextParserError(Exception):
    """Excepción base para errores de parseo morfosintáctico de texto."""
    pass


@dataclass
class ElementoTexto:
    """Representa un bloque atómico de texto estructurado."""
    tipo: str  # 'h1', 'h2', 'h3', 'separador', 'caja_sistema', 'dialogo', 'parrafo', 'html_bloque', 'ilustracion_slot'
    contenido_raw: str
    contenido_html: str
    personaje_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    tokens: List[TokenDialogo] = field(default_factory=list)

    @property
    def contenido(self) -> str:
        return self.contenido_html

    @contenido.setter
    def contenido(self, valor: str) -> None:
        self.contenido_html = valor


# Re-exportación canónica del pre-sanitizador universal (Regla Invariante #2)
from core.parser_pre_sanitizador import sanitizar_rayas_espurias_y_asteriscos


