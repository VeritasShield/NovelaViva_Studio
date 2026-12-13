/**
 * Real-Time Canonical A4 Page Preview Modal Controller (ES Module, <= 350 LOC).
 * Executes exact same `.nv-hoja-a4` pagination script as PDF & Animated WEBP export.
 */

import { abrirUrlSegura, encodePathSegment, mostrarToast, parseJsonErrorSeguro } from "../dom_utils.js";
import {
  PATRON_SLOT_ID,
  cargarRuntimePaginacionA4,
  guardarEscalaSlotApi,
  inyectarEstilosDocumentoPreview,
  normalizarEscalaPct,
  renderizarBadgesPaginasAnimadas,
  renderizarControlesSlots,
} from "./page_preview_controls.js";

export class PagePreviewModal {
  constructor({ liveReaderCtrl = null, onExportarWebp = null, fetchImpl = null, paginatorLoader = null } = {}) {
    this.liveReaderCtrl = liveReaderCtrl;
    this.onExportarWebp = onExportarWebp;
    this._fetchImpl = fetchImpl;
    this._paginatorLoader = paginatorLoader;
    this._assetsPromise = null;
    this._slug = null;
    this._cap = null;
    this._slots = [];
    this._mapaEscalas = {};
    this._openSeq = 0;
    this._repaginarTimer = null;
    this._patchTimers = new Map();
    this._pendingPatchValues = new Map();
    this._onIframeLoad = null;
    this._exportandoWebp = false;

    this.modal = document.getElementById("modal-preview-paginas");
    this.layout = document.getElementById("preview-paginas-layout");
    this.btnToggleSidebar = document.getElementById("btn-preview-toggle-sidebar");
    this.btnCerrar = document.getElementById("btn-cerrar-preview-paginas");
    this.btnPdf = document.getElementById("btn-preview-exportar-pdf");
    this.btnWebp = document.getElementById("btn-preview-exportar-webp");
    this.titulo = document.getElementById("preview-paginas-titulo");
    this.resumen = document.getElementById("preview-paginas-resumen");
    this.estado = document.getElementById("preview-paginas-estado");
    this.sliderGlobal = document.getElementById("preview-ilus-global-slider");
    this.valGlobal = document.getElementById("preview-ilus-global-val");
    this.btnGlobalReset = document.getElementById("btn-preview-ilus-global-reset");
    this.slotsCont = document.getElementById("preview-slots-container");
    this.fxBadges = document.getElementById("preview-fx-badges");
    this.iframe = document.getElementById("preview-paginas-iframe");

    this.initEventListeners();
  }

  _fetch(url, init) {
    return (this._fetchImpl || globalThis.fetch)(url, init);
  }

