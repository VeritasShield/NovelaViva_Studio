"""
NovelaViva Studio - Purga y Filtrado Léxico Universal de Entidades y Sitios
===========================================================================
Garantiza la higiene de db_personajes y db_sitios_y_sistemas mediante:
- Filtro de falsos amigos bilingües y descarte de sustantivos comunes colectivos.
- Purga de entidades polucionadas (saludos, topónimos, instituciones).
- Purga de sitios polucionados (organizaciones abstractas, reliquias, libros, semillas).
- Restablecimiento de citas estáticas/plantilla a None para habilitar citas dinámicas.
"""

import json
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from core.ia_arquetipos_paleta import slugify
from core.repositorio_global import RepositorioGlobalError, repositorio_global

logger = logging.getLogger("NovelaViva.PurgaEntidades")

CONECTORES_NOMBRE_INTERMEDIOS = frozenset({"de", "del", "el", "la", "los", "las", "y"})
_PARES_CONECTORES_PERMITIDOS = frozenset({("de", "la"), ("de", "las"), ("de", "los")})

PATRON_PLURAL_COLECTIVO_O_ROL = re.compile(
    r'^(?:[a-záéíóúñ]+(?:ers|ors|ians|ists|adores|edores|idores|antes|entes|istas|eros|eras)|'
    r'(?:(?:los|las|the)[_\s]+)?(?:adoradores|creyentes|seguidores|miembros|habitantes|disc[íi]pulos|'
    r'hijos|siervos|fieles|devotos|worshipers|worshippers|believers|followers|members|disciples|servants)'
    r'(?:[_\s]+.*)?|'
    r'(?:grupo[_\s]+de[_\s]+[a-záéíóúñ]+|soberano[_\s]+juez)|'
    r'(?:(?:los|las|the)[_\s]+)?(?:hunters|cazadores|magicians|magos|traitors|traidores|beasts|bestias|'
    r'customers|clientes|guards|guardias|soldiers|soldados|knights|caballeros|wolves|lobos|druids|druidas|'
    r'priests|sacerdotes|monks|monjes)(?:[_\s]+.*)?)$',
    re.IGNORECASE
)

PATRON_CRIATURA_U_OBJETO_GENERICO = re.compile(
    r'^(?:(?:el|la|un|una|the|a)[_\s]+)?(?:estatuas?|estatuillas?|esculturas?|'
    r'marionetas?|t[íi]teres?|artefactos?|reliquias?|libros?|espadas?|bast[oó]n(?:es)?|'
    r'bestias?|beasts?|monstruos?|monsters?|criaturas?|creatures?|hechicero[_\s]+oscuro|dark[_\s]+magician|black[_\s]+magician)(?:[_\s]+(?:de\s+piedra|artefacto|sculpture))?$',
    re.IGNORECASE
)

PATRON_SITIO_ABSTRACTO_O_NO_ESCENICO = re.compile(
    r'\b(?:union|uni[oó]n|sect|secta|knights|caballeros|'
    r'capital[_\s]+city|ciudad[_\s]+capital|'
    r'mundo_interior|inner_world|distrito_generico|evento_historico)\b',
    re.IGNORECASE
)

PATRON_SITIO_RELIGIOSO_CONDICIONAL = re.compile(
    r'\b(?:church|iglesia|cult|culto|order|orden|temple|templo|cathedral|catedral|shrine|santuario)\b',
    re.IGNORECASE
)
_PATRON_ARQ_FISICA_SITIO = re.compile(
    r'\b(?:abandonad[oa]|en\s+ruinas|ruinas|derruid[oa]|deteriorad[oa]|abandoned|ruined|ventanales|vidrieras|techo|suelo|muros|paredes|altar|fachada|campanario|nave|interior|stained\s+glass|roof|walls|floor)\b',
    re.IGNORECASE
)

PATRON_CONTEXTO_LOCATIVO_FISICO_SITIO = re.compile(
    r'\b(?:entr[oó]\s+(?:a|en)|lleg[oó]\s+a|se\s+adentr[oó]\s+en|se\s+encontraba\s+en|'
    r'cruz[oó]\s+(?:la\s+puerta|el\s+umbral)\s+de|en\s+el\s+interior\s+de|sali[oó]\s+de|'
    r'camin[oó]\s+hacia|avanz[oó]\s+hacia|frente\s+a\s+la\s+puerta\s+de|'
    r'stepped\s+into|entered|arrived\s+at|inside\s+the|walked\s+into)\b',
    re.IGNORECASE
)

