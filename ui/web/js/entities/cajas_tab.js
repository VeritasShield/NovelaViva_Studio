/**
 * Entity Manager - Cajas Especiales Tab Renderer & CRUD Bindings (ES Module).
 */

import { escapeHtml, mostrarToast } from "../dom_utils.js";

export function renderCajasTab({ container, novelaSlug, datos, onReload, onChanged }) {
  const cajas = datos.cajas_especiales || {};
  const keys = Object.keys(cajas);

  let html = `
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 1rem;">
      <span style="color: var(--text-dim); font-size: 0.85rem;">${keys.length} cajas y sistemas especiales</span>
      <button id="btn-nueva-caja" class="btn btn-primary" style="padding: 0.3rem 0.7rem; font-size: 0.8rem;">
        + Nueva Caja
      </button>
    </div>
    <div class="entity-cards-grid">
  `;

  if (keys.length === 0) {
    html += `<div style="color: var(--text-muted); padding: 2rem; text-align: center; grid-column: 1 / -1;">No hay cajas especiales registradas.</div>`;
  } else {
    keys.forEach((cid) => {
      const c = cajas[cid];
      const cidEsc = escapeHtml(cid);
      const gatillos = escapeHtml(Array.isArray(c.palabras_gatillo) ? c.palabras_gatillo.join(", ") : "");
      const claseCss = escapeHtml(c.clase_css || "special-box");
      const icono = escapeHtml(c.icono || "📜");
      const titulo = escapeHtml(c.titulo_caja || cid);
      const fuente = escapeHtml(c.fuente || "JetBrains Mono");

      html += `
        <div class="entity-card glass" data-cid="${cidEsc}">
          <div class="entity-card-header">
            <span style="font-weight: 700; color: var(--accent-cyan); font-family: var(--font-mono);">${icono} ${titulo}</span>
            <span class="entity-id-badge">${cidEsc}</span>
          </div>

          <div class="entity-card-form">
            <div class="form-row-2">
              <div>
                <label class="form-label-small">Título de Caja</label>
                <input type="text" class="input-custom field-titulo-caja" value="${titulo}">
              </div>
              <div>
                <label class="form-label-small">Icono</label>
                <input type="text" class="input-custom field-icono" value="${icono}" style="max-width: 60px; text-align: center;">
              </div>
            </div>

            <div class="form-row-2">
              <div>
                <label class="form-label-small">Clase CSS</label>
                <input type="text" class="input-custom field-clase-css" value="${claseCss}">
              </div>
              <div>
                <label class="form-label-small">Fuente</label>
                <input type="text" class="input-custom field-fuente" value="${fuente}">
              </div>
            </div>

            <div>
              <label class="form-label-small">Palabras Gatillo (separadas por coma)</label>
              <input type="text" class="input-custom field-gatillos" value="${gatillos}">
            </div>

            <div class="entity-actions">
              <button class="btn btn-secondary btn-del-caja" data-cid="${cidEsc}">🗑️ Eliminar</button>
              <button class="btn btn-primary btn-save-caja" data-cid="${cidEsc}">💾 Guardar</button>
            </div>
          </div>
        </div>
      `;
    });
  }

  html += `</div>`;
  container.innerHTML = html;

  document.getElementById("btn-nueva-caja")?.addEventListener("click", () => {
    const nuevoId = prompt("Ingresa el ID de la caja especial (ej. decreto_imperial):");
    if (!nuevoId) return;
    const cleanId = nuevoId.toLowerCase().replace(/[^a-z0-9_]/g, "_");
    datos.cajas_especiales[cleanId] = {
      palabras_gatillo: [cleanId.replace(/_/g, " ")],
      clase_css: "special-box",
      icono: "📜",
      titulo_caja: "Documento:",
      fuente: "JetBrains Mono",
    };
    onReload?.();
  });

  container.querySelectorAll(".btn-save-caja").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      const cid = e.currentTarget.getAttribute("data-cid");
      const card = e.currentTarget.closest(".entity-card");
      if (!card) return;

      const titulo = card.querySelector(".field-titulo-caja").value.trim();
      const icono = card.querySelector(".field-icono").value.trim() || "📜";
      const claseCss = card.querySelector(".field-clase-css").value.trim();
      const fuente = card.querySelector(".field-fuente").value.trim();
      const rawGatillos = card.querySelector(".field-gatillos").value;
      const gatillosList = rawGatillos.split(",").map((g) => g.trim()).filter(Boolean);

      try {
        const res = await fetch(`/api/entidades/${novelaSlug}/cajas/${cid}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            palabras_gatillo: gatillosList,
            clase_css: claseCss,
            icono: icono,
            titulo_caja: titulo,
            fuente: fuente,
          }),
        });
        if (!res.ok) throw new Error("Error guardando caja especial.");
        mostrarToast(`Caja '${cid}' actualizada.`, "success");
        await onChanged?.();
      } catch (err) {
        mostrarToast(err.message, "error");
      }
    });
  });

  container.querySelectorAll(".btn-del-caja").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      const cid = e.currentTarget.getAttribute("data-cid");
      if (!confirm(`¿Eliminar la caja '${cid}'?`)) return;

      try {
        const res = await fetch(`/api/entidades/${novelaSlug}/cajas/${cid}`, {
          method: "DELETE",
        });
        if (!res.ok) throw new Error("Error eliminando caja.");
        mostrarToast(`Caja '${cid}' eliminada.`, "info");
        await onChanged?.();
      } catch (err) {
        mostrarToast(err.message, "error");
      }
    });
  });
}
