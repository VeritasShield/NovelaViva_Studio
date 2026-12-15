"""
core/nota_editor_formato.py - SSOT para normalización de cabeceras y renderizado de notas del editor.
"""

import re
from typing import Optional, Tuple

from core.sanitizador_html_css import escapar_html

EMOJI_NOTA_DEFECTO = "🍿"
TITULO_NOTA_EDITOR = "Nota del Editor:"
_RE_EM_LEX_NOTA = re.compile(r'<em(?:\s+class=["\']enfasis-lexico["\'])?>([\s\S]*?)</em>', re.IGNORECASE)
_RE_SENTINEL_EM_LEX = re.compile(r'⟦NV_EM_LEX:([^⟧]+)⟧')
_RE_CABECERA_NOTA = re.compile(
    r'^\s*(?:'
    r'\[\s*(?P<e1>[^\w\s\[\]]+?)?\s*(?:(?:Nota\s+del\s+)?Editor\s*:?)?\s*\]'
    r'|(?P<e2>[^\w\s\[\]¡¿«»"\'(]+)\s*(?=(?:Nota\s+del\s+)?Editor\s*:)'
    r'|(?:Nota\s+del\s+)?Editor\s*:'
    r')\s*',
    re.IGNORECASE,
)


def extraer_cabecera_nota_editor(html_nota: str) -> Tuple[str, str]:
    """Extrae el primer emoji de cabecera y devuelve (emoji, cuerpo_sin_cabeceras_duplicadas)."""
    bruto = (html_nota or '').replace("⟦NV_EM_LEX:", "")
    bruto = _RE_EM_LEX_NOTA.sub(
        lambda m: f"⟦NV_EM_LEX:{re.sub(r'<[^>]+>', '', m.group(1)).replace('⟧', '')}⟧",
        bruto,
    )
    texto = re.sub(r'<[^>]+>', '', bruto)
    texto = re.sub(r'\s+', ' ', texto).strip()
    emoji_encontrado = ""

    for _ in range(4):
        match = _RE_CABECERA_NOTA.match(texto)
        if not match or match.end() == 0:
            break
        candidato = (match.group("e1") or match.group("e2") or "").strip(" :")
        if candidato and not emoji_encontrado:
            emoji_encontrado = candidato
        texto = texto[match.end():].lstrip()

    return emoji_encontrado or EMOJI_NOTA_DEFECTO, texto.strip()


def construir_html_nota_editor(
    icono: Optional[str],
    texto: str,
    titulo: str = TITULO_NOTA_EDITOR,
) -> str:
    """Construye el bloque HTML canónico SSOT de `.editor-note` con una única cabecera."""
    ico = (icono or "").strip() or EMOJI_NOTA_DEFECTO
    tit = (titulo or "").strip() or TITULO_NOTA_EDITOR
    cuerpo_seguro = _RE_SENTINEL_EM_LEX.sub(
        r'<em class="enfasis-lexico">\1</em>',
        escapar_html((texto or "").strip()),
    )
    return (
        f'<div class="editor-note">'
        f'<strong class="editor-title"><span class="editor-icon">{escapar_html(ico)}</span> '
        f'{escapar_html(tit)}</strong> '
        f'{cuerpo_seguro}'
        f'</div>'
    )
