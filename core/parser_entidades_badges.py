"""
core/parser_entidades_badges.py - Gestión de alias, resolución difusa, clases CSS y badges de personajes/pensamientos.
"""

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.fx_calidad_filtro import sanitizar_propuesta_fx_entidades
from core.fx_deduplicador import evaluar_propuesta_fx_con_redireccion, leer_fx_rechazados
from core.fx_repositorio_novela import (
    ARCHIVO_FX_PROPUESTAS_NOVELA,
    leer_rechazados_fx_novela,
    resolver_lexico_efectos_novela,
)
from core.ia_entidades_unificadas import (
    es_propuesta_entidad_duplicada_o_rechazada,
    leer_entidades_rechazadas,
    normalizar_slug_entidad,
)
from core.repositorio_global import cargar_lexico_efectos_combinado
from core.repositorio_io import leer_y_actualizar_json_atomico
from core.sanitizador_html_css import escapar_html, validar_identificador_css

logger = logging.getLogger("NovelaViva.ParserEntidadesBadges")


class GestorEntidadesBadges:
    """Encapsula la indexación léxica de entidades, cálculo de estilos CSS y generación de badges visuales."""

    def __init__(self, ctx: Any) -> None:
        self.ctx = ctx

    def preparar_alias_personajes(self) -> None:
        """Sincroniza y ordena los alias de personajes integrando variantes morfológicas de rol."""
        self.ctx.dialogo_nlp.db_personajes = self.ctx.db_personajes
        self.ctx.dialogo_nlp.preparar_alias_personajes()

        self.ctx.alias_ordenados = []
        for alias_str, pid in self.ctx.dialogo_nlp._mapeo_alias:
            pdata = self.ctx.db_personajes.get(pid, {})
            self.ctx.alias_ordenados.append((alias_str.lower(), pid, pdata))
        self.ctx.alias_ordenados.sort(key=lambda x: len(x[0]), reverse=True)

    def esta_dentro_de_badge(self, texto: str, ini: int, fin: int) -> bool:
        """Verifica si un rango de caracteres se encuentra contenido dentro de un badge HTML."""
        patron_tag = re.compile(r'<span class="c-tag[^"]*">.*?</span>', re.IGNORECASE)
        for m in patron_tag.finditer(texto):
            if m.start() <= ini and fin <= m.end():
                return True
        return False

    def obtener_clase_css_personaje(self, personaje_id: str) -> str:
        """Determina la clase CSS corta (.c-{short_id}) o canónica (.c-{pid}) evitando colisiones."""
        if not personaje_id or personaje_id == "__ROL_ANONIMO__":
            return ""
        pdata = self.ctx.db_personajes.get(personaje_id)
        if not pdata:
            return personaje_id
        short_id = pdata.get("css_alias") or (personaje_id.split("_")[0] if "_" in personaje_id else personaje_id)
        if not short_id or short_id == personaje_id:
            return personaje_id

        for other_pid, other_data in self.ctx.db_personajes.items():
            if other_pid == personaje_id:
                break
            other_short = other_data.get("css_alias") or (other_pid.split("_")[0] if "_" in other_pid else other_pid)
            if other_short == short_id:
                return personaje_id

        return short_id

    def generar_badge_personaje(self, personaje_id: str) -> str:
        """Genera el badge HTML de personaje: <span class="c-tag c-tag_id">[ 💀 Nombre ]</span>"""
        if not personaje_id or personaje_id not in self.ctx.db_personajes or personaje_id == "__ROL_ANONIMO__":
            return ""
        pdata = self.ctx.db_personajes.get(personaje_id)
        if not pdata:
            return ""
        emoji = escapar_html(pdata.get("emoji", "👤"))
        nombre = escapar_html(pdata.get("nombre_mostrar", personaje_id.capitalize()))
        tag_id = validar_identificador_css(self.obtener_clase_css_personaje(personaje_id), "personaje")
        return f'<span class="c-tag c-{tag_id}">[ {emoji} {nombre} ]</span>'

    def generar_badge_pensamiento(self, personaje_id: str) -> str:
        """Genera la insignia de pensamiento: <span class="thought-badge c-{tag_id}">[ 💭 {Nombre} ]</span>"""
        if not personaje_id or personaje_id not in self.ctx.db_personajes or personaje_id == "__ROL_ANONIMO__":
            return ""
        pdata = self.ctx.db_personajes.get(personaje_id)
        if not pdata:
            return ""
        nombre = escapar_html(pdata.get("nombre_mostrar", personaje_id.capitalize()))
        tag_id = validar_identificador_css(self.obtener_clase_css_personaje(personaje_id), "personaje")
        return f'<span class="thought-badge c-{tag_id}">[ 💭 {nombre} ]</span>'

    def resolver_entidad_por_nombre_o_fuzzy(self, nombre: str) -> Optional[str]:
        """Resuelve el ID de personaje por coincidencia canónica o difusa con Levenshtein <= 1."""
        if not nombre:
            return None
        nombre_clean = nombre.strip().lower()
        for a_low, pid, _ in getattr(self.ctx, "alias_ordenados", []):
            if a_low == nombre_clean:
                return pid
        return self.ctx.dialogo_nlp.resolver_identidad_difusa_universal(nombre, self.ctx.db_personajes)

    def registrar_propuesta_fx(self, prop_data: Dict[str, Any]) -> bool:
        """Valida contra léxico completo, sanitiza nombres propios y persiste FX por novela (modo etiqueta)."""
        if not isinstance(prop_data, dict) or "id_efecto" not in prop_data:
            return False
        prop_limpia = sanitizar_propuesta_fx_entidades(
            prop_data, getattr(self.ctx, "db_personajes", None), getattr(self.ctx, "db_sitios_y_sistemas", None)
        )
        prop_limpia.setdefault("modo_aplicacion", "etiqueta")

        g_path = (self.ctx.biblioteca_path.parent / "global_db") if self.ctx.biblioteca_path else Path("global_db")
        novel_dir = (
            self.ctx._resolver_novel_dir()
            if (getattr(self.ctx, "slug", None) and hasattr(self.ctx, "_resolver_novel_dir"))
            else None
        )
        lex_global = cargar_lexico_efectos_combinado(g_path) if g_path.exists() else {}
        lexico_act = resolver_lexico_efectos_novela(lex_global, ruta_novela=novel_dir)
        rechazados = list(leer_fx_rechazados(g_path))
        if novel_dir is not None:
            rechazados.extend(leer_rechazados_fx_novela(novel_dir))

        dup_mem, razon_mem, redirect_cls = evaluar_propuesta_fx_con_redireccion(
            prop_limpia, lexico_act, self.ctx.propuestas_fx_emitidas, rechazados
        )
        if dup_mem:
            if redirect_cls:
                redirs = getattr(self.ctx, "_redirecciones_fx_capitulo", None)
                if not isinstance(redirs, dict):
                    redirs = {}
                    self.ctx._redirecciones_fx_capitulo = redirs
                raw_cls = prop_limpia.get("clases_aplicar") or [f"fx-{str(prop_limpia.get('id_efecto') or '').strip().replace('_', '-')}"]
                for rc in (raw_cls if isinstance(raw_cls, (list, tuple)) else [raw_cls]):
                    rc_val = validar_identificador_css(str(rc or ""), "")
                    if rc_val and rc_val != redirect_cls:
                        redirs[rc_val] = redirect_cls
                logger.debug("[Dynamic FX] Propuesta '%s' redirigida a '%s' (%s).", prop_limpia.get("id_efecto"), redirect_cls, razon_mem)
            return False

        self.ctx.propuestas_fx_emitidas.append(prop_limpia)
        if novel_dir is not None:
            prop_limpia["alcance"] = "novela"
            novel_dir.mkdir(parents=True, exist_ok=True)
            prop_file = novel_dir / ARCHIVO_FX_PROPUESTAS_NOVELA
            lock_file = novel_dir / f"{ARCHIVO_FX_PROPUESTAS_NOVELA}.lock"
        else:
            prop_file = g_path / "lexico_efectos_propuestas.json"
            lock_file = g_path / "lexico_efectos_propuestas.json.lock"
        try:
            def _mutar_fx(raw: Any) -> tuple[List[Dict[str, Any]], bool, bool]:
                propuestas = list(raw) if isinstance(raw, list) else []
                dup, razon, _ = evaluar_propuesta_fx_con_redireccion(prop_limpia, lexico_act, propuestas, rechazados)
                if dup:
                    logger.debug(f"[Dynamic FX] Propuesta '{prop_limpia.get('id_efecto')}' omitida ({razon}).")
                    return propuestas, False, False
                propuestas.append(prop_limpia)
                return propuestas, True, True

            if leer_y_actualizar_json_atomico(prop_file, lock_file, _mutar_fx, default_factory=list):
                logger.info(f"[Dynamic FX] Nueva propuesta de efecto registrada: {prop_limpia.get('id_efecto')}")
        except Exception as err:
            logger.warning(f"Error al persistir propuesta FX: {err}")
        return True

    def registrar_propuesta_entidad(self, prop_data: Dict[str, Any]) -> bool:
        """Registra una propuesta de entidad emitida por IA evitando duplicados; retorna True si fue aceptada."""
        if not isinstance(prop_data, dict):
            return False
        nom = prop_data.get("nombre_mostrar") or prop_data.get("id") or ""
        nom_clean = str(nom).strip()
        if not nom_clean:
            return False

        ent_id = normalizar_slug_entidad(prop_data.get("id") or nom_clean)
        if not ent_id:
            return False

        prop_data["id"] = ent_id
        prop_data["nombre_mostrar"] = nom_clean
        if "tipo" not in prop_data:
            prop_data["tipo"] = "personaje"

        target_dir: Optional[Path] = None
        if self.ctx.biblioteca_path and self.ctx.slug:
            target_dir = self.ctx.biblioteca_path / self.ctx.slug
        elif self.ctx.biblioteca_path:
            target_dir = self.ctx.biblioteca_path.parent / "global_db"

        rechazados = leer_entidades_rechazadas(target_dir) if (target_dir and self.ctx.slug) else []
        dup_mem, razon_mem = es_propuesta_entidad_duplicada_o_rechazada(
            prop_data, self.ctx.db_personajes, self.ctx.db_sitios_y_sistemas,
            self.ctx.propuestas_entidades_emitidas, rechazados,
        )
        if dup_mem:
            logger.debug(f"[Entity Proposal] '{ent_id}' omitida ({razon_mem}).")
            return False
        self.ctx.propuestas_entidades_emitidas.append(prop_data)

        if target_dir:
            target_dir.mkdir(parents=True, exist_ok=True)
            prop_file = target_dir / "entidades_propuestas.json"
            lock_file = target_dir / "entidades_propuestas.json.lock"
            try:
                def _mutar_ent(raw: Any) -> tuple[List[Dict[str, Any]], bool, bool]:
                    propuestas = list(raw) if isinstance(raw, list) else []
                    dup_d, _ = es_propuesta_entidad_duplicada_o_rechazada(
                        prop_data, self.ctx.db_personajes, self.ctx.db_sitios_y_sistemas, propuestas, rechazados,
                    )
                    if dup_d:
                        return propuestas, False, False
                    propuestas.append(prop_data)
                    return propuestas, True, True

                if leer_y_actualizar_json_atomico(prop_file, lock_file, _mutar_ent, default_factory=list):
                    logger.info(f"[Entity Proposal] Nueva entidad propuesta registrada: {ent_id} ({nom_clean})")
            except Exception as err:
                logger.warning(f"Error al persistir propuesta de entidad: {err}")
        return True

