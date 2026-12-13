/**
 * Nano Banana Local .webp Illustrations Modal Controller (ES Module, DOM seguro, $0 COP).
 * Gestiona prompts ⟦ILUSTRACION⟧, copia al portapapeles, subida drag-and-drop y recarga HTML sin retraducir.
 */

import { crearNodo, encodePathSegment, limpiarNodo, mostrarToast, parseJsonErrorSeguro } from "../dom_utils.js";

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

    this.modal = document.getElementById("modal-ilustraciones");
    this.chapterTag = document.getElementById("ilus-modal-chapter");
    this.summaryBar = document.getElementById("ilus-summary-bar");
    this.emptyState = document.getElementById("ilus-empty-state");
    this.slotsList = document.getElementById("ilus-slots-list");
    this.badgeCount = document.getElementById("badge-ilustraciones-count");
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

  async _leerJsonSeguro(res, etiqueta) {
    try {
      return await res.json();
    } catch (err) {
      console.error(`Error leyendo JSON (${etiqueta}):`, err);
      return null;
    }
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
      const url = `/api/capitulos/${encodePathSegment(slug)}/ilustraciones/${encodePathSegment(capitulo)}`;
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
      const url = `/api/capitulos/${encodePathSegment(this.currentSlug)}/ilustraciones/${encodePathSegment(this.currentCapitulo)}`;
      const res = await this._fetch(url);
      if (!res.ok) {
        const errData = await this._leerJsonSeguro(res, "GET ilustraciones");
        throw new Error(parseJsonErrorSeguro(errData, "No se pudieron cargar las ilustraciones."));
      }
      const data = await res.json();
      const slots = Array.isArray(data?.slots) ? data.slots : [];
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

  _renderizarSlots(slots) {
    if (this.slotsList) limpiarNodo(this.slotsList);
    const adjuntas = slots.filter((s) => Boolean(s?.existe_webp)).length;
    if (this.summaryBar) {
      this.summaryBar.textContent = slots.length > 0
        ? `${adjuntas} de ${slots.length} ilustración(es) .webp adjunta(s) — listas para lectura offline y PDF.`
        : "Sin marcadores ⟦ILUSTRACION⟧ detectados en este capítulo.";
    }
    if (this.emptyState) {
      this.emptyState.classList.toggle("hidden", slots.length > 0);
    }
    if (!this.slotsList) return;

    slots.forEach((slot) => {
      this.slotsList.appendChild(this._construirTarjetaSlot(slot));
    });
  }

  _construirTarjetaSlot(slot) {
    const existe = Boolean(slot?.existe_webp);
    const tamKb = slot?.tamano_bytes ? `${Math.max(1, Math.round(slot.tamano_bytes / 1024))} KB` : "";
    const statusText = existe ? `✓ .webp adjunta${tamKb ? ` (${tamKb})` : ""}` : "⏳ Pendiente .webp";

    const header = crearNodo("div", { className: "ilus-slot-header" }, [
      crearNodo("span", { className: "visor-pagina-badge", text: slot.id || "ilus" }),
      crearNodo("span", {
        className: `ilus-status-pill ${existe ? "is-attached" : "is-pending"}`,
        text: statusText,
      }),
    ]);

    const descNodes = [
      crearNodo("p", { className: "ilus-scene-text", text: `Escena: ${slot.escena || ""}` }),
    ];
    if (slot.pie) {
      descNodes.push(crearNodo("p", { className: "ilus-caption-text", text: `Pie: ${slot.pie}` }));
    }

    const promptArea = crearNodo("textarea", {
      className: "ilus-prompt-box",
      attrs: { readonly: true, rows: "3", "aria-label": `Prompt Nano Banana para ${slot.id}` },
    });
    promptArea.value = slot.prompt_nano_banana || "";

    const btnCopiar = crearNodo("button", {
      className: "btn btn-secondary btn-sm",
      text: "📋 Copiar Prompt Nano Banana",
      attrs: { type: "button" },
      on: { click: () => this._copiarPrompt(promptArea, slot.prompt_nano_banana || "") },
    });

    const inputId = `ilus-file-${slot.id}`;
    const fileInput = crearNodo("input", {
      className: "ilus-file-input",
      attrs: {
        id: inputId,
        type: "file",
        accept: "image/webp,image/png,image/jpeg,image/gif",
        "aria-label": `Subir imagen para ${slot.id}`,
      },
      on: {
        change: (e) => {
          const archivo = e.target?.files?.[0];
          if (archivo) this._subirImagen(slot.id, archivo);
        },
      },
    });

    const dropzone = crearNodo("label", {
      className: "ilus-dropzone",
      attrs: { for: inputId },
      on: {
        dragover: (e) => { e.preventDefault(); dropzone.classList.add("is-dragover"); },
        dragleave: () => dropzone.classList.remove("is-dragover"),
        drop: (e) => {
          e.preventDefault();
          dropzone.classList.remove("is-dragover");
          const archivo = e.dataTransfer?.files?.[0];
          if (archivo) this._subirImagen(slot.id, archivo);
        },
      },
    }, [
      crearNodo("span", {
        text: existe ? "🖼️ Arrastra otra imagen o haz clic para reemplazar (.webp)" : "🖼️ Arrastra aquí tu imagen de Nano Banana o haz clic (PNG/JPG/WEBP)",
      }),
      fileInput,
    ]);

    const mediaChildren = [];
    if (existe && slot.url_imagen) {
      mediaChildren.push(crearNodo("img", { className: "ilus-thumb", attrs: { src: `${slot.url_imagen}?t=${Date.now()}`, alt: slot.escena || slot.id, loading: "lazy" } }));
    }
    mediaChildren.push(dropzone);

    const actions = [btnCopiar];
    if (existe) {
      actions.push(crearNodo("button", { className: "btn btn-secondary btn-sm", text: "🗑️ Eliminar .webp", attrs: { type: "button" }, on: { click: () => this._eliminarImagen(slot.id) } }));
    }

    return crearNodo("article", { className: "ilus-slot-card", dataset: { slotId: slot.id || "" } }, [
      header,
      ...descNodes,
      promptArea,
      crearNodo("div", { className: "ilus-media-row" }, mediaChildren),
      crearNodo("div", { className: "ilus-actions" }, actions),
    ]);
  }

  async _copiarPrompt(textareaEl, texto) {
    if (!texto.trim()) {
      mostrarToast("No hay prompt para copiar en esta ranura.", "warning");
      return;
    }
    try {
      const clip = this._clipboardImpl || globalThis.navigator?.clipboard;
      if (clip && typeof clip.writeText === "function") {
        await clip.writeText(texto);
      } else {
        textareaEl.focus();
        textareaEl.select();
        const ok = document.execCommand("copy");
        if (!ok) throw new Error("document.execCommand('copy') devolvió false");
      }
      mostrarToast("Prompt Nano Banana copiado al portapapeles.", "success");
    } catch (err) {
      console.error("Error copiando prompt Nano Banana:", err);
      try {
        textareaEl?.focus();
        textareaEl?.select();
      } catch (selErr) {
        console.error("Error seleccionando prompt:", selErr);
      }
      mostrarToast("No se pudo copiar automáticamente; texto seleccionado (Ctrl+C).", "warning");
    }
  }

  async _subirImagen(slotId, file) {
    if (!this.currentSlug || !this.currentCapitulo || !slotId || !file) return;
    const formData = new FormData();
    formData.append("archivo", file);
    if (this.summaryBar) this.summaryBar.textContent = `Optimizando ${slotId} a .webp...`;

    try {
      const url = `/api/capitulos/${encodePathSegment(this.currentSlug)}/ilustraciones/${encodePathSegment(this.currentCapitulo)}/${encodePathSegment(slotId)}`;
      const res = await this._fetch(url, { method: "POST", body: formData });
      if (!res.ok) {
        const errData = await this._leerJsonSeguro(res, "POST ilustraciones");
        throw new Error(parseJsonErrorSeguro(errData, "No se pudo subir la ilustración."));
      }
      await this.cargarSlots();
      mostrarToast(`Ilustración ${slotId}.webp guardada. Actualizando lector ($0 COP)...`, "success");
      await this.onCambioIlustraciones?.();
    } catch (err) {
      console.error("Error subiendo ilustración:", err);
      mostrarToast(err.message || "Error procesando la imagen.", "error");
      await this.cargarSlots();
    }
  }

  async _eliminarImagen(slotId) {
    if (!this.currentSlug || !this.currentCapitulo || !slotId) return;
    try {
      const url = `/api/capitulos/${encodePathSegment(this.currentSlug)}/ilustraciones/${encodePathSegment(this.currentCapitulo)}/${encodePathSegment(slotId)}`;
      const res = await this._fetch(url, { method: "DELETE" });
      if (!res.ok) {
        const errData = await this._leerJsonSeguro(res, "DELETE ilustraciones");
        throw new Error(parseJsonErrorSeguro(errData, "No se pudo eliminar la ilustración."));
      }
      await this.cargarSlots();
      mostrarToast(`Ilustración ${slotId}.webp eliminada. Actualizando lector ($0 COP)...`, "info");
      await this.onCambioIlustraciones?.();
    } catch (err) {
      console.error("Error eliminando ilustración:", err);
      mostrarToast(err.message || "Error eliminando la ilustración.", "error");
    }
  }
}
