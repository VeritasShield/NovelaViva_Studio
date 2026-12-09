/**
 * Chapter Compiler & X-Ray Diagnostic Ribbon Panel (ES Module).
 */

import { crearNodo, escapeHtml, limpiarNodo, mostrarToast } from "../dom_utils.js";
import { detectarCacheStale } from "./audit_viewer_renderers.js";

export class CompilerPanel {
  constructor({ telemetry = null, onOpenFxProposals = null, onRefreshIA = null, onOpenAudit = null } = {}) {
    this.telemetry = telemetry;
    this.onOpenFxProposals = onOpenFxProposals;
    this.onRefreshIA = onRefreshIA;
    this.onOpenAudit = onOpenAudit;
    this.qualityBadge = document.getElementById("compilation-quality-badge");
    this.auditTriggerSlot = document.getElementById("audit-trigger-slot");
    this.currentSlug = null;
    this.currentCapitulo = null;
    this.lastAuditTraceId = null;
    this.lastAuditSummary = null;
  }

  resetear() {
    this.currentSlug = null;
    this.currentCapitulo = null;
    this.lastAuditTraceId = null;
    this.lastAuditSummary = null;
    if (this.qualityBadge) this.qualityBadge.style.display = "none";
    this.renderizarBarraDiagnostico(null);
    this.renderizarBotonAuditoria();
  }

  actualizarContextoCapitulo(slug, capitulo) {
    if (!slug || !capitulo) {
      this.resetear();
      return;
    }
    const cambio = slug !== this.currentSlug || capitulo !== this.currentCapitulo;
    this.currentSlug = slug;
    this.currentCapitulo = capitulo;
    if (cambio) {
      this.lastAuditTraceId = null;
      this.lastAuditSummary = null;
      if (this.qualityBadge) this.qualityBadge.style.display = "none";
      this.renderizarBarraDiagnostico(null);
    }
    this.renderizarBotonAuditoria();
  }

  renderizarBotonAuditoria() {
    if (!this.auditTriggerSlot) return;
    limpiarNodo(this.auditTriggerSlot);
    if (!this.currentSlug || !this.currentCapitulo) {
      this.auditTriggerSlot.classList.add("hidden");
      return;
    }
    this.auditTriggerSlot.classList.remove("hidden");
    const label = this.lastAuditTraceId ? "🔬 Auditoría (Traza lista)" : "🔬 Auditoría";
    const btn = crearNodo("button", {
      className: "btn btn-secondary btn-sm audit-trigger-btn",
      text: label,
      attrs: { id: "btn-abrir-auditoria", type: "button", title: "Abrir visor de Audit Trace del capítulo" },
      on: {
        click: () => {
          this.onOpenAudit?.({
            slug: this.currentSlug,
            capitulo: this.currentCapitulo,
            preferredTraceId: this.lastAuditTraceId,
          });
        },
      },
    });
    this.auditTriggerSlot.appendChild(btn);
    if (detectarCacheStale(this.lastAuditSummary)) {
      this.auditTriggerSlot.appendChild(crearNodo("span", {
        className: "audit-stale-chip",
        text: "⚠️ Caché Legada",
        attrs: { title: "Caché de esquema legado detectada; considera recompilar con 'Forzar Re-Trad.'" },
      }));
    }
  }

