/**
 * Nano Banana Local .webp Illustrations Modal Controller (ES Module, DOM seguro, $0 COP).
 * Gestiona prompts ⟦ILUSTRACION⟧, copia al portapapeles, subida drag-and-drop y recarga HTML sin retraducir.
 */

import { limpiarNodo, mostrarToast } from "../dom_utils.js";
import { construirTarjetaSlotIlustracion } from "./illustrations_card.js";
import {
  construirUrlIlustraciones,
  copiarTextoPortapapelesSeguro,
  ejecutarPeticionJsonSegura,
} from "./illustrations_api.js";

export class IllustrationsModal {
  constructor({ getContextoActivo = null, onCambioIlustraciones = null, fetchImpl = null, clipboardImpl = null } = {}) {
    this.getContextoActivo = getContextoActivo;
    this.onCambioIlustraciones = onCambioIlustraciones;
    this._fetchImpl = fetchImpl;
    this._clipboardImpl = clipboardImpl;
    this.currentSlug = null;
    this.currentCapitulo = null;
    this._openerEl = null;
    this._bound = false;
    this._slotsGenerando = new Set();
    this._loteEnProgreso = false;
    this._ultimosSlots = [];

    this.modal = document.getElementById("modal-ilustraciones");
    this.chapterTag = document.getElementById("ilus-modal-chapter");
    this.summaryBar = document.getElementById("ilus-summary-bar");
    this.errorBanner = document.getElementById("ilus-error-banner");
    this.emptyState = document.getElementById("ilus-empty-state");
    this.slotsList = document.getElementById("ilus-slots-list");
    this.badgeCount = document.getElementById("badge-ilustraciones-count");
    this.btnGenerarFaltantes = document.getElementById("btn-ilus-generar-faltantes");
    this.btnCerrar = document.getElementById("btn-cerrar-modal-ilustraciones");
    this.btnCerrarFooter = document.getElementById("btn-ilus-cerrar");
    this.btnRefrescar = document.getElementById("btn-ilus-refrescar");

    this._bindEvents();
  }