  initEventListeners() {
    this.btnCerrar?.addEventListener("click", () => this.cerrar());
    this.btnToggleSidebar?.addEventListener("click", () => this.toggleSidebar());
    this.modal?.addEventListener("click", (e) => { if (e.target === this.modal) this.cerrar(); });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.modal?.classList.contains("active")) this.cerrar();
    });
    this.sliderGlobal?.addEventListener("input", (e) => {
      this.actualizarGlobalEnVivo(normalizarEscalaPct(e.target.value, 80));
    });
    this.btnGlobalReset?.addEventListener("click", () => this.actualizarGlobalEnVivo(80));
    this.btnPdf?.addEventListener("click", async () => {
      if (!this._slug || !this._cap || this._exportandoWebp) return;
      await this.flushPendientesEscalas();
      const url = this.liveReaderCtrl?.construirUrlPdf(this._slug, this._cap)
        || `/api/capitulos/${encodePathSegment(this._slug)}/pdf/${encodePathSegment(this._cap)}`;
      abrirUrlSegura(url);
    });
    this.btnWebp?.addEventListener("click", () => this.exportarWebpDesdePreview());
  }

  toggleSidebar(forzarColapsado = null) {
    if (!this.layout) return false;
    const colapsado = forzarColapsado === null
      ? this.layout.classList.toggle("is-sidebar-collapsed")
      : (this.layout.classList.toggle("is-sidebar-collapsed", Boolean(forzarColapsado)), Boolean(forzarColapsado));
    if (this.btnToggleSidebar) {
      this.btnToggleSidebar.textContent = colapsado ? "⚙️ Mostrar Panel" : "⚙️ Ocultar Panel";
      this.btnToggleSidebar.setAttribute("aria-pressed", String(colapsado));
    }
    return colapsado;
  }

  irAPagina(numPagina) {
    const target = this.iframe?.contentDocument?.querySelector(`section.nv-hoja-a4[data-pagina="${numPagina}"]`);
    target?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }

  async obtenerAssetsYModulos() {
    if (!this._assetsPromise) {
      this._assetsPromise = cargarRuntimePaginacionA4(
        (u, o) => this._fetch(u, o),
        this._paginatorLoader,
      ).catch((err) => {
        this._assetsPromise = null;
        throw err;
      });
    }
    return await this._assetsPromise;
  }

  async abrir({ slug, nombreCap }) {
    if (!this.modal || !slug || !nombreCap) return;
    const seq = ++this._openSeq;
    this._slug = slug;
    this._cap = nombreCap;
    if (this.titulo) this.titulo.textContent = `📑 Vista Previa A4 — ${nombreCap}`;
    if (this.resumen) this.resumen.textContent = "Cargando capítulo y paginación A4...";
    this.setEstado("Preparando hojas A4...");

    const escalaGlobal = normalizarEscalaPct(this.liveReaderCtrl?.ilustracionEscalaPct, 80);
    this.sincronizarBadgeGlobal(escalaGlobal);
    this.modal.classList.remove("hidden");
    this.modal.classList.add("active");

    try {
      const slugEnc = encodePathSegment(slug);
      const capEnc = encodePathSegment(nombreCap);
      const [slotsRes, runtime] = await Promise.all([
        this._fetch(`/api/capitulos/${slugEnc}/ilustraciones/${capEnc}`),
        this.obtenerAssetsYModulos(),
      ]);
      if (seq !== this._openSeq) return;
      if (!slotsRes.ok) throw new Error(await parseJsonErrorSeguro(slotsRes, "Error al leer ilustraciones."));

      const slotsData = await slotsRes.json();
      this._slots = Array.isArray(slotsData.slots) ? slotsData.slots : [];
      this._mapaEscalas = {};
      for (const s of this._slots) {
        if (s && PATRON_SLOT_ID.test(String(s.id || "")) && s.escala_pct !== null && s.escala_pct !== undefined) {
          this._mapaEscalas[s.id] = normalizarEscalaPct(s.escala_pct, escalaGlobal);
        }
      }
      this.liveReaderCtrl?.aplicarEscalasSlots(this._mapaEscalas);
      this.refrescarControlesSlots();

      if (this.iframe) {
        if (this._onIframeLoad) this.iframe.removeEventListener("load", this._onIframeLoad);
        this._onIframeLoad = async () => {
          if (seq !== this._openSeq) return;
          await this.aplicarYPaginarIframe(runtime);
        };
        this.iframe.addEventListener("load", this._onIframeLoad, { once: true });
        this.iframe.src = `/api/capitulos/${slugEnc}/html/${capEnc}?t=${Date.now()}`;
      }
    } catch (err) {
      console.error("Error al abrir vista previa A4:", err);
      this.setEstado(err?.message || "Error al abrir vista previa.");
      mostrarToast(err?.message || "Error al abrir vista previa A4.", "error");
    }
  }

  sincronizarBadgeGlobal(pct) {
    const norm = normalizarEscalaPct(pct, 80);
    if (this.sliderGlobal) this.sliderGlobal.value = String(norm);
    if (this.valGlobal) this.valGlobal.textContent = `${norm}%`;
  }

  setEstado(msg) {
    if (this.estado) this.estado.textContent = msg;
  }

  refrescarControlesSlots() {
    const glob = normalizarEscalaPct(this.liveReaderCtrl?.ilustracionEscalaPct, 80);
    renderizarControlesSlots(this.slotsCont, this._slots, this._mapaEscalas, glob, {
      onSlide: (slotId, pct) => this.actualizarSlotEnVivo(slotId, pct),
      onReset: (slotId) => this.restablecerSlotAGlobal(slotId),
    });
  }

  inyectarEstilosPreview(assets) {
    const opts = this.liveReaderCtrl?.obtenerOpcionesUI() || {};
    const glob = normalizarEscalaPct(this.liveReaderCtrl?.ilustracionEscalaPct, 80);
    return inyectarEstilosDocumentoPreview(this.iframe?.contentDocument, assets, opts, glob, this._mapaEscalas);
  }

  async aplicarYPaginarIframe(runtimePre = null) {
    try {
      const runtime = runtimePre || await this.obtenerAssetsYModulos();
      const doc = this.iframe?.contentDocument;
      const win = this.iframe?.contentWindow;
      if (!doc || !win) return;
      this.inyectarEstilosPreview(runtime.assets);
      const reporte = await runtime.paginarHojasA4(doc, win);
      if (this.resumen) this.resumen.textContent = `${reporte.total_paginas} hojas A4 (${reporte.ancho_px}×${reporte.alto_px} px)`;
      renderizarBadgesPaginasAnimadas(this.fxBadges, reporte.paginas || [], { onSelectPage: (num) => this.irAPagina(num) });
      this.setEstado("Paginación A4 sincronizada.");
    } catch (err) {
      console.error("Error al paginar vista previa A4:", err);
      this.setEstado(err?.message || "No se pudo recalcular la paginación A4.");
      mostrarToast("Error al recalcular las hojas A4.", "error");
    }
  }

  programarRepaginacion(delayMs = 120) {
    if (this._repaginarTimer) clearTimeout(this._repaginarTimer);
    this._repaginarTimer = setTimeout(() => {
      this._repaginarTimer = null;
      this.aplicarYPaginarIframe();
    }, delayMs);
  }

  actualizarGlobalEnVivo(pct) {
    const norm = this.liveReaderCtrl?.setIlustracionEscalaPct(pct) ?? normalizarEscalaPct(pct, 80);
    this.sincronizarBadgeGlobal(norm);
    this.refrescarControlesSlots();
    this.setEstado(`Escala global en ${norm}%. Recalculando hojas...`);
    this.programarRepaginacion(120);
  }

  actualizarSlotEnVivo(slotId, pct) {
    if (!PATRON_SLOT_ID.test(slotId)) return;
    this._mapaEscalas[slotId] = normalizarEscalaPct(pct, 80);
    this.liveReaderCtrl?.aplicarEscalasSlots(this._mapaEscalas);
    this.setEstado(`Ajustando ${slotId} al ${this._mapaEscalas[slotId]}%...`);
    this.programarRepaginacion(120);
    this.programarGuardarSlot(slotId, this._mapaEscalas[slotId]);
  }

  async restablecerSlotAGlobal(slotId) {
    delete this._mapaEscalas[slotId];
    if (this._patchTimers.has(slotId)) {
      clearTimeout(this._patchTimers.get(slotId));
      this._patchTimers.delete(slotId);
    }
    this._pendingPatchValues.delete(slotId);
    this.liveReaderCtrl?.aplicarEscalasSlots(this._mapaEscalas);
    this.refrescarControlesSlots();
    this.setEstado(`${slotId} restablecido a escala global.`);
    this.programarRepaginacion(80);
    await this.persistirEscalaSlot(slotId, null);
  }

  programarGuardarSlot(slotId, pct) {
    if (this._patchTimers.has(slotId)) clearTimeout(this._patchTimers.get(slotId));
    this._pendingPatchValues.set(slotId, pct);
    const tid = setTimeout(() => {
      this._patchTimers.delete(slotId);
      const val = this._pendingPatchValues.get(slotId);
      this._pendingPatchValues.delete(slotId);
      this.persistirEscalaSlot(slotId, val);
    }, 300);
    this._patchTimers.set(slotId, tid);
  }

  async flushPendientesEscalas() {
    for (const tid of this._patchTimers.values()) clearTimeout(tid);
    this._patchTimers.clear();
    const pendientes = Array.from(this._pendingPatchValues.entries());
    this._pendingPatchValues.clear();
    if (pendientes.length > 0) {
      await Promise.all(pendientes.map(([slotId, pct]) => this.persistirEscalaSlot(slotId, pct)));
    }
  }

  async persistirEscalaSlot(slotId, escalaPct) {
    if (!this._slug || !this._cap) return;
    try {
      await guardarEscalaSlotApi((u, o) => this._fetch(u, o), this._slug, this._cap, slotId, escalaPct);
      this.setEstado(escalaPct === null ? `${slotId} guardado como Global.` : `${slotId} guardado al ${escalaPct}%.`);
    } catch (err) {
      console.error("Error persistiendo escala de ilustración:", err);
      const msg = err?.message || "No se pudo guardar la escala de la lámina.";
      this.setEstado(msg);
      mostrarToast(msg, "error");
    }
  }

  async exportarWebpDesdePreview() {
    if (this._exportandoWebp || !this._slug || !this._cap) return null;
    this._exportandoWebp = true;
    const textoOriginal = this.btnWebp?.textContent || "🖼️ Generar WEBP";
    if (this.btnWebp) {
      this.btnWebp.disabled = true;
      this.btnWebp.textContent = "⏳ Generando WEBP...";
    }
    if (this.btnPdf) this.btnPdf.disabled = true;
    this.setEstado("Guardando escalas y exportando páginas WEBP...");
    mostrarToast("Generando páginas WEBP animadas...", "info");

    try {
      await this.flushPendientesEscalas();
      const res = await this.onExportarWebp?.({ slug: this._slug, nombreCap: this._cap });
      mostrarToast("¡Páginas e imágenes WEBP generadas con éxito!", "success");
      this.cerrar();
      return res;
    } catch (err) {
      console.error("Error exportando WEBP desde vista previa:", err);
      const msg = err?.message || "No se pudieron exportar las imágenes WEBP.";
      this.setEstado(msg);
      mostrarToast(msg, "error");
      return null;
    } finally {
      this._exportandoWebp = false;
      if (this.btnWebp) {
        this.btnWebp.disabled = false;
        this.btnWebp.textContent = textoOriginal;
      }
      if (this.btnPdf) this.btnPdf.disabled = false;
    }
  }

  cerrar() {
    this._openSeq += 1;
    if (this._repaginarTimer) {
      clearTimeout(this._repaginarTimer);
      this._repaginarTimer = null;
    }
    for (const tid of this._patchTimers.values()) clearTimeout(tid);
    this._patchTimers.clear();
    this._pendingPatchValues.clear();
    if (this._onIframeLoad && this.iframe) {
      this.iframe.removeEventListener("load", this._onIframeLoad);
      this._onIframeLoad = null;
    }
    if (this.iframe) this.iframe.src = "about:blank";
    if (this.modal) {
      this.modal.classList.remove("active");
      this.modal.classList.add("hidden");
    }
  }
}
