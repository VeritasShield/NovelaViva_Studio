"""
core/auditoria_exportador.py - Métricas de auditoría, render Markdown y persistencia atómica (<= 210 LOC).
Aplica orden estricto de lock único por capítulo evitando deadlocks y pares .json/.md huérfanos.
"""

from datetime import datetime, timezone
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from filelock import FileLock, Timeout

from core.auditoria_redaccion import redactar_secretos, redactar_texto
from core.auditoria_traza import OrigenAtribucion, RegistroAuditoriaCapitulo
from core.repositorio_io import ConcurrenciaError, escribir_texto_atomico, escribir_y_reemplazar
from core.seguridad_rutas import (
    resolver_directorio_novela, resolver_ruta_segura, sanitizar_nombre_capitulo, sanitizar_slug, validar_hash_hex,
)

logger = logging.getLogger("NovelaViva.AuditoriaExportador")
_ORIGENES_HUERFANO = frozenset({OrigenAtribucion.HUERFANO_ALTERNANCIA.value, OrigenAtribucion.HUERFANO_FALLBACK_DB.value})


def _extraer_par_metrica(stats: Any, keys: Tuple[str, ...]) -> Optional[int]:
    if hasattr(stats, "get"):
        for k in keys:
            if k in stats and stats[k] is not None:
                return int(stats[k])
    return None


def _origen_str(val: Any) -> str:
    return val.value if isinstance(val, OrigenAtribucion) else str(val)


def calcular_metricas_auditoria(registro: RegistroAuditoriaCapitulo) -> Dict[str, Any]:
    """Calcula las 10 métricas diagnósticas cuantitativas sobre una traza inmutable."""
    elems = registro.traza_elementos
    dialogos = [e for e in elems if "dialogo" in (e.tipo_final, e.tipo_inicial)]
    parrafos = [e for e in elems if e.tipo_final == "parrafo"]
    tags_h_raw = sum(int(ll.tags_detectados_raw.get("H", 0)) for ll in registro.llamadas_ia)
    tags_p_raw = sum(int(ll.tags_detectados_raw.get("P", 0)) for ll in registro.llamadas_ia)
    elems_tag = [e for e in elems if e.gemini_tag_raw]
    tags_emitidos = (tags_h_raw + tags_p_raw) or len(elems_tag)
    tags_usados = sum(1 for e in elems_tag if e.gemini_tag_descartado_razon is None)
    tags_h_tot = tags_h_raw or sum(1 for e in elems_tag if str(e.gemini_tag_raw).startswith("⟦H:") or "dialogo" in (e.tipo_inicial, e.tipo_final))
    tags_desc = sum(1 for e in elems_tag if e.gemini_tag_descartado_razon is not None)
    citas_bp = next((v for et in registro.etapas if (v := _extraer_par_metrica(et.delta_stats, ("citas_blueprint_en", "citas_blueprint"))) is not None), 0)
    lineas_es = next((v for et in registro.etapas if (v := _extraer_par_metrica(et.delta_stats, ("lineas_dialogo_es", "lineas_dialogo"))) is not None), 0)
    lotes = [ll for ll in registro.llamadas_ia if ll.operacion == "traduccion_lote"] or list(registro.llamadas_ia)
    fallbacks = sum(1 for ll in lotes if ll.es_fallback)
    huerfanos = sum(1 for d in dialogos if _origen_str(d.origen_atribucion) in _ORIGENES_HUERFANO)
    sin_atrib = sum(1 for d in dialogos if d.personaje_id_final is None and not d.es_rol_anonimo)
    vetos_idx = {d.indice for d in dialogos if _origen_str(d.origen_atribucion) == OrigenAtribucion.VETO_VOCATIVO.value}
    vetos_dec = sum(1 for d in (*registro.decisiones_validador, *registro.auditorias_dom) if "vocativ" in d.regla_id.lower())
    dom_res = sum(1 for d in registro.auditorias_dom if any(t in d.regla_id.lower() for t in ("residu", "asterisco")))
    pov_flips, pov_prev = 0, None
    for e in elems:
        if e.tipo_final in ("separador", "h1", "h2"):
            pov_prev = None
        elif e.tipo_final == "parrafo" and e.pov_despues:
            if pov_prev is not None and e.pov_despues != pov_prev:
                pov_flips += 1
            pov_prev = e.pov_despues
    fx_anom = sum(1 for e in elems if (len(e.efectos_capa_ab) + len(e.efectos_capa_c)) > 3 or (e.tipo_final == "parrafo" and e.pensador_id_final is not None and (e.efectos_capa_ab or e.efectos_capa_c)))
    return {
        "tag_survival_rate": round(tags_usados / tags_emitidos, 4) if tags_emitidos > 0 else None,
        "gemini_tag_discard_rate": round(tags_desc / tags_h_tot, 4) if tags_h_tot > 0 else None,
        "blueprint_alignment_drift": round(abs(citas_bp - lineas_es) / citas_bp, 4) if citas_bp > 0 else 0.0,
        "fallback_rate": round(fallbacks / len(lotes), 4) if lotes else 0.0,
        "orphan_attribution_rate": round(huerfanos / len(dialogos), 4) if dialogos else 0.0,
        "unattributed_dialogue_rate": round(sin_atrib / len(dialogos), 4) if dialogos else 0.0,
        "vocative_veto_rate": round(max(len(vetos_idx), vetos_dec) / len(dialogos), 4) if dialogos else 0.0,
        "dom_residual_tag_count": dom_res,
        "pov_flip_density": round((pov_flips / len(parrafos)) * 10.0, 4) if parrafos else 0.0,
        "fx_anomaly_count": fx_anom,
        "cache_schema_stale": any(ll.cache_schema_stale for ll in registro.llamadas_ia),
        "total_elementos": len(elems), "total_dialogos": len(dialogos), "total_parrafos": len(parrafos),
    }


