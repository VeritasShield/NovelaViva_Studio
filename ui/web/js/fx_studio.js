/**
 * NovelaViva Studio - FX Studio Controller (ES Module, Safe DOM).
 * Gestiona el modal de Estudio FX, propuestas de IA y CRUD de disparadores léxicos.
 */

import { crearNodo, limpiarNodo, mostrarToast, sanitizeCssClass } from "./dom_utils.js";
import { FxCatalogView } from "./fx_catalog_view.js";
import { crearTarjetaPropuestaFx, crearTarjetaReglaFx } from "./fx_preview_builder.js";

export class FxStudio {
  constructor() {
    this.catalogView = new FxCatalogView();
    this.btnEstudioFx = document.getElementById("btn-estudio-fx");
    this.modalEstudioFx = document.getElementById("modal-estudio-fx");
    this.btnCerrarModal = document.getElementById("btn-cerrar-modal-fx");
    this.badgePendientes = document.getElementById("badge-fx-pendientes");

    this.tabPropuestas = document.getElementById("tab-fx-propuestas");
    this.tabCatalogo = document.getElementById("tab-fx-catalogo");
    this.tabDisparadores = document.getElementById("tab-fx-disparadores");

    this.panelPropuestas = document.getElementById("panel-fx-propuestas");
    this.panelCatalogo = document.getElementById("panel-fx-catalogo");
    this.panelDisparadores = document.getElementById("panel-fx-disparadores");

    this.catalogoActual = null;
    this.clasesPersonalizadasActivas = new Set();

    this.initEventListeners();
    this.cargarCatalogoSilencioso();
  }