PATRON_TOKEN_GEOGRAFICO_O_INSTITUCION = re.compile(
    r'\b(?:capital|city|ciudad|town|pueblo|aldea|village|reino|kingdom|imperio|empire|'
    r'continente|continent|provincia|prefectura|prefecture|distrito|district|tierra|land|'
    r'torre|tower|uni[oó]n|union|academia|academy|secta|sect|centro|center|'
    r'church|iglesia|cult|culto|order|orden|temple|templo|shrine|santuario|'
    r'religion|religi[oó]n|faith|fe|dome|c[uú]pula|pestilence|pestilencia|'
    r'cathedral|catedral|guild|gremio|clan|tribe|tribu)\b',
    re.IGNORECASE
)

PATRON_CONTEXTO_LOCATIVO_UNIVERSAL = re.compile(
    r'\b(?:en\s+tod[oa]\s+|tierra\s+conocida\s+como\s+|ciudad\s+de\s+|reino\s+de\s+|'
    r'continente\s+de\s+|prefectura\s+de\s+|nivel\s+superior\s+de\s+|vivir\s+en\s+|'
    r'transita(?:r|ba[ns]?|ron)\s+por\s+(?:el\s+|la\s+)?|'
    r'in\s+all\s+of\s+|land\s+known\s+as\s+|city\s+of\s+|prefecture\s+of\s+)'
    r'([A-ZÁÉÍÓÚ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚ][a-záéíóúñ]+)*)',
    re.IGNORECASE
)

