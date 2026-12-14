"""
core/auditoria_hooks.py - Helpers ligeros de instrumentación para el pipeline de 7 etapas (<= 190 LOC).
Mantiene los módulos cercanos al límite de 350 LOC libres de boilerplate de telemetría.
"""

import hashlib
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

from core.auditoria_exportador import calcular_metricas_auditoria, persistir_auditoria_atomica
from core.auditoria_traza import OrigenAtribucion, TrazaElementoNarrativo

_RE_TAGS_H = re.compile(r'⟦H:[^⟧]+⟧')
_RE_TAGS_P = re.compile(r'⟦P:[^⟧]+⟧')
_RE_TAGS_FX = re.compile(r'⟦FX:[^⟧]+⟧')
_RE_TAGS_E = re.compile(r'⟦E:[^⟧]+⟧')
_RE_PROP_FX = re.compile(r'⟦PROPUESTA_FX:')
_RE_PROP_ENT = re.compile(r'⟦PROPUESTA_ENTIDAD:')


def resumen_texto(texto: Optional[str]) -> Dict[str, Any]:
    """Calcula estadísticas compactas (chars, líneas, SHA-256 corto) sin duplicar textos grandes."""
    txt = texto or ""
    return {
        "chars": len(txt),
        "lineas": len(txt.splitlines()) if txt else 0,
        "sha256": hashlib.sha256(txt.encode("utf-8")).hexdigest()[:16],
    }


def contar_tags_inline(texto: Optional[str]) -> Dict[str, int]:
    """Cuenta marcadores semánticos crudos emitidos por la IA o recuperados de caché."""
    if not texto:
        return {"H": 0, "P": 0, "FX": 0, "E": 0, "PROPUESTA_FX": 0, "PROPUESTA_ENTIDAD": 0}
    return {
        "H": len(_RE_TAGS_H.findall(texto)),
        "P": len(_RE_TAGS_P.findall(texto)),
        "FX": len(_RE_TAGS_FX.findall(texto)),
        "E": len(_RE_TAGS_E.findall(texto)),
        "PROPUESTA_FX": len(_RE_PROP_FX.findall(texto)),
        "PROPUESTA_ENTIDAD": len(_RE_PROP_ENT.findall(texto)),
    }


def marcar_audit_elem(elem: Any, audit: Any = None, **campos: Any) -> None:
    """Adjunta trazabilidad temporal en metadata['_audit'] solo cuando la auditoría está activa."""
    if elem is None or (audit is not None and not getattr(audit, "habilitado", False)):
        return
    meta = getattr(elem, "metadata", None)
    if not isinstance(meta, dict):
        return
    audit_box = meta.setdefault("_audit", {})
    for k, v in campos.items():
        if v is not None:
            audit_box[k] = v


def marcar_pov_elem(elem: Any, ctx: Any, pov_antes: Optional[str], **extra: Any) -> None:
    """Adjunta trazabilidad de POV e interlocutores en salidas tempranas o splits narrativos."""
    aud = getattr(ctx, "audit", None)
    if aud and getattr(aud, "habilitado", False):
        interlocs = tuple(getattr(getattr(ctx, "dialogo_nlp", None), "interlocutores_activos", ()) or ())
        marcar_audit_elem(
            elem, audit=aud, tipo_inicial=getattr(elem, "tipo", "parrafo"),
            pov_antes=pov_antes, pov_despues=getattr(ctx, "pov_actual_id", None),
            interlocutores_activos=interlocs, **extra,
        )


def _resolver_origen(raw_val: Any, es_rol_anonimo: bool) -> OrigenAtribucion:
    if isinstance(raw_val, OrigenAtribucion):
        return raw_val
    if isinstance(raw_val, str) and raw_val:
        try:
            return OrigenAtribucion(raw_val)
        except ValueError:
            return OrigenAtribucion.ROL_ANONIMO if es_rol_anonimo else OrigenAtribucion.SIN_ATRIBUIR
    return OrigenAtribucion.ROL_ANONIMO if es_rol_anonimo else OrigenAtribucion.SIN_ATRIBUIR


