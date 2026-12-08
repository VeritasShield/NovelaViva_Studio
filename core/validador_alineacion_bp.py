"""
core/validador_alineacion_bp.py - Alineación estructural con blueprint de origen (<= 175 LOC).
Aplica guardia estricta de desfase EN/ES (!= 0) y catálogo SSOT de verbos de habla desde global_db.
"""

from functools import lru_cache
from pathlib import Path
import re
from typing import Any, Callable, Dict, List, Optional, Set

from core.auditoria_hooks import resumen_texto
from core.nlp_lexico_dialogo import VERBOS_GESTO_REACCION
from core.parser_dialogo_atribucion import es_item_lista_no_dialogo
from core.repositorio_global import repositorio_global
from core.validador_blueprint import SegmentoOrigen

_RE_MARCADOR_HABLANTE = re.compile(r'⟦H:[^⟧]+⟧')
_RE_SOLO_SIGNOS = re.compile(r'^(?:—+|--+)\s*[¿?¡!…\.]+\s*$')
_RE_LINEA_SEPARADOR = re.compile(r'^[—\-\s*~_]{2,}$')


@lru_cache(maxsize=1)
def _obtener_regex_verbos_acotacion() -> re.Pattern:
    """Compila el patrón SSOT de verbos dicendi y gesto desde global_db/verbos_dialogo.json."""
    global_db_dir = Path(__file__).resolve().parent.parent / "global_db"
    if not getattr(repositorio_global, "_inicializado", False):
        repositorio_global.inicializar(global_db_dir)
    verbos_cfg = repositorio_global.get_verbos_dialogo()
    verbos: Set[str] = set(VERBOS_GESTO_REACCION)
    for lista in (verbos_cfg.get("categorias") or {}).values():
        if isinstance(lista, list):
            verbos.update(str(v).strip() for v in lista if str(v).strip())
    som_cfg = verbos_cfg.get("somatico") or {}
    for v in som_cfg.get("verbos_voz_conjugados", []):
        if str(v).strip():
            verbos.add(str(v).strip())
    alternativas = "|".join(re.escape(v) for v in sorted(verbos, key=len, reverse=True))
    return re.compile(rf'—\s*(?:{alternativas})\b', re.IGNORECASE)


def _normalizar_linea_previa(
    idx: int,
    linea: str,
    re_honorificos: re.Pattern,
    frases_residuales: Dict[str, str],
    db_personajes: Dict[str, Any],
    audit: Optional[Any],
) -> str:
    aud_on = bool(audit and getattr(audit, "habilitado", False))
    for m in re_honorificos.finditer(linea):
        full_hon, stem = m.group(0), m.group(1).lower()
        for pdata in db_personajes.values():
            if stem in str(pdata.get("nombre_mostrar", "")).lower().split():
                trad_hon = (
                    full_hon.replace("Teacher", "Maestro")
                    .replace("Elder", "Anciano")
                    .replace("Master", "Maestro")
                    .replace("Steward", "Mayordomo")
                )
                if trad_hon != full_hon:
                    linea = linea.replace(full_hon, trad_hon)
                    if aud_on:
                        audit.registrar_decision_validador("validador_doble_check", "normalizar_honorifico", idx, "modificado", full_hon, trad_hon, "Honorífico traducido")
                break
    for en_phrase, es_phrase in frases_residuales.items():
        if en_phrase in linea.lower():
            linea_n = re.sub(rf'(?i){re.escape(en_phrase)}', es_phrase, linea)
            if aud_on and linea_n != linea:
                audit.registrar_decision_validador("validador_doble_check", "frase_residual_en", idx, "modificado", en_phrase, es_phrase, "Frase residual traducida")
            linea = linea_n
    return linea


