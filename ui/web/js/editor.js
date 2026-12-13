/**
 * Split-Pane Ingestion Workbench Controller (ES Module Facade).
 * Coordinates chapter editing, LiveReaderController, CompilerPanel, and WebpViewerModal.
 */

import { ejecutarAccionBoton, mostrarToast } from "./dom_utils.js";
import { AuditViewerModal } from "./editor/audit_viewer.js";
import { CompilerPanel } from "./editor/compiler_panel.js";
import { IllustrationsModal } from "./editor/illustrations_modal.js";
import { LiveReaderController } from "./editor/live_reader.js";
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
        this.illustrationsModal.cerrar();
        this.illustrationsModal.resetearBadge();
        this.compilerPanel.actualizarContextoCapitulo(this.novelaActual, null);
      }
    });

    document.getElementById("btn-guardar-crudo")?.addEventListener("click", () => this.guardarCrudo());
    document.getElementById("btn-compilar")?.addEventListener("click", () => this.compilar());
    document.getElementById("btn-puente-web")?.addEventListener("click", () => this.abrirPuenteWeb());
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
    this.selectCapitulo.innerHTML = `<option value="">-- Nuevo Capítulo --</option>`;

    const todos = Array.from(
      new Set([...this.novelaData.capitulos_crudos, ...this.novelaData.capitulos_compilados])
    ).sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" }));

    todos.forEach((cap) => {
      const opt = document.createElement("option");
      opt.value = cap;
      opt.textContent = cap;
      this.selectCapitulo.appendChild(opt);
    });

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
    if (!capitulosExistentes || capitulosExistentes.length === 0) return "capitulo_1";

    const actual = this.inputNombreCapitulo?.value?.trim() || this.capituloActual || "";
    const matchActual = actual.match(/^(.*?)(\d+)$/);
    if (matchActual) {
      const prefix = matchActual[1];
      const digits = matchActual[2];
      const nextNum = parseInt(digits, 10) + 1;
      return `${prefix}${String(nextNum).padStart(digits.length, "0")}`;
    }

    let maxNum = 0;
    let bestPrefix = "capitulo_";
    capitulosExistentes.forEach((cap) => {
      const m = cap.match(/^(.*?)(\d+)$/);
      if (m) {
        const n = parseInt(m[2], 10);
        if (n > maxNum) {
          maxNum = n;
          bestPrefix = m[1];
        }
      }
    });

    return maxNum > 0 ? `${bestPrefix}${maxNum + 1}` : `capitulo_${capitulosExistentes.length + 1}`;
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
    const texto = this.rawTextarea?.value || "";
    const palabras = texto.trim() ? texto.trim().split(/\s+/).length : 0;
    const parrafos = texto.trim() ? texto.split(/\n\s*\n/).filter((p) => p.trim()).length : 0;
    const minutos = palabras === 0 ? 0 : Math.max(1, Math.round(palabras / 200));

    if (this.statPalabras) this.statPalabras.textContent = palabras.toLocaleString();
    if (this.statParrafos) this.statParrafos.textContent = parrafos.toLocaleString();
    if (this.statTiempo) this.statTiempo.textContent = `${minutos} min`;
  }

  async guardarCrudo() {
    const nombre = this.inputNombreCapitulo?.value.trim() || "capitulo_1";
    const texto = this.rawTextarea?.value || "";

    if (!texto.trim()) {
      mostrarToast("El texto crudo está vacío.", "error");
      return;
    }

    try {
      const res = await fetch("/api/capitulos/guardar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          novela_slug: this.novelaActual,
          nombre_capitulo: nombre,
          texto_crudo: texto,
        }),
      });
      if (!res.ok) throw new Error("Fallo al guardar archivo");
      mostrarToast(`Capítulo '${nombre}' guardado exitosamente.`, "success");

      if (this.novelaData && !this.novelaData.capitulos_crudos.includes(nombre)) {
        this.novelaData.capitulos_crudos.push(nombre);
        this.poblarCapitulos();
        if (this.selectCapitulo) this.selectCapitulo.value = nombre;
      }
    } catch (err) {
      mostrarToast(err.message, "error");
    }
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

  async exportarImagenesCapitulo() {
    const nombreCap = this.capituloActual || this.inputNombreCapitulo?.value;
    return await this.webpModal.exportarImagenesCapitulo({
      slug: this.novelaActual,
      nombreCap,
      opcionesUI: this.liveReaderCtrl.obtenerOpcionesUI(),
    });
  }
}