def _esc_md(txt: Any) -> str:
    return redactar_texto(str(txt or "")).replace("|", "\\|").replace("\n", " ")


def renderizar_auditoria_markdown(registro: RegistroAuditoriaCapitulo, metricas: Optional[Dict[str, Any]] = None) -> str:
    """Genera el reporte Markdown redactado con resumen de etapas, métricas, decisiones y diálogos."""
    datos = redactar_secretos(registro.to_dict())
    met = redactar_secretos(metricas or datos.get("metricas_calidad") or calcular_metricas_auditoria(registro))
    lines: List[str] = [
        f"# Auditoría de Compilación: `{datos['novela_slug']}` / `{datos['nombre_capitulo']}`", "",
        f"- **Trace ID:** `{datos['trace_id']}` | **Fecha UTC:** `{datos['timestamp_utc']}`",
        f"- **Idioma:** `{datos['idioma_detectado']}` | **Modo Validación:** `{datos['modo_validacion']}` | **Duración:** `{datos['duracion_total_ms']} ms`", "",
        "## Métricas de Calidad", "| Métrica | Valor |", "| :--- | :--- |",
    ]
    lines.extend(f"| `{k}` | `{'N/A' if v is None else v}` |" for k, v in met.items())
    lines.extend(["", "## Resumen de Etapas", "| Etapa | Inicio (ms) | Duración (ms) | Delta |", "| :--- | :---: | :---: | :--- |"])
    lines.extend(f"| `{et['nombre']}` | {et['inicio_ms']} | {et['duracion_ms']} | `{_esc_md(et.get('delta_stats', {}))}` |" for et in datos.get("etapas", []))
    sys_map = datos.get("system_instructions", {})
    lines.extend(["", f"## Llamadas IA ({len(datos.get('llamadas_ia', []))}) y System Instructions ({len(sys_map)})"])
    lines.extend(
        f"- `{ll['operacion']}` lote {ll['lote_index'] + 1}/{ll['lotes_total']} | prov=`{ll['proveedor']}` modelo=`{ll['modelo_efectivo']}` slot={ll['key_slot_index']} cache_hit={ll['cache_hit']} fallback={ll['es_fallback']} schema={ll.get('prompt_schema_version') or 'legacy'} stale={ll.get('cache_schema_stale', False)} sys_ref=`{ll['system_instruction_ref']}`"
        for ll in datos.get("llamadas_ia", [])
    )
    decs = list(datos.get("decisiones_validador", [])) + list(datos.get("auditorias_dom", []))
    lines.extend(["", f"## Decisiones de Validador y Auditorías DOM ({len(decs)})", "| Capa | Regla | Índice | Acción | Razón |", "| :--- | :--- | :---: | :--- | :--- |"])
    lines.extend(f"| `{d['capa']}` | `{d['regla_id']}` | {d['linea_o_indice']} | `{d['accion']}` | {_esc_md(d.get('razon'))} |" for d in decs)
    lines.extend(["", "## Traza de Atribución por Elemento", "| # | Tipo | Origen | Hablante/Pensador | Tag Gemini | FX | Extracto |", "| :---: | :--- | :--- | :--- | :--- | :--- | :--- |"])
    for el in datos.get("traza_elementos", []):
        actor = el.get("personaje_id_final") or el.get("pensador_id_final") or ("__ROL_ANONIMO__" if el.get("es_rol_anonimo") else "—")
        fx = ", ".join(list(el.get("efectos_capa_ab", [])) + list(el.get("efectos_capa_c", []))) or "—"
        lines.append(f"| {el['indice']} | `{el['tipo_final']}` | `{el['origen_atribucion']}` | `{actor}` | `{_esc_md(el.get('gemini_tag_raw') or '—')}` | `{_esc_md(fx)}` | {_esc_md(el.get('raw_excerpt', '')[:60])} |")
    if datos.get("errores_y_advertencias"):
        lines.extend(["", "## Errores y Advertencias"])
        lines.extend(f"- {_esc_md(adv)}" for adv in datos["errores_y_advertencias"])
    return "\n".join(lines) + "\n"


