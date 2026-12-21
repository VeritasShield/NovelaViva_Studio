/**
 * Two-Tier Zero-State Novel Reset Modal Controller (ES Module, safe-DOM).
 */

import { crearNodo, encodePathSegment, limpiarNodo, mostrarToast, parseJsonErrorSeguro } from "../dom_utils.js";

const ETIQUETAS_CONTEO = [
  ["capitulos_crudos", "Capítulos crudos"],
  ["capitulos_html", "HTML compilados"],
  ["ilustraciones_archivos", "Ilustraciones"],
  ["personajes", "Personajes"],
  ["sitios", "Sitios"],
  ["cache_archivos", "Archivos caché"],
  ["auditoria_archivos", "Auditorías"],
];

export class ResetNovelModal {
  constructor({ onReset = null } = {}) {
    this.onReset = onReset;
    this.slugActivo = null;
    this.modoActual = "editorial";
    this.conteos = {};
    this.enviando = false;

    this.modal = document.getElementById("modal-reiniciar-novela");
    this.subtitulo = document.getElementById("reset-novela-subtitulo");
    this.radioEditorial = document.getElementById("radio-reset-editorial");
    this.radioTotal = document.getElementById("radio-reset-total");
    this.cardEditorial = document.getElementById("card-reset-editorial");
    this.cardTotal = document.getElementById("card-reset-total");
    this.resumenBox = document.getElementById("reset-artefactos-resumen");
    this.alertaModo = document.getElementById("reset-modo-alerta");
    this.slugObjetivo = document.getElementById("reset-slug-objetivo");
    this.inputConfirm = document.getElementById("input-reset-confirmacion-slug");
    this.feedback = document.getElementById("reset-novel-feedback");
    this.btnConfirmar = document.getElementById("btn-confirmar-reiniciar-novela");
    this.initEventListeners();
  }