def alinear_y_corregir_traduccion(
    texto_traducido: str,
    blueprint: List[SegmentoOrigen],
    db_personajes: Dict[str, Any],
    texto_crudo: str = "",
    re_honorificos: Optional[re.Pattern] = None,
    frases_residuales: Optional[Dict[str, str]] = None,
    limpiar_em_fn: Optional[Callable[[re.Match], str]] = None,
    audit: Optional[Any] = None,
) -> str:
    """Alinea el texto traducido con el blueprint aplicando guardia estricta != 0 contra desfases."""
    if not texto_traducido:
        return ""
    aud_on = bool(audit and getattr(audit, "habilitado", False))
    ini_ms = audit.elapsed_ms() if aud_on else 0.0
    re_hon = re_honorificos or re.compile(r'$^')
    frases = frases_residuales or {}
    re_acot_ssot = _obtener_regex_verbos_acotacion()

    lineas_norm = [
        _normalizar_linea_previa(i, l, re_hon, frases, db_personajes, audit)
        for i, l in enumerate(texto_traducido.splitlines())
    ]

    # Pre-pase: desenvolver narración con rayas alucinadas antes de contar diálogos ES reales
    lineas_pre: List[str] = []
    indices_dialogo: Set[int] = set()
    for idx_l, l in enumerate(lineas_norm):
        l_strip = l.strip()
        if l_strip.startswith("⟦P:"):
            lineas_pre.append(l_strip)
            continue
        l_clean = re.sub(r'⟦H:[^⟧]+⟧\s*', '', l_strip)
        if _RE_LINEA_SEPARADOR.match(l_clean):
            lineas_pre.append(l_strip)
            continue
        if l_clean.startswith(("—", "--")):
            if not _RE_MARCADOR_HABLANTE.search(l_strip) and es_item_lista_no_dialogo(l_clean):
                lineas_pre.append(l_strip)
                continue
            m_narr = re.search(
                r'^(?:—|--)\s*(?:(?i:Haa\.\.\.|Uff|Ah\.\.\.))?\s*(?:—|--)\s*([A-ZÁÉÍÓÚ][a-záéíóúñ]+\s+(?i:se\s+esforz[oó]).*?)(?:—|--)\.?$',
                l_strip,
            )
            if m_narr:
                narr_pura = m_narr.group(1).rstrip("—").strip()
                if not narr_pura.endswith("."):
                    narr_pura += "."
                if aud_on:
                    audit.registrar_decision_validador("validador_doble_check", "narrativa_raya_alucinada", idx_l, "modificado", l_strip[:80], narr_pura[:80], "Raya alucinada removida")
                lineas_pre.append(narr_pura)
                continue
            indices_dialogo.add(len(lineas_pre))
        elif re.match(r'^«[^»\n]+»\s*,?\s*—\s*\S+', l_clean):
            indices_dialogo.add(len(lineas_pre))
        lineas_pre.append(l_strip)

    total_citas_bp = len(blueprint)
    total_dialogos_es = len(indices_dialogo)
    desfase_estricto = total_citas_bp > 0 and total_dialogos_es != total_citas_bp

    if aud_on and desfase_estricto:
        audit.registrar_decision_validador(
            "validador_doble_check", "blueprint_desfase_estricto", 0, "omitido_por_desfase",
            f"blueprint={total_citas_bp}", f"dialogos_es={total_dialogos_es}",
            "Desfase exacto EN/ES (!= 0); alineación posicional omitida",
        )

    pids_bp = {seg.sujeto_inquit for seg in blueprint if seg.sujeto_inquit}
    crudo_low = (texto_crudo or "").lower()
    pids_crudo = set(pids_bp)
    if crudo_low:
        for pid_c, pdata_c in db_personajes.items():
            nombres_c = [pdata_c.get("nombre_mostrar", pid_c)] + list(pdata_c.get("alias", []))
            if any(n and str(n).lower() in crudo_low for n in nombres_c):
                pids_crudo.add(pid_c)
    p_interloc = next((p for p in pids_bp if not db_personajes.get(p, {}).get("es_protagonista_1ra_persona", False)), None)

    lineas_corregidas: List[str] = []
    idx_diag_actual = 0
    for idx_pos, l_strip in enumerate(lineas_pre):
        if not desfase_estricto and idx_pos in indices_dialogo and idx_diag_actual < total_citas_bp:
            seg = blueprint[idx_diag_actual]
            l_clean = re.sub(r'⟦[HP]:[^⟧]+⟧\s*', '', l_strip)
            if "—" in l_strip[1:]:
                partes = l_strip.split("—", 2)
                if len(partes) >= 3:
                    pref_t, habla, acot = partes[0], partes[1], partes[2]
                    for pid_aus, pdata_aus in db_personajes.items():
                        if pid_aus not in pids_crudo:
                            nom_aus = pdata_aus.get("nombre_mostrar", pid_aus)
                            if re.search(rf'\b{re.escape(nom_aus)}\b', acot):
                                target_pid = seg.sujeto_inquit or p_interloc
                                if target_pid and target_pid in db_personajes:
                                    target_nom = db_personajes[target_pid].get("nombre_mostrar", target_pid)
                                    acot = re.sub(rf'\b{re.escape(nom_aus)}\b', target_nom, acot)
                                    if aud_on:
                                        audit.registrar_decision_validador("validador_doble_check", "reemplazo_ausente_acotacion", idx_pos, "modificado", nom_aus, target_nom, "Personaje ausente en origen")
                    l_strip = f"{pref_t}—{habla}—{acot}"
            tiene_tag_o_acot = bool(_RE_MARCADOR_HABLANTE.search(l_strip)) or bool(re_acot_ssot.search(l_strip))
            if not tiene_tag_o_acot and seg.sujeto_inquit and seg.sujeto_inquit in db_personajes and not _RE_SOLO_SIGNOS.match(l_clean):
                p_nom = db_personajes[seg.sujeto_inquit].get("nombre_mostrar", seg.sujeto_inquit)
                if seg.mismo_hablante_que_anterior:
                    l_antes, l_strip = l_strip, f"{l_strip} —agregó {p_nom}."
                    if aud_on:
                        audit.registrar_decision_validador("validador_doble_check", "inyectar_agregado", idx_pos, "inyectado", l_antes[:60], l_strip[:80], f"Blueprint {seg.sujeto_inquit}")
                elif len(l_strip) <= 25 and l_strip.endswith(('?', '!', '.')):
                    l_antes, l_strip = l_strip, f"{l_strip} —dijo {p_nom}."
                    if aud_on:
                        audit.registrar_decision_validador("validador_doble_check", "inyectar_dijo", idx_pos, "inyectado", l_antes[:60], l_strip[:80], f"Blueprint {seg.sujeto_inquit}")
            idx_diag_actual += 1
        lineas_corregidas.append(l_strip)

    texto_final = "\n\n".join(l for l in lineas_corregidas if l)
    texto_em = re.sub(r'<em>([\s\S]*?)</em>', limpiar_em_fn, texto_final) if limpiar_em_fn else texto_final
    if aud_on and texto_em != texto_final:
        audit.registrar_decision_validador("validador_doble_check", "limpiar_em_narrativo", 0, "modificado", "", "", "Remoción de <em> en narración pasada")
    if aud_on:
        audit.registrar_etapa(
            "validador_doble_check", ini_ms, max(0.0, audit.elapsed_ms() - ini_ms),
            entrada_resumen=resumen_texto(texto_traducido), salida_resumen=resumen_texto(texto_em),
            delta_stats={"modo": "bilingue", "citas_blueprint_en": total_citas_bp, "lineas_dialogo_es": total_dialogos_es, "omitido_por_desfase": desfase_estricto},
        )
    return texto_em
