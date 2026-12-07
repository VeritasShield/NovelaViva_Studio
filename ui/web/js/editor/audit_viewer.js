/**
 * Offline Web Studio Audit Trace Viewer Modal Controller (ES Module, Pure DOM API).
 */

import { crearNodo, encodePathSegment, limpiarNodo, parseJsonErrorSeguro } from "../dom_utils.js";
import { renderElementsTab } from "./audit_viewer_elements.js";
import {
  detectarCacheStale,
  renderAuditBanner,
  renderEmptyState,
  renderErrorState,
  renderLoadingState,
  renderPipelineTab,
  renderRawTab,
  renderSummaryTab,
  renderValidatorTab,
} from "./audit_viewer_renderers.js";

const TAB_IDS = ["summary", "pipeline", "validator", "elements", "raw"];

export class AuditViewerModal {
  constructor({ fetchImpl = null, clipboardImpl = null } = {}) {
    this._fetchImpl = fetchImpl;
    this._clipboardImpl = clipboardImpl;
    this.modal = document.getElementById("modal-auditoria");
    this.chapterTag = document.getElementById("audit-modal-chapter");
    this.runSelect = document.getElementById("audit-run-select");
    this.btnRefresh = document.getElementById("btn-audit-refresh");
    this.btnCerrar = document.getElementById("btn-cerrar-modal-auditoria");
    this.btnCerrarFooter = document.getElementById("btn-audit-footer-close");
    this.bannerSlot = document.getElementById("audit-banner-slot");
    this.tabsBar = document.getElementById("audit-tabs");
    this.bodyEl = document.getElementById("audit-body");
    this.footerMeta = document.getElementById("audit-footer-meta");

    this.slug = null;
    this.capitulo = null;
    this.trazas = [];
    this.selectedTraceId = null;
    this.traceDetail = null;
    this.activeTab = "summary";
    this.rawMode = "md";
    this.mdCache = new Map();
    this._mdLoading = false;
    this._mdError = null;
    this._requestSeq = 0;
    this._abortList = null;
    this._abortDetail = null;
    this._abortMd = null;
    this._openerEl = null;
    this.initEventListeners();
  }

  _fetch(url, init) {
    const fn = this._fetchImpl || globalThis.fetch;
    return fn(url, init);
  }

  async _fetchJsonConError(url, contexto, signal) {
    const res = await this._fetch(url, { signal });
    if (!res.ok) {
      let errData = {};
      try { errData = await res.json(); } catch (e) { console.error(`[AuditViewer] JSON error (${contexto}):`, e); }
      const detail = res.status === 503 ? "Auditoría ocupada por otro proceso (503). Reintenta." : parseJsonErrorSeguro(errData, `HTTP ${res.status}`);
      return { ok: false, status: res.status, detail };
    }
    return { ok: true, status: res.status, data: await res.json() };
  }

