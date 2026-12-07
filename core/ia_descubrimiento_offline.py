"""
ia_descubrimiento_offline.py - Motor de descubrimiento autónomo offline de entidades, sitios y notas.
SRP: Deducción heurística basada en morfología verbal, arquetipos temáticos y deduplicación estricta de paletas.
"""

import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.ia_arquetipos_paleta import (
    EMOJIS_EXTENDIDOS,
    PALETA_ARQUETIPOS,
    asignar_arquetipo_unico,
    deduplicar_paleta_colores,
    distancia_edicion_levenshtein,
    generar_css_alias,
    slugify,
)
from core.ia_circuit_breaker import NotaEditor, NuevaEntidad
from core.ia_extractor_sitios_notas import (
    descubrir_sitios_y_sistemas_offline,
    generar_notas_editor,
)
from core.ia_identidad_difusa import resolver_identidad_difusa_universal
from core.ia_purga_entidades import (
    PATRON_CONTEXTO_LOCATIVO_FISICO_SITIO,
    PATRON_CONTEXTO_LOCATIVO_UNIVERSAL,
    PATRON_CRIATURA_U_OBJETO_GENERICO,
    PATRON_PLURAL_COLECTIVO_O_ROL,
    PATRON_SITIO_ABSTRACTO_O_NO_ESCENICO,
    PATRON_SITIO_RELIGIOSO_CONDICIONAL,
    PATRON_TOKEN_GEOGRAFICO_O_INSTITUCION,
    es_nombre_valido,
    get_falsos_amigos,
    purgar_entidades_polucionadas,
    purgar_sitios_polucionados,
)

logger = logging.getLogger("NovelaViva.DescubrimientoOffline")


