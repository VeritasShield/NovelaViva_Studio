/**
 * NovelaViva Studio - FX Studio Controller (ES Module, Safe DOM).
 * Gestiona Estudio FX aislado por novela, modo etiqueta/automatico, alcance Global/Legado y recarga CSS.
 */

import { crearNodo, limpiarNodo, mostrarToast, sanitizeCssClass } from "./dom_utils.js";
import { FxCatalogView } from "./fx_catalog_view.js";
import { crearTarjetaPropuestaFx, crearTarjetaReglaFx } from "./fx_preview_builder.js";
import {
  aprobarPropuestaFxApi,
  asignarLegadoNovelaFxApi,
  cambiarModoReglaFxApi,
  construirUrlCustomCss,
  descartarPropuestaFxApi,
  eliminarReglaFxApi,
  fetchCatalogoFx,
  guardarReglaFxApi,
  leerPayloadReglaManual,
  limpiarFormularioReglaManual,
  promoverReglaGlobalFxApi,
} from "./fx_studio_api.js";

export class FxStudio {
  constructor({ getCurrentSlug = null, onCssUpdated = null } = {}) {
    this.getCurrentSlug = getCurrentSlug;
    this.onCssUpdated = onCssUpdated;
    this.catalogView = new FxCatalogView();
    this.btnEstudioFx = document.getElementById("btn-estudio-fx");
    this.modalEstudioFx = document.getElementById("modal-estudio-fx");
    this.btnCerrarModal = document.getElementById("btn-cerrar-modal-fx");
    this.badgePendientes = document.getElementById("badge-fx-pendientes");
    this.scopeIndicator = document.getElementById("fx-scope-indicator");

    this.tabPropuestas = document.getElementById("tab-fx-propuestas");
    this.tabCatalogo = document.getElementById("tab-fx-catalogo");
    this.tabDisparadores = document.getElementById("tab-fx-disparadores");
    this.panelPropuestas = document.getElementById("panel-fx-propuestas");
    this.panelCatalogo = document.getElementById("panel-fx-catalogo");
    this.panelDisparadores = document.getElementById("panel-fx-disparadores");

    this.catalogoActual = null;
    this.clasesPersonalizadasActivas = new Set();
    this.filtroAlcance = "todos";
    this.filtroTexto = "";

    this.initEventListeners();
    this.cargarCatalogoSilencioso();
  }

  obtenerSlugActivo() {
    const slug = typeof this.getCurrentSlug === "function" ? this.getCurrentSlug() : null;
    return slug && String(slug).trim() ? String(slug).trim() : null;
  }

  actualizarIndicadorAlcance(slug = this.obtenerSlugActivo()) {
    if (this.scopeIndicator) {
      this.scopeIndicator.textContent = slug ? `📖 Novela: ${slug}` : "🌐 Vista Global";
      this.scopeIndicator.classList.toggle("fx-chip-novela", Boolean(slug));
      this.scopeIndicator.classList.toggle("fx-chip-global", !slug);
    }
    const selAlc = document.getElementById("select-regla-alcance");
    if (selAlc) {
      const optNov = selAlc.querySelector('option[value="novela"]');
      if (optNov) optNov.disabled = !slug;
      if (!slug && selAlc.value === "novela") selAlc.value = "global";
    }
  }

