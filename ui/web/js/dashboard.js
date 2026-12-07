/**
 * Dashboard & Novel Library Management Controller (ES Module).
 */

import { ejecutarAccionBoton, mostrarToast } from "./dom_utils.js";
import { CreateNovelModal } from "./dashboard/create_novel_modal.js";
import { renderizarBarraMetricas } from "./dashboard/metrics_bar.js";
import { crearTarjetaNovela, crearTarjetaNuevaNovela } from "./dashboard/novel_card.js";

export class DashboardController {
  constructor({ onOpenNovel = null } = {}) {
    this.onOpenNovel = onOpenNovel;
    this.novelas = [];
    this.grid = document.getElementById("novelas-grid");
    this.createModal = new CreateNovelModal({
      onCreated: async (creada) => {
        await this.cargarNovelas();
        this.onOpenNovel?.(creada.id);
      },
    });
  }

  abrirModal() {
    this.createModal.abrir();
  }

  cerrarModal() {
    this.createModal.cerrar();
  }

  async cargarNovelas() {
    try {
      const [resNovelas, resMetricas] = await Promise.all([
        fetch("/api/novelas"),
        fetch("/api/novelas/metricas").catch((err) => {
          console.warn("No se pudieron obtener métricas:", err);
          return null;
        }),
      ]);
      if (!resNovelas.ok) throw new Error("Error obteniendo novelas");
      this.novelas = await resNovelas.json();

      if (resMetricas && resMetricas.ok) {
        const metricas = await resMetricas.json();
        renderizarBarraMetricas(metricas);
      }
      this.render();
    } catch (err) {
      mostrarToast(`Fallo al cargar novelas: ${err.message}`, "error");
    }
  }

  render() {
    if (!this.grid) return;
    this.grid.innerHTML = "";
    this.grid.appendChild(crearTarjetaNuevaNovela(() => this.abrirModal()));

    if (this.novelas.length === 0) return;

    this.novelas.forEach((nov) => {
      const card = crearTarjetaNovela(nov, {
        onOpenNovel: (slug) => this.onOpenNovel?.(slug),
        onCiclarTema: (slug, cardEl) => this.ciclarTema(slug, cardEl),
        onEliminarNovela: (slug, titulo, btn) => this.eliminarNovela(slug, titulo, btn),
        onSubirPortada: (slug, file, cardEl) => this.subirPortada(slug, file, cardEl),
      });
      this.grid.appendChild(card);
    });
  }

  async ciclarTema(slug, cardElement) {
    const temas = ["holografico_oscuro", "grimdark_sangriento", "victoriano_arcano", "celestial_arcano", "victoriano_oscuro"];
    const actual = cardElement.dataset.tema || "holografico_oscuro";
    const nextIdx = (temas.indexOf(actual) + 1) % temas.length;
    const nuevoTema = temas[nextIdx];
    try {
      const res = await fetch(`/api/novelas/${encodeURIComponent(slug)}/tema`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tema: nuevoTema }),
      });
      if (res.ok) {
        cardElement.dataset.tema = nuevoTema;
        const img = cardElement.querySelector(".novela-cover-img");
        if (img) {
          img.src = `/api/novelas/${encodeURIComponent(slug)}/portada.svg?tema=${encodeURIComponent(nuevoTema)}&t=${Date.now()}`;
        }
        mostrarToast(`Tema visual cambiado a '${nuevoTema}'`, "info");
      }
    } catch (err) {
      console.warn(`No se pudo cambiar tema para '${slug}':`, err);
      mostrarToast("No se pudo cambiar el tema", "error");
    }
  }

  async eliminarNovela(slug, titulo, botonEl) {
    const confirmar = confirm(`¿Estás seguro de eliminar permanentemente la novela "${titulo}"?\nSe borrarán todos sus capítulos y configuraciones asociadas.`);
    if (!confirmar) return;

    const accion = async () => {
      const res = await fetch(`/api/novelas/${encodeURIComponent(slug)}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Error al eliminar la novela");
      }
      mostrarToast(`Novela "${titulo}" eliminada`, "success");
      await this.cargarNovelas();
    };

    if (botonEl) {
      await ejecutarAccionBoton(botonEl, "Eliminando...", accion);
    } else {
      await accion();
    }
  }

  async subirPortada(slug, file, cardElement) {
    const formData = new FormData();
    formData.append("archivo", file);

    try {
      mostrarToast(`Subiendo portada para '${slug}'...`, "info");
      const res = await fetch(`/api/novelas/${slug}/portada`, {
        method: "POST",
        body: formData,
      });
      if (!res.ok) throw new Error("Fallo al subir la portada");
      const data = await res.json();
      mostrarToast("Portada actualizada exitosamente", "success");
      const img = cardElement.querySelector(".novela-cover-img");
      if (img) {
        img.src = `${data.portada_url}?t=${Date.now()}`;
      }
    } catch (err) {
      mostrarToast(`Error: ${err.message}`, "error");
    }
  }
}