class DescubridorOffline:
    """Motor de análisis léxico-narrativo para descubrimiento determinista sin conexión de red."""

    PALETA_ARQUETIPOS = PALETA_ARQUETIPOS
    EMOJIS_EXTENDIDOS = EMOJIS_EXTENDIDOS

    @classmethod
    def slugify(cls, texto: str) -> str:
        return slugify(texto)

    @classmethod
    def generar_css_alias(cls, entidad_id: str) -> str:
        return generar_css_alias(entidad_id)

    @classmethod
    def _distancia_edicion_levenshtein(cls, s1: str, s2: str) -> int:
        return distancia_edicion_levenshtein(s1, s2)

    @classmethod
    def resolver_identidad_difusa_universal(cls, nombre: str, entidades: Dict[str, Any]) -> Optional[str]:
        return resolver_identidad_difusa_universal(nombre, entidades)

    @classmethod
    def get_falsos_amigos(cls) -> Set[str]:
        return get_falsos_amigos()

    @classmethod
    def es_nombre_valido(cls, nombre: str, texto_completo: Optional[str] = None, palabras_ignorar_extra: Optional[Set[str]] = None) -> bool:
        return es_nombre_valido(nombre, texto_completo=texto_completo, palabras_ignorar_extra=palabras_ignorar_extra)

    @classmethod
    def purgar_entidades_polucionadas(cls, db_personajes: Dict[str, Any], texto_contexto: str = "") -> Tuple[Dict[str, Any], bool]:
        return purgar_entidades_polucionadas(db_personajes, texto_contexto=texto_contexto)

    @classmethod
    def purgar_sitios_polucionados(cls, db_sitios: Dict[str, Any], texto_contexto: str = "") -> Tuple[Dict[str, Any], bool]:
        return purgar_sitios_polucionados(db_sitios, texto_contexto=texto_contexto)

    @classmethod
    def deduplicar_paleta_colores(cls, db_personajes: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        return deduplicar_paleta_colores(db_personajes)

    @classmethod
    def asignar_arquetipo_unico(cls, nombre: str, contexto: str, emojis_usados: Set[str], colores_usados: Set[str]) -> Dict[str, str]:
        return asignar_arquetipo_unico(nombre, contexto, emojis_usados, colores_usados)

    @classmethod
    def descubrir_sitios_y_sistemas_offline(cls, texto: str, db_sitios: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        return descubrir_sitios_y_sistemas_offline(texto, db_sitios)

    @classmethod
    def generar_notas_editor(cls, texto_o_elementos: Any, num_notas: int = 2) -> List[NotaEditor]:
        return generar_notas_editor(texto_o_elementos, num_notas=num_notas)

    @classmethod
    def descubrir_entidades_offline(
        cls,
        texto: str,
        conocidos: Set[str],
        db_personajes: Optional[Dict[str, Any]] = None
    ) -> List[NuevaEntidad]:
        if not texto or not texto.strip():
            return []

        palabras_ignorar = {
            "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "en", "por",
            "con", "sin", "sobre", "tras", "este", "esta", "estos", "estas", "aquel", "aquella",
            "aquellos", "aquellas", "mientras", "luego", "después", "despues", "así", "asi",
            "además", "ademas", "también", "tambien", "tampoco", "aunque", "porque", "pues",
            "ya", "ahora", "hoy", "ayer", "mañana", "afuera", "adentro", "cerca", "lejos",
            "aquí", "aqui", "allí", "alli", "allá", "alla", "todo", "toda", "todos", "todas",
            "otro", "otra", "otros", "otras", "mucho", "mucha", "poco", "poca", "era", "fue",
            "había", "habia", "estaba", "estaban", "tenía", "tenia", "siempre", "nunca",
            "jamás", "jamas", "finalmente", "repentinamente", "incluso", "pero", "sin embargo",
            "cuando", "entonces", "capítulo", "capitulo", "ventana", "estado", "prueba",
            "torre", "cazador", "cazadora", "mago", "maga", "librería", "tienda", "ciudad",
            "calle", "callejón", "habitación", "puerta", "primero", "segundo",
            "yo", "tú", "tu", "él", "ella", "nosotros", "ustedes", "ellos", "ellas",
            "me", "te", "se", "nos", "he", "she", "it", "they", "we", "you", "the",
            "chapter", "welcome", "bienvenido", "bienvenida", "bienvenidos", "bienvenidas"
        }
        falsos_amigos = cls.get_falsos_amigos()
        palabras_ignorar.update(falsos_amigos)
        for fa in falsos_amigos:
            palabras_ignorar.update(fa.split())

        emojis_usados: Set[str] = set()
        colores_usados: Set[str] = set()
        if db_personajes:
            for pdata in db_personajes.values():
                if pdata.get("emoji"):
                    emojis_usados.add(pdata["emoji"])
                if pdata.get("color_texto"):
                    colores_usados.add(pdata["color_texto"])
        elif conocidos:
            for i, _ in enumerate(conocidos):
                colores_usados.add(f"offset_conocido_{i}")

        nuevas_entidades: List[NuevaEntidad] = []
        ids_vistos: Set[str] = set()

        def _es_valido(nom: str) -> bool:
            return cls.es_nombre_valido(nom, texto_completo=texto, palabras_ignorar_extra=palabras_ignorar)

        titulos_lista = [
            "Lord", "Lady", "Conde", "Condesa", "Duque", "Duquesa", "Marqués", "Marquesa",
            "Rey", "Reina", "Capitán", "Capitan", "Maestro", "Maestra", "Doctor", "Doctora",
            "Teacher", "Master", "Elder", "Profesor", "Profesora", "Professor", "Steward", "Mayordomo",
            "Mago", "Maga", "Caballero", "Erudito", "Erudita", "Cazador", "Cazadora",
            "Sanador", "Sanadora", "Vidente", "Sacerdote", "Sacerdotisa", "Príncipe", "Principe", "Princesa", "Sir"
        ]
        patron_titulos = rf'\b(?:(?i:el|la|the)\s+)?((?i:{"|".join(titulos_lista)}))\s+([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)?)\b'
        for m in re.finditer(patron_titulos, texto):
            raw_t, nombre = m.group(1), m.group(2)
            if nombre.strip().lower() in {"negro", "negra", "blanco", "blanca", "oscuro", "oscura", "anciano", "viejo", "malvado", "despiadado", "supremo", "real", "imperial"} or not _es_valido(nombre):
                continue
            titulo = raw_t.capitalize()
            nombre_completo = f"{titulo} {nombre}".strip()
            if nombre_completo.lower() in conocidos or nombre.lower() in conocidos or any(nombre.lower() in c.split() for c in conocidos):
                continue
            ent_id = cls.slugify(nombre_completo)
            if ent_id and ent_id not in ids_vistos:
                ids_vistos.add(ent_id)
                ctx = texto[max(0, m.start() - 60):min(len(texto), m.end() + 100)]
                colores = cls.asignar_arquetipo_unico(nombre_completo, ctx, emojis_usados, colores_usados)
                t_low = titulo.lower()
                genero = "F" if t_low in ["lady", "reina", "maga", "condesa", "duquesa", "marquesa", "cazadora", "erudita", "sanadora", "vidente", "maestra", "doctora", "sacerdotisa", "princesa"] else ("M" if t_low in ["lord", "conde", "rey", "capitán", "capitan", "maestro", "doctor", "caballero", "cazador", "erudito", "sanador", "mago", "sacerdote", "príncipe", "principe", "sir", "duque", "marqués"] else "O")
                nuevas_entidades.append(NuevaEntidad(
                    id=ent_id, tipo="personaje", nombre_mostrar=nombre_completo, alias=[nombre] if nombre != nombre_completo else [],
                    genero=genero, emoji=colores["emoji"], css_alias=cls.generar_css_alias(ent_id),
                    color_texto=colores["texto"], color_fondo=colores["fondo"], color_borde=colores["borde"],
                    fuente_especial="Cinzel", personalidad="Entidad honorífica detectada en narrativa"
                ))

        verbos_habla_estrictos = [
            "dijo", "preguntó", "exclamó", "murmuró", "gritó", "susurró", "respondió", "contestó", "inquirió",
            "comentó", "añadió", "declaró", "afirmó", "repuso", "intervino", "prosiguió", "continuó", "señaló",
            "expresó", "mencionó", "observó", "manifestó", "indagó", "aseguró", "aclaró", "pensó", "explicó", "advirtió",
            "said", "asked", "replied", "remarked", "probed", "exclaimed", "whispered", "muttered", "continued", "added", "stated", "inquired", "answered", "yelled", "screamed", "noted"
        ]
        verbos_accion_general = [
            "sonrió", "asintió", "negó", "miró", "frunció", "suspiró", "abrió", "tomó", "levantó", "caminó", "avanzó",
            "entró", "sacó", "empujó", "sintió", "escuchó", "rompió", "desenvainó", "anotó", "limpió", "sostuvo", "preparó", "canalizó",
            "smiled", "nodded", "sighed", "frowned", "opened", "took", "pulled", "stepped", "looked", "picked", "trudged", "eyed", "pushed", "walked", "turned", "snapped", "drew", "held", "shook", "gestured"
        ]
        patron_v = "|".join(verbos_habla_estrictos + verbos_accion_general)
        patron_pos = rf'(?i:\b(?:{patron_v})\b)\s+(?:(?i:(?:el|la|the|su|his|her)\s+[a-zñáéíóú]+\s+)?)([A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+){{0,2}})'
        patron_pre = rf'([A-ZÁÉÍÓÚ][a-zñáéíóú]+(?:\s+[A-ZÁÉÍÓÚ][a-zñáéíóú]+){{0,2}})\s+(?i:\b(?:{patron_v})\b)'

        coincidencias: List[Tuple[str, int]] = [(m.group(1).strip(), m.start()) for m in re.finditer(patron_pos, texto)]
        coincidencias.extend((m.group(1).strip(), m.start()) for m in re.finditer(patron_pre, texto))

        patron_autopres = (
            r'\b(?:[Aa]qu[íi]\s+([A-ZÁÉÍÓÚ][a-zñáéíóú]{2,})\s+(?:informando|reportando|al\s+habla)|'
            r'[Hh]abla\s+([A-ZÁÉÍÓÚ][a-zñáéíóú]{2,})\s+(?:informando|reportando)|'
            r'[Tt]his\s+is\s+([A-Z][a-z]{2,})\s+reporting)\b'
        )
        for m in re.finditer(patron_autopres, texto):
            nom_auto = (m.group(1) or m.group(2) or m.group(3) or "").strip()
            if nom_auto:
                coincidencias.append((nom_auto, m.start()))

        ign_apodos = {"old", "viejo", "anciano", "joven", "young", "little", "pequeño", "mr", "mrs", "señor", "señora", "sr", "sra"}
        coincidencias_ordenadas = sorted(
            coincidencias,
            key=lambda item: (0 if (len(item[0].split()) >= 2 and item[0].split()[0].lower() not in ign_apodos) else 1, item[1])
        )

        for nombre_raw, pos in coincidencias_ordenadas:
            palabras = [p for p in re.split(r'\s+', nombre_raw.strip()) if p]
            while len(palabras) > 1 and palabras[0].lower() in palabras_ignorar:
                palabras.pop(0)
            while len(palabras) > 1 and palabras[-1].lower() in palabras_ignorar:
                palabras.pop()
            nombre = " ".join(palabras).strip()
            if not nombre or not _es_valido(nombre):
                continue
            nombre_lower = nombre.lower()
            if nombre_lower in conocidos:
                continue

            if len(palabras) == 2 and palabras[0].lower() in ign_apodos and len(palabras[1]) >= 3:
                nucleo_low = palabras[1].lower()
                if any(any(tok.startswith(nucleo_low) for tok in c.split()) for c in conocidos):
                    continue
                ent_match = next((e for e in nuevas_entidades if any(tok.startswith(nucleo_low) for tok in e.nombre_mostrar.lower().split())), None)
                if ent_match:
                    if nombre not in ent_match.alias:
                        ent_match.alias.append(nombre)
                    continue

            if any(nombre_lower in c.split() or (c in nombre_lower and len(c) > 3) for c in conocidos):
                continue
            if any(nombre_lower in e.nombre_mostrar.lower().split() or (e.nombre_mostrar.lower() in nombre_lower and len(e.nombre_mostrar) > 3) for e in nuevas_entidades):
                continue

            mapa_temp: Dict[str, Any] = dict(db_personajes or {})
            for e_prev in nuevas_entidades:
                mapa_temp[e_prev.id] = {"nombre_mostrar": e_prev.nombre_mostrar, "alias": e_prev.alias}
            pid_difuso = cls.resolver_identidad_difusa_universal(nombre, mapa_temp)
            if pid_difuso:
                ent_dif = next((e for e in nuevas_entidades if e.id == pid_difuso), None)
                if ent_dif and nombre not in ent_dif.alias:
                    ent_dif.alias.append(nombre)
                elif db_personajes and pid_difuso in db_personajes:
                    alias_db = db_personajes[pid_difuso].setdefault("alias", [])
                    if nombre not in alias_db:
                        alias_db.append(nombre)
                continue

            ent_id = cls.slugify(nombre)
            if not ent_id or ent_id in ids_vistos:
                continue

            oraciones_p = [o.strip() for o in re.split(r'[.!?\n]+', texto) if re.search(rf'\b{re.escape(nombre_lower)}\b', o.lower())]
            if len([s for s in re.split(r'[.!?\n]+', texto) if s.strip()]) > 15:
                patron_he = rf'(?i:\b(?:{"|".join(verbos_habla_estrictos)})\b)\s+(?:(?i:(?:el|la|the|su|his|her)\s+[a-zñáéíóú]+\s+)?){re.escape(nombre)}\b|\b{re.escape(nombre)}\s+(?i:\b(?:{"|".join(verbos_habla_estrictos)})\b)'
                if not (re.search(patron_he, texto) or re.search(rf'\b{re.escape(nombre)}\b.*?(?:informando|reportando)', texto, re.IGNORECASE)) and len(oraciones_p) < 3:
                    continue

            ids_vistos.add(ent_id)
            ini_p = max(0, texto.rfind("\n", 0, pos) + 1)
            fin_p = texto.find("\n", pos)
            fin_p = len(texto) if fin_p == -1 else fin_p
            ctx_arq = f"{texto[max(ini_p, pos - 120):min(fin_p, pos + 160)].lower()} {' '.join(oraciones_p[:5]).lower()}"

            patron_pm = rf'\b(?:hermano(?:\s+menor|\s+mayor)?|younger\s+brother|older\s+brother|brother|hijo|son|padre|father)\s*,?\s*{re.escape(nombre_lower)}\b|\b{re.escape(nombre_lower)}\s*,?\s*(?:el\s+hermano|su\s+hermano|su\s+padre|el\s+hijo)'
            patron_pf = rf'\b(?:hermana(?:\s+menor|\s+mayor)?|younger\s+sister|older\s+sister|sister|hija|daughter|madre|mother)\s*,?\s*{re.escape(nombre_lower)}\b|\b{re.escape(nombre_lower)}\s*,?\s*(?:la\s+hermana|su\s+hermana|su\s+madre|la\s+hija)'

            if re.search(patron_pm, texto, re.IGNORECASE):
                genero = "M"
            elif re.search(patron_pf, texto, re.IGNORECASE) or re.search(r'\b(?:¿\s*soy\s+(?:la\s+m[aá]s\s+in[uú]til|una\s+in[uú]til|tan\s+d[eé]bil)|estoy\s+(?:lista|cansada|sola)|she\s+was\s+tired|her\s+own\s+weakness)\b', ctx_arq, re.IGNORECASE):
                genero = "F"
            else:
                ctx_orac = " ".join(oraciones_p[:5]) if oraciones_p else ctx_arq
                fc = len(re.findall(r'\b(ella|her|she|mujer|chica|dama|cazadora|señora|señorita|lady|girl|woman)\b', ctx_orac))
                mc = len(re.findall(r'\b(él|el|his|he|him|hombre|joven|muchacho|señor|caballero|anciano|viejo|mago|erudito|old|man|mr|gentleman)\b', ctx_orac))
                genero = "F" if fc > mc else ("M" if mc > fc else "O")

            if len(palabras) == 2:
                ap = palabras[-1]
                if any(re.search(rf'\b{re.escape(v)}\b', texto, re.IGNORECASE) for v in (f"Mr. {ap}", f"Mr {ap}", f"Señor {ap}", f"Old {ap}", f"Viejo {ap}")):
                    genero = "M"
                elif any(re.search(rf'\b{re.escape(v)}\b', texto, re.IGNORECASE) for v in (f"Mrs. {ap}", f"Ms. {ap}", f"Lady {ap}", f"Señora {ap}", f"Señorita {ap}")):
                    genero = "F"

            colores = cls.asignar_arquetipo_unico(nombre, ctx_arq, emojis_usados, colores_usados)
            alias_lista = [nombre]
            if len(palabras) == 2:
                ap = palabras[-1]
                if len(ap) >= 4 and ap not in alias_lista:
                    alias_lista.append(ap)
                for var in (f"Old {ap}", f"Viejo {ap}", f"Mr. {ap}", f"Mr {ap}", f"Señor {ap}"):
                    if re.search(rf'\b{re.escape(var)}\b', texto, re.IGNORECASE) and var not in alias_lista:
                        alias_lista.append(var)

            nuevas_entidades.append(NuevaEntidad(
                id=ent_id, tipo="personaje", nombre_mostrar=nombre, alias=alias_lista, genero=genero,
                emoji=colores["emoji"], css_alias=cls.generar_css_alias(ent_id),
                color_texto=colores["texto"], color_fondo=colores["fondo"], color_borde=colores["borde"],
                fuente_especial="Cinzel", personalidad="Personaje detectado en contexto narrativo"
            ))

        patron_emisoras = r'\b([A-ZÁÉÍÓÚ][a-zñáéíóú]+\s+(?:Meteorológico|Meteorological|Noticias|Informativo|Centro|Centre))\b'
        for m in re.finditer(patron_emisoras, texto):
            nom_inst = m.group(1).strip()
            ent_id = cls.slugify(nom_inst)
            nom_l = nom_inst.lower()
            if ent_id not in conocidos and nom_l not in conocidos and ent_id not in ids_vistos and not any(nom_l == c or ent_id == c or nom_l in c or c in nom_l for c in conocidos if len(c) > 3) and not any(e.id == ent_id or e.nombre_mostrar.lower() == nom_l for e in nuevas_entidades):
                ids_vistos.add(ent_id)
                colores = cls.asignar_arquetipo_unico(nom_inst, "broadcast meteorológico noticias", emojis_usados, colores_usados)
                nuevas_entidades.append(NuevaEntidad(
                    id=ent_id, tipo="personaje", nombre_mostrar=nom_inst, alias=[nom_inst], genero="O",
                    emoji=colores["emoji"], css_alias=cls.generar_css_alias(ent_id), color_texto=colores["texto"], color_fondo=colores["fondo"],
                    color_borde=colores["borde"], fuente_especial="JetBrains Mono", personalidad="Emisión informativa o alerta institucional"
                ))

        return nuevas_entidades
