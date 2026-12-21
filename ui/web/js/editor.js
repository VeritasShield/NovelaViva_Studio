/**
 * Split-Pane Ingestion Workbench Controller (ES Module Facade).
 * Coordinates chapter editing, LiveReaderController, CompilerPanel, and WebpViewerModal.
 */

import { ejecutarAccionBoton, mostrarToast } from "./dom_utils.js";
import { AuditViewerModal } from "./editor/audit_viewer.js";
import {
  actualizarDomEstadisticas,
  calcularSiguienteCapitulo as calcularCapituloSiguiente,
  guardarCapituloCrudo,
  poblarSelectCapitulos,
} from "./editor/chapter_navigator.js";
import { CompilerPanel } from "./editor/compiler_panel.js";
import { IllustrationsModal } from "./editor/illustrations_modal.js";
import { LiveReaderController } from "./editor/live_reader.js";
import { PagePreviewModal } from "./editor/page_preview_modal.js";
import { WebBridgeModal } from "./editor/web_bridge_modal.js";
import { WebpViewerModal } from "./editor/webp_viewer_modal.js";

export class EditorWorkbenchController {
  constructor({ telemetry = null, onOpenFxProposals = null, onRefreshIA = null } = {}) {
    this.novelaActual = null;
    this.novelaData = null;
    this.capituloActual = null;
    this._statsDebounceTimer = null;

    this.liveReaderCtrl = new LiveReaderController({
      onNavigateChapter: (capDestino) => {
        if (!this.novelaActual) return;
        if (this.selectCapitulo) this.selectCapitulo.value = capDestino;
        this.cargarCapitulo(capDestino);
      },
    });
    this.auditViewerModal = new AuditViewerModal();
    this.compilerPanel = new CompilerPanel({
      telemetry,
      onOpenFxProposals,
      onRefreshIA,
      onOpenAudit: (ctx) => this.auditViewerModal.abrir(ctx),
    });
    this.webpModal = new WebpViewerModal();
    this.pagePreviewModal = new PagePreviewModal({
      liveReaderCtrl: this.liveReaderCtrl,
      onExportarWebp: (ctx) => this.exportarImagenesCapitulo(ctx),
    });
    this.illustrationsModal = new IllustrationsModal({
      getContextoActivo: () => ({
        slug: this.novelaActual,
        capitulo: this.capituloActual || this.inputNombreCapitulo?.value?.trim() || null,
      }),
      onCambioIlustraciones: () => this.hotReloadLector(),
    });
    this.webBridgeModal = new WebBridgeModal({
      onCompiledResult: (data, capNombre) => {
        this.compilerPanel.aplicarResultadoCompilacion(this.novelaActual, capNombre, data);
        this.liveReaderCtrl.cargarLectorHtml(this.novelaActual, capNombre);
        if (this.novelaData && !this.novelaData.capitulos_compilados.includes(capNombre)) {
          this.novelaData.capitulos_compilados.push(capNombre);
          this.poblarCapitulos(capNombre);
        }
        this.illustrationsModal.refrescarBadge(this.novelaActual, capNombre);
        onRefreshIA?.();
      },
    });

    this.initElements();
    this.initEventListeners();
  }

  initElements() {
    this.novelaTitulo = document.getElementById("workbench-novela-titulo");
    this.selectCapitulo = document.getElementById("select-capitulo");
    this.inputNombreCapitulo = document.getElementById("input-nombre-capitulo");
    this.rawTextarea = document.getElementById("raw-textarea");
    this.statPalabras = document.getElementById("stat-palabras");
    this.statParrafos = document.getElementById("stat-parrafos");
    this.statTiempo = document.getElementById("stat-tiempo");
    this.btnExportarImagenes = document.getElementById("btn-exportar-imagenes");
  }

  initEventListeners() {
    this.rawTextarea?.addEventListener("input", () => {
      if (this._statsDebounceTimer) clearTimeout(this._statsDebounceTimer);
      this._statsDebounceTimer = setTimeout(() => {
        this._statsDebounceTimer = null;
        this.actualizarEstadisticas();
      }, 150);
    });

    this.selectCapitulo?.addEventListener("change", (e) => {
      const val = e.target.value;
      if (val) {
        this.cargarCapitulo(val);
      } else {
        this.inputNombreCapitulo.value = "capitulo_nuevo";
        this.rawTextarea.value = "";
        this.actualizarEstadisticas();
        this.auditViewerModal.cerrar();
        this.webBridgeModal.cerrar();
        this.pagePreviewModal.cerrar();
        this.illustrationsModal.cerrar();
        this.illustrationsModal.resetearBadge();
        this.compilerPanel.actualizarContextoCapitulo(this.novelaActual, null);
      }
    });

    document.getElementById("btn-guardar-crudo")?.addEventListener("click", () => this.guardarCrudo());
    document.getElementById("btn-compilar")?.addEventListener("click", () => this.compilar());
    document.getElementById("btn-puente-web")?.addEventListener("click", () => this.abrirPuenteWeb());
    document.getElementById("btn-vista-previa-paginas")?.addEventListener("click", () => this.abrirVistaPreviaPaginas());
    document.getElementById("btn-ilustraciones-cap")?.addEventListener("click", () => this.illustrationsModal.abrir());
    document.getElementById("btn-siguiente-capitulo")?.addEventListener("click", () => this.avanzarSiguienteCapitulo());

    this.btnExportarImagenes?.addEventListener("click", () => {
      ejecutarAccionBoton(this.btnExportarImagenes, () => this.exportarImagenesCapitulo(), {
        textoCargando: "⏳ Generando WEBP...",
        mensajeExito: "¡Páginas e imágenes WEBP generadas con éxito!",
      });
    });
  }

