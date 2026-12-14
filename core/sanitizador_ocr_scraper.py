"""
core/sanitizador_ocr_scraper.py - Purga de ruido de scrapers y reparación morfológica OCR (<= 350 LOC).
"""

import re
from typing import Set

from core.sanitizador_titulos_incisos import separar_onomatopeya_o_dialogo_de_titulo

VALID_SHORT_WORDS: Set[str] = {
    # Inglés
    "a", "i", "an", "as", "at", "be", "by", "do", "go", "he", "hi", "if", "in",
    "is", "it", "me", "my", "no", "of", "oh", "on", "or", "so", "to", "up", "us", "we", "am",
    # Español
    "y", "e", "o", "u", "a", "al", "de", "el", "en", "es", "la", "le", "lo",
    "mi", "ni", "no", "se", "si", "sí", "su", "te", "tu", "tú", "un", "va", "ve", "ya", "yo"
}


def reparar_roturas_ocr_morfologicas(texto: str) -> str:
    """Motor morfológico universal de reparación de roturas OCR (Engine B)."""
    if not texto:
        return ""

    limpio = texto

    # 1. Contracciones y apóstrofes con espacios anómalos
    limpio = re.sub(r"\bain\s*[‘'’]\s*t\b", "ain't", limpio, flags=re.IGNORECASE)
    limpio = re.sub(r"\b([a-zA-Z]+)\s+[‘'’]\s*([a-zA-Z]+)\b", r"\1'\2", limpio)

    # 2. Reensamblaje morfológico de sufijos ingleses
    sufijos_patron = r'(ing|ed|tion|tions|ly|er|ers|est|ment|ments|ness|ible)'

    def _reensamblar_sufijo(m: re.Match) -> str:
        raiz, sufijo = m.group(1), m.group(2)
        if raiz.lower() in {"to", "do", "go", "be", "me", "we", "he", "so", "no", "if"}:
            return m.group(0)
        return f"{raiz}{sufijo}"

    limpio = re.sub(
        rf'\b([a-zA-Z]{{2,}})\s+{sufijos_patron}\b',
        _reensamblar_sufijo,
        limpio,
        flags=re.IGNORECASE
    )

    # 3. Prefijos desprendidos de consonante minúscula o dígrafo 'th'
    def _reensamblar_prefijo(m: re.Match) -> str:
        pref, resto = m.group(1), m.group(2)
        if pref.lower() in VALID_SHORT_WORDS:
            return m.group(0)
        return f"{pref}{resto}"

    limpio = re.sub(
        r'\b([b-df-hj-np-tv-z]|th)\s+([a-z]{2,})\b',
        _reensamblar_prefijo,
        limpio
    )

    # 4. Sufijos desprendidos de consonante minúscula única (excluye rangos 'Rank S' y romanos 'Siglo X')
    def _reensamblar_consonante_final(m: re.Match) -> str:
        raiz, suf = m.group(1), m.group(2)
        if suf.lower() in VALID_SHORT_WORDS:
            return m.group(0)
        if suf.lower() in {"s", "x", "v"} and raiz.lower() in {"rank", "rango", "nivel", "clase", "grado", "tipo", "siglo", "fase", "etapa"}:
            return m.group(0)
        return f"{raiz}{suf}"

    limpio = re.sub(
        r'\b([a-zA-Z]{2,})\s+([b-df-hj-np-tv-z])\b(?!\-)',
        _reensamblar_consonante_final,
        limpio
    )

    # 5. Artículos y giros adverbiales divididos por OCR
    limpio = re.sub(r'\ba\s+n\s+([aeiouhAEIOUH])', r'an \1', limpio)
    limpio = re.sub(r'\bn\s+o\s+one\b', 'no one', limpio, flags=re.IGNORECASE)
    limpio = re.sub(
        r'\b(push(?:ed)?|turn(?:ed)?|wash(?:ed)?|run|ran|walk(?:ed)?|fad(?:ed)?|cast|mov(?:ed)?|far)\s+a\s+way\b',
        r'\1 away',
        limpio,
        flags=re.IGNORECASE
    )
    limpio = re.sub(
        r'\ba\s+way\s+(from|to|back|out|down|through|into)\b',
        r'away \1',
        limpio,
        flags=re.IGNORECASE
    )

    # 6. Reparación de palabras compuestas divididas por OCR
    limpio = re.sub(r'\btea\s+cup\b', 'teacup', limpio, flags=re.IGNORECASE)
    limpio = re.sub(r'\bcounter\s+top\b', 'countertop', limpio, flags=re.IGNORECASE)
    limpio = re.sub(r'\bkind\s+hearted\b', 'kind-hearted', limpio, flags=re.IGNORECASE)
    limpio = re.sub(r'\blow\s+cut\b', 'low-cut', limpio, flags=re.IGNORECASE)
    limpio = re.sub(r'\bheart\s+to\s+heart\b', 'heart-to-heart', limpio, flags=re.IGNORECASE)

    return limpio


