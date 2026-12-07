/**
 * NovelaViva Studio - FX Studio Controller (ES Module).
 * Gestiona el modal de Estudio FX, propuestas de IA y CRUD de disparadores léxicos.
 */

import { escapeHtml, mostrarToast, sanitizeCssClass } from "./dom_utils.js";
import { FxCatalogView } from "./fx_catalog_view.js";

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
    const tabs = [this.tabPropuestas, this.tabCatalogo, this.tabDisparadores];
    const panels = [this.panelPropuestas, this.panelCatalogo, this.panelDisparadores];

    tabs.forEach((t) => t?.classList.remove("active"));
    panels.forEach((p) => { if (p) p.style.display = "none"; });

    if (tab === "propuestas") {
      this.tabPropuestas?.classList.add("active");
      if (this.panelPropuestas) this.panelPropuestas.style.display = "block";
    } else if (tab === "catalogo") {
      this.tabCatalogo?.classList.add("active");
      if (this.panelCatalogo) this.panelCatalogo.style.display = "block";
    } else if (tab === "disparadores") {
      this.tabDisparadores?.classList.add("active");
      if (this.panelDisparadores) this.panelDisparadores.style.display = "block";
    }
  }

  async cargarCatalogoSilencioso() {
    try {
      const res = await fetch("/api/efectos/catalogo");
      if (!res.ok) return;
      const data = await res.json();
      this.catalogoActual = data;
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
      this.actualizarBadgePendientes(data.conteo_pendientes || 0);

      this.renderizarPropuestas(data.propuestas_pendientes || []);
      const contenedorCat = document.getElementById("fx-catalogo-container");
      if (contenedorCat) {
        this.catalogView.renderizar(contenedorCat, data.estilos_dinamicos_atomicos || [], data.capas_motor || {});
      }
      this.renderizarDisparadores(data.reglas_combinadas || []);
    } catch (err) {
      mostrarToast(`Error al cargar Estudio FX: ${err.message}`, "error");
    }
  }

  actualizarBadgePendientes(conteo) {
    if (!this.badgePendientes) return;
    if (conteo > 0) {
      this.badgePendientes.textContent = conteo;
      this.badgePendientes.style.display = "inline-flex";
    } else {
      this.badgePendientes.textContent = "0";
      this.badgePendientes.style.display = "none";
    }

    const tabBadge = document.getElementById("tab-badge-propuestas");
    if (tabBadge) {
      tabBadge.textContent = conteo;
      tabBadge.style.display = conteo > 0 ? "inline-flex" : "none";
    }
  }

  renderizarPropuestas(propuestas) {
    const contenedor = document.getElementById("fx-propuestas-container");
    if (!contenedor) return;

    if (!propuestas || propuestas.length === 0) {
      contenedor.innerHTML = `
        <div style="text-align: center; padding: 3rem 1.5rem; color: var(--text-dim);">
          <div style="font-size: 2.2rem; margin-bottom: 0.75rem;">📥✨</div>
          <h4 style="color: var(--text-main); margin-bottom: 0.5rem;">No hay propuestas pendientes de IA</h4>
          <p style="font-size: 0.85rem; max-width: 480px; margin: 0 auto; line-height: 1.5;">
            Cuando Gemini compile capítulos con nuevas escenas climáticas, podrá proponer automáticamente nuevos estilos dinámicos (<code>⟦PROPUESTA_FX:...⟧</code>) para tu aprobación aquí.
          </p>
        </div>`;
      return;
    }

    let html = `<div class="fx-grid">`;
    propuestas.forEach((p) => {
      const idRaw = p.id_efecto || "efecto_personalizado";
      const idEsc = escapeHtml(idRaw);
      const clases = sanitizeCssClass(Array.isArray(p.clases_aplicar) ? p.clases_aplicar.join(" ") : `fx-${idRaw}`, "fx-dinamico");
      const frases = escapeHtml(Array.isArray(p.frases_o_palabras_dialogo) && p.frases_o_palabras_dialogo.length > 0
        ? p.frases_o_palabras_dialogo.slice(0, 5).join(", ")
        : (Array.isArray(p.palabras_gatillo) ? p.palabras_gatillo.slice(0, 5).join(", ") : ""));
      const contexto = escapeHtml(Array.isArray(p.contexto_previo_requerido) && p.contexto_previo_requerido.length > 0
        ? p.contexto_previo_requerido.slice(0, 5).join(", ")
        : (typeof p.contexto_requerido === "string" ? p.contexto_requerido : (Array.isArray(p.contexto_requerido) ? p.contexto_requerido.join(", ") : "")));
      const muestra = escapeHtml(p.muestra || "¡El poder despierta en la oscuridad!");

      html += `<div class="fx-card">
        <div style="display: flex; justify-content: space-between; align-items: flex-start;">
          <div>
            <span class="fx-proposal-badge">PROPUESTA IA</span>
            <h4 style="color: var(--accent-gold); margin: 0.35rem 0 0.15rem 0; font-family: var(--font-epic); font-size: 1rem;">${idEsc}</h4>
            <small style="color: var(--text-dim); font-family: var(--font-mono); font-size: 0.72rem;">Clase: .${escapeHtml(clases)}</small>
          </div>
        </div>
        <div class="fx-preview-box"><span class="fx-dinamico ${clases}">${muestra}</span></div>
        <div style="font-size: 0.75rem; color: var(--text-dim); display: flex; flex-direction: column; gap: 0.25rem;">
          ${frases ? `<div><strong style="color: var(--text-main);">Disparadores:</strong> ${frases}</div>` : ""}
          ${contexto ? `<div><strong style="color: var(--text-main);">Contexto:</strong> ${contexto}</div>` : ""}
        </div>
        <div style="display: flex; gap: 0.5rem; margin-top: auto; padding-top: 0.5rem; border-top: 1px solid rgba(255, 255, 255, 0.08);">
          <button class="btn btn-secondary" data-fx-action="descartar-propuesta" data-fx-id="${idEsc}" style="flex: 1; padding: 0.35rem 0.6rem; font-size: 0.75rem; color: var(--accent-crimson);">✕ Descartar</button>
          <button class="btn btn-primary" data-fx-action="aprobar-propuesta" data-fx-id="${idEsc}" style="flex: 1; padding: 0.35rem 0.6rem; font-size: 0.75rem;">✓ Aprobar</button>
        </div>
      </div>`;
    });
    contenedor.innerHTML = `${html}</div>`;
  }

  renderizarDisparadores(reglas) {
    const contenedor = document.getElementById("fx-disparadores-container");
    if (!contenedor) return;
    if (!reglas || reglas.length === 0) {
      contenedor.innerHTML = `<div style="text-align: center; padding: 2rem; color: var(--text-dim);">No hay reglas activas configuradas.</div>`;
      return;
    }

    let html = `<div style="display: flex; flex-direction: column; gap: 0.75rem;">`;
    reglas.forEach((r) => {
      const idRaw = String(r.id_efecto || "");
      const idEsc = escapeHtml(idRaw);
      const clasesRaw = Array.isArray(r.clases_aplicar) ? r.clases_aplicar.join(", ") : "";
      const frasesRaw = Array.isArray(r.frases_o_palabras_dialogo) ? r.frases_o_palabras_dialogo.join(", ") : "";
      const ctxRaw = Array.isArray(r.contexto_previo_requerido) ? r.contexto_previo_requerido.join(", ") : "";
      const searchStr = escapeHtml(`${idRaw.toLowerCase()} ${frasesRaw.toLowerCase()} ${ctxRaw.toLowerCase()}`);

      html += `<div class="fx-card regla-item" data-id="${idEsc}" data-search="${searchStr}">
        <div style="display: flex; justify-content: space-between; align-items: center;">
          <div style="display: flex; align-items: center; gap: 0.5rem;">
            <strong style="color: var(--accent-gold); font-size: 0.95rem;">${idEsc}</strong>
            <span class="fx-chip-tag">Clases: ${escapeHtml(clasesRaw)}</span>
            ${r.sumar_grito_si_exclamacion ? '<span class="fx-chip-tag" style="color: var(--accent-amber);">+grito en «!»</span>' : ""}
          </div>
          <button class="btn btn-secondary" data-fx-action="eliminar-regla" data-fx-id="${idEsc}" style="padding: 0.2rem 0.5rem; font-size: 0.72rem; color: var(--accent-crimson);">🗑️ Eliminar</button>
        </div>
        <div style="font-size: 0.78rem; color: var(--text-dim); display: flex; flex-direction: column; gap: 0.25rem;">
          <div><strong style="color: var(--text-main);">Disparadores:</strong> ${escapeHtml(frasesRaw) || "—"}</div>
          <div><strong style="color: var(--text-main);">Contexto requerido:</strong> ${escapeHtml(ctxRaw) || "—"}</div>
        </div>
      </div>`;
    });
    contenedor.innerHTML = `${html}</div>`;
  }

  filtrarDisparadores(query) {
    document.querySelectorAll(".regla-item").forEach((el) => {
      const s = el.getAttribute("data-search") || "";
      el.style.display = !query || s.includes(query) ? "flex" : "none";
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