def get_falsos_amigos() -> Set[str]:
    """Obtiene los falsos amigos léxicos de forma thread-safe desde RepositorioGlobal."""
    palabras: Set[str] = set()
    data: Dict[str, Any] = {}
    try:
        data = repositorio_global.get_falsos_amigos_lexicos()
    except RepositorioGlobalError:
        ruta_json = Path(__file__).resolve().parent.parent / "global_db" / "falsos_amigos_lexicos.json"
        if ruta_json.exists():
            try:
                with open(ruta_json, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as err:
                logger.warning(f"No se pudo leer respaldo local de falsos amigos: {err}")
    except Exception as err:
        logger.warning(f"Error consultando falsos amigos en RepositorioGlobal: {err}")

    for cat in data.values():
        if isinstance(cat, list):
            for item in cat:
                if isinstance(item, str):
                    palabras.add(item.strip().lower())
    return palabras


def _es_conector_intermedio(words_low: List[str], idx: int) -> bool:
    """Retorna True si el token en idx es un conector estrictamente intermedio."""
    return 0 < idx < len(words_low) - 1 and words_low[idx] in CONECTORES_NOMBRE_INTERMEDIOS


def es_alias_polucionado(alias: str, ignorar: Set[str]) -> bool:
    """Detecta alias vacíos, conectores sueltos/colgantes, falsos amigos o colectivos polucionados."""
    a_clean = str(alias or "").strip().lower()
    a_words = a_clean.split()
    if not a_words or all(w in CONECTORES_NOMBRE_INTERMEDIOS for w in a_words) or a_words[-1] in CONECTORES_NOMBRE_INTERMEDIOS:
        return True
    if any(w in ignorar and not _es_conector_intermedio(a_words, idx) for idx, w in enumerate(a_words)):
        return True
    return bool(PATRON_PLURAL_COLECTIVO_O_ROL.match(a_clean) or PATRON_CRIATURA_U_OBJETO_GENERICO.match(a_clean))


def es_nombre_valido(
    nombre: str,
    texto_completo: Optional[str] = None,
    palabras_ignorar_extra: Optional[Set[str]] = None
) -> bool:
    ignorar = set(get_falsos_amigos())
    if palabras_ignorar_extra:
        ignorar.update(palabras_ignorar_extra)

    palabras = nombre.strip().split()
    palabras_low = [p.lower() for p in palabras]
    if not palabras or len(palabras) > 5 or palabras_low[0] in CONECTORES_NOMBRE_INTERMEDIOS or palabras_low[-1] in CONECTORES_NOMBRE_INTERMEDIOS:
        return False

    tokens_contenido: List[str] = []
    prev_con: Optional[str] = None
    consec = 0
    for idx, (p, p_low) in enumerate(zip(palabras, palabras_low)):
        if _es_conector_intermedio(palabras_low, idx):
            if p not in (p_low, p_low.capitalize()) or (prev_con and (consec >= 2 or (prev_con, p_low) not in _PARES_CONECTORES_PERMITIDOS)):
                return False
            prev_con, consec = p_low, consec + 1
            continue
        if p_low in ignorar or not p[0].isupper():
            return False
        tokens_contenido.append(p)
        prev_con, consec = None, 0

    if not tokens_contenido or len(tokens_contenido) > 3:
        return False

    cand_slug = slugify(nombre)
    if (
        PATRON_PLURAL_COLECTIVO_O_ROL.match(cand_slug)
        or PATRON_PLURAL_COLECTIVO_O_ROL.match(nombre.strip())
        or any(PATRON_PLURAL_COLECTIVO_O_ROL.match(p) for p in tokens_contenido)
        or PATRON_CRIATURA_U_OBJETO_GENERICO.match(cand_slug)
        or PATRON_CRIATURA_U_OBJETO_GENERICO.match(nombre.strip())
    ):
        return False

    for fa in ignorar:
        if len(fa) >= 3 and (cand_slug.startswith(f"{fa}_") or cand_slug.endswith(f"_{fa}")):
            return False

    if len(palabras) == 1:
        w = palabras[0]
        if w.lower().endswith(("mente", "ly", "ing", "ando", "iendo", "ed")) and texto_completo:
            mid_sentence = re.search(rf'(?:[a-zñáéíóú]|[a-zñáéíóú][,;:—])\s+\b{re.escape(w)}\b', texto_completo)
            if not mid_sentence:
                return False

    return True


def purgar_entidades_polucionadas(
    db_personajes: Dict[str, Any],
    texto_contexto: str = ""
) -> Tuple[Dict[str, Any], bool]:
    ignorar = get_falsos_amigos()
    limpio: Dict[str, Any] = {}
    modificado = False
    copia_db = dict(db_personajes)
    prefijo_fusion = (
        r'^(?:old|viejo|anciano|joven|young|little|'
        r'teacher|maestro|maestra|master|elder|profesor|profesora|professor|'
        r'doctor|doctora|steward|mayordomo|brother|hermano|sister|hermana|'
        r'lord|lady|sir|tio|tia|uncle|aunt)_([a-záéíóúñ]{3,})$'
    )
    for pid_cand, datos_cand in list(copia_db.items()):
        m_old = re.match(prefijo_fusion, pid_cand.lower())
        if m_old:
            raiz_apodo = m_old.group(1)
            for pid_target, datos_target in copia_db.items():
                if pid_target != pid_cand:
                    partes_target = [p.lower() for p in pid_target.split("_")]
                    if raiz_apodo in partes_target:
                        alias_target = datos_target.setdefault("alias", [])
                        nombre_cand = datos_cand.get("nombre_mostrar", pid_cand)
                        if nombre_cand not in alias_target:
                            alias_target.append(nombre_cand)
                        del copia_db[pid_cand]
                        modificado = True
                        break

    for pid, pdata in copia_db.items():
        if not isinstance(pdata, dict):
            modificado = True
            continue
        pid_clean = pid.lower().strip()
        pid_words = pid_clean.split("_")
        nombre_mostrar = pdata.get("nombre_mostrar", "").strip()

        es_polucionado = False
        if any(w in ignorar and not _es_conector_intermedio(pid_words, idx) for idx, w in enumerate(pid_words)):
            es_polucionado = True

        if not es_polucionado:
            for fa in ignorar:
                if len(fa) >= 3 and (pid_clean.startswith(f"{fa}_") or pid_clean.endswith(f"_{fa}")):
                    es_polucionado = True
                    break

        if not es_polucionado and (
            PATRON_PLURAL_COLECTIVO_O_ROL.match(pid_clean)
            or PATRON_PLURAL_COLECTIVO_O_ROL.match(nombre_mostrar)
            or PATRON_CRIATURA_U_OBJETO_GENERICO.match(pid_clean)
            or PATRON_CRIATURA_U_OBJETO_GENERICO.match(nombre_mostrar)
            or (nombre_mostrar and nombre_mostrar[0].islower())
            or re.search(r'^(?:bienvenid[oa]s?|welcome)', pid_clean)
            or re.search(r'^(?:master|maestro|maestra|teacher|elder|profesor|profesora|lord|lady|hermano|brother|hijo|son|padre|father|amigo|friend|disc[íi]pulo|disciple|sirviente|servant|t[íi]o|uncle)[_\s]+(?:de|del|of)[_\s]+', pid_clean)
        ):
            es_polucionado = True

        if not es_polucionado and PATRON_TOKEN_GEOGRAFICO_O_INSTITUCION.search(pid_clean):
            if any(w in pid_words for w in ["city", "ciudad", "capital", "centro", "center", "kingdom", "reino", "empire", "imperio"]):
                es_polucionado = True

        if not es_polucionado and texto_contexto and PATRON_CONTEXTO_LOCATIVO_UNIVERSAL.search(texto_contexto):
            for m_loc in PATRON_CONTEXTO_LOCATIVO_UNIVERSAL.finditer(texto_contexto):
                toponimo = m_loc.group(1).lower()
                if any(w in toponimo.split() for w in pid_words if len(w) > 3):
                    es_polucionado = True
                    break

        if es_polucionado:
            modificado = True
            continue

        alias_limpios = []
        for a in pdata.get("alias", []):
            if not es_alias_polucionado(a, ignorar):
                alias_limpios.append(a)
            else:
                modificado = True

        pdata_copia = dict(pdata)
        pdata_copia["alias"] = alias_limpios
        limpio[pid] = pdata_copia

    return limpio, modificado


def purgar_sitios_polucionados(
    db_sitios: Dict[str, Any],
    texto_contexto: str = ""
) -> Tuple[Dict[str, Any], bool]:
    if not isinstance(db_sitios, dict):
        return {"sitios": {}, "cajas_especiales": {}}, False

    sitios_orig = db_sitios.get("sitios", {})
    cajas_orig = db_sitios.get("cajas_especiales", {})
    if not isinstance(sitios_orig, dict):
        return db_sitios, False

    sitios_limpios: Dict[str, Any] = {}
    modificado = False

    for sid, sdata in sitios_orig.items():
        if not isinstance(sdata, dict):
            modificado = True
            continue
        sid_low = sid.lower().strip()
        sid_words = sid_low.replace("_", " ")
        subt = str(sdata.get("subtitulo_escena", "")).strip()
        tit_orn = str(sdata.get("titulo_ornamental", "")).strip()
        cita = str(sdata.get("cita_impacto", "")).strip()
        claves_str = " ".join(str(k) for k in sdata.get("nombres_clave", []) if isinstance(k, str))
        texto_combinado = f"{sid_words} {subt} {tit_orn} {claves_str}".lower()

        es_polucionado = False

        if PATRON_SITIO_ABSTRACTO_O_NO_ESCENICO.search(texto_combinado):
            if not re.search(r'\b(?:torre|tower|castillo|castle|mansi[oó]n|mansion|librer[íi]a|callej[oó]n)\b', texto_combinado):
                es_polucionado = True

        if not es_polucionado and re.search(r'\b(?:libro|book|cuento\s+infantil|semilla|campana|bell|estatua|reliquia|artefacto)\b', texto_combinado):
            es_polucionado = True

        if not es_polucionado and PATRON_SITIO_RELIGIOSO_CONDICIONAL.search(texto_combinado):
            desc_vis = str(sdata.get("descripcion_visual") or "").strip()
            texto_eval_loc = f"{cita} {texto_contexto}".strip()
            if not PATRON_CONTEXTO_LOCATIVO_FISICO_SITIO.search(texto_eval_loc) and not _PATRON_ARQ_FISICA_SITIO.search(f"{texto_combinado} {desc_vis}"):
                es_polucionado = True

        if es_polucionado:
            modificado = True
            continue

        claves_orig = sdata.get("nombres_clave", [])
        claves_limpias: List[str] = []
        for k in claves_orig:
            if not isinstance(k, str):
                continue
            k_clean = k.strip()
            if k_clean.lower() in {"abrió la puerta", "church", "iglesia", "capital", "secta", "sect", "union", "unión"}:
                modificado = True
                continue
            if k_clean and k_clean not in claves_limpias:
                claves_limpias.append(k_clean)

        sdata_copia = dict(sdata)
        if claves_limpias != claves_orig:
            sdata_copia["nombres_clave"] = claves_limpias
            modificado = True

        # Restablecer citas de plantilla/estáticas a None para forzar cita auténtica del capítulo
        if cita and any(t in cita for t in ("Horizontes de", "Un aura imponente", "Las sombras y el misterio")):
            sdata_copia["cita_impacto"] = None
            modificado = True

        sitios_limpios[sid] = sdata_copia

    from core.ia_terminologia_glosario import preservar_claves_sistemas_opcionales
    salida: Dict[str, Any] = {"sitios": sitios_limpios, "cajas_especiales": dict(cajas_orig) if isinstance(cajas_orig, dict) else {}}
    preservar_claves_sistemas_opcionales(db_sitios, salida)
    return salida, modificado