def limpiar_ruido_scraper(texto: str) -> str:
    """Elimina anuncios residuales de web scrapers, avisos de capítulos y repara roturas de OCR."""
    if not texto:
        return ""

    limpio = texto.replace('\r\n', '\n').replace('\r', '\n').replace('\xa0', ' ')

    # 1. Deduplicación de encabezados repetidos/truncados en la misma línea
    limpio = re.sub(
        r'^\s*(?:Chapter|Cap[ií]tulo)\s+(\d+)\s*:[^\n]*?\s+((?:Chapter|Cap[ií]tulo)\s+\1\s*:)',
        r'\2',
        limpio,
        flags=re.IGNORECASE | re.MULTILINE
    )

    # 2. Eliminar avisos de scrapers y footers (sin truncar capítulos si aparece en cuerpo)
    patrones_scraper = [
        r'(?m)^\s*If you find any errors[^\n]*(?:\n\s*(?:Please\s+(?:report|let\s+us\s+know)|Click\s+here|Read\s+more|Download|Ads\s+popup)[^\n]*)*',
        r'<\s*report chapter\s*>',
        r'Ads popup,?\s*ads redirect[^\n]*',
        r'Please let us know[^\n]*',
        r'Download our app[^\n]*',
        r'Read more at [^\n]*',
        r'(?m)^\s*(?:Only|Read|Novel|Webnovel)\s*$',
    ]
    for pat in patrones_scraper:
        limpio = re.sub(pat, '', limpio, flags=re.IGNORECASE)

    limpio = re.sub(r'\s{2,}(?:Only|Read)\s{2,}', '  ', limpio)

    # 3. Aplicar Engine B de reparación morfológica OCR
    limpio = reparar_roturas_ocr_morfologicas(limpio)

    # 4. Limpieza de espacios anómalos antes de puntuación y artefactos
    limpio = re.sub(
        r"\b(el|la|los|las|un|una|de|del|a|al)(['‘’])([A-ZÁÉÍÓÚÑ])",
        r"\1 \2\3",
        limpio,
        flags=re.IGNORECASE
    )
    limpio = re.sub(
        r'\b(at|in|on|to|from|of|by)([A-Z][a-z]{2,})(\d+(?:st|nd|rd|th))\b',
        r'\1 \2 \3',
        limpio
    )
    limpio = re.sub(
        r'\b([A-Z][a-z]{2,})(\d+(?:st|nd|rd|th))\b',
        r'\1 \2',
        limpio
    )
    limpio = re.sub(r'(^|[\s\n(,|:])”\s*([a-zA-ZÁÉÍÓÚáéíóú¿¡])', r'\1“\2', limpio, flags=re.MULTILINE)
    limpio = re.sub(r'(?<![a-zA-Z0-9áéíóúÁÉÍÓÚñÑ.!?])([“"«])\s+([^\s"”»])', r'\1\2', limpio)
    limpio = re.sub(r'([a-zA-Z0-9.!?])\s+([”"»])(?=\s|[.,!?;]|$)', r'\1\2', limpio)
    limpio = re.sub(
        r'\b([a-z]{2,})\s+(He|She|They|It)\s+(said|asked|thought|replied|probed|turned|smiled|looked|nodded|sighed|stepped|walked|felt|knew|took|pulled)\b',
        r'\1. \2 \3',
        limpio
    )
    limpio = re.sub(r'([!\?\.])>', r'\1”', limpio)

    def _limpiar_corrupto_cierre(m: re.Match) -> str:
        linea_txt = m.group(0)
        if re.search(r'</?[a-zA-Z]', linea_txt):
            return linea_txt
        return re.sub(r'([a-zA-Z0-9])>\s*$', r'\1.', linea_txt)

    limpio = re.sub(r'^.*[a-zA-Z0-9]>\s*$', _limpiar_corrupto_cierre, limpio, flags=re.MULTILINE)
    limpio = re.sub(r'(?<![</a-zA-Z0-9_\-"\'])\b([a-zA-Z0-9])>\s+(?=[A-Z])', r'\1. ', limpio)
    limpio = re.sub(r'(?<=\s)[”"]\s+([A-ZÁÉÍÓÚ])', r'“\1', limpio)
    limpio = re.sub(r'[ \t]+([,\.!?:;])', r'\1', limpio)

    # 4.5. Separar em-dashes dobles tras puntuación terminal sin colapsar saltos de línea ni cierres HTML
    limpio = re.sub(r'(?<=[.!?])[ \t]*——[ \t]*', '\n\n——\n\n', limpio)
    limpio = re.sub(r'(\b\w+)[ \t]*——[ \t]*([“"«\'‘][^”"»\'’\n]+[”"»\'’])', r'\1: \2', limpio)
    limpio = re.sub(r'(?<=[^\s.!?>])[ \t]*——[ \t]*(?=[a-zA-Z0-9«“"\'‘])', ' — ', limpio)

    # 4.6. Normalización multi-novela
    limpio = re.sub(
        r'(?m)^\s*(?:Translator|Translated\s+by|Editor|Edited\s+by|Proofreader|TLC|PR|Traductor|Traducido\s+por)\s*:[^\n]+$',
        '',
        limpio,
        flags=re.IGNORECASE
    )
    limpio = re.sub(
        r'\b([A-Z][a-z]+\s+[A-Z][a-z]{2,})(and|or|but)\b',
        r'\1 \2',
        limpio
    )
    patron_cita_sin_cierre = re.compile(
        r'(^[“"«][^”"»\n]+?[.!?])\s+([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?\s+(?:said|asked|replied|muttered|chuckled|inquired|dijo|preguntó|respondió|murmuró)\b)',
        re.MULTILINE
    )
    limpio = patron_cita_sin_cierre.sub(r'\1” \2', limpio)

    patron_pensamiento_comilla_simple = re.compile(
        r'(?<!\w)[‘\']([A-ZÁÉÍÓÚ¿¡][^’\'\n]{3,}?[.!?…])[’\'](?!\w)'
    )
    limpio = patron_pensamiento_comilla_simple.sub(r'<em>\1</em>', limpio)

    limpio = re.sub(r'(?m)^\s*[✦❖◇◈▪]\s*$', '', limpio)
    limpio = re.sub(r'\s*[✦❖◇◈▪]+\s*$', '', limpio)
    limpio = re.sub(r'(?m)^\s*——\s*$', '\n\n——\n\n', limpio)
    limpio = re.sub(r'\n{3,}——\n{3,}', '\n\n——\n\n', limpio)

    # 5. Desacoplar texto narrativo u onomatopeyas pegadas a títulos
    limpio = separar_onomatopeya_o_dialogo_de_titulo(limpio)

    return limpio.strip()

