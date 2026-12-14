"""
core/parser_sitios_h2.py - Detección y posicionamiento seguro de subtítulos <h2> de sitios (<= 350 LOC).
SRP: Evita cortes entre introducciones con dos puntos (:) y diálogos, e impide <h2> tardíos en escenas activas.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from core.parser_modelos import ElementoTexto
from core.sanitizador_html_css import escapar_html

PATRON_ENTRADA_SITIO = re.compile(
    r'\b(?:entr[oó]\s+en|lleg[oó]\s+a|se\s+adentr[oó]\s+en|camin[oó]\s+(?:[a-záéíóúñ]+\s+)?(?:hacia|penosamente)|'
    r'empuj[oó]\s+la\s+puerta|avanz[oó]\s+(?:hacia|pesadamente|con\s+dificultad)|se\s+dirigi[oó]\s+a|'
    r'se\s+refugi[oó]\s+en|busc[oó]\s+refugio\s+en|trudged|entered|stepped\s+into)\b',
    re.IGNORECASE,
)
_RE_CLAVES_ACCION_ESCENA = re.compile(r'\b(?:pelea|batalla|salir|salido|fuera|huida|cacer[íi]a)\b', re.IGNORECASE)


def detectar_subtitulo_sitio_en_parrafo(
    linea: str,
    sitios_cfg: Dict[str, Any],
    estado: Any,
) -> Optional[Tuple[str, str]]:
    """Evalúa entrada a un sitio nuevo o marca sitios ya mencionados en escena para evitar <h2> tardíos."""
    if not linea or not isinstance(sitios_cfg, dict) or not sitios_cfg:
        return None

    oraciones = [s.strip().lower() for s in re.split(r'(?<=[.!?])\s+', linea) if s.strip()]
    if not oraciones:
        return None

    candidato: Optional[Tuple[str, str]] = None
    for sid, sdata in sitios_cfg.items():
        if not isinstance(sdata, dict):
            continue
        subt = sdata.get("subtitulo_escena")
        nombres = [str(k).strip().lower() for k in sdata.get("nombres_clave", []) if str(k).strip()]
        if not nombres:
            continue

        tiene_accion_clave = any(_RE_CLAVES_ACCION_ESCENA.search(k) for k in nombres)
        for orac in oraciones:
            if not any(re.search(rf'\b{re.escape(k)}\b', orac) for k in nombres):
                continue
            es_entrada = bool(PATRON_ENTRADA_SITIO.search(orac) or tiene_accion_clave)
            if (
                subt
                and candidato is None
                and sid not in estado.sitios_subtitulados
                and sid not in estado.sitios_ya_presentados_en_escena
                and es_entrada
            ):
                candidato = (sid, str(subt))
                break
            if not estado.sitios_ya_presentados_en_escena or sid in estado.sitios_ya_presentados_en_escena:
                estado.sitios_ya_presentados_en_escena.add(sid)

    return candidato


def inyectar_subtitulo_sitio_antes_de_parrafo(
    linea: str,
    sitios_cfg: Dict[str, Any],
    estado: Any,
    elementos: List[ElementoTexto],
) -> Optional[str]:
    """Inserta <h2> ANTES del párrafo de llegada protegiendo intros con `:` y duplicados."""
    sep_actual = sum(1 for e in elementos if getattr(e, "tipo", "") == "separador")
    if sep_actual > getattr(estado, "_sep_vistos_sitios", 0):
        estado.sitios_ya_presentados_en_escena.clear()
        setattr(estado, "_sep_vistos_sitios", sep_actual)

    detectado = detectar_subtitulo_sitio_en_parrafo(linea, sitios_cfg, estado)
    if not detectado:
        return None

    sid, subt = detectado
    if elementos:
        prev = elementos[-1]
        if prev.tipo == "parrafo" and prev.contenido_raw.rstrip().endswith(":"):
            return None
        if prev.tipo in ("h1", "h2") and subt.lower() in (prev.contenido_html or "").lower():
            estado.sitios_subtitulados.add(sid)
            estado.sitios_ya_presentados_en_escena.clear()
            estado.sitios_ya_presentados_en_escena.add(sid)
            return None

    estado.sitios_subtitulados.add(sid)
    estado.sitios_ya_presentados_en_escena.clear()
    estado.sitios_ya_presentados_en_escena.add(sid)
    elementos.append(ElementoTexto(tipo="h2", contenido_raw=subt, contenido_html=f"<h2>{escapar_html(subt)}</h2>"))
    return subt
