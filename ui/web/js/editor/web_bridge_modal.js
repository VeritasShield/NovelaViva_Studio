/**
 * Manual Web Bridge Modal Controller (ES Module, DOM seguro crearNodo/limpiarNodo, $0 COP).
 * Step 1: Export Schema v2.4 prompt package -> Step 2: Paste & compile with HTTP 422 completeness guard.
 */

import { crearNodo, limpiarNodo, mostrarToast, parseJsonErrorSeguro } from "../dom_utils.js";

export class WebBridgeModal {
  constructor({ onCompiledResult = null, fetchImpl = null, clipboardImpl = null } = {}) {
    this.onCompiledResult = onCompiledResult;
    this._fetchImpl = fetchImpl;
    this._clipboardImpl = clipboardImpl;
    this.currentSlug = null;
    this.currentNombre = null;
    this.currentTexto = "";
    this.currentOpcionesUI = {};
    this._openerEl = null;
    this._bound = false;

    this.modal = document.getElementById("modal-web-bridge");
    this.chapterTag = document.getElementById("wb-modal-chapter");
    this.selectVinetas = document.getElementById("wb-select-vinetas");
    this.selectIlustraciones = document.getElementById("wb-select-ilustraciones");
    this._ilustracionesOverride = null;
    this.btnRegenerar = document.getElementById("btn-wb-regenerar-prompt");
    this.btnCopiar = document.getElementById("btn-wb-copiar-prompt");
    this.statsBox = document.getElementById("wb-prompt-stats");
    this.lengthWarning = document.getElementById("wb-length-warning");
    this.copyStatus = document.getElementById("wb-copy-status");
    this.promptOutput = document.getElementById("wb-prompt-output");
    this.responseInput = document.getElementById("wb-response-input");
    this.responseChars = document.getElementById("wb-response-chars");
    this.incompleteAlert = document.getElementById("wb-incomplete-alert");
    this.forceRow = document.getElementById("wb-force-row");
    this.chkForzar = document.getElementById("wb-chk-forzar-incompleto");
    this.btnCompilar = document.getElementById("btn-wb-compilar");
    this.btnCerrar = document.getElementById("btn-cerrar-modal-web-bridge");
    this.btnCancelar = document.getElementById("btn-wb-cancelar");

    this._bindEvents();
  }

  _bindEvents() {
    if (this._bound || !this.modal) return;
    this._bound = true;

    this.btnCerrar?.addEventListener("click", () => this.cerrar());
    this.btnCancelar?.addEventListener("click", () => this.cerrar());
    this.modal.addEventListener("click", (e) => {
      if (e.target === this.modal) this.cerrar();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.modal?.classList.contains("active")) {
        this.cerrar();
      }
    });