  initEventListeners() {
    this.btnEstudioFx?.addEventListener("click", () => this.abrirModal());
    this.btnCerrarModal?.addEventListener("click", () => this.cerrarModal());

    this.tabPropuestas?.addEventListener("click", () => this.cambiarTab("propuestas"));
    this.tabCatalogo?.addEventListener("click", () => this.cambiarTab("catalogo"));
    this.tabDisparadores?.addEventListener("click", () => this.cambiarTab("disparadores"));

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.modalEstudioFx?.classList.contains("active")) {
        this.cerrarModal();
      }
    });

    document.getElementById("input-buscar-reglas-fx")?.addEventListener("input", (e) => {
      this.filtroTexto = String(e.target.value || "").toLowerCase().trim();
      this.aplicarFiltrosDisparadores();
    });

    document.getElementById("btn-guardar-regla-manual")?.addEventListener("click", () => {
      this.guardarReglaManual();
    });

    this.modalEstudioFx?.addEventListener("click", (e) => {
      const btnScope = e.target.closest("[data-fx-scope-filter]");
      if (btnScope) {
        this.seleccionarFiltroAlcance(btnScope.getAttribute("data-fx-scope-filter") || "todos");
        return;
      }
      const btn = e.target.closest("[data-fx-action]");
      if (!btn) return;
      const action = btn.getAttribute("data-fx-action");
      const id = btn.getAttribute("data-fx-id");
      if (!id) return;
      const alcance = btn.getAttribute("data-fx-alcance") || null;
      const modo = btn.getAttribute("data-fx-modo") || "etiqueta";
      if (action === "descartar-propuesta") this.descartarPropuesta(id);
      else if (action === "aprobar-propuesta") this.aprobarPropuesta(id);
      else if (action === "toggle-modo-regla") this.cambiarModoRegla(id, modo, alcance);
      else if (action === "promover-regla") this.promoverRegla(id);
      else if (action === "asignar-legado") this.asignarLegadoANovela(id);
      else if (action === "eliminar-regla") this.eliminarRegla(id, alcance);
    });
  }

  seleccionarFiltroAlcance(filtro) {
    this.filtroAlcance = filtro || "todos";
    document.querySelectorAll("[data-fx-scope-filter]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-fx-scope-filter") === this.filtroAlcance);
    });
    this.aplicarFiltrosDisparadores();
  }

  abrirModal(tab = "propuestas") {
    if (!this.modalEstudioFx) return;
    this.actualizarIndicadorAlcance();
    this.modalEstudioFx.classList.add("active");
    this.cambiarTab(tab);
    this.cargarCatalogo();
  }

  cerrarModal() {
    this.modalEstudioFx?.classList.remove("active");
  }

  cambiarTab(tab) {
    const mapa = {
      propuestas: [this.tabPropuestas, this.panelPropuestas],
      catalogo: [this.tabCatalogo, this.panelCatalogo],
      disparadores: [this.tabDisparadores, this.panelDisparadores],
    };
    Object.entries(mapa).forEach(([clave, [btn, panel]]) => {
      const activo = clave === tab;
      btn?.classList.toggle("active", activo);
      panel?.classList.toggle("hidden", !activo);
    });
  }

  _registrarClasesPersonalizadas(data) {
    const conjunto = new Set();
    for (const col of [data?.reglas_combinadas, data?.propuestas_pendientes]) {
      if (!Array.isArray(col)) continue;
      for (const item of col) {
        const lista = Array.isArray(item?.clases_aplicar) ? item.clases_aplicar : [];
        for (const cls of lista) {
          const limpia = sanitizeCssClass(String(cls || ""), "");
          if (limpia) conjunto.add(limpia);
        }
      }
    }
    this.clasesPersonalizadasActivas = conjunto;
  }

  recargarHojaEstilosCustom(slugOverride = undefined) {
    const slug = slugOverride === undefined ? this.obtenerSlugActivo() : slugOverride;
    const link = document.getElementById("fx-custom-stylesheet");
    if (link) link.setAttribute("href", construirUrlCustomCss(slug));
    this.onCssUpdated?.(slug);
  }

  async sincronizarNovelaActiva(slug = null) {
    this.actualizarIndicadorAlcance(slug);
    this.recargarHojaEstilosCustom(slug);
    await this.cargarCatalogoSilencioso(slug);
  }

  async cargarCatalogoSilencioso(slugOverride = undefined) {
    const slug = slugOverride === undefined ? this.obtenerSlugActivo() : slugOverride;
    try {
      const data = await fetchCatalogoFx(slug);
      this.catalogoActual = data;
      this._registrarClasesPersonalizadas(data);
      this.actualizarBadgePendientes(data.conteo_pendientes || 0);
    } catch (e) {
      console.warn("No se pudo pre-cargar catálogo de FX:", e);
    }
  }

  async cargarCatalogo() {
    const slug = this.obtenerSlugActivo();
    this.actualizarIndicadorAlcance(slug);
    try {
      const data = await fetchCatalogoFx(slug);
      this.catalogoActual = data;
      this._registrarClasesPersonalizadas(data);
      this.recargarHojaEstilosCustom(slug);
      this.actualizarBadgePendientes(data.conteo_pendientes || 0);

      this.renderizarPropuestas(data.propuestas_pendientes || [], slug);
      const contenedorCat = document.getElementById("fx-catalogo-container");
      if (contenedorCat) {
        this.catalogView.renderizar(
          contenedorCat,
          data.estilos_dinamicos_atomicos || [],
          data.capas_motor || {},
          this.clasesPersonalizadasActivas,
        );
      }
      this.renderizarDisparadores(data.reglas_combinadas || [], slug);
    } catch (err) {
      mostrarToast(`Error al cargar Estudio FX: ${err.message}`, "error");
    }
  }

  actualizarBadgePendientes(conteo) {
    const val = Number(conteo) || 0;
    if (this.badgePendientes) {
      this.badgePendientes.textContent = String(val);
      this.badgePendientes.classList.toggle("hidden", val <= 0);
    }
    const tabBadge = document.getElementById("tab-badge-propuestas");
    if (tabBadge) {
      tabBadge.textContent = String(val);
      tabBadge.classList.toggle("hidden", val <= 0);
    }
  }

  renderizarPropuestas(propuestas, novelaActiva = this.obtenerSlugActivo()) {
    const contenedor = document.getElementById("fx-propuestas-container");
    if (!contenedor) return;
    limpiarNodo(contenedor);
    if (!propuestas || propuestas.length === 0) {
      contenedor.appendChild(crearNodo("div", { className: "fx-empty-state" }, [
        crearNodo("div", { className: "fx-empty-icon", text: "📥✨" }),
        crearNodo("h4", { className: "fx-empty-title", text: "No hay propuestas pendientes de IA" }),
        crearNodo("p", {
          className: "fx-empty-desc",
          text: "Las nuevas propuestas ⟦PROPUESTA_FX:...⟧ se aíslan por novela y se aprueban en modo etiqueta por defecto.",
        }),
      ]));
      return;
    }
    const grid = crearNodo("div", { className: "fx-grid" });
    propuestas.forEach((p) => grid.appendChild(crearTarjetaPropuestaFx(p, this.clasesPersonalizadasActivas, { novelaActiva })));
    contenedor.appendChild(grid);
  }

  renderizarDisparadores(reglas, novelaActiva = this.obtenerSlugActivo()) {
    const contenedor = document.getElementById("fx-disparadores-container");
    if (!contenedor) return;
    limpiarNodo(contenedor);
    if (!reglas || reglas.length === 0) {
      contenedor.appendChild(crearNodo("div", { className: "fx-empty-state", text: "No hay reglas activas configuradas." }));
      return;
    }
    const lista = crearNodo("div", { className: "fx-rules-list" });
    reglas.forEach((r) => lista.appendChild(crearTarjetaReglaFx(r, this.clasesPersonalizadasActivas, { novelaActiva })));
    contenedor.appendChild(lista);
    this.aplicarFiltrosDisparadores();
  }

  aplicarFiltrosDisparadores() {
    document.querySelectorAll(".regla-item").forEach((el) => {
      const s = el.getAttribute("data-search") || "";
      const alc = el.getAttribute("data-alcance") || "base";
      const matchTxt = !this.filtroTexto || s.includes(this.filtroTexto);
      const matchAlc = this.filtroAlcance === "todos" || alc === this.filtroAlcance;
      el.classList.toggle("hidden", !(matchTxt && matchAlc));
    });
  }

  async _ejecutarMutacion(fn, msgOk = null, tipoOk = "success") {
    try {
      const data = await fn();
      if (msgOk || data?.mensaje) mostrarToast(msgOk || data.mensaje, tipoOk);
      await this.cargarCatalogo();
    } catch (err) {
      mostrarToast(`Error: ${err.message}`, "error");
    }
  }

  async aprobarPropuesta(id) {
    const slug = this.obtenerSlugActivo();
    await this._ejecutarMutacion(() => aprobarPropuestaFxApi(id, slug, { modo_aplicacion: "etiqueta" }), null, "success");
  }

  async descartarPropuesta(id) {
    const slug = this.obtenerSlugActivo();
    await this._ejecutarMutacion(() => descartarPropuestaFxApi(id, slug), `✕ Propuesta '${id}' descartada.`, "info");
  }

  async cambiarModoRegla(id, modoAplicacion, alcance) {
    const slug = this.obtenerSlugActivo();
    await this._ejecutarMutacion(() => cambiarModoReglaFxApi(id, modoAplicacion, alcance, slug), null, "info");
  }

  async promoverRegla(id) {
    const slug = this.obtenerSlugActivo();
    await this._ejecutarMutacion(() => promoverReglaGlobalFxApi(id, slug), null, "success");
  }

  async asignarLegadoANovela(id) {
    const slug = this.obtenerSlugActivo();
    if (!slug) {
      mostrarToast("Abre una novela para asignar esta regla legado.", "warning");
      return;
    }
    await this._ejecutarMutacion(() => asignarLegadoNovelaFxApi(id, slug), null, "success");
  }

  async eliminarRegla(id, alcance = null) {
    const destino = alcance === "novela" ? "la novela actual" : "el léxico de usuario";
    if (!confirm(`¿Eliminar la regla de efecto '${id}' de ${destino}?`)) return;
    const slug = this.obtenerSlugActivo();
    await this._ejecutarMutacion(() => eliminarReglaFxApi(id, alcance, slug), `Regla '${id}' eliminada.`, "info");
  }

  async guardarReglaManual() {
    const slug = this.obtenerSlugActivo();
    const payload = leerPayloadReglaManual(slug);
    if (!payload) {
      mostrarToast("El ID del efecto es obligatorio.", "error");
      return;
    }
    await this._ejecutarMutacion(async () => {
      await guardarReglaFxApi(payload, slug);
      limpiarFormularioReglaManual();
      return { mensaje: `Regla '${payload.id_efecto}' guardada (${payload.alcance}, ${payload.modo_aplicacion}).` };
    }, null, "success");
  }
}