  async inicializarNovela(slug) {
    this.novelaActual = slug;
    this.novelaData = null;
    this.capituloActual = null;
    if (this.inputNombreCapitulo) this.inputNombreCapitulo.value = "";
    if (this.rawTextarea) this.rawTextarea.value = "";
    this.auditViewerModal.cerrar();
    this.webBridgeModal.cerrar();
    this.pagePreviewModal.cerrar();
    this.illustrationsModal.cerrar();
    this.illustrationsModal.resetearBadge();
    this.liveReaderCtrl.resetear();
    this.compilerPanel.resetear();
    this.actualizarEstadisticas();

    try {
      const res = await fetch(`/api/novelas/${slug}`);
      if (!res.ok) throw new Error("No se pudo cargar la novela");
      this.novelaData = await res.json();

      if (this.novelaTitulo) {
        const fullTitle = `${this.novelaData.metadata.titulo} (${this.novelaData.metadata.genero})`;
        this.novelaTitulo.textContent = fullTitle;
        this.novelaTitulo.title = fullTitle;
      }

      this.poblarCapitulos();
    } catch (err) {
      mostrarToast(err.message, "error");
    }
  }

  poblarCapitulos(capituloASeleccionar = null) {
    if (!this.selectCapitulo || !this.novelaData) return;
    const todos = poblarSelectCapitulos(
      this.selectCapitulo,
      this.novelaData.capitulos_crudos,
      this.novelaData.capitulos_compilados,
    );

    const objetivo = capituloASeleccionar || this.capituloActual || this.inputNombreCapitulo?.value?.trim() || todos[0];
    if (todos.includes(objetivo)) {
      this.selectCapitulo.value = objetivo;
      this.cargarCapitulo(objetivo);
    } else if (todos.length > 0) {
      this.selectCapitulo.value = todos[0];
      this.cargarCapitulo(todos[0]);
    } else {
      if (this.inputNombreCapitulo) this.inputNombreCapitulo.value = "capitulo_1";
      if (this.rawTextarea) this.rawTextarea.value = "";
      this.actualizarEstadisticas();
    }
  }

  calcularSiguienteCapitulo(capitulosExistentes) {
    const actual = this.inputNombreCapitulo?.value?.trim() || this.capituloActual || "";
    return calcularCapituloSiguiente(capitulosExistentes, actual);
  }

  avanzarSiguienteCapitulo() {
    const todos = this.novelaData
      ? Array.from(new Set([...(this.novelaData.capitulos_crudos || []), ...(this.novelaData.capitulos_compilados || [])]))
      : [];
    const siguiente = this.calcularSiguienteCapitulo(todos);

    if (this.inputNombreCapitulo) this.inputNombreCapitulo.value = siguiente;

    if (this.selectCapitulo) {
      if (todos.includes(siguiente)) {
        this.selectCapitulo.value = siguiente;
        this.cargarCapitulo(siguiente);
      } else {
        this.selectCapitulo.value = "";
        this.capituloActual = siguiente;
        if (this.rawTextarea) this.rawTextarea.value = "";
        this.actualizarEstadisticas();
        this.liveReaderCtrl.resetear();
        this.auditViewerModal.cerrar();
        this.webBridgeModal.cerrar();
        this.pagePreviewModal.cerrar();
        this.illustrationsModal.cerrar();
        this.illustrationsModal.resetearBadge();
        this.compilerPanel.actualizarContextoCapitulo(this.novelaActual, null);
      }
    }
    mostrarToast(`Capítulo listo para redacción: ${siguiente}`, "info");
  }