    this.selectVinetas?.addEventListener("change", () => this.cargarPrompt());
    this.selectIlustraciones?.addEventListener("change", () => {
      this._ilustracionesOverride = Number(this.selectIlustraciones.value);
      this.cargarPrompt();
    });
    this.btnRegenerar?.addEventListener("click", () => this.cargarPrompt());
    this.btnCopiar?.addEventListener("click", () => this.copiarPrompt());
    this.responseInput?.addEventListener("input", () => {
      this._actualizarContadorPegado();
      this._ocultarAlertaIncompleta();
    });
    this.btnCompilar?.addEventListener("click", () => this.compilarRespuesta());
  }

  _fetch(url, init) {
    const fn = this._fetchImpl || globalThis.fetch;
    return fn(url, init);
  }

  async abrir({ slug, nombre, texto = "", opcionesUI = {} } = {}) {
    if (!this.modal) {
      console.error("Modal #modal-web-bridge no encontrado en el DOM.");
      mostrarToast("No se encontró el modal del Puente Web en la interfaz.", "error");
      return;
    }
    if (!slug || !nombre) {
      mostrarToast("Selecciona o nombra un capítulo antes de abrir el Puente Web.", "warning");
      return;
    }
    this.currentSlug = slug;
    this.currentNombre = nombre;
    this.currentTexto = texto || "";
    this.currentOpcionesUI = opcionesUI || {};
    this._ilustracionesOverride = null;
    this._openerEl = document.activeElement || null;

    if (this.chapterTag) {
      this.chapterTag.textContent = `${slug} / ${nombre}`;
    }
    if (this.responseInput) this.responseInput.value = "";
    this._actualizarContadorPegado();
    this._ocultarAlertaIncompleta();
    this._mostrarEstadoCopia("", false);
    this.modal.classList.remove("hidden");
    this.modal.classList.add("active");
    this.modal.setAttribute("aria-hidden", "false");
    await this.cargarPrompt();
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

  _actualizarContadorPegado() {
    if (!this.responseChars) return;
    const n = (this.responseInput?.value || "").length;
    this.responseChars.textContent = `${n.toLocaleString()} caracteres pegados`;
  }

  _ocultarAlertaIncompleta() {
    if (this.incompleteAlert) {
      limpiarNodo(this.incompleteAlert);
      this.incompleteAlert.classList.add("hidden");
    }
    if (this.forceRow) this.forceRow.classList.add("hidden");
    if (this.chkForzar) this.chkForzar.checked = false;
  }

  _mostrarAlertaIncompleta(mensaje) {
    if (!this.incompleteAlert) return;
    limpiarNodo(this.incompleteAlert);
    this.incompleteAlert.appendChild(crearNodo("strong", { text: "⚠️ Validación de completitud: " }));
    this.incompleteAlert.appendChild(document.createTextNode(mensaje));
    this.incompleteAlert.classList.remove("hidden");
    if (this.forceRow) this.forceRow.classList.remove("hidden");
  }

  _mostrarEstadoCopia(mensaje, esError = false) {
    if (!this.copyStatus) return;
    limpiarNodo(this.copyStatus);
    if (!mensaje) {
      this.copyStatus.classList.add("hidden");
      return;
    }
    this.copyStatus.className = `wb-copy-status ${esError ? "is-error" : "is-success"}`;
    this.copyStatus.appendChild(document.createTextNode(mensaje));
    this.copyStatus.classList.remove("hidden");
  }

  _renderizarEstadisticasPrompt(data) {
    if (this.statsBox) {
      limpiarNodo(this.statsBox);
      const chips = [
        `Schema v${data.prompt_schema_version}`,
        `Ilustraciones: ${data.max_ilustraciones ?? 2}`,
        `Prompt: ${(data.caracteres_prompt || 0).toLocaleString()} chars`,
        `Fuente: ${(data.caracteres_fuente || 0).toLocaleString()} chars`,
        `Glosario: ${data.personajes_en_glosario ?? 0} pers. / ${data.sitios_en_glosario ?? 0} sitios`,
      ];
      for (const txt of chips) {
        this.statsBox.appendChild(crearNodo("span", { className: "wb-stat-chip", text: txt }));
      }
    }
    if (this.lengthWarning) {
      limpiarNodo(this.lengthWarning);
      if (data.advertencia_longitud) {
        this.lengthWarning.appendChild(document.createTextNode(`ℹ️ ${data.advertencia_longitud}`));
        this.lengthWarning.classList.remove("hidden");
      } else {
        this.lengthWarning.classList.add("hidden");
      }
    }
  }

  async cargarPrompt() {
    if (!this.currentSlug || !this.currentNombre) return;
    const maxV = Number(this.selectVinetas?.value || 0);
    if (this.promptOutput) this.promptOutput.value = "Ensamblando paquete de prompt Schema v2.5...";
    if (this.btnRegenerar) this.btnRegenerar.disabled = true;

    try {
      const payload = {
        novela_slug: this.currentSlug,
        nombre_capitulo: this.currentNombre,
        texto_crudo: this.currentTexto.trim() ? this.currentTexto : null,
        max_vinetas_svg: maxV,
      };
      if (this._ilustracionesOverride !== null && !Number.isNaN(this._ilustracionesOverride)) {
        payload.max_ilustraciones = this._ilustracionesOverride;
      }
      const res = await this._fetch("/api/web-bridge/prompt", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const errData = await res.json().catch((e) => {
          console.error("Error leyendo JSON de /api/web-bridge/prompt:", e);
          return null;
        });
        throw new Error(parseJsonErrorSeguro(errData, "No se pudo ensamblar el prompt."));
      }
      const data = await res.json();
      if (this.promptOutput) this.promptOutput.value = data.prompt_completo || "";
      if (data.max_ilustraciones !== undefined && this.selectIlustraciones) {
        this.selectIlustraciones.value = String(data.max_ilustraciones);
      }
      this._renderizarEstadisticasPrompt(data);
    } catch (err) {
      console.error("Fallo cargando prompt Web Bridge:", err);
      if (this.promptOutput) this.promptOutput.value = "";
      mostrarToast(err.message || "Error generando prompt web.", "error");
    } finally {
      if (this.btnRegenerar) this.btnRegenerar.disabled = false;
    }
  }

  async copiarPrompt() {
    const contenido = this.promptOutput?.value || "";
    if (!contenido.trim()) {
      this._mostrarEstadoCopia("No hay prompt disponible para copiar.", true);
      return;
    }
    try {
      const clip = this._clipboardImpl || globalThis.navigator?.clipboard;
      if (clip && typeof clip.writeText === "function") {
        await clip.writeText(contenido);
      } else {
        this.promptOutput.focus();
        this.promptOutput.select();
        const ok = document.execCommand("copy");
        if (!ok) throw new Error("document.execCommand('copy') devolvió false");
      }
      this._mostrarEstadoCopia("✓ Prompt Schema v2.5 copiado al portapapeles.", false);
      mostrarToast("Prompt copiado. Pégalo en tu chat externo.", "success");
    } catch (err) {
      console.error("Error copiando prompt Web Bridge:", err);
      try {
        this.promptOutput?.focus();
        this.promptOutput?.select();
      } catch (selErr) {
        console.error("Error seleccionando texto del prompt:", selErr);
      }
      this._mostrarEstadoCopia(
        "No se pudo copiar automáticamente; texto seleccionado para copiar manualmente (Ctrl+C).",
        true,
      );
      mostrarToast("Copia manual requerida (Ctrl+C).", "warning");
    }
  }

  async compilarRespuesta() {
    const respuesta = this.responseInput?.value || "";
    if (!respuesta.trim()) {
      mostrarToast("Pega primero la respuesta del chat externo.", "error");
      return;
    }
    const maxV = Number(this.selectVinetas?.value || 0);
    const forzar = Boolean(this.chkForzar?.checked);
    if (this.btnCompilar) this.btnCompilar.disabled = true;

    try {
      const res = await this._fetch("/api/web-bridge/compilar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          novela_slug: this.currentSlug,
          nombre_capitulo: this.currentNombre,
          texto_crudo: this.currentTexto.trim() ? this.currentTexto : null,
          texto_respuesta: respuesta,
          max_vinetas_svg: maxV,
          forzar_incompleto: forzar,
          exportar_pdf: false,
          opciones_ui: this.currentOpcionesUI,
        }),
      });
      const data = await res.json().catch((e) => {
        console.error("Error leyendo respuesta JSON de /api/web-bridge/compilar:", e);
        return null;
      });
      if (res.status === 422) {
        const msg = data?.detail?.mensaje || parseJsonErrorSeguro(data, "Respuesta posiblemente truncada.");
        this._mostrarAlertaIncompleta(msg);
        mostrarToast("La respuesta parece incompleta. Revisa o marca forzar.", "warning");
        return;
      }
      if (!res.ok) {
        throw new Error(parseJsonErrorSeguro(data, "Error compilando respuesta vía Puente Web."));
      }
      this._ocultarAlertaIncompleta();
      this.cerrar();
      this.onCompiledResult?.(data, this.currentNombre);
      mostrarToast("¡Capítulo compilado vía Puente Web Manual ($0 COP)!", "success");
    } catch (err) {
      console.error("Error en compilación Puente Web:", err);
      mostrarToast(err.message || "Fallo en Puente Web.", "error");
    } finally {
      if (this.btnCompilar) this.btnCompilar.disabled = false;
    }
  }
}
