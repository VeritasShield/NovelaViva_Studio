/**
 * Dashboard & Novel Library Management Controller (ES Module, safe-DOM).
 */

import { ejecutarAccionBoton, encodePathSegment, limpiarNodo, mostrarToast, parseJsonErrorSeguro } from "./dom_utils.js";
import { CreateNovelModal } from "./dashboard/create_novel_modal.js";
import { EditNovelModal } from "./dashboard/edit_novel_modal.js";
import { renderizarBarraMetricas } from "./dashboard/metrics_bar.js";
import { crearTarjetaNovela, crearTarjetaNuevaNovela } from "./dashboard/novel_card.js";
import { ResetNovelModal } from "./dashboard/reset_novel_modal.js";

const TEMAS_CICLO = [
  "holografico_oscuro",
  "grimdark_sangriento",
  "victoriano_arcano",
  "celestial_arcano",
  "victoriano_oscuro",
  "cyberpunk",
  "fantasia_epica",
  "pergamino_antiguo",
  "minimalista_tinta",
];

export class DashboardController {
  constructor({ onOpenNovel = null, onNovelUpdated = null, onNovelReset = null, onNovelDeleted = null } = {}) {
    this.onOpenNovel = onOpenNovel;
    this.onNovelUpdated = onNovelUpdated;
    this.onNovelReset = onNovelReset;
    this.onNovelDeleted = onNovelDeleted;
    this.novelas = [];
    this.coverVersions = new Map();
    this.grid = document.getElementById("novelas-grid");

    this.createModal = new CreateNovelModal({
      onCreated: async (creada) => {
        await this.cargarNovelas();
        this.onOpenNovel?.(creada.id);
      },
    });
    this.editModal = new EditNovelModal({
      onUpdated: async (actualizada) => {
        this.coverVersions.set(actualizada.id, Date.now());
        await this.cargarNovelas();
        await this.onNovelUpdated?.(actualizada);
      },
      onCoverChanged: async (slug) => {
        this.coverVersions.set(slug, Date.now());
        await this.cargarNovelas();
      },
    });
    this.resetModal = new ResetNovelModal({
      onReset: async (slug, modo, resultado) => {
        await this.onNovelReset?.(slug, modo, resultado);
        await this.cargarNovelas();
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
    limpiarNodo(this.grid);
    this.grid.appendChild(crearTarjetaNuevaNovela(() => this.abrirModal()));

    if (this.novelas.length === 0) return;

    this.novelas.forEach((nov) => {
      const card = crearTarjetaNovela(nov, {
        coverVersion: this.coverVersions.get(nov.id) || 0,
        onOpenNovel: (slug) => this.onOpenNovel?.(slug),
        onCiclarTema: (slug, cardEl) => this.ciclarTema(slug, cardEl),
        onEditarNovela: (novelObj) => this.editModal.abrir(novelObj),
        onReiniciarNovela: (novelObj) => this.resetModal.abrir(novelObj),
        onEliminarNovela: (slug, titulo, btn) => this.eliminarNovela(slug, titulo, btn),
        onSubirPortada: (slug, file, cardEl) => this.subirPortada(slug, file, cardEl),
      });
      this.grid.appendChild(card);
    });
  }

  async ciclarTema(slug, cardElement) {
    const actual = cardElement.dataset.tema || "holografico_oscuro";
    const nextIdx = (TEMAS_CICLO.indexOf(actual) + 1) % TEMAS_CICLO.length;
    const nuevoTema = TEMAS_CICLO[nextIdx];
    const slugEnc = encodePathSegment(slug);
    try {
      const res = await fetch(`/api/novelas/${slugEnc}/tema`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tema: nuevoTema }),
      });
      if (res.ok) {
        cardElement.dataset.tema = nuevoTema;
        const ts = Date.now();
        this.coverVersions.set(slug, ts);
        const img = cardElement.querySelector(".novela-cover-img");
        if (img) {
          img.setAttribute("src", `/api/novelas/${slugEnc}/portada?t=${ts}`);
        }
        const local = this.novelas.find((n) => n.id === slug);
        if (local) {
          local.estilo_visual = nuevoTema;
          await this.onNovelUpdated?.(local);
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
      const res = await fetch(`/api/novelas/${encodePathSegment(slug)}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(parseJsonErrorSeguro(err, "Error al eliminar la novela"));
      }
      this.coverVersions.delete(slug);
      mostrarToast(`Novela "${titulo}" eliminada`, "success");
      await this.onNovelDeleted?.(slug);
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
    const slugEnc = encodePathSegment(slug);

    try {
      mostrarToast(`Subiendo portada para '${slug}'...`, "info");
      const res = await fetch(`/api/novelas/${slugEnc}/portada`, {
        method: "POST",
        body: formData,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg = parseJsonErrorSeguro(data, "Fallo al subir la portada");
        mostrarToast(msg, res.status === 409 ? "warning" : "error");
        return;
      }
      const ts = Date.now();
      this.coverVersions.set(slug, ts);
      mostrarToast("Portada actualizada exitosamente", "success");
      const img = cardElement.querySelector(".novela-cover-img");
      if (img) {
        img.setAttribute("src", `/api/novelas/${slugEnc}/portada?t=${ts}`);
      }
    } catch (err) {
      mostrarToast(`Error: ${err.message}`, "error");
    }
  }
}