  async compilar({ slug, nombre, texto, opcionesUI, onCompiled = null }) {
    if (!texto.trim()) {
      mostrarToast("No hay texto para compilar.", "error");
      return;
    }

    const btn = document.getElementById("btn-compilar");
    if (btn) btn.disabled = true;

    this.telemetry?.updateProgress(5, "Iniciando compilación...", "TRADUCCION");

    try {
      const chkForzar = document.getElementById("chk-forzar-re-traduccion");
      const forzarReTraduccion = !!(chkForzar && chkForzar.checked);

      const res = await fetch("/api/compilar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          novela_slug: slug,
          nombre_capitulo: nombre,
          texto_crudo: texto,
          exportar_pdf: false,
          forzar_re_traduccion: forzarReTraduccion,
          opciones_ui: opcionesUI,
        }),
      });

      if (!res.ok) {
        const errData = await res.json();
        throw new Error(errData.detail || "Fallo en compilación");
      }

      const data = await res.json();
      this.aplicarResultadoCompilacion(slug, nombre, data);

      const toastTipo = (data.advertencias && data.advertencias.length > 0) ? "warning" : "success";
      const toastMsg = data.es_fallback
        ? `¡Compilado! (${data.calidad_ia})`
        : `¡Compilación finalizada con éxito! (${data.calidad_ia})`;
      mostrarToast(toastMsg, toastTipo);

      onCompiled?.(nombre);
    } catch (err) {
      mostrarToast(err.message, "error");
    } finally {
      if (btn) btn.disabled = false;
      this.onRefreshIA?.();
    }
  }

  aplicarResultadoCompilacion(slug, nombre, data) {
    if (!data) return;
    this.currentSlug = slug;
    this.currentCapitulo = nombre;
    this.lastAuditTraceId = data.audit_trace_id || null;
    this.lastAuditSummary = data.audit_summary || null;

    if (data.job_id) {
      this.telemetry?.subscribe(data.job_id);
    }
    if (data.diagnostico_motor) {
      this.renderizarBarraDiagnostico(data.diagnostico_motor);
    }
    this.actualizarBadgeCalidad(data);
    this.renderizarBotonAuditoria();
  }

  actualizarBadgeCalidad(data) {
    if (!this.qualityBadge) return;
    const calidad = escapeHtml(data.calidad_ia || "100% Procesado");
    const prov = data.proveedor_traduccion || "gemini";
    const esFb = data.es_fallback;
    const pct = data.porcentaje_procesado ?? 100;
    const tieneAdvs = data.advertencias && data.advertencias.length > 0;

    this.qualityBadge.className = "quality-badge";
    if (pct === 100 && !tieneAdvs) {
      this.qualityBadge.classList.add(esFb ? "info" : "success");
      this.qualityBadge.innerHTML = esFb ? `<span>🛡️</span> ${calidad}` : `<span>✨</span> ${calidad}`;
    } else if (pct > 0) {
      this.qualityBadge.classList.add("warning");
      this.qualityBadge.innerHTML = `<span>⚠️</span> ${calidad}`;
    } else {
      this.qualityBadge.classList.add("danger");
      this.qualityBadge.innerHTML = `<span>✕</span> ${calidad}`;
    }

    const detalleTooltip = `Proveedor: ${prov} | Lotes: ${data.lotes_completados || 1}/${data.lotes_totales || 1}${tieneAdvs ? " | " + data.advertencias.join("; ") : ""}`;
    this.qualityBadge.title = detalleTooltip;
    this.qualityBadge.style.display = "inline-flex";
  }

  renderizarBarraDiagnostico(diag) {
    const bar = document.getElementById("xray-diagnostic-bar");
    if (!bar) return;

    if (!diag) {
      bar.style.display = "none";
      bar.innerHTML = "";
      return;
    }

    let html = "";
    const origen = diag.origen_traduccion || "desconocido";
    const badgeOrigen = {
      cache_gemini: `<span class="xray-pill pill-gemini-cache" title="Traducción recuperada de caché SHA-256 sin coste de API">💎 Caché Gemini ($0 COP)</span>`,
      web_bridge: `<span class="xray-pill pill-gemini-cache" title="Traducción importada vía Puente Web Manual ($0 COP, 0 llamadas API)">🌐 Puente Web ($0 COP)</span>`,
      cache_fallback: `<span class="xray-pill pill-fallback-cache" title="Traducción recuperada de caché local a $0 COP">🛡️ Caché Offline ($0 COP)</span>`,
      api_gemini: `<span class="xray-pill pill-api-live" title="Capítulo traducido en vivo con Gemini API">✨ Gemini API Live</span>`,
      api_fallback: `<span class="xray-pill pill-fallback-cache" title="Capítulo traducido en vivo por lotes con motor gratuito">🛡️ Motor Offline Live</span>`,
      nativo_espanol: `<span class="xray-pill pill-dialogo" title="Texto original en español">📜 Español Nativo</span>`,
    };
    html += badgeOrigen[origen] || "";

    if (diag.parrafos_curados_memoria && diag.parrafos_curados_memoria > 0) {
      html += `<span class="xray-pill pill-healed" title="Párrafos residuales en inglés traducidos quirúrgicamente a $0 COP">🩺 ${diag.parrafos_curados_memoria} Curados ($0)</span>`;
    }

    html += `<span class="xray-pill pill-dialogo" title="Total de líneas de diálogo con em-dash y atribución">💬 ${diag.conteo_dialogos ?? 0} Diálogos</span>`;
    html += `<span class="xray-pill pill-pensamiento" title="Total de monólogos interiores y discurso indirecto libre">💭 ${diag.conteo_pensamientos ?? 0} Pensamientos</span>`;
    html += `<span class="xray-pill pill-fx" title="Efectos visuales de voz, materia y dinámicos aplicados">✨ ${diag.conteo_fx_aplicados ?? 0} FX</span>`;

    const pjs = diag.personajes_en_capitulo || [];
    const tooltipPjs = pjs.length > 0
      ? escapeHtml(pjs.map((p) => `${p.emoji || "👤"} ${p.nombre}`).join(", "))
      : "Ningún personaje identificado con nombre propio";
    html += `<span class="xray-pill pill-personajes" title="${tooltipPjs}">👥 ${pjs.length} Personajes</span>`;

    const props = diag.propuestas_fx_nuevas || [];
    if (props.length > 0) {
      html += `
        <span class="xray-pill pill-proposals" data-action="abrir-propuestas-fx" title="Se detectaron ${props.length} nuevas propuestas de FX emitidas por IA. Clic para abrir Estudio FX.">
          ✨ ${props.length} Propuesta(s) FX (Revisar)
        </span>
      `;
    }

    bar.innerHTML = html;
    bar.querySelector("[data-action='abrir-propuestas-fx']")?.addEventListener("click", () => {
      this.onOpenFxProposals?.();
    });
    bar.style.display = "flex";
  }
}