  async cargarCapitulo(nombre) {
    this.capituloActual = nombre;
    this.auditViewerModal.cerrar();
    this.webBridgeModal.cerrar();
    this.pagePreviewModal.cerrar();
    this.illustrationsModal.cerrar();
    this.illustrationsModal.refrescarBadge(this.novelaActual, nombre);
    this.compilerPanel.actualizarContextoCapitulo(this.novelaActual, nombre);
    if (this.inputNombreCapitulo) this.inputNombreCapitulo.value = nombre;

    let textoCargado = "";
    try {
      const res = await fetch(`/api/capitulos/${this.novelaActual}/crudos/${nombre}`);
      if (res.ok) textoCargado = (await res.json()).texto || "";
    } catch (e) {
      console.warn("Capítulo sin archivo crudo previo.", e);
    }
    if (this.rawTextarea) this.rawTextarea.value = textoCargado;
    this.actualizarEstadisticas();

    if (this.novelaData?.capitulos_compilados?.includes(nombre)) {
      this.liveReaderCtrl.cargarLectorHtml(this.novelaActual, nombre);
    } else {
      this.liveReaderCtrl.resetear();
    }
  }

  actualizarEstadisticas() {
    actualizarDomEstadisticas(this.rawTextarea?.value || "", {
      statPalabras: this.statPalabras,
      statParrafos: this.statParrafos,
      statTiempo: this.statTiempo,
    });
  }

  async guardarCrudo() {
    const nombre = this.inputNombreCapitulo?.value.trim() || "capitulo_1";
    await guardarCapituloCrudo({
      novelaSlug: this.novelaActual,
      nombre,
      texto: this.rawTextarea?.value || "",
      novelaData: this.novelaData,
      onNuevoCrudo: (cap) => {
        this.poblarCapitulos();
        if (this.selectCapitulo) this.selectCapitulo.value = cap;
      },
    });
  }

  async compilar() {
    const nombre = this.inputNombreCapitulo?.value.trim() || "capitulo_1";
    const texto = this.rawTextarea?.value || "";
    await this.compilerPanel.compilar({
      slug: this.novelaActual,
      nombre,
      texto,
      opcionesUI: this.liveReaderCtrl.obtenerOpcionesUI(),
      onCompiled: (capNombre) => {
        this.liveReaderCtrl.cargarLectorHtml(this.novelaActual, capNombre);
        if (this.novelaData && !this.novelaData.capitulos_compilados.includes(capNombre)) {
          this.novelaData.capitulos_compilados.push(capNombre);
          this.poblarCapitulos(capNombre);
        }
        this.illustrationsModal.refrescarBadge(this.novelaActual, capNombre);
      },
    });
  }

  async abrirPuenteWeb() {
    const nombre = this.inputNombreCapitulo?.value.trim() || this.capituloActual || "capitulo_1";
    await this.webBridgeModal.abrir({
      slug: this.novelaActual,
      nombre,
      texto: this.rawTextarea?.value || "",
      opcionesUI: this.liveReaderCtrl.obtenerOpcionesUI(),
    });
  }

  actualizarPreferenciaLector(opts) {
    this.liveReaderCtrl.actualizarPreferenciaLector(opts);
  }

  async hotReloadLector() {
    const nombreCap = this.capituloActual || this.inputNombreCapitulo?.value;
    await this.liveReaderCtrl.hotReloadLector(this.novelaActual, nombreCap);
  }

  async exportarImagenesCapitulo({ slug = null, nombreCap = null } = {}) {
    const slugTarget = slug || this.novelaActual;
    const capTarget = nombreCap || this.capituloActual || this.inputNombreCapitulo?.value?.trim();
    return await this.webpModal.exportarImagenesCapitulo({
      slug: slugTarget,
      nombreCap: capTarget,
      opcionesUI: this.liveReaderCtrl.obtenerOpcionesUI(),
    });
  }

  async abrirVistaPreviaPaginas() {
    const nombreCap = this.capituloActual || this.inputNombreCapitulo?.value?.trim();
    await this.pagePreviewModal.abrir({
      slug: this.novelaActual,
      nombreCap,
    });
  }

  sincronizarMetadataNovela(meta) {
    if (!meta || this.novelaActual !== meta.id) return;
    if (this.novelaData) this.novelaData.metadata = { ...this.novelaData.metadata, ...meta };
    if (this.novelaTitulo) this.novelaTitulo.textContent = this.novelaTitulo.title = `${meta.titulo || meta.id} (${meta.genero || "Fantasía"})`;
  }

  async limpiarSiNovelaAfectada(slug, modo) {
    if (this.novelaActual !== slug) return;
    [this.auditViewerModal, this.webBridgeModal, this.pagePreviewModal, this.illustrationsModal].forEach((m) => m?.cerrar());
    this.illustrationsModal.resetearBadge(); this.liveReaderCtrl.resetear(); this.compilerPanel.resetear();
    if (modo === "delete") {
      this.novelaActual = this.novelaData = this.capituloActual = null;
      if (this.rawTextarea) this.rawTextarea.value = ""; if (this.novelaTitulo) this.novelaTitulo.textContent = "";
      return;
    }
    await this.inicializarNovela(slug);
  }
}