  initEventListeners() {
    document.getElementById("btn-cerrar-modal-reiniciar-novela")?.addEventListener("click", () => this.cerrar());
    document.getElementById("btn-cancelar-reiniciar-novela")?.addEventListener("click", () => this.cerrar());
    this.radioEditorial?.addEventListener("change", () => this.actualizarModo("editorial"));
    this.radioTotal?.addEventListener("change", () => this.actualizarModo("total"));
    this.inputConfirm?.addEventListener("input", () => this.actualizarEstadoConfirmacion());
    this.btnConfirmar?.addEventListener("click", () => this.ejecutarReinicio());

    this.modal?.addEventListener("click", (e) => {
      if (e.target === this.modal && !this.enviando) this.cerrar();
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.modal?.classList.contains("active") && !this.enviando) {
        this.cerrar();
      }
    });
  }

  mostrarFeedback(mensaje, tipo = "info") {
    if (!this.feedback) return;
    this.feedback.classList.remove("hidden", "is-error", "is-warning", "is-success");
    if (tipo === "error") this.feedback.classList.add("is-error");
    else if (tipo === "warning") this.feedback.classList.add("is-warning");
    else if (tipo === "success") this.feedback.classList.add("is-success");
    this.feedback.textContent = mensaje;
  }

  limpiarFeedback() {
    if (!this.feedback) return;
    this.feedback.classList.add("hidden");
    this.feedback.classList.remove("is-error", "is-warning", "is-success");
    this.feedback.textContent = "";
  }

  renderizarConteos() {
    if (!this.resumenBox) return;
    limpiarNodo(this.resumenBox);
    for (const [clave, etiqueta] of ETIQUETAS_CONTEO) {
      const val = Number(this.conteos?.[clave] ?? 0);
      this.resumenBox.appendChild(
        crearNodo("div", { className: "reset-count-chip" }, [
          crearNodo("span", { text: etiqueta }),
          crearNodo("strong", { text: String(val) }),
        ])
      );
    }
  }

  actualizarModo(modo) {
    this.modoActual = modo === "total" ? "total" : "editorial";
    if (this.radioEditorial) this.radioEditorial.checked = this.modoActual === "editorial";
    if (this.radioTotal) this.radioTotal.checked = this.modoActual === "total";
    this.cardEditorial?.classList.toggle("is-selected", this.modoActual === "editorial");
    this.cardTotal?.classList.toggle("is-selected", this.modoActual === "total");

    if (this.alertaModo) {
      this.alertaModo.classList.remove("is-error", "is-warning");
      const crudos = Number(this.conteos?.capitulos_crudos ?? 0);
      if (this.modoActual === "total") {
        this.alertaModo.classList.add("is-error");
        this.alertaModo.textContent = `Reinicio Total: se eliminarán también los ${crudos} capítulos crudos (.txt). Solo quedarán metadatos y portada.`;
      } else {
        this.alertaModo.classList.add("is-warning");
        this.alertaModo.textContent = `Reinicio Editorial: se conservarán los ${crudos} capítulos crudos (.txt), metadatos y portada. DBs, HTML, PDF, WEBP, caché y auditorías volverán a estado cero.`;
      }
    }
    this.actualizarEstadoConfirmacion();
  }

  actualizarEstadoConfirmacion() {
    if (!this.btnConfirmar) return;
    const escrito = (this.inputConfirm?.value || "").trim();
    const coincide = Boolean(this.slugActivo) && escrito === this.slugActivo;
    this.btnConfirmar.disabled = this.enviando || !coincide;
  }

  async abrir(nov) {
    if (!nov?.id) return;
    this.slugActivo = nov.id;
    this.enviando = false;
    this.conteos = {};
    this.limpiarFeedback();
    if (this.subtitulo) this.subtitulo.textContent = `${nov.titulo || nov.id} (${nov.id})`;
    if (this.slugObjetivo) this.slugObjetivo.textContent = nov.id;
    if (this.inputConfirm) this.inputConfirm.value = "";
    this.renderizarConteos();
    this.actualizarModo("editorial");
    this.modal?.classList.add("active");
    this.inputConfirm?.focus();

    try {
      const res = await fetch(`/api/novelas/${encodePathSegment(nov.id)}`);
      if (!res.ok) return;
      const detalle = await res.json();
      if (this.slugActivo !== nov.id) return;
      this.conteos = detalle?.conteos_artefactos || {};
      this.renderizarConteos();
      this.actualizarModo(this.modoActual);
    } catch (err) {
      console.warn("No se pudieron obtener conteos pre-reinicio:", err);
      this.mostrarFeedback("No se pudo cargar el inventario actual de la novela.", "warning");
    }
  }

  cerrar() {
    this.modal?.classList.remove("active");
    this.limpiarFeedback();
    this.slugActivo = null;
    this.enviando = false;
    if (this.inputConfirm) this.inputConfirm.value = "";
    this.actualizarEstadoConfirmacion();
  }

  async ejecutarReinicio() {
    const slug = this.slugActivo;
    const confirmacion = (this.inputConfirm?.value || "").trim();
    if (!slug || confirmacion !== slug || this.enviando) return;

    this.enviando = true;
    this.actualizarEstadoConfirmacion();
    if (this.btnConfirmar) this.btnConfirmar.textContent = "Reiniciando...";
    this.limpiarFeedback();

    try {
      const res = await fetch(`/api/novelas/${encodePathSegment(slug)}/reiniciar`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ modo: this.modoActual, confirmacion_slug: confirmacion }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (res.status === 409) {
          const detalle = parseJsonErrorSeguro(body, "Hay una operación activa o un archivo bloqueado.");
          this.mostrarFeedback(`Operación en curso: ${detalle} Espera a que finalice e inténtalo de nuevo.`, "warning");
          mostrarToast("Reinicio bloqueado: operación activa en curso", "warning");
        } else {
          this.mostrarFeedback(parseJsonErrorSeguro(body, `Error al reiniciar (${res.status})`), "error");
        }
        return;
      }

      const modoHecho = this.modoActual;
      await this.onReset?.(slug, modoHecho, body);
      mostrarToast(`Reinicio '${modoHecho}' completado para '${slug}'`, "success");
      this.cerrar();
    } catch (err) {
      this.mostrarFeedback(err?.message || "No se pudo completar el reinicio.", "error");
    } finally {
      this.enviando = false;
      if (this.btnConfirmar) this.btnConfirmar.textContent = "Confirmar Reinicio";
      this.actualizarEstadoConfirmacion();
    }
  }
}
