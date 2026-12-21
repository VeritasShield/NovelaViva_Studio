/**
 * Create New Novel Modal Controller (ES Module).
 */

import { mostrarToast, parseJsonErrorSeguro } from "../dom_utils.js";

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

export class CreateNovelModal {
  constructor({ onCreated = null } = {}) {
    this.onCreated = onCreated;
    this.modal = document.getElementById("modal-nueva-novela");
    this.initEventListeners();
  }

  initEventListeners() {
    document.getElementById("btn-nueva-novela")?.addEventListener("click", () => this.abrir());
    document.getElementById("btn-cerrar-modal-novela")?.addEventListener("click", () => this.cerrar());
    document.getElementById("btn-cancelar-novela")?.addEventListener("click", () => this.cerrar());
    document.getElementById("btn-confirmar-crear-novela")?.addEventListener("click", () => this.crearNovela());

    ["input-nueva-titulo", "input-nueva-genero", "input-nueva-autor"].forEach((id) => {
      document.getElementById(id)?.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          this.crearNovela();
        }
      });
    });
  }

  abrir() {
    this.modal?.classList.add("active");
    document.getElementById("input-nueva-titulo")?.focus();
  }

  cerrar() {
    this.modal?.classList.remove("active");
    const tit = document.getElementById("input-nueva-titulo");
    const gen = document.getElementById("input-nueva-genero");
    const aut = document.getElementById("input-nueva-autor");
    const sin = document.getElementById("input-nueva-sinopsis");
    const temaCajas = document.getElementById("select-nueva-tema-cajas");
    if (tit) tit.value = "";
    if (gen) gen.value = "";
    if (aut) aut.value = "";
    if (sin) sin.value = "";
    if (temaCajas) temaCajas.value = "default";
  }

  async crearNovela() {
    const titulo = document.getElementById("input-nueva-titulo")?.value.trim();
    const generoRaw = document.getElementById("input-nueva-genero")?.value || "";
    const genero = normalizarGenerosCsv(generoRaw);
    const autor = document.getElementById("input-nueva-autor")?.value.trim() || "Autor Desconocido";
    const sinopsis = document.getElementById("input-nueva-sinopsis")?.value.trim() || "";
    const estilo = document.getElementById("select-nueva-estilo")?.value || "holografico_oscuro";
    const temaCajas = document.getElementById("select-nueva-tema-cajas")?.value || "default";

    if (!titulo) {
      mostrarToast("El título de la novela es obligatorio.", "error");
      return;
    }
    if (genero.length > MAX_GENERO_LENGTH) {
      mostrarToast(`El campo Género Literario admite como máximo ${MAX_GENERO_LENGTH} caracteres.`, "error");
      return;
    }
    if (sinopsis.length > MAX_SINOPSIS_LENGTH) {
      mostrarToast(`La sinopsis admite como máximo ${MAX_SINOPSIS_LENGTH} caracteres.`, "error");
      return;
    }

    const btnConfirmar = document.getElementById("btn-confirmar-crear-novela");
    if (btnConfirmar) {
      btnConfirmar.disabled = true;
      btnConfirmar.textContent = "Creando...";
    }

    try {
      const payload = {
        titulo,
        title: titulo,
        genero,
        genre: genero,
        autor,
        author: autor,
        sinopsis,
        estilo,
        style: estilo,
        estilo_visual: estilo,
        tema_cajas: temaCajas,
        box_theme: temaCajas,
      };

      const res = await fetch("/api/novelas", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(parseJsonErrorSeguro(errData, `Error al crear novela (${res.status})`));
      }

      const creada = await res.json();
      mostrarToast(`Universo '${creada.titulo}' creado exitosamente`, "success");
      this.cerrar();
      await this.onCreated?.(creada);
    } catch (err) {
      mostrarToast(err.message, "error");
    } finally {
      if (btnConfirmar) {
        btnConfirmar.disabled = false;
        btnConfirmar.textContent = "Crear Universo";
      }
    }
  }
}
