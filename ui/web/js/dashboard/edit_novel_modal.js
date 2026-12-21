/**
 * Edit Novel Metadata & Cover Modal Controller (ES Module, safe-DOM).
 */

import { encodePathSegment, mostrarToast, parseJsonErrorSeguro } from "../dom_utils.js";

const MAX_GENERO_LENGTH = 200;
const MAX_SINOPSIS_LENGTH = 600;

function normalizarGenerosCsv(valor) {
  const vistos = new Set();
  const limpios = [];
  for (const parte of String(valor || "").split(",")) {
    const limpio = parte.trim().replace(/\s+/g, " ");
    if (!limpio) continue;
    const clave = limpio.toLowerCase();
    if (!vistos.has(clave)) {
      vistos.add(clave);
      limpios.push(limpio);
    }
  }
  return limpios.length > 0 ? limpios.join(", ") : "Fantasía";
}

export class EditNovelModal {
  constructor({ onUpdated = null, onCoverChanged = null } = {}) {
    this.onUpdated = onUpdated;
    this.onCoverChanged = onCoverChanged;
    this.slugActivo = null;
    this.usuarioEdito = false;
    this.modal = document.getElementById("modal-editar-novela");
    this.inputSlug = document.getElementById("input-editar-slug");
    this.inputTitulo = document.getElementById("input-editar-titulo");
    this.inputGenero = document.getElementById("input-editar-genero");
    this.inputAutor = document.getElementById("input-editar-autor");
    this.inputSinopsis = document.getElementById("input-editar-sinopsis");
    this.selectEstilo = document.getElementById("select-editar-estilo");
    this.selectTemaCajas = document.getElementById("select-editar-tema-cajas");
    this.imgPreview = document.getElementById("img-editar-portada-preview");
    this.inputPortada = document.getElementById("input-editar-portada");
    this.btnRestaurarSvg = document.getElementById("btn-restaurar-portada-svg");
    this.btnGuardar = document.getElementById("btn-confirmar-editar-novela");
    this.feedback = document.getElementById("edit-novel-feedback");
    this.initEventListeners();
  }

