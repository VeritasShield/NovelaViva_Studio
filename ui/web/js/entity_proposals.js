/**
 * NovelaViva Studio - Entity Proposals Controller (UI Layer, ES Module).
 */

import { escapeHtml, mostrarToast, sanitizeCssColor } from "./dom_utils.js";

export class EntityProposalsManager {
  constructor({ getCurrentSlug = null, onApproved = null } = {}) {
    this.getCurrentSlug = getCurrentSlug;
    this.onApproved = onApproved;
    this.tabPropuestas = document.getElementById("tab-btn-propuestas");
    this.badgePropuestas = document.getElementById("badge-propuestas-entidades");
    this.contenedor = document.getElementById("entidades-propuestas-container");

    this.novelaActual = null;
    this.propuestasActuales = [];

    this.initEventListeners();
  }

  initEventListeners() {
    this.tabPropuestas?.addEventListener("click", () => this.activarTab());

    this.contenedor?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-proposal-action]");
      if (!btn) return;
      const action = btn.getAttribute("data-proposal-action");
      const entityId = btn.getAttribute("data-entity-id");
      if (action === "purgar") {
        this.purgarTodas();
      } else if (action === "descartar" && entityId) {
        this.descartarPropuesta(entityId);
      } else if (action === "aprobar" && entityId) {
        this.aprobarPropuesta(entityId);
      }
    });
  }

  activarTab() {
    const tabs = ["tab-btn-personajes", "tab-btn-sitios", "tab-btn-cajas", "tab-btn-propuestas"];
    tabs.forEach((id) => document.getElementById(id)?.classList.remove("active"));
    this.tabPropuestas?.classList.add("active");

    const contentBox = document.getElementById("gestor-tab-content");
    if (contentBox) contentBox.style.display = "none";

    const panelPropuestas = document.getElementById("panel-gestor-propuestas");
    if (panelPropuestas) panelPropuestas.style.display = "block";

    const slug = this.novelaActual || this.getCurrentSlug?.();
    if (slug) {
      this.cargarPropuestas(slug);
    } else if (this.propuestasActuales && this.propuestasActuales.length > 0) {
      this.renderizarPropuestas(this.propuestasActuales);
    }
  }

  async cargarPropuestas(novelaSlug) {
    if (!novelaSlug) return;
    this.novelaActual = novelaSlug;

    try {
      const res = await fetch(`/api/entidades/propuestas/${encodeURIComponent(novelaSlug)}`);
      if (!res.ok) return;
      const data = await res.json();
      this.propuestasActuales = data.propuestas || [];
      this.actualizarBadge(data.conteo_pendientes || 0);

      const panel = document.getElementById("panel-gestor-propuestas");
      if (panel && panel.style.display !== "none") {
        this.renderizarPropuestas(this.propuestasActuales);
      }
    } catch (err) {
      console.warn("No se pudieron cargar propuestas de entidades:", err);
    }
  }

  actualizarBadge(conteo) {
    if (!this.badgePropuestas) return;
    if (conteo > 0) {
      this.badgePropuestas.textContent = conteo;
      this.badgePropuestas.style.display = "inline-flex";
    } else {
      this.badgePropuestas.textContent = "0";
      this.badgePropuestas.style.display = "none";
    }
  }

  renderizarPropuestas(propuestas) {
    if (!this.contenedor) return;

    if (!propuestas || propuestas.length === 0) {
      this.contenedor.innerHTML = `
        <div style="text-align: center; padding: 3rem 1.5rem; color: var(--text-dim);">
          <div style="font-size: 2.2rem; margin-bottom: 0.75rem;">📥✨</div>
          <h4 style="color: var(--text-main); margin-bottom: 0.5rem;">No hay propuestas de entidades pendientes</h4>
          <p style="font-size: 0.85rem; max-width: 480px; margin: 0 auto; line-height: 1.5;">
            Cuando Gemini detecte nuevos personajes o escenarios durante la traducción o el escaneo, aparecerán aquí con su paleta cromática y arquetipo para tu aprobación quirúrgica.
          </p>
        </div>
      `;
      return;
    }

    let html = `
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 1.25rem;">
        <span style="font-size: 0.85rem; color: var(--text-dim);">
          Se encontraron <strong style="color: var(--accent-gold);">${propuestas.length}</strong> propuestas emitidas por IA:
        </span>
        <button class="btn btn-secondary" data-proposal-action="purgar" style="font-size: 0.75rem; padding: 0.25rem 0.6rem; color: var(--accent-crimson);">
          🗑️ Descartar Todas
        </button>
      </div>
      <div class="fx-grid">
    `;

    propuestas.forEach((p) => {
      const id = p.id || "nueva_entidad";
      const idEsc = escapeHtml(id);
      const tipo = escapeHtml((p.tipo || "personaje").toUpperCase());
      const nom = escapeHtml(p.nombre_mostrar || id);
      const emoji = escapeHtml(p.emoji || (p.tipo === "sitio" ? "🏛️" : "👤"));
      const colTxt = sanitizeCssColor(p.color_texto, "#93c5fd");
      const colBg = sanitizeCssColor(p.color_fondo, "rgba(30, 58, 138, 0.45)");
      const colBrd = sanitizeCssColor(p.color_borde, "rgba(96, 165, 250, 0.4)");
      const aliasStr = Array.isArray(p.alias) && p.alias.length > 0 ? p.alias.join(", ") : "—";
      const genero = p.genero || "O";
      const generoEtiqueta = genero === "M" ? "Masculino" : (genero === "F" ? "Femenino" : "Neutro/Otro");

      html += `
        <div class="fx-card" style="display: flex; flex-direction: column; gap: 0.75rem;">
          <div style="display: flex; justify-content: space-between; align-items: flex-start;">
            <div style="display: flex; align-items: center; gap: 0.5rem;">
              <span style="font-size: 1.5rem;">${emoji}</span>
              <div>
                <h4 style="color: var(--text-main); margin: 0; font-size: 1rem;">${nom}</h4>
                <small style="color: var(--text-dim); font-family: var(--font-mono); font-size: 0.72rem;">ID: ${idEsc}</small>
              </div>
            </div>
            <span class="fx-chip-tag" style="color: ${p.tipo === "sitio" ? "var(--accent-cyan)" : "var(--accent-purple)"};">
              ${tipo}
            </span>
          </div>

          <div style="background: rgba(0, 0, 0, 0.3); border: 1px solid rgba(255, 255, 255, 0.05); border-radius: 6px; padding: 0.6rem; text-align: center;">
            <span style="display: inline-flex; align-items: center; gap: 0.35rem; font-family: 'Cinzel', serif; font-size: 0.85rem; font-weight: 600; padding: 2px 10px; border-radius: 4px; color: ${colTxt}; background: ${colBg}; border: 1px solid ${colBrd};">
              <span>${emoji}</span> ${nom}
            </span>
          </div>

          <div style="font-size: 0.75rem; color: var(--text-dim); display: flex; flex-direction: column; gap: 0.35rem;">
            <div><strong style="color: var(--text-main);">Género:</strong> ${generoEtiqueta}</div>
            <div><strong style="color: var(--text-main);">Alias:</strong> ${escapeHtml(aliasStr)}</div>
            ${p.personalidad ? `<div><strong style="color: var(--text-main);">Rol / Lore:</strong> ${escapeHtml(p.personalidad)}</div>` : ""}
          </div>

          <div style="display: flex; gap: 0.5rem; margin-top: auto; padding-top: 0.5rem; border-top: 1px solid rgba(255, 255, 255, 0.08);">
            <button class="btn btn-secondary" data-proposal-action="descartar" data-entity-id="${idEsc}" style="flex: 1; padding: 0.35rem 0.6rem; font-size: 0.75rem; color: var(--accent-crimson);">
              ✕ Descartar
            </button>
            <button class="btn btn-primary" data-proposal-action="aprobar" data-entity-id="${idEsc}" style="flex: 1; padding: 0.35rem 0.6rem; font-size: 0.75rem;">
              ✓ Aprobar
            </button>
          </div>
        </div>
      `;
    });

    html += `</div>`;
    this.contenedor.innerHTML = html;
  }

  async aprobarPropuesta(entityId) {
    if (!this.novelaActual) return;
    try {
      const res = await fetch(`/api/entidades/propuestas/${encodeURIComponent(this.novelaActual)}/${encodeURIComponent(entityId)}/aprobar`, {
        method: "POST",
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Error al aprobar entidad.");
      }
      const data = await res.json();
      mostrarToast(`✓ ${data.mensaje}`, "success");
      await this.cargarPropuestas(this.novelaActual);
      await this.onApproved?.(this.novelaActual);
    } catch (err) {
      mostrarToast(`Error: ${err.message}`, "error");
    }
  }

  async descartarPropuesta(entityId) {
    if (!this.novelaActual) return;
    try {
      const res = await fetch(`/api/entidades/propuestas/${encodeURIComponent(this.novelaActual)}/${encodeURIComponent(entityId)}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Error al descartar entidad.");
      }
      mostrarToast(`✕ Propuesta '${entityId}' descartada.`, "info");
      await this.cargarPropuestas(this.novelaActual);
    } catch (err) {
      mostrarToast(`Error: ${err.message}`, "error");
    }
  }

  async purgarTodas() {
    if (!this.novelaActual) return;
    if (!confirm("¿Deseas descartar todas las propuestas de entidades pendientes?")) return;
    try {
      const res = await fetch(`/api/entidades/propuestas/${encodeURIComponent(this.novelaActual)}/purgar`, {
        method: "POST",
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Error al purgar propuestas.");
      }
      mostrarToast("✓ Todas las propuestas han sido purgadas.", "info");
      await this.cargarPropuestas(this.novelaActual);
    } catch (err) {
      mostrarToast(`Error: ${err.message}`, "error");
    }
  }
}