def registrar_elementos_en_auditoria(audit: Any, elementos: List[Any]) -> None:
    """Extrae y purga metadata['_audit'] de los elementos finales registrando TrazaElementoNarrativo."""
    if not elementos:
        return
    habilitado = bool(audit and getattr(audit, "habilitado", False))
    notas_inline = 0
    for idx, elem in enumerate(elementos):
        meta = getattr(elem, "metadata", None)
        audit_box = meta.pop("_audit", {}) if isinstance(meta, dict) else {}
        if not habilitado:
            continue
        if "editor-note" in str(getattr(elem, "contenido_html", "") or ""):
            notas_inline += 1
        tipo_final = str(getattr(elem, "tipo", "parrafo"))
        tipo_inicial = str(audit_box.get("tipo_inicial") or tipo_final)
        raw_txt = str(getattr(elem, "contenido_raw", "") or "")
        es_rol_anonimo = bool(audit_box.get("es_rol_anonimo") or (isinstance(meta, dict) and meta.get("es_rol_anonimo")))
        pensador_id = audit_box.get("pensador_id_final")
        if pensador_id is None and isinstance(meta, dict):
            pensador_id = meta.get("pensador_id")
        origen = _resolver_origen(audit_box.get("origen_atribucion"), es_rol_anonimo)
        audit.registrar_elemento(
            TrazaElementoNarrativo(
                indice=idx,
                tipo_inicial=tipo_inicial,
                tipo_final=tipo_final,
                raw_excerpt=raw_txt[:140],
                gemini_tag_raw=audit_box.get("gemini_tag_raw"),
                gemini_tag_resuelto=audit_box.get("gemini_tag_resuelto"),
                gemini_tag_descartado_razon=audit_box.get("gemini_tag_descartado_razon"),
                personaje_id_final=getattr(elem, "personaje_id", None),
                pensador_id_final=pensador_id,
                origen_atribucion=origen,
                es_rol_anonimo=es_rol_anonimo,
                pov_antes=audit_box.get("pov_antes"),
                pov_despues=audit_box.get("pov_despues"),
                interlocutores_activos=tuple(str(x) for x in audit_box.get("interlocutores_activos", ())),
                efectos_capa_ab=tuple(str(x) for x in audit_box.get("efectos_capa_ab", ())),
                efectos_capa_c=tuple(str(x) for x in audit_box.get("efectos_capa_c", ())),
                reglas_fx_disparadas=tuple(str(x) for x in audit_box.get("reglas_fx_disparadas", ())),
                onomatopeya_aplicada=audit_box.get("onomatopeya_aplicada"),
            )
        )
    if habilitado and notas_inline > 0 and hasattr(audit, "actualizar_delta_etapa"):
        audit.actualizar_delta_etapa("motor_efectos", notas_editor=notas_inline, notas_editor_inline=notas_inline)


def finalizar_y_persistir_auditoria(
    audit: Any,
    biblioteca_path: Path,
    slug: str,
    nombre_capitulo: str,
    config: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[Path], Optional[Dict[str, Any]]]:
    """Calcula métricas, construye el registro inmutable y persiste el par .json/.md atómicamente."""
    if not audit or not getattr(audit, "habilitado", False):
        return None, None
    reg_base = audit.construir_registro()
    metricas = calcular_metricas_auditoria(reg_base)
    reg_final = audit.construir_registro(metricas_calidad=metricas)
    aud_cfg = (config or {}).get("auditoria", {})
    max_ret = int(aud_cfg.get("max_retencion", 5)) if isinstance(aud_cfg, dict) else 5
    json_path, md_path = persistir_auditoria_atomica(
        biblioteca_path=biblioteca_path,
        slug=slug,
        nombre_capitulo=nombre_capitulo,
        registro=reg_final,
        max_retencion=max_ret,
    )
    resumen = {
        "trace_id": reg_final.trace_id,
        "archivo_json": json_path.name,
        "archivo_md": md_path.name,
        "idioma_detectado": reg_final.idioma_detectado,
        "modo_validacion": reg_final.modo_validacion,
        "duracion_total_ms": reg_final.duracion_total_ms,
        "metricas_calidad": metricas,
    }
    return json_path, resumen