  _bindEvents() {
    if (this._bound || !this.modal) return;
    this._bound = true;

    this.btnCerrar?.addEventListener("click", () => this.cerrar());
    this.btnCerrarFooter?.addEventListener("click", () => this.cerrar());
    this.btnRefrescar?.addEventListener("click", () => this.cargarSlots());
    this.btnGenerarFaltantes?.addEventListener("click", () => this._generarFaltantesApi());
    this.modal.addEventListener("click", (e) => {
      if (e.target === this.modal) this.cerrar();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.modal?.classList.contains("active")) {
        this.cerrar();
      }
    });
  }

  _fetch(url, init) {
    const fn = this._fetchImpl || globalThis.fetch;
    return fn(url, init);
  }

  _ejecutarApi(url, init, etiqueta, errFallback) {
    return ejecutarPeticionJsonSegura((u, o) => this._fetch(u, o), url, init, etiqueta, errFallback);
  }

  resetearBadge() {
    if (!this.badgeCount) return;
    this.badgeCount.textContent = "0";
    this.badgeCount.classList.add("hidden");
    this.badgeCount.removeAttribute("title");
  }

  actualizarBadge(slots) {
    if (!this.badgeCount) return;
    const lista = Array.isArray(slots) ? slots : [];
    if (lista.length === 0) {
      this.resetearBadge();
      return;
    }
    const adjuntas = lista.filter((s) => Boolean(s?.existe_webp)).length;
    this.badgeCount.textContent = `${adjuntas}/${lista.length}`;
    this.badgeCount.title = `${adjuntas} de ${lista.length} ilustraciones .webp adjuntas`;
    this.badgeCount.classList.remove("hidden");
  }

  async refrescarBadge(slug, capitulo) {
    if (!slug || !capitulo) {
      this.resetearBadge();
      return [];
    }
    try {
      const url = construirUrlIlustraciones(slug, capitulo);
      const res = await this._fetch(url);
      if (!res.ok) {
        this.resetearBadge();
        return [];
      }
      const data = await res.json();
      const slots = Array.isArray(data?.slots) ? data.slots : [];
      this.actualizarBadge(slots);
      return slots;
    } catch (err) {
      console.warn("No se pudo actualizar el contador de ilustraciones:", err);
      this.resetearBadge();
      return [];
    }
  }

  async abrir() {
    if (!this.modal) {
      mostrarToast("Modal de ilustraciones no disponible en la interfaz.", "error");
      return;
    }
    const ctx = this.getContextoActivo?.() || {};
    if (!ctx.slug || !ctx.capitulo) {
      mostrarToast("Selecciona o nombra un capítulo antes de abrir Ilustraciones.", "warning");
      return;
    }
    this.currentSlug = ctx.slug;
    this.currentCapitulo = ctx.capitulo;
    this._openerEl = document.activeElement || null;

    if (this.chapterTag) {
      this.chapterTag.textContent = `${ctx.slug} / ${ctx.capitulo}`;
    }
    this.modal.classList.remove("hidden");
    this.modal.classList.add("active");
    this.modal.setAttribute("aria-hidden", "false");
    await this.cargarSlots();
  }

  cerrar() {
    if (!this.modal) return;
    this.modal.classList.remove("active");
    this.modal.classList.add("hidden");
    this.modal.setAttribute("aria-hidden", "true");
    if (this._openerEl?.isConnected && typeof this._openerEl.focus === "function") {
      this._openerEl.focus();
    }
    this._openerEl = null;
  }

  async cargarSlots() {
    if (!this.currentSlug || !this.currentCapitulo) return [];
    if (this.summaryBar) this.summaryBar.textContent = "Cargando ranuras de ilustración...";
    if (this.btnRefrescar) this.btnRefrescar.disabled = true;

    try {
      const url = construirUrlIlustraciones(this.currentSlug, this.currentCapitulo);
      const data = await this._ejecutarApi(url, undefined, "GET ilustraciones", "No se pudieron cargar las ilustraciones.");
      const slots = Array.isArray(data?.slots) ? data.slots : [];
      this._ultimosSlots = slots;
      this.actualizarBadge(slots);
      this._renderizarSlots(slots);
      return slots;
    } catch (err) {
      console.error("Error cargando ilustraciones del capítulo:", err);
      if (this.summaryBar) this.summaryBar.textContent = `Error: ${err.message}`;
      mostrarToast(err.message || "Error consultando ilustraciones.", "error");
      return [];
    } finally {
      if (this.btnRefrescar) this.btnRefrescar.disabled = false;
    }
  }

  _mostrarError(mensaje) {
    if (!this.errorBanner) return;
    this.errorBanner.textContent = mensaje || "";
    this.errorBanner.classList.toggle("hidden", !mensaje);
  }

  _actualizarBotonFaltantes(slots) {
    if (!this.btnGenerarFaltantes) return;
    const pendientes = (Array.isArray(slots) ? slots : []).filter((s) => !s?.existe_webp).length;
    this.btnGenerarFaltantes.classList.toggle("hidden", pendientes === 0);
    this.btnGenerarFaltantes.disabled = this._loteEnProgreso || this._slotsGenerando.size > 0 || pendientes === 0;
    this.btnGenerarFaltantes.textContent = this._loteEnProgreso
      ? "⏳ Generando faltantes..."
      : `✨ Generar faltantes (${pendientes})`;
  }

  _renderizarSlots(slots) {
    if (this.slotsList) limpiarNodo(this.slotsList);
    this._ultimosSlots = Array.isArray(slots) ? slots : [];
    const adjuntas = this._ultimosSlots.filter((s) => Boolean(s?.existe_webp)).length;
    if (this.summaryBar) {
      this.summaryBar.textContent = this._ultimosSlots.length > 0
        ? `${adjuntas} de ${this._ultimosSlots.length} ilustración(es) .webp adjunta(s) — listas para lectura offline y PDF.`
        : "Sin marcadores ⟦ILUSTRACION⟧ detectados en este capítulo.";
    }
    this._actualizarBotonFaltantes(this._ultimosSlots);
    if (this.emptyState) {
      this.emptyState.classList.toggle("hidden", this._ultimosSlots.length > 0);
    }
    if (!this.slotsList) return;

    this._ultimosSlots.forEach((slot) => {
      this.slotsList.appendChild(this._construirTarjetaSlot(slot));
    });
  }

  _construirTarjetaSlot(slot) {
    const enProgreso = this._loteEnProgreso || this._slotsGenerando.has(slot.id);
    return construirTarjetaSlotIlustracion(slot, {
      onCopiarPrompt: (area, texto) => this._copiarPrompt(area, texto),
      onSubirImagen: (slotId, archivo) => this._subirImagen(slotId, archivo),
      onEliminarImagen: (slotId) => this._eliminarImagen(slotId),
      onGenerarApi: (slotId) => this._generarSlotApi(slotId),
      enProgreso,
    });
  }

  async _copiarPrompt(textareaEl, texto) {
    if (!texto.trim()) {
      mostrarToast("No hay prompt para copiar en esta ranura.", "warning");
      return;
    }
    try {
      await copiarTextoPortapapelesSeguro(textareaEl, texto, this._clipboardImpl);
      mostrarToast("Prompt Nano Banana copiado al portapapeles.", "success");
    } catch (err) {
      console.error("Error copiando prompt Nano Banana:", err);
      textareaEl?.focus();
      textareaEl?.select();
      mostrarToast("No se pudo copiar automáticamente; texto seleccionado (Ctrl+C).", "warning");
    }
  }

  _urlCapitulo(slotId = null, accion = null) {
    return construirUrlIlustraciones(this.currentSlug, this.currentCapitulo, slotId, accion);
  }

  async _generarSlotApi(slotId) {
    if (!this.currentSlug || !this.currentCapitulo || !slotId) return;
    if (this._loteEnProgreso || this._slotsGenerando.has(slotId)) return;

    this._mostrarError("");
    this._slotsGenerando.add(slotId);
    if (this.summaryBar) this.summaryBar.textContent = `Generando ilustración ${slotId} vía API bajo demanda...`;
    this._renderizarSlots(this._ultimosSlots);

    try {
      const data = await this._ejecutarApi(
        this._urlCapitulo(slotId, "generar"),
        { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) },
        "POST generar ilustracion",
        "No se pudo generar la ilustración con API.",
      );
      mostrarToast(`Ilustración ${slotId}.webp generada (${data?.modelo_usado || "API"}). Actualizando lector ($0 COP)...`, "success");
      await this.cargarSlots();
      await this.onCambioIlustraciones?.();
    } catch (err) {
      const msg = err.message || "Error generando ilustración vía API.";
      this._mostrarError(msg);
      mostrarToast(msg, "error");
    } finally {
      this._slotsGenerando.delete(slotId);
      this._renderizarSlots(this._ultimosSlots);
    }
  }

  async _generarFaltantesApi() {
    if (!this.currentSlug || !this.currentCapitulo) return;
    if (this._loteEnProgreso || this._slotsGenerando.size > 0) return;

    this._mostrarError("");
    this._loteEnProgreso = true;
    if (this.summaryBar) this.summaryBar.textContent = "Generando ilustraciones pendientes vía API bajo demanda...";
    this._renderizarSlots(this._ultimosSlots);

    try {
      const data = await this._ejecutarApi(
        this._urlCapitulo(null, "generar-faltantes"),
        { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) },
        "POST generar faltantes",
        "No se pudieron generar las ilustraciones faltantes.",
      );
      const generadas = Array.isArray(data?.generadas) ? data.generadas : [];
      await this.cargarSlots();
      if (generadas.length > 0) {
        mostrarToast(`${generadas.length} ilustración(es) generada(s). Actualizando lector ($0 COP)...`, "success");
        await this.onCambioIlustraciones?.();
      }
      if (data?.error) {
        this._mostrarError(data.error);
        mostrarToast(data.error, "warning");
      }
    } catch (err) {
      const msg = err.message || "Error generando ilustraciones faltantes.";
      this._mostrarError(msg);
      mostrarToast(msg, "error");
    } finally {
      this._loteEnProgreso = false;
      this._renderizarSlots(this._ultimosSlots);
    }
  }

  async _subirImagen(slotId, file) {
    if (!this.currentSlug || !this.currentCapitulo || !slotId || !file) return;
    this._mostrarError("");
    const formData = new FormData();
    formData.append("archivo", file);
    if (this.summaryBar) this.summaryBar.textContent = `Optimizando ${slotId} a .webp...`;

    try {
      await this._ejecutarApi(
        this._urlCapitulo(slotId),
        { method: "POST", body: formData },
        "POST ilustraciones",
        "No se pudo subir la ilustración.",
      );
      await this.cargarSlots();
      mostrarToast(`Ilustración ${slotId}.webp guardada. Actualizando lector ($0 COP)...`, "success");
      await this.onCambioIlustraciones?.();
    } catch (err) {
      mostrarToast(err.message || "Error procesando la imagen.", "error");
      await this.cargarSlots();
    }
  }

  async _eliminarImagen(slotId) {
    if (!this.currentSlug || !this.currentCapitulo || !slotId) return;
    try {
      await this._ejecutarApi(
        this._urlCapitulo(slotId),
        { method: "DELETE" },
        "DELETE ilustraciones",
        "No se pudo eliminar la ilustración.",
      );
      await this.cargarSlots();
      mostrarToast(`Ilustración ${slotId}.webp eliminada. Actualizando lector ($0 COP)...`, "info");
      await this.onCambioIlustraciones?.();
    } catch (err) {
      mostrarToast(err.message || "Error eliminando la ilustración.", "error");
    }
  }
}