  initEventListeners() {
    this.btnEstudioFx?.addEventListener("click", () => this.abrirModal());
    this.btnCerrarModal?.addEventListener("click", () => this.cerrarModal());

    this.tabPropuestas?.addEventListener("click", () => this.cambiarTab("propuestas"));
    this.tabCatalogo?.addEventListener("click", () => this.cambiarTab("catalogo"));
    this.tabDisparadores?.addEventListener("click", () => this.cambiarTab("disparadores"));

    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.modalEstudioFx?.classList.contains("active")) {
        this.cerrarModal();
      }
    });

    document.getElementById("input-buscar-reglas-fx")?.addEventListener("input", (e) => {
      this.filtrarDisparadores(e.target.value.toLowerCase().trim());
    });

    document.getElementById("btn-guardar-regla-manual")?.addEventListener("click", () => {
      this.guardarReglaManual();
    });

    this.modalEstudioFx?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-fx-action]");
      if (!btn) return;
      const action = btn.getAttribute("data-fx-action");
      const id = btn.getAttribute("data-fx-id");
      if (!id) return;
      if (action === "descartar-propuesta") this.descartarPropuesta(id);
      else if (action === "aprobar-propuesta") this.aprobarPropuesta(id);
      else if (action === "eliminar-regla") this.eliminarRegla(id);
    });
  }

  abrirModal(tab = "propuestas") {
    if (!this.modalEstudioFx) return;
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

  recargarHojaEstilosCustom() {
    const link = document.getElementById("fx-custom-stylesheet");
    if (link) {
      link.setAttribute("href", `/api/efectos/custom.css?t=${Date.now()}`);
    }
  }

  async cargarCatalogoSilencioso() {
    try {
      const res = await fetch("/api/efectos/catalogo");
      if (!res.ok) return;
      const data = await res.json();
      this.catalogoActual = data;
      this._registrarClasesPersonalizadas(data);
      this.actualizarBadgePendientes(data.conteo_pendientes || 0);
    } catch (e) {
      console.warn("No se pudo pre-cargar catálogo de FX:", e);
    }
  }

  async cargarCatalogo() {
    try {
      const res = await fetch("/api/efectos/catalogo");
      if (!res.ok) throw new Error("Error al obtener catálogo de efectos.");
      const data = await res.json();
      this.catalogoActual = data;
      this._registrarClasesPersonalizadas(data);
      this.recargarHojaEstilosCustom();
      this.actualizarBadgePendientes(data.conteo_pendientes || 0);

      this.renderizarPropuestas(data.propuestas_pendientes || []);
      const contenedorCat = document.getElementById("fx-catalogo-container");
      if (contenedorCat) {
        this.catalogView.renderizar(
          contenedorCat,
          data.estilos_dinamicos_atomicos || [],
          data.capas_motor || {},
          this.clasesPersonalizadasActivas,
        );
      }
      this.renderizarDisparadores(data.reglas_combinadas || []);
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

  renderizarPropuestas(propuestas) {
    const contenedor = document.getElementById("fx-propuestas-container");
    if (!contenedor) return;
    limpiarNodo(contenedor);

    if (!propuestas || propuestas.length === 0) {
      contenedor.appendChild(crearNodo("div", { className: "fx-empty-state" }, [
        crearNodo("div", { className: "fx-empty-icon", text: "📥✨" }),
        crearNodo("h4", { className: "fx-empty-title", text: "No hay propuestas pendientes de IA" }),
        crearNodo("p", {
          className: "fx-empty-desc",
          text: "Cuando Gemini compile capítulos con nuevas escenas climáticas, podrá proponer automáticamente nuevos estilos dinámicos (⟦PROPUESTA_FX:...⟧) para tu aprobación aquí.",
        }),
      ]));
      return;
    }

    const grid = crearNodo("div", { className: "fx-grid" });
    propuestas.forEach((p) => grid.appendChild(crearTarjetaPropuestaFx(p, this.clasesPersonalizadasActivas)));
    contenedor.appendChild(grid);
  }

  renderizarDisparadores(reglas) {
    const contenedor = document.getElementById("fx-disparadores-container");
    if (!contenedor) return;
    limpiarNodo(contenedor);
    if (!reglas || reglas.length === 0) {
      contenedor.appendChild(crearNodo("div", { className: "fx-empty-state", text: "No hay reglas activas configuradas." }));
      return;
    }

    const lista = crearNodo("div", { className: "fx-rules-list" });
    reglas.forEach((r) => lista.appendChild(crearTarjetaReglaFx(r, this.clasesPersonalizadasActivas)));
    contenedor.appendChild(lista);
  }

  filtrarDisparadores(query) {
    document.querySelectorAll(".regla-item").forEach((el) => {
      const s = el.getAttribute("data-search") || "";
      el.classList.toggle("hidden", Boolean(query && !s.includes(query)));
    });
  }

  async aprobarPropuesta(id) {
    try {
      const res = await fetch(`/api/efectos/propuestas/${encodeURIComponent(id)}/aprobar`, { method: "POST" });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Error al aprobar propuesta.");
      }
      const data = await res.json();
      mostrarToast(`✓ ${data.mensaje}`, "success");
      await this.cargarCatalogo();
    } catch (err) {
      mostrarToast(`Error: ${err.message}`, "error");
    }
  }

  async descartarPropuesta(id) {
    try {
      const res = await fetch(`/api/efectos/propuestas/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Error al descartar propuesta.");
      }
      mostrarToast(`✕ Propuesta '${id}' descartada.`, "info");
      await this.cargarCatalogo();
    } catch (err) {
      mostrarToast(`Error: ${err.message}`, "error");
    }
  }

  async eliminarRegla(id) {
    if (!confirm(`¿Eliminar la regla de efecto '${id}' del léxico global?`)) return;
    try {
      const res = await fetch(`/api/efectos/regla/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Error al eliminar regla.");
      }
      mostrarToast(`Regla '${id}' eliminada.`, "info");
      await this.cargarCatalogo();
    } catch (err) {
      mostrarToast(`Error: ${err.message}`, "error");
    }
  }

  async guardarReglaManual() {
    const inputId = document.getElementById("input-regla-id");
    const inputClases = document.getElementById("input-regla-clases");
    const inputFrases = document.getElementById("input-regla-frases");
    const inputContexto = document.getElementById("input-regla-contexto");
    const checkGrito = document.getElementById("check-regla-grito");

    const id = inputId?.value.trim().toLowerCase().replace(/[^a-z0-9_-]/g, "_");
    if (!id) {
      mostrarToast("El ID del efecto es obligatorio.", "error");
      return;
    }

    const clasesStr = inputClases?.value.trim() || `fx-${id}`;
    const clases = clasesStr.split(/[,\s]+/).filter(Boolean);
    const frases = (inputFrases?.value || "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
    const contexto = (inputContexto?.value || "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);

    const payload = {
      id_efecto: id,
      clases_aplicar: clases,
      frases_o_palabras_dialogo: frases,
      contexto_previo_requerido: contexto,
      sumar_grito_si_exclamacion: !!checkGrito?.checked,
    };

    try {
      const res = await fetch("/api/efectos/regla", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Error al guardar regla.");
      }
      mostrarToast(`Regla '${id}' guardada con éxito.`, "success");
      if (inputId) inputId.value = "";
      if (inputClases) inputClases.value = "";
      if (inputFrases) inputFrases.value = "";
      if (inputContexto) inputContexto.value = "";
      if (checkGrito) checkGrito.checked = false;
      await this.cargarCatalogo();
    } catch (err) {
      mostrarToast(`Error: ${err.message}`, "error");
    }
  }
}
