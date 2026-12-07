"""
NovelaViva Studio - Descubridor de Sitios, Sistemas y Notas de Editor
====================================================================
Módulo de extracción determinista de escenarios, cajas de estado y notas editoriales:
- Detección de escenarios arquetípicos y compuestos por nombres propios.
- Identificación de cajas de sistema, avisos meteorológicos y decretos oficiales.
- Generación de notas editoriales contextualmente adaptadas al contenido del capítulo.
"""

import logging
import re
from typing import Any, Dict, List, Set, Tuple

from core.ia_arquetipos_paleta import slugify
from core.ia_circuit_breaker import NotaEditor
from core.ia_purga_entidades import (
    PATRON_CONTEXTO_LOCATIVO_FISICO_SITIO,
    PATRON_SITIO_ABSTRACTO_O_NO_ESCENICO,
    PATRON_SITIO_RELIGIOSO_CONDICIONAL,
)

logger = logging.getLogger("NovelaViva.ExtractorSitiosNotas")


def descubrir_sitios_y_sistemas_offline(
    texto: str,
    db_sitios: Dict[str, Any]
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    nuevos_sitios: Dict[str, Any] = {}
    nuevas_cajas: Dict[str, Any] = {}

    if not texto or not texto.strip():
        return nuevos_sitios, nuevas_cajas

    sitios_conocidos = db_sitios.get("sitios", {})
    claves_conocidas: Set[str] = set()
    for sid, sdata in sitios_conocidos.items():
        claves_conocidas.add(sid.lower())
        for nc in sdata.get("nombres_clave", []):
            claves_conocidas.add(nc.lower())

    cajas_conocidas = db_sitios.get("cajas_especiales", {})
    gatillos_conocidos: Set[str] = set()
    for cid, cdata in cajas_conocidas.items():
        gatillos_conocidos.add(cid.lower())
        for pg in cdata.get("palabras_gatillo", []):
            gatillos_conocidos.add(pg.lower())

    patron_sitios = (
        r'\b(?:'
        r'Librería|Bookstore|Torre|Tower|Gremio|Guild|Callejón|Alley|'
        r'Templo|Temple|Academia|Academy|Colegio|'
        r'Mansión|Mansion|Castillo|Castle|Distrito|District|'
        r'Iglesia|Church|Refugio|Shelter|Taberna|Tavern|'
        r'Bosque|Forest|Ciudad|City|Capital City'
        r')(?:\s+(?:de\s+|del\s+|de\s+la\s+|de\s+los\s+|of\s+(?:the\s+)?)?[A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+)?)\b'
    )

    for m in re.finditer(patron_sitios, texto):
        sitio_nombre = m.group(0).strip()
        sitio_id = slugify(sitio_nombre)
        if not sitio_id or sitio_id in claves_conocidas or sitio_id in nuevos_sitios:
            continue
        if sitio_nombre.lower() in claves_conocidas or PATRON_SITIO_ABSTRACTO_O_NO_ESCENICO.search(sitio_id):
            continue

        pos = m.start()
        ini_oracion = pos
        while ini_oracion > 0 and texto[ini_oracion - 1] not in ".!?\n":
            ini_oracion -= 1
        fin_oracion = m.end()
        while fin_oracion < len(texto) and texto[fin_oracion] not in ".!?\n":
            fin_oracion += 1
        oracion_completa = texto[ini_oracion:fin_oracion].strip()
        ctx = oracion_completa.lower()

        if PATRON_SITIO_RELIGIOSO_CONDICIONAL.search(sitio_nombre):
            if not PATRON_CONTEXTO_LOCATIVO_FISICO_SITIO.search(oracion_completa):
                continue

        if any(k in ctx or k in sitio_nombre.lower() for k in ["sangre", "blood", "cacería", "hunter", "cadáver", "corpse", "callejón", "alley"]):
            svg_id = "ecos_caceria"
            clase_extra = "v-sangre"
            titulo_orn = "Ecos de la Cacería"
            color_at = "#450a0a"
        elif any(k in ctx or k in sitio_nombre.lower() for k in ["té", "tea", "librería", "bookstore", "tienda", "shop", "refugio", "shelter"]):
            svg_id = "taza_destino"
            clase_extra = ""
            titulo_orn = "La Taza del Destino"
            color_at = "#1e1b4b"
        elif any(k in ctx or k in sitio_nombre.lower() for k in ["magia", "magic", "arcano", "arcane", "torre", "tower", "academia"]):
            svg_id = "sello_magico"
            clase_extra = ""
            titulo_orn = "Sello Arcano"
            color_at = "#134e4a"
        elif any(k in ctx or k in sitio_nombre.lower() for k in ["combate", "espada", "sword", "gremio", "guild", "guerrero"]):
            svg_id = "espadas_cruzadas"
            clase_extra = ""
            titulo_orn = "Pacto de Acero"
            color_at = "#0c4a6e"
        elif any(k in ctx or k in sitio_nombre.lower() for k in ["luz", "light", "templo", "temple", "divino", "iglesia"]):
            svg_id = "orbe_luz"
            clase_extra = ""
            titulo_orn = "Orbe de Luz Divina"
            color_at = "#78350f"
        elif any(k in ctx or k in sitio_nombre.lower() for k in ["ojo", "eye", "misterio", "mystery", "abismo", "abyss"]):
            svg_id = "ojo_abisal"
            clase_extra = ""
            titulo_orn = "El Ojo Abisal"
            color_at = "#3b0764"
        else:
            svg_id = None
            clase_extra = ""
            titulo_orn = sitio_nombre.title()
            color_at = "#1e1b4b"

        cita = oracion_completa if oracion_completa else None
        if cita and len(cita) > 130:
            corte = cita[:127].rsplit(" ", 1)[0]
            cita = f"{corte}..."

        primera_palabra = sitio_nombre.split()[0]
        claves_sitio = [sitio_nombre]
        if primera_palabra.lower() not in {"iglesia", "church", "templo", "temple", "ciudad", "city", "capital"}:
            claves_sitio.append(primera_palabra)

        nuevos_sitios[sitio_id] = {
            "nombres_clave": claves_sitio,
            "subtitulo_escena": sitio_nombre,
            "titulo_ornamental": titulo_orn,
            "cita_impacto": cita,
            "svg_predeterminado": svg_id,
            "color_atmosfera": color_at,
            "clase_extra": clase_extra
        }
        claves_conocidas.add(sitio_id)
        claves_conocidas.add(sitio_nombre.lower())

    patrones_cajas = [
        (
            r'(?i:\b(?:Centro Meteorológico|Meteorological Centre|Alerta Amarilla|Yellow Warning|Alerta Roja|Red Warning|Transmisión de Emergencia)\b)',
            "alerta_meteorologica", "special-box", "📺", "Alerta Amarilla Emitida:", "JetBrains Mono", None
        ),
        (
            r'(?i:\b(?:Notificación del Sistema|System Notification|Ventana de Estado|Status Window|Misión del Sistema|System Quest)\b)',
            "notificacion_sistema", "system-box", "⚙️", "Notificación del Sistema:", "JetBrains Mono", None
        ),
        (
            r'(?i:\b(?:Decreto Real|Royal Decree|Carta Sellada|Sealed Letter|Orden Oficial|Official Order)\b)',
            "comunicado_oficial", "special-box", "📜", "Documento Oficial:", "Cinzel", None
        )
    ]

    for patron_caja, default_cid, clase_css, icono, titulo_caja, fuente, badge_p in patrones_cajas:
        m = re.search(patron_caja, texto)
        if m:
            encontrado = m.group(0).strip()
            cid = slugify(encontrado) or default_cid
            if cid not in gatillos_conocidos and cid not in nuevas_cajas:
                if encontrado.lower() not in gatillos_conocidos:
                    caja_dict = {
                        "palabras_gatillo": [encontrado, encontrado.lower()],
                        "clase_css": clase_css,
                        "icono": icono,
                        "titulo_caja": titulo_caja,
                        "fuente": fuente
                    }
                    if badge_p:
                        caja_dict["badge_personaje"] = badge_p
                    nuevas_cajas[cid] = caja_dict
                    gatillos_conocidos.add(cid)
                    gatillos_conocidos.add(encontrado.lower())

    return nuevos_sitios, nuevas_cajas


def generar_notas_editor(texto_o_elementos: Any, num_notas: int = 2) -> List[NotaEditor]:
    if isinstance(texto_o_elementos, list):
        lineas: List[str] = []
        for elem in texto_o_elementos:
            if hasattr(elem, "contenido_raw"):
                lineas.append(elem.contenido_raw)
            elif isinstance(elem, dict) and "contenido_raw" in elem:
                lineas.append(elem["contenido_raw"])
            else:
                lineas.append(str(elem))
        texto = "\n\n".join(lineas)
    else:
        texto = str(texto_o_elementos)

    parrafos = [p.strip() for p in re.split(r'\n\s*\n', texto) if p.strip()]
    if not parrafos:
        return []

    candidatos = [i for i, p in enumerate(parrafos) if not p.startswith("—") and len(p) > 30]
    if not candidatos:
        candidatos = list(range(len(parrafos)))

    notas: List[NotaEditor] = []
    paso = max(1, len(candidatos) // (num_notas + 1))
    indices_seleccionados = [candidatos[min(len(candidatos)-1, (k + 1) * paso)] for k in range(min(num_notas, len(candidatos)))]
    indices_unicos = list(dict.fromkeys(indices_seleccionados))
    tiene_espadas = any(w in texto.lower() for w in ["espada", "espadas", "filo", "acero", "mandoble", "tajo", "sword", "blade"])

    for idx_elegido in indices_unicos:
        parrafo_ref = parrafos[idx_elegido].lower()
        if any(w in parrafo_ref for w in ["libro", "páginas", "caracteres", "lectura", "librero", "conocimiento", "leer", "prohibido"]):
            icono, comentario = "📖", "La literatura arcana no perdona la ignorancia ni los malos clientes."
        elif any(w in parrafo_ref for w in ["té", "taza", "beber", "bebida", "sabor", "mostrador", "caliente"]):
            icono, comentario = "☕", "Una taza de cortesía es el mejor catalizador para malentendidos cósmicos."
        elif any(w in parrafo_ref for w in ["lluvia", "tormenta", "paraguas", "aguacero", "trueno", "viento"]):
            icono, comentario = "🌧️", "Caminar bajo la tormenta con secretos ajenos siempre atrae relámpagos."
        elif any(w in parrafo_ref for w in ["sangre", "mutación", "bestia", "herida", "garras", "venas", "monstruo"]):
            icono, comentario = "🩸", "La sangre infectada tiene el mal hábito de recordar a sus antiguos dueños."
        elif tiene_espadas and any(w in parrafo_ref for w in ["espada", "filo", "acero", "tajo", "duelo", "mandoble"]):
            icono, comentario = "🗡️", "La espada fue más rápida que su sentido común."
        else:
            icono = "📜" if "misterio" in parrafo_ref else "☕"
            comentario = "Los secretos de este lugar trascienden la comprensión humana."

        notas.append(NotaEditor(indice_parrafo=idx_elegido, texto=comentario, icono=icono))

    return notas

