/**
 * NovelaViva Studio - Native ES Module Entrypoint & Explicit Dependency Graph.
 */

import { DashboardController } from "./dashboard.js";
import { EditorWorkbenchController } from "./editor.js";
import { EntityManager } from "./entity_manager.js";
import { EntityModalController } from "./entity_modal.js";
import { EntityProposalsManager } from "./entity_proposals.js";
import { FxStudio } from "./fx_studio.js";
import { construirUrlCustomCss } from "./fx_studio_api.js";
import { ScraperUIController } from "./scraper_ui.js";
import { SettingsModalController } from "./settings_modal.js";
import { TelemetryClient } from "./telemetry.js";

export class AppRouter {
  constructor({ dashboard, editorWorkbench, settingsModal, onNovelChanged = null } = {}) {
    this.dashboard = dashboard;
    this.editorWorkbench = editorWorkbench;
    this.settingsModal = settingsModal;
    this.onNovelChanged = onNovelChanged;
    this.viewDashboard = document.getElementById("view-dashboard");
    this.viewWorkbench = document.getElementById("view-workbench");
    this.novelaActual = null;

    document.getElementById("btn-volver-dashboard")?.addEventListener("click", () => this.mostrarDashboard());
  }

  async iniciar() {
    console.log("Inicializando NovelaViva Studio UI (ES Modules)...");
    await this.settingsModal?.cargarEstadoIA();
    await this.dashboard?.cargarNovelas();
  }

  mostrarDashboard() {
    this.novelaActual = null;
    if (this.viewDashboard) {
      this.viewDashboard.removeAttribute("style");
      this.viewDashboard.classList.remove("hidden");
    }
    if (this.viewWorkbench) {
      this.viewWorkbench.removeAttribute("style");
      this.viewWorkbench.classList.remove("is-view-active");
      this.viewWorkbench.classList.add("hidden");
    }
    this.onNovelChanged?.(null);
    this.dashboard?.cargarNovelas();
  }

  async abrirNovela(slug) {
    this.novelaActual = slug;
    if (this.viewDashboard) {
      this.viewDashboard.removeAttribute("style");
      this.viewDashboard.classList.add("hidden");
    }
    if (this.viewWorkbench) {
      this.viewWorkbench.removeAttribute("style");
      this.viewWorkbench.classList.remove("hidden");
      this.viewWorkbench.classList.add("is-view-active");
    }
    this.onNovelChanged?.(slug);
    await this.editorWorkbench?.inicializarNovela(slug);
  }
}

export function actualizarCssEfectosPersonalizados(slug = null) {
  const link = document.getElementById("fx-custom-stylesheet");
  if (link) link.setAttribute("href", construirUrlCustomCss(slug));
}

export function bootstrapStudio() {
  const telemetry = new TelemetryClient();
  const settingsModal = new SettingsModalController({ telemetry });
  telemetry.setCBOptions({
    getConfigIA: () => settingsModal.configIA,
    onResetSuccess: () => settingsModal.cargarEstadoIA(),
  });

  let app = null;
  let editorWorkbench = null;
  const getCurrentSlug = () => editorWorkbench?.novelaActual || app?.novelaActual || null;

  const fxStudio = new FxStudio({
    getCurrentSlug,
    onCssUpdated: (slug) => {
      const link = document.getElementById("fx-custom-stylesheet");
      if (link && !link.getAttribute("href")?.includes(slug ? `novela_slug=${encodeURIComponent(slug)}` : "/api/efectos/custom.css")) {
        actualizarCssEfectosPersonalizados(slug);
      }
    },
  });

  editorWorkbench = new EditorWorkbenchController({
    telemetry,
    onOpenFxProposals: () => fxStudio.abrirModal("propuestas"),
    onRefreshIA: () => {
      settingsModal.cargarEstadoIA();
      fxStudio.cargarCatalogoSilencioso();
    },
  });

  let entityManager = null;

  const dashboard = new DashboardController({
    onOpenNovel: (slug) => app?.abrirNovela(slug),
    onNovelUpdated: (meta) => editorWorkbench.sincronizarMetadataNovela(meta),
    onNovelReset: async (slug, modo) => {
      entityManager?.limpiarSiNovelaAfectada(slug);
      await editorWorkbench.limpiarSiNovelaAfectada(slug, modo);
      if (getCurrentSlug() === slug) await fxStudio.sincronizarNovelaActiva(slug);
    },
    onNovelDeleted: async (slug) => {
      entityManager?.limpiarSiNovelaAfectada(slug);
      await editorWorkbench.limpiarSiNovelaAfectada(slug, "delete");
      if (app?.novelaActual === slug) {
        app.novelaActual = null;
        app.mostrarDashboard();
      }
    },
  });

  app = new AppRouter({
    dashboard,
    editorWorkbench,
    settingsModal,
    onNovelChanged: (slug) => {
      actualizarCssEfectosPersonalizados(slug);
      fxStudio.sincronizarNovelaActiva(slug);
    },
  });

  new EntityModalController({
    getEditorState: () => ({
      slug: editorWorkbench.novelaActual,
      texto: editorWorkbench.rawTextarea?.value,
      nombreCapitulo: editorWorkbench.inputNombreCapitulo?.value,
      novelaData: editorWorkbench.novelaData,
    }),
  });

  const entityProposals = new EntityProposalsManager({
    getCurrentSlug: () => entityManager?.novelaActual || app.novelaActual,
    onApproved: (slug) => entityManager?.cargarEntidades(slug),
  });

  entityManager = new EntityManager({
    getCurrentSlug,
    onEntityChanged: async (slug) => {
      if (editorWorkbench.novelaActual === slug) {
        await editorWorkbench.hotReloadLector();
        if (editorWorkbench.illustrationsModal?.estaAbierto?.()) {
          await editorWorkbench.illustrationsModal.cargarSlots();
        }
      }
    },
    onOpenProposals: (slug) => entityProposals.cargarPropuestas(slug),
  });

  new ScraperUIController({
    telemetry,
    getCurrentSlug,
    onCompleted: (slugDestino) => {
      if (!slugDestino || editorWorkbench.novelaActual === slugDestino) {
        editorWorkbench.inicializarNovela(editorWorkbench.novelaActual || slugDestino);
      }
      dashboard.cargarNovelas();
    },
  });

  // Exposición controlada solo para automatización Playwright E2E existente
  globalThis.app = app;
  globalThis.editorWorkbench = editorWorkbench;
  globalThis.entityManager = entityManager;

  app.iniciar();
  return { app, dashboard, editorWorkbench, entityManager, entityProposals, fxStudio, settingsModal, telemetry };
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => bootstrapStudio());
} else {
  bootstrapStudio();
}
