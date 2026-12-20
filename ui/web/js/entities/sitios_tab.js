/**
 * Entity Manager - Sitios Tab Renderer & CRUD Bindings (ES Module).
 */

import { crearNodo, escapeHtml, mostrarToast } from "../dom_utils.js";
import { crearEditorRasgosVisuales } from "./visual_traits_editor.js";

export function renderSitiosTab({ container, novelaSlug, datos, onReload, onChanged }) {
  const sitios = datos.sitios || {};
  const keys = Object.keys(sitios);

  let html = `
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 1rem;">
      <span style="color: var(--text-dim); font-size: 0.85rem;">${keys.length} sitios y escenarios</span>
      <button id="btn-nuevo-sitio" class="btn btn-primary" style="padding: 0.3rem 0.7rem; font-size: 0.8rem;">
        + Nuevo Sitio
      </button>
    </div>
    <div class="entity-cards-grid">
  `;

  if (keys.length === 0) {
    html += `<div style="color: var(--text-muted); padding: 2rem; text-align: center; grid-column: 1 / -1;">No hay sitios registrados.</div>`;
  } else {
    keys.forEach((sid) => {
      const s = sitios[sid];
      const sidEsc = escapeHtml(sid);
      const subt = escapeHtml(s.subtitulo_escena || sid);
      const tituloOrn = escapeHtml(s.titulo_ornamental || "");
      const cita = escapeHtml(s.cita_impacto || "");
      const claves = escapeHtml(Array.isArray(s.nombres_clave) ? s.nombres_clave.join(", ") : "");
      const svg = escapeHtml(s.svg_predeterminado || "bosque_oscuro");
      const colorAt = escapeHtml(s.color_atmosfera || "#312e81");
      const claseExtra = escapeHtml(s.clase_extra || "");

      html += `
        <div class="entity-card glass" data-sid="${sidEsc}">
          <div class="entity-card-header">
            <span style="font-weight: 700; color: var(--accent-gold); font-family: var(--font-epic);">${subt}</span>
            <span class="entity-id-badge">${sidEsc}</span>
          </div>

          <div class="entity-card-form">
            <div>
              <label class="form-label-small">Subtítulo de Escena (H2)</label>
              <input type="text" class="input-custom field-subtitulo" value="${subt}">
            </div>

            <div class="form-row-2">
              <div>
                <label class="form-label-small">Título Ornamental</label>
                <input type="text" class="input-custom field-titulo-orn" value="${tituloOrn}">
              </div>
              <div>
                <label class="form-label-small">SVG ID</label>
                <input type="text" class="input-custom field-svg" value="${svg}">
              </div>
            </div>

            <div>
              <label class="form-label-small">Cita de Impacto (Figcaption)</label>
              <input type="text" class="input-custom field-cita" value="${cita}">
            </div>

            <div class="form-row-2">
              <div>
                <label class="form-label-small">Color Atmósfera</label>
                <input type="text" class="input-custom field-color-at" value="${colorAt}">
              </div>
              <div>
                <label class="form-label-small">Clase Extra (ej: v-sangre)</label>
                <input type="text" class="input-custom field-clase-extra" value="${claseExtra}">
              </div>
            </div>

            <div>
              <label class="form-label-small">Nombres Clave Gatillo (separados por coma)</label>
              <input type="text" class="input-custom field-claves" value="${claves}">
            </div>

            <div class="entity-actions">
              <button class="btn btn-secondary btn-del-sitio" data-sid="${sidEsc}">🗑️ Eliminar</button>
              <button class="btn btn-primary btn-save-sitio" data-sid="${sidEsc}">💾 Guardar</button>
            </div>
          </div>
        </div>
      `;
    });
  }

  html += `</div>`;
  container.innerHTML = html;

  const siteVisualEditors = new Map();
  container.querySelectorAll(".entity-card[data-sid]").forEach((card) => {
    const sid = card.getAttribute("data-sid");
    const s = sitios[sid] || {};
    const form = card.querySelector(".entity-card-form");
    const actions = card.querySelector(".entity-actions");
    if (!form || !actions) return;

    const descInput = crearNodo("input", {
      className: "input-custom field-descripcion-visual",
      attrs: {
        type: "text",
        maxlength: "220",
        placeholder: "Ej. Interior estrecho con estanterías oscuras, mostrador con estatua pequeña",
        "aria-label": `Descripción visual de ${s.subtitulo_escena || sid}`,
      },
    });
    descInput.value = String(s.descripcion_visual || "");

    const cambiosEditor = crearEditorRasgosVisuales({
      items: s.cambios_visuales || [],
      fieldKey: "detalle",
      label: "Cambios visuales permanentes del escenario",
      placeholder: "Ej. Lámpara de bronce sobre el mostrador",
    });
    siteVisualEditors.set(sid, cambiosEditor);

    const visualSection = crearNodo("div", { className: "entity-visual-section" }, [
      crearNodo("label", { className: "form-label-small", text: "Descripción visual / anclaje espacial (ilustraciones, máx. 220)" }),
      descInput,
      cambiosEditor.element,
    ]);
    form.insertBefore(visualSection, actions);
  });

  document.getElementById("btn-nuevo-sitio")?.addEventListener("click", () => {
    const nuevoId = prompt("Ingresa el ID del nuevo sitio (ej. bosque_ancestral):");
    if (!nuevoId) return;
    const cleanId = nuevoId.toLowerCase().replace(/[^a-z0-9_]/g, "_");
    datos.sitios[cleanId] = {
      nombres_clave: [cleanId.replace(/_/g, " ")],
      subtitulo_escena: cleanId.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
      titulo_ornamental: "Misterio Oculto",
      cita_impacto: "Un aura imponente envolvía el lugar.",
      svg_predeterminado: "bosque_oscuro",
      color_atmosfera: "#312e81",
      clase_extra: "",
      descripcion_visual: "",
      cambios_visuales: [],
    };
    onReload?.();
  });

  container.querySelectorAll(".btn-save-sitio").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      const sid = e.currentTarget.getAttribute("data-sid");
      const card = e.currentTarget.closest(".entity-card");
      if (!card) return;

      const subtitulo = card.querySelector(".field-subtitulo").value.trim();
      const tituloOrn = card.querySelector(".field-titulo-orn").value.trim();
      const svg = card.querySelector(".field-svg").value.trim();
      const cita = card.querySelector(".field-cita").value.trim();
      const colorAt = card.querySelector(".field-color-at").value.trim();
      const claseExtra = card.querySelector(".field-clase-extra").value.trim();
      const descripcionVisual = (card.querySelector(".field-descripcion-visual")?.value || "").trim().slice(0, 220);
      const cambiosVisuales = siteVisualEditors.get(sid)?.getValues() || [];
      const rawClaves = card.querySelector(".field-claves").value;
      const clavesList = rawClaves.split(",").map((c) => c.trim()).filter(Boolean);

      try {
        const res = await fetch(`/api/entidades/${novelaSlug}/sitios/${sid}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            nombres_clave: clavesList,
            subtitulo_escena: subtitulo,
            titulo_ornamental: tituloOrn,
            cita_impacto: cita,
            svg_predeterminado: svg,
            color_atmosfera: colorAt,
            clase_extra: claseExtra,
            descripcion_visual: descripcionVisual,
            cambios_visuales: cambiosVisuales,
          }),
        });
        if (!res.ok) throw new Error("Error guardando sitio.");
        mostrarToast(`Sitio '${sid}' actualizado.`, "success");
        await onChanged?.();
      } catch (err) {
        mostrarToast(err.message, "error");
      }
    });
  });

  container.querySelectorAll(".btn-del-sitio").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      const sid = e.currentTarget.getAttribute("data-sid");
      if (!confirm(`¿Eliminar el sitio '${sid}'?`)) return;

      try {
        const res = await fetch(`/api/entidades/${novelaSlug}/sitios/${sid}`, {
          method: "DELETE",
        });
        if (!res.ok) throw new Error("Error eliminando sitio.");
        mostrarToast(`Sitio '${sid}' eliminado.`, "info");
        await onChanged?.();
      } catch (err) {
        mostrarToast(err.message, "error");
      }
    });
  });
}
