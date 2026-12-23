/**
 * Universal Entity & World Database Viewer/Editor Controller (ES Module).
 * Coordinates personajes, sitios, and cajas_especiales tabs.
 */

import { limpiarNodo, mostrarToast } from "./dom_utils.js";
import { renderCajasTab } from "./entities/cajas_tab.js";
import { renderPersonajesTab } from "./entities/personajes_tab.js";
import { renderRangosGlosarioTab } from "./entities/rangos_glosario_tab.js";
import { renderSitiosTab } from "./entities/sitios_tab.js";

export class EntityManager {
  constructor({ getCurrentSlug = null, onEntityChanged = null, onOpenProposals = null } = {}) {
    this.getCurrentSlug = getCurrentSlug;
    this.onEntityChanged = onEntityChanged;
    this.onOpenProposals = onOpenProposals;
    this.novelaActual = null;
    this.datos = { personajes: {}, sitios: {}, cajas_especiales: {}, rangos: {}, glosario_terminos: {} };
    this.tabActiva = "personajes";

    this.initElements();
    this.bindEvents();
  }

  initElements() {
    this.modal = document.getElementById("modal-gestor-entidades");
    this.btnAbrir = document.getElementById("btn-gestor-entidades");
    this.btnCerrar = document.getElementById("btn-cerrar-gestor-entidades");
    this.tabsContainer = document.getElementById("gestor-tabs");
    this.tabPersonajes = document.getElementById("tab-btn-personajes");
    this.tabSitios = document.getElementById("tab-btn-sitios");
    this.tabCajas = document.getElementById("tab-btn-cajas");
    this.tabRangosGlosario = document.getElementById("tab-btn-rangos-glosario");
    this.contenidoTab = document.getElementById("gestor-tab-content");
    this.tituloNovela = document.getElementById("gestor-novela-titulo");
  }

  bindEvents() {
    this.btnAbrir?.addEventListener("click", async () => {
      let slug = this.getCurrentSlug?.() || this.novelaActual;
      if (!slug) {
        try {
          const res = await fetch("/api/novelas");
          if (res.ok) {
            const novelas = await res.json();
            if (Array.isArray(novelas) && novelas.length > 0) {
              slug = novelas[0].id;
            }
          }
        } catch (err) {
          console.warn("No se pudo obtener lista de novelas en Gestor de Entidades:", err);
        }
      }
      if (!slug) {
        mostrarToast("Selecciona una novela primero en el Dashboard.", "warning");
        return;
      }
      await this.abrirModal(slug);
    });

    this.btnCerrar?.addEventListener("click", () => this.cerrarModal());
    this.tabPersonajes?.addEventListener("click", () => this.cambiarTab("personajes"));
    this.tabSitios?.addEventListener("click", () => this.cambiarTab("sitios"));
    this.tabCajas?.addEventListener("click", () => this.cambiarTab("cajas"));
    this.tabRangosGlosario?.addEventListener("click", () => this.cambiarTab("rangos_glosario"));
    document.getElementById("tab-btn-propuestas")?.addEventListener("click", () => this.tabRangosGlosario?.classList.remove("active"));

    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.modal?.classList.contains("active")) {
        this.cerrarModal();
      }
    });

    this.modal?.addEventListener("click", (e) => {
      if (e.target === this.modal) {
        this.cerrarModal();
      }
    });
  }

  async abrirModal(novelaSlug) {
    this.novelaActual = novelaSlug;
    if (this.tituloNovela) {
      this.tituloNovela.textContent = `Universo: ${novelaSlug}`;
    }
    if (this.modal) {
      this.modal.removeAttribute("style");
      this.modal.classList.remove("hidden");
      this.modal.classList.add("active");
    }
    await this.cargarDatos();
    this.onOpenProposals?.(novelaSlug);
  }

  cerrarModal() {
    if (this.modal) {
      this.modal.removeAttribute("style");
      this.modal.classList.remove("active");
      this.modal.classList.add("hidden");
    }
  }

  limpiarSiNovelaAfectada(slug) {
    if (slug && this.novelaActual !== slug) return;
    this.datos = { personajes: {}, sitios: {}, cajas_especiales: {}, rangos: {}, glosario_terminos: {} };
    this.novelaActual = null;
    if (this.tituloNovela) this.tituloNovela.textContent = "";
    limpiarNodo(this.contenidoTab);
    this.cerrarModal();
  }

  cambiarTab(tabName) {
    this.tabActiva = tabName;
    const tabPropuestas = document.getElementById("tab-btn-propuestas");
    const panelPropuestas = document.getElementById("panel-gestor-propuestas");
    [this.tabPersonajes, this.tabSitios, this.tabCajas, this.tabRangosGlosario, tabPropuestas].forEach((btn) => btn?.classList.remove("active"));
    if (panelPropuestas) {
      panelPropuestas.removeAttribute("style");
      panelPropuestas.classList.add("is-hidden-initial");
    }
    if (this.contenidoTab) {
      this.contenidoTab.removeAttribute("style");
      this.contenidoTab.classList.remove("is-hidden-initial");
    }

    if (tabName === "personajes") this.tabPersonajes?.classList.add("active");
    if (tabName === "sitios") this.tabSitios?.classList.add("active");
    if (tabName === "cajas") this.tabCajas?.classList.add("active");
    if (tabName === "rangos_glosario") this.tabRangosGlosario?.classList.add("active");

    this.render();
  }

  async cargarDatos() {
    if (!this.novelaActual) return;
    try {
      const res = await fetch(`/api/entidades/${this.novelaActual}`);
      if (!res.ok) throw new Error("No se pudo cargar la base de datos.");
      this.datos = await res.json();
      this.render();
    } catch (err) {
      mostrarToast(err.message, "error");
    }
  }

  async cargarEntidades(novelaSlug = null) {
    if (novelaSlug) this.novelaActual = novelaSlug;
    return await this.cargarDatos();
  }

  async notificarCambioEntidad() {
    await this.cargarDatos();
    await this.onEntityChanged?.(this.novelaActual);
  }

  render() {
    if (!this.contenidoTab) return;
    const ctx = {
      container: this.contenidoTab,
      novelaSlug: this.novelaActual,
      datos: this.datos,
      onReload: () => this.render(),
      onChanged: () => this.notificarCambioEntidad(),
    };
    if (this.tabActiva === "personajes") renderPersonajesTab(ctx);
    else if (this.tabActiva === "sitios") renderSitiosTab(ctx);
    else if (this.tabActiva === "cajas") renderCajasTab(ctx);
    else if (this.tabActiva === "rangos_glosario") renderRangosGlosarioTab(ctx);
  }
}