  initEventListeners() {
    this.btnCerrar?.addEventListener("click", () => this.cerrar());
    this.btnCerrarFooter?.addEventListener("click", () => this.cerrar());
    this.btnRefresh?.addEventListener("click", () => {
      if (this.slug && this.capitulo) { this.mdCache.clear(); this.cargarListaTrazas(this.selectedTraceId); }
    });
    this.runSelect?.addEventListener("change", (e) => { if (e.target.value) this.cargarDetalleTraza(e.target.value); });
    this.tabsBar?.addEventListener("click", (e) => {
      const btn = e.target.closest?.("[data-audit-tab]");
      if (btn?.dataset?.auditTab) this.seleccionarTab(btn.dataset.auditTab);
    });
    this.tabsBar?.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      const idx = TAB_IDS.indexOf(this.activeTab);
      if (idx === -1) return;
      const nextId = TAB_IDS[(idx + (e.key === "ArrowRight" ? 1 : -1) + TAB_IDS.length) % TAB_IDS.length];
      e.preventDefault();
      this.seleccionarTab(nextId);
      this.tabsBar.querySelector?.(`[data-audit-tab="${nextId}"]`)?.focus?.();
    });
    this.modal?.addEventListener("click", (e) => { if (e.target === this.modal) this.cerrar(); });
    globalThis.window?.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.modal?.classList.contains("active")) this.cerrar();
    });
  }

  _abortarEnVuelo() {
    for (const key of ["_abortList", "_abortDetail", "_abortMd"]) {
      this[key]?.abort?.();
      this[key] = null;
    }
  }

  async abrir({ slug, capitulo, preferredTraceId = null } = {}) {
    if (!this.modal || !slug || !capitulo) return;
    if (this.slug !== slug || this.capitulo !== capitulo) {
      this.mdCache.clear();
      this.traceDetail = null;
      this.trazas = [];
      this.selectedTraceId = null;
    }
    this.slug = slug;
    this.capitulo = capitulo;
    this.activeTab = "summary";
    this._sincronizarTabUI();
    this._openerEl = document.activeElement || null;
    if (this.chapterTag) this.chapterTag.textContent = `${slug} / ${capitulo}`;
    if (this.footerMeta) this.footerMeta.textContent = "";
    this.modal.classList.remove("hidden");
    this.modal.classList.add("active");
    await this.cargarListaTrazas(preferredTraceId);
  }

  cerrar() {
    this._requestSeq += 1;
    this._abortarEnVuelo();
    if (this.modal) {
      this.modal.classList.remove("active");
      this.modal.classList.add("hidden");
    }
    if (this._openerEl?.isConnected && typeof this._openerEl.focus === "function") this._openerEl.focus();
    this._openerEl = null;
  }

  _sincronizarTabUI() {
    this.tabsBar?.querySelectorAll?.("[data-audit-tab]")?.forEach((btn) => {
      const activo = btn.dataset.auditTab === this.activeTab;
      btn.classList.toggle("active", activo);
      btn.setAttribute("aria-selected", activo ? "true" : "false");
    });
  }

  seleccionarTab(tabId) {
    if (!TAB_IDS.includes(tabId)) return;
    this.activeTab = tabId;
    this._sincronizarTabUI();
    this.renderTabActual();
    if (tabId === "raw" && this.rawMode === "md" && this.selectedTraceId) this.asegurarMarkdownCargado(this.selectedTraceId);
  }

  async cargarListaTrazas(preferredTraceId = null) {
    const seq = ++this._requestSeq;
    this._abortarEnVuelo();
    this._abortList = new AbortController();
    renderAuditBanner(this.bannerSlot, null);
    renderLoadingState(this.bodyEl, "Cargando ejecuciones de auditoría...");

    const url = `/api/auditoria/${encodePathSegment(this.slug)}/${encodePathSegment(this.capitulo)}`;
    try {
      const out = await this._fetchJsonConError(url, "lista", this._abortList.signal);
      if (seq !== this._requestSeq) return;
      if (!out.ok) {
        renderErrorState(this.bodyEl, { titulo: "No se pudieron cargar las trazas", detalle: out.detail, onRetry: () => this.cargarListaTrazas(preferredTraceId) });
        return;
      }
      this.trazas = Array.isArray(out.data.trazas) ? out.data.trazas : [];
      this._poblarSelectorTrazas(preferredTraceId);
      if (this.trazas.length === 0) {
        this.traceDetail = null;
        this.selectedTraceId = null;
        renderEmptyState(this.bodyEl, { titulo: "Sin trazas de auditoría para este capítulo", detalle: "Compila el capítulo para generar un registro de auditoría completo." });
        return;
      }
      await this.cargarDetalleTraza(this.selectedTraceId, seq);
    } catch (err) {
      if (err?.name === "AbortError" || seq !== this._requestSeq) return;
      console.error("[AuditViewer] Error listando trazas:", err);
      renderErrorState(this.bodyEl, { titulo: "Error de red al listar trazas", detalle: err.message || "Error inesperado", onRetry: () => this.cargarListaTrazas(preferredTraceId) });
    }
  }

  _poblarSelectorTrazas(preferredTraceId) {
    if (!this.runSelect) return;
    limpiarNodo(this.runSelect);
    if (this.trazas.length === 0) {
      this.runSelect.appendChild(crearNodo("option", { text: "Sin trazas disponibles", attrs: { value: "", disabled: true } }));
      this.runSelect.disabled = true;
      return;
    }
    this.runSelect.disabled = false;
    const match = preferredTraceId && this.trazas.some((t) => t.trace_id === preferredTraceId);
    this.selectedTraceId = match ? preferredTraceId : this.trazas[0].trace_id;
    for (const item of this.trazas) {
      const label = `${item.timestamp_utc || ""} • ${item.trace_id} (${item.duracion_total_ms ?? 0} ms)`;
      this.runSelect.appendChild(crearNodo("option", { text: label, attrs: { value: item.trace_id } }));
    }
    this.runSelect.value = this.selectedTraceId;
  }

  async cargarDetalleTraza(traceId, parentSeq = null) {
    const seq = parentSeq ?? ++this._requestSeq;
    this._abortDetail?.abort?.();
    this._abortMd?.abort?.();
    this._abortDetail = new AbortController();
    this.selectedTraceId = traceId;
    renderLoadingState(this.bodyEl, "Cargando detalle de auditoría...");

    const url = `/api/auditoria/${encodePathSegment(this.slug)}/${encodePathSegment(this.capitulo)}/${encodePathSegment(traceId)}?formato=json`;
    try {
      const out = await this._fetchJsonConError(url, "detalle", this._abortDetail.signal);
      if (seq !== this._requestSeq) return;
      if (!out.ok) {
        renderErrorState(this.bodyEl, { titulo: `No se pudo abrir la traza (${out.status})`, detalle: out.detail, onRetry: () => this.cargarDetalleTraza(traceId) });
        return;
      }
      const data = out.data;
      this.traceDetail = data;
      renderAuditBanner(this.bannerSlot, detectarCacheStale(data) ? {
        tipo: "warn",
        titulo: "Caché de esquema legado detectada: ",
        detalle: "Recompila con 'Forzar Re-Trad.' activado para aprovechar systemInstruction v2 y micro-glosario.",
      } : null);
      if (this.footerMeta) this.footerMeta.textContent = `trace_id=${data.trace_id} | schema=v${data.schema_version || "1.0"} | ${(data.traza_elementos || []).length} elementos`;
      this.renderTabActual();
      if (this.activeTab === "raw" && this.rawMode === "md") await this.asegurarMarkdownCargado(traceId, seq);
    } catch (err) {
      if (err?.name === "AbortError" || seq !== this._requestSeq) return;
      console.error("[AuditViewer] Error cargando detalle:", err);
      renderErrorState(this.bodyEl, { titulo: "Error cargando detalle de traza", detalle: err.message || "Error inesperado", onRetry: () => this.cargarDetalleTraza(traceId) });
    }
  }

  async asegurarMarkdownCargado(traceId, parentSeq = null) {
    if (!traceId || this.mdCache.has(traceId)) {
      this._mdLoading = false;
      this._mdError = null;
      if (this.activeTab === "raw") this.renderTabActual();
      return;
    }
    const seq = parentSeq ?? ++this._requestSeq;
    this._abortMd?.abort?.();
    this._abortMd = new AbortController();
    this._mdLoading = true;
    this._mdError = null;
    if (this.activeTab === "raw") this.renderTabActual();

    const url = `/api/auditoria/${encodePathSegment(this.slug)}/${encodePathSegment(this.capitulo)}/${encodePathSegment(traceId)}?formato=md`;
    try {
      const res = await this._fetch(url, { signal: this._abortMd.signal });
      if (seq !== this._requestSeq) return;
      if (!res.ok) throw new Error(`HTTP ${res.status} al cargar Markdown`);
      this.mdCache.set(traceId, await res.text());
      this._mdLoading = false;
    } catch (err) {
      if (err?.name === "AbortError" || seq !== this._requestSeq) return;
      console.error("[AuditViewer] Error cargando Markdown:", err);
      this._mdLoading = false;
      this._mdError = err.message || "Error cargando Markdown";
    }
    if (seq === this._requestSeq && this.activeTab === "raw") this.renderTabActual();
  }

  async _copiarTexto(texto, statusEl) {
    const clip = this._clipboardImpl || globalThis.navigator?.clipboard;
    if (!clip || typeof clip.writeText !== "function") {
      console.error("[AuditViewer] Error al copiar:", new Error("clipboard.writeText no disponible"));
      if (statusEl) {
        statusEl.className = "audit-copy-status err";
        statusEl.textContent = "Error al copiar: API de portapapeles no disponible.";
      }
      return false;
    }
    try {
      await clip.writeText(texto);
      if (statusEl) {
        statusEl.className = "audit-copy-status ok";
        statusEl.textContent = "Copiado al portapapeles.";
      }
      return true;
    } catch (err) {
      console.error("[AuditViewer] Error al copiar al portapapeles:", err);
      if (statusEl) {
        statusEl.className = "audit-copy-status err";
        statusEl.textContent = "No se pudo copiar al portapapeles (permiso denegado).";
      }
      return false;
    }
  }

  _descargarContenido(mode, texto) {
    const mime = mode === "json" ? "application/json;charset=utf-8" : "text/markdown;charset=utf-8";
    const file = `${this.slug}_${this.capitulo}_${this.selectedTraceId || "auditoria"}.${mode}`;
    const url = URL.createObjectURL(new Blob([texto], { type: mime }));
    try {
      const anchor = crearNodo("a", { attrs: { href: url, download: file } });
      document.body?.appendChild?.(anchor);
      anchor.click?.();
      anchor.remove?.();
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  renderTabActual() {
    if (!this.bodyEl || !this.traceDetail) return;
    if (this.activeTab === "summary") renderSummaryTab(this.bodyEl, this.traceDetail);
    else if (this.activeTab === "pipeline") renderPipelineTab(this.bodyEl, this.traceDetail);
    else if (this.activeTab === "validator") renderValidatorTab(this.bodyEl, this.traceDetail);
    else if (this.activeTab === "elements") renderElementsTab(this.bodyEl, this.traceDetail.traza_elementos || []);
    else if (this.activeTab === "raw") {
      renderRawTab(this.bodyEl, {
        trace: this.traceDetail,
        markdownText: this.mdCache.get(this.selectedTraceId) || "",
        markdownLoading: this._mdLoading,
        markdownError: this._mdError,
        mode: this.rawMode,
        onSwitchMode: (m) => {
          this.rawMode = m;
          this.renderTabActual();
          if (m === "md" && this.selectedTraceId) this.asegurarMarkdownCargado(this.selectedTraceId);
        },
        onCopyText: (txt, statusEl) => this._copiarTexto(txt, statusEl),
        onDownload: (m, txt) => this._descargarContenido(m, txt),
      });
    }
  }
}