  initEventListeners() {
    document.getElementById("btn-cerrar-modal-editar-novela")?.addEventListener("click", () => this.cerrar());
    document.getElementById("btn-cancelar-editar-novela")?.addEventListener("click", () => this.cerrar());
    this.btnGuardar?.addEventListener("click", () => this.guardar());
    this.btnRestaurarSvg?.addEventListener("click", () => this.restaurarPortadaSvg());

    [this.inputTitulo, this.inputGenero, this.inputAutor, this.inputSinopsis, this.selectEstilo, this.selectTemaCajas]
      .forEach((el) => {
        el?.addEventListener("input", () => { this.usuarioEdito = true; });
        el?.addEventListener("change", () => { this.usuarioEdito = true; });
      });

    this.inputPortada?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      await this.subirPortada(file);
      e.target.value = "";
    });

    this.imgPreview?.addEventListener("error", () => {
      if (!this.slugActivo) return;
      const fb = `/api/novelas/${encodePathSegment(this.slugActivo)}/portada.svg`;
      if (this.imgPreview.getAttribute("src") !== fb) {
        this.imgPreview.setAttribute("src", fb);
      }
    });

    this.modal?.addEventListener("click", (e) => {
      if (e.target === this.modal) this.cerrar();
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.modal?.classList.contains("active")) {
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

  poblarCampos(meta) {
    if (this.inputSlug) this.inputSlug.value = this.slugActivo || "";
    if (this.inputTitulo) this.inputTitulo.value = meta.titulo || "";
    if (this.inputGenero) this.inputGenero.value = meta.genero || "Fantasía";
    if (this.inputAutor) this.inputAutor.value = meta.autor || "Autor Desconocido";
    if (this.inputSinopsis) this.inputSinopsis.value = meta.sinopsis || "";
    if (this.selectEstilo) this.selectEstilo.value = meta.estilo_visual || meta.estilo || "holografico_oscuro";
    if (this.selectTemaCajas) this.selectTemaCajas.value = meta.tema_cajas || "default";
    this.refrescarPreviewPortada();
  }

  refrescarPreviewPortada() {
    if (!this.imgPreview || !this.slugActivo) return;
    this.imgPreview.setAttribute("src", `/api/novelas/${encodePathSegment(this.slugActivo)}/portada?t=${Date.now()}`);
  }

  async abrir(nov) {
    if (!nov?.id) return;
    this.slugActivo = nov.id;
    this.usuarioEdito = false;
    this.limpiarFeedback();
    this.poblarCampos(nov);
    this.modal?.classList.add("active");
    this.inputTitulo?.focus();

    try {
      const res = await fetch(`/api/novelas/${encodePathSegment(nov.id)}`);
      if (!res.ok) return;
      const detalle = await res.json();
      if (this.slugActivo !== nov.id) return;
      if (detalle?.metadata && !this.usuarioEdito) this.poblarCampos(detalle.metadata);
      if (this.btnRestaurarSvg && detalle?.conteos_artefactos) {
        this.btnRestaurarSvg.disabled = !Number(detalle.conteos_artefactos.tiene_portada_personalizada);
      }
    } catch (err) {
      console.warn("No se pudo refrescar detalle de novela en edición:", err);
    }
  }

  cerrar() {
    this.modal?.classList.remove("active");
    this.limpiarFeedback();
    this.slugActivo = null;
  }

  async guardar() {
    const slug = this.slugActivo;
    if (!slug) return;
    const titulo = this.inputTitulo?.value.trim() || "";
    const genero = normalizarGenerosCsv(this.inputGenero?.value || "");
    const autor = this.inputAutor?.value.trim() || "Autor Desconocido";
    const sinopsis = this.inputSinopsis?.value.trim() || "";
    const estiloVisual = this.selectEstilo?.value || "holografico_oscuro";
    const temaCajas = this.selectTemaCajas?.value || "default";

    if (!titulo) {
      this.mostrarFeedback("El título de la novela es obligatorio.", "error");
      return;
    }
    if (genero.length > MAX_GENERO_LENGTH) {
      this.mostrarFeedback(`El género admite como máximo ${MAX_GENERO_LENGTH} caracteres.`, "error");
      return;
    }
    if (sinopsis.length > MAX_SINOPSIS_LENGTH) {
      this.mostrarFeedback(`La sinopsis admite como máximo ${MAX_SINOPSIS_LENGTH} caracteres.`, "error");
      return;
    }

    if (this.btnGuardar) {
      this.btnGuardar.disabled = true;
      this.btnGuardar.textContent = "Guardando...";
    }

    try {
      const res = await fetch(`/api/novelas/${encodePathSegment(slug)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          titulo,
          autor,
          genero,
          sinopsis,
          estilo_visual: estiloVisual,
          tema_cajas: temaCajas,
        }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg = parseJsonErrorSeguro(body, `Error al guardar cambios (${res.status})`);
        this.mostrarFeedback(msg, res.status === 409 ? "warning" : "error");
        return;
      }
      await this.onUpdated?.(body);
      mostrarToast(`Metadatos de '${body.titulo || titulo}' actualizados`, "success");
      this.cerrar();
    } catch (err) {
      this.mostrarFeedback(err?.message || "No se pudo guardar la edición.", "error");
    } finally {
      if (this.btnGuardar) {
        this.btnGuardar.disabled = false;
        this.btnGuardar.textContent = "Guardar Cambios";
      }
    }
  }

  async subirPortada(file) {
    const slug = this.slugActivo;
    if (!slug) return;
    const formData = new FormData();
    formData.append("archivo", file);
    this.mostrarFeedback("Subiendo portada...", "info");
    try {
      const res = await fetch(`/api/novelas/${encodePathSegment(slug)}/portada`, { method: "POST", body: formData });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg = parseJsonErrorSeguro(body, `Error al subir portada (${res.status})`);
        this.mostrarFeedback(msg, res.status === 409 ? "warning" : "error");
        return;
      }
      this.refrescarPreviewPortada();
      if (this.btnRestaurarSvg) this.btnRestaurarSvg.disabled = false;
      this.mostrarFeedback("Portada personalizada actualizada.", "success");
      mostrarToast("Portada actualizada exitosamente", "success");
      await this.onCoverChanged?.(slug);
    } catch (err) {
      this.mostrarFeedback(err?.message || "Fallo al subir portada.", "error");
    }
  }

  async restaurarPortadaSvg() {
    const slug = this.slugActivo;
    if (!slug) return;
    if (this.btnRestaurarSvg) this.btnRestaurarSvg.disabled = true;
    try {
      const res = await fetch(`/api/novelas/${encodePathSegment(slug)}/portada`, { method: "DELETE" });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg = parseJsonErrorSeguro(body, `Error al restaurar portada (${res.status})`);
        this.mostrarFeedback(msg, res.status === 409 ? "warning" : "error");
        if (this.btnRestaurarSvg) this.btnRestaurarSvg.disabled = false;
        return;
      }
      this.refrescarPreviewPortada();
      this.mostrarFeedback("Portada SVG dinámica restaurada.", "success");
      mostrarToast("Portada SVG restaurada", "success");
      await this.onCoverChanged?.(slug);
    } catch (err) {
      this.mostrarFeedback(err?.message || "Fallo al restaurar portada SVG.", "error");
      if (this.btnRestaurarSvg) this.btnRestaurarSvg.disabled = false;
    }
  }
}