def _podar_trazas_antiguas(cap_dir: Path, max_retencion: int) -> None:
    """Poda pares excedentes y huérfanos dentro del lock de directorio del capítulo."""
    jsons = {p.stem: p for p in cap_dir.glob("*.json") if p.is_file()}
    mds = {p.stem: p for p in cap_dir.glob("*.md") if p.is_file()}
    for huerfano in (set(jsons) ^ set(mds)):
        p = jsons.get(huerfano) or mds.get(huerfano)
        if p is not None and p.exists():
            try: p.unlink()
            except OSError as err: logger.warning(f"No se pudo limpiar archivo de auditoría huérfano {p}: {err}")
    pares = [(max(jsons[s].stat().st_mtime_ns, mds[s].stat().st_mtime_ns), s, jsons[s], mds[s]) for s in (set(jsons) & set(mds))]
    pares.sort(key=lambda item: (item[0], item[1]), reverse=True)
    for _, _, j_path, m_path in pares[max_retencion:]:
        for target in (j_path, m_path):
            try:
                if target.exists(): target.unlink()
            except OSError as err:
                logger.warning(f"No se pudo podar archivo de auditoría antiguo {target}: {err}")


def persistir_auditoria_atomica(
    biblioteca_path: Path, slug: str, nombre_capitulo: str, registro: RegistroAuditoriaCapitulo,
    max_retencion: int = 5, timeout: float = 10.0,
) -> Tuple[Path, Path]:
    """Persiste el par redactado (.json, .md) bajo lock único de directorio y poda antigüedad."""
    clean_slug, clean_cap, clean_trace = sanitizar_slug(slug), sanitizar_nombre_capitulo(nombre_capitulo), validar_hash_hex(registro.trace_id)
    novel_dir = resolver_directorio_novela(biblioteca_path, clean_slug, debe_existir=False, crear=True)
    cap_dir = resolver_ruta_segura(novel_dir, ".auditoria", clean_cap)
    cap_dir.mkdir(parents=True, exist_ok=True)
    metricas = dict(registro.metricas_calidad) if registro.metricas_calidad else calcular_metricas_auditoria(registro)
    payload_dict = redactar_secretos(registro.to_dict())
    payload_dict["metricas_calidad"] = redactar_secretos(metricas)
    md_text = renderizar_auditoria_markdown(registro, metricas=metricas)
    base_stem = f"{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{clean_trace[:8]}"
    lock_path = resolver_ruta_segura(cap_dir, ".auditoria.lock")
    try:
        with FileLock(str(lock_path), timeout=timeout):
            stem, seq = base_stem, 1
            while (cap_dir / f"{stem}.json").exists() or (cap_dir / f"{stem}.md").exists():
                stem = f"{base_stem}_{seq}"
                seq += 1
            json_path = resolver_ruta_segura(cap_dir, f"{stem}.json")
            md_path = resolver_ruta_segura(cap_dir, f"{stem}.md")
            escribir_y_reemplazar(json_path, payload_dict)
            try:
                escribir_texto_atomico(md_path, md_text, lock_path=None, timeout=timeout)
            except Exception:
                if json_path.exists():
                    try: json_path.unlink()
                    except OSError as rm_err: logger.warning(f"No se pudo revertir JSON huérfano {json_path}: {rm_err}")
                raise
            _podar_trazas_antiguas(cap_dir, max_retencion=max(1, int(max_retencion)))
            return json_path, md_path
    except Timeout as err:
        raise ConcurrenciaError(f"Timeout al obtener lock de auditoría en {cap_dir}: {err}") from err
