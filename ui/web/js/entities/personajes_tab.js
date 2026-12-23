/**
 * Entity Manager - Personajes Tab Renderer & CRUD Bindings (ES Module).
 */

import { crearNodo, escapeHtml, mostrarToast, sanitizeCssColor } from "../dom_utils.js";
import { notificarGuardadoCacheSeguro, vincularPickerPersonaje } from "./emoji_color_picker.js";
import { crearEditorRasgosVisuales } from "./visual_traits_editor.js";

export function renderPersonajesTab({ container, novelaSlug, datos, onReload, onChanged }) {
  const personajes = datos.personajes || {};
  const keys = Object.keys(personajes);

  let html = `
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 1rem;">
      <span style="color: var(--text-dim); font-size: 0.85rem;">${keys.length} personajes registrados</span>
      <button id="btn-nuevo-personaje" class="btn btn-primary" style="padding: 0.3rem 0.7rem; font-size: 0.8rem;">
        + Nuevo Personaje
      </button>
    </div>
    <div class="entity-cards-grid">
  `;

  if (keys.length === 0) {
    html += `<div style="color: var(--text-muted); padding: 2rem; text-align: center; grid-column: 1 / -1;">No hay personajes registrados en esta novela.</div>`;
  } else {
    keys.forEach((pid) => {
      const p = personajes[pid];
      const pidEsc = escapeHtml(pid);
      const emoji = escapeHtml(p.emoji || "👤");
      const nombre = escapeHtml(p.nombre_mostrar || pid);
      const colorTxt = sanitizeCssColor(p.color_texto, "#fef08a");
      const colorBg = sanitizeCssColor(p.color_fondo, "rgba(45, 26, 14, 0.6)");
      const colorBorder = sanitizeCssColor(p.color_borde, "rgba(217, 119, 6, 0.4)");
      const genero = p.genero || "O";
      const aliasList = escapeHtml(Array.isArray(p.alias) ? p.alias.join(", ") : "");
      const cssAlias = escapeHtml(p.css_alias || "");
      const pers = escapeHtml(p.personalidad || "");

      html += `
        <div class="entity-card glass" data-pid="${pidEsc}">
          <div class="entity-card-header">
            <div class="c-tag-preview" style="color: ${colorTxt}; background: ${colorBg}; border-color: ${colorBorder};">
              <span class="c-emoji">${emoji}</span>
              <span class="c-nombre">${nombre}</span>
            </div>
            <span class="entity-id-badge" title="ID canónico">${pidEsc}</span>
          </div>

          <div class="entity-card-form">
            <div class="form-row-2">
              <div>
                <label class="form-label-small">Nombre</label>
                <input type="text" class="input-custom field-nombre" value="${nombre}">
              </div>
              <div>
                <label class="form-label-small">Emoji</label>
                <input type="text" class="input-custom field-emoji" value="${emoji}" style="max-width: 60px; text-align: center;">
              </div>
            </div>

            <div class="form-row-3">
              <div>
                <label class="form-label-small">Texto</label>
                <input type="color" class="color-picker-custom field-color-txt" value="${colorTxt.startsWith("#") ? colorTxt : "#fef08a"}">
              </div>
              <div>
                <label class="form-label-small">Fondo</label>
                <input type="text" class="input-custom field-color-bg" value="${escapeHtml(colorBg)}" style="border-left: 6px solid ${colorBg};">
              </div>
              <div>
                <label class="form-label-small">Borde</label>
                <input type="text" class="input-custom field-color-borde" value="${escapeHtml(colorBorder)}" style="border-left: 6px solid ${colorBorder};">
              </div>
            </div>

            <div class="form-row-2">
              <div>
                <label class="form-label-small">Género</label>
                <select class="select-custom field-genero">
                  <option value="M" ${genero === "M" ? "selected" : ""}>M (Masculino)</option>
                  <option value="F" ${genero === "F" ? "selected" : ""}>F (Femenino)</option>
                  <option value="O" ${genero === "O" ? "selected" : ""}>O (Otro)</option>
                  <option value="N" ${genero === "N" ? "selected" : ""}>N (Neutro / Transmisión)</option>
                </select>
              </div>
              <div>
                <label class="form-label-small">CSS Alias</label>
                <input type="text" class="input-custom field-css-alias" value="${cssAlias}">
              </div>
            </div>

            <div>
              <label class="form-label-small">Alias (separados por coma)</label>
              <input type="text" class="input-custom field-alias" value="${aliasList}">
            </div>

            <div>
              <label class="form-label-small">Personalidad / Nota</label>
              <input type="text" class="input-custom field-personalidad" value="${pers}">
            </div>

            <div class="entity-actions">
              <button class="btn btn-secondary btn-del-personaje" data-pid="${pidEsc}">🗑️ Eliminar</button>
              <button class="btn btn-primary btn-save-personaje" data-pid="${pidEsc}">💾 Guardar</button>
            </div>
          </div>
        </div>
      `;
    });
  }

  html += `</div>`;
  container.innerHTML = html;

  const visualEditors = new Map();
  container.querySelectorAll(".entity-card[data-pid]").forEach((card) => {
    const pid = card.getAttribute("data-pid");
    const p = personajes[pid] || {};
    const form = card.querySelector(".entity-card-form");
    const actions = card.querySelector(".entity-actions");
    if (!form || !actions) return;

    const aparienciaInput = crearNodo("input", {
      className: "input-custom field-apariencia-visual",
      attrs: {
        type: "text",
        maxlength: "220",
        placeholder: "Ej. Cabello negro largo, abrigo oscuro, ojos gris acero",
        "aria-label": `Apariencia visual de ${p.nombre_mostrar || pid}`,
      },
    });
    aparienciaInput.value = String(p.apariencia_visual || "");

    const atuendoInput = crearNodo("input", {
      className: "input-custom field-atuendo-habitual",
      attrs: {
        type: "text",
        maxlength: "140",
        placeholder: "Ej. Gabardina azul marino, botas oscuras",
        "aria-label": `Atuendo habitual de ${p.nombre_mostrar || pid}`,
      },
    });
    atuendoInput.value = String(p.atuendo_habitual || "");

    const traitsEditor = crearEditorRasgosVisuales({
      items: p.rasgos_evolutivos || [],
      fieldKey: "rasgo",
      label: "Rasgos evolutivos permanentes (por capítulo)",
      placeholder: "Ej. Cicatriz en la mejilla derecha",
    });
    visualEditors.set(pid, traitsEditor);

    const visualSection = crearNodo("div", { className: "entity-visual-section" }, [
      crearNodo("label", { className: "form-label-small", text: "Apariencia visual base (ilustraciones, máx. 220)" }),
      aparienciaInput,
      crearNodo("label", { className: "form-label-small", text: "Atuendo habitual del arco (ilustraciones, máx. 140)" }),
      atuendoInput,
      traitsEditor.element,
    ]);
    form.insertBefore(visualSection, actions);
    vincularPickerPersonaje(card);
  });

  document.getElementById("btn-nuevo-personaje")?.addEventListener("click", () => {
    const nuevoId = prompt("Ingresa el ID del nuevo personaje (ej. lord_valerius):");
    if (!nuevoId) return;
    const cleanId = nuevoId.toLowerCase().replace(/[^a-z0-9_]/g, "_");
    datos.personajes[cleanId] = {
      nombre_mostrar: cleanId.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
      alias: [cleanId.replace(/_/g, " ")],
      genero: "O",
      emoji: "👤",
      color_texto: "#fef08a",
      color_fondo: "rgba(45, 26, 14, 0.6)",
      color_borde: "rgba(217, 119, 6, 0.4)",
      css_alias: cleanId.split("_")[0],
      fuente_especial: "Cinzel",
      personalidad: "Nuevo personaje",
      apariencia_visual: "",
      atuendo_habitual: "",
      rasgos_evolutivos: [],
    };
    onReload?.();
  });

  container.querySelectorAll(".btn-save-personaje").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      const pid = e.currentTarget.getAttribute("data-pid");
      const card = e.currentTarget.closest(".entity-card");
      if (!card) return;

      const nombre = card.querySelector(".field-nombre").value.trim();
      const emoji = card.querySelector(".field-emoji").value.trim() || "👤";
      const colorTxt = card.querySelector(".field-color-txt").value;
      const colorBg = card.querySelector(".field-color-bg").value.trim();
      const colorBorde = card.querySelector(".field-color-borde").value.trim();
      const genero = card.querySelector(".field-genero").value;
      const cssAlias = card.querySelector(".field-css-alias").value.trim();
      const rawAlias = card.querySelector(".field-alias").value;
      const personalidad = card.querySelector(".field-personalidad").value.trim();
      const aparienciaVisual = (card.querySelector(".field-apariencia-visual")?.value || "").trim().slice(0, 220);
      const atuendoHabitual = (card.querySelector(".field-atuendo-habitual")?.value || "").trim().slice(0, 140);
      const rasgosEvolutivos = visualEditors.get(pid)?.getValues() || [];
      const fuentePrevia = datos.personajes?.[pid]?.fuente_especial || "Cinzel";
      const aliasList = rawAlias.split(",").map((a) => a.trim()).filter(Boolean);

      try {
        const res = await fetch(`/api/entidades/${novelaSlug}/personajes/${pid}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            nombre_mostrar: nombre,
            alias: aliasList,
            genero: genero,
            emoji: emoji,
            css_alias: cssAlias,
            color_texto: colorTxt,
            color_fondo: colorBg,
            color_borde: colorBorde,
            fuente_especial: fuentePrevia,
            personalidad: personalidad,
            apariencia_visual: aparienciaVisual,
            atuendo_habitual: atuendoHabitual,
            rasgos_evolutivos: rasgosEvolutivos,
          }),
        });
        if (!res.ok) throw new Error("Error guardando personaje.");
        notificarGuardadoCacheSeguro(nombre);
        await onChanged?.();
      } catch (err) {
        mostrarToast(err.message, "error");
      }
    });
  });

  container.querySelectorAll(".btn-del-personaje").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      const pid = e.currentTarget.getAttribute("data-pid");
      if (!confirm(`¿Eliminar al personaje '${pid}' permanentemente?`)) return;

      try {
        const res = await fetch(`/api/entidades/${novelaSlug}/personajes/${pid}`, {
          method: "DELETE",
        });
        if (!res.ok) throw new Error("Error eliminando personaje.");
        mostrarToast(`Personaje '${pid}' eliminado.`, "info");
        await onChanged?.();
      } catch (err) {
        mostrarToast(err.message, "error");
      }
    });
  });
}
