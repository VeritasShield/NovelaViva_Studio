/**
 * NovelaViva Studio - FX Visual Catalog View (Zero-Reflow GPU 60 FPS, ES Module).
 */

import { escapeHtml, sanitizeCssClass, sanitizeCssColor } from "./dom_utils.js";

export class FxCatalogView {
  constructor() {
    this.textoMuestraLive = "«¡La energía del abismo despertó en su interior!»";
  }

  renderizar(contenedor, estilosAtomicos = [], capasMotor = {}) {
    if (!contenedor) return;

    const textoMuestra = this.textoMuestraLive;

    let html = `
      <div style="background: rgba(0, 0, 0, 0.25); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 8px; padding: 1rem; margin-bottom: 1.5rem;">
        <label style="font-size: 0.8rem; color: var(--text-dim); display: block; margin-bottom: 0.35rem;">
          ✏️ Probar Texto en Vivo (Zero-Reflow a 60 FPS):
        </label>
        <input type="text" id="input-fx-sample-live" class="input-custom" value="${escapeHtml(textoMuestra)}" style="width: 100%; font-size: 0.95rem; font-family: 'Lora', serif;">
      </div>

      <div style="margin-bottom: 2rem;">
        <h3 style="color: var(--accent-cyan); font-family: var(--font-epic); font-size: 1.1rem; border-bottom: 1px solid rgba(56, 189, 248, 0.2); padding-bottom: 0.4rem; margin-bottom: 1rem;">
          🔮 1. Estilos Dinámicos Atómicos (Zero-Reflow GPU)
        </h3>
        <div class="fx-grid">
    `;

    estilosAtomicos.forEach((est) => {
      const claseEfecto = sanitizeCssClass(est.clase || `fx-${est.id}`, "fx-dinamico");
      const colMuestra = sanitizeCssColor(est.color_muestra, "var(--text-main)");
      html += `
        <div class="fx-card">
          <div style="display: flex; justify-content: space-between; align-items: center;">
            <strong style="color: ${colMuestra}; font-size: 0.9rem;">${escapeHtml(est.nombre)}</strong>
            <span class="fx-chip-tag">.${escapeHtml(claseEfecto)}</span>
          </div>
          <div class="fx-preview-box">
            <span class="fx-dinamico ${claseEfecto} sample-preview-text">${escapeHtml(textoMuestra)}</span>
          </div>
          <p style="font-size: 0.75rem; color: var(--text-dim); margin: 0; line-height: 1.4;">${escapeHtml(est.descripcion || "")}</p>
        </div>
      `;
    });
    html += `</div></div>`;

    if (capasMotor.fisica_vocal && capasMotor.fisica_vocal.length > 0) {
      html += `
        <div style="margin-bottom: 2rem;">
          <h3 style="color: var(--accent-gold); font-family: var(--font-epic); font-size: 1.1rem; border-bottom: 1px solid rgba(245, 158, 11, 0.2); padding-bottom: 0.4rem; margin-bottom: 1rem;">
            📢 2. Física Vocal y Modulación
          </h3>
          <div class="fx-grid">
      `;
      capasMotor.fisica_vocal.forEach((fv) => {
        const claseEfecto = sanitizeCssClass(fv.clase || `fx-${fv.id}`, "fx-dinamico");
        html += `
          <div class="fx-card">
            <div style="display: flex; justify-content: space-between; align-items: center;">
              <strong style="color: var(--text-main); font-size: 0.9rem;">${escapeHtml(fv.nombre)}</strong>
              <span class="fx-chip-tag">.${escapeHtml(claseEfecto)}</span>
            </div>
            <div class="fx-preview-box">
              <span class="${claseEfecto} sample-preview-text">${escapeHtml(textoMuestra)}</span>
            </div>
            <p style="font-size: 0.75rem; color: var(--text-dim); margin: 0; line-height: 1.4;">${escapeHtml(fv.descripcion || "")}</p>
          </div>
        `;
      });
      html += `</div></div>`;
    }

    if (capasMotor.manifestacion_materia && capasMotor.manifestacion_materia.length > 0) {
      html += `
        <div style="margin-bottom: 2rem;">
          <h3 style="color: var(--accent-crimson); font-family: var(--font-epic); font-size: 1.1rem; border-bottom: 1px solid rgba(239, 68, 68, 0.2); padding-bottom: 0.4rem; margin-bottom: 1rem;">
            🩸 3. Manifestación de Materia y Elementos
          </h3>
          <div class="fx-grid">
      `;
      capasMotor.manifestacion_materia.forEach((mat) => {
        const claseEfecto = sanitizeCssClass(mat.clase || `fx-${mat.id}`, "fx-dinamico");
        html += `
          <div class="fx-card">
            <div style="display: flex; justify-content: space-between; align-items: center;">
              <strong style="color: var(--text-main); font-size: 0.9rem;">${escapeHtml(mat.nombre)}</strong>
              <span class="fx-chip-tag">.${escapeHtml(claseEfecto)}</span>
            </div>
            <div class="fx-preview-box">
              <span class="${claseEfecto} sample-preview-text">${escapeHtml(textoMuestra)}</span>
            </div>
            <p style="font-size: 0.75rem; color: var(--text-dim); margin: 0; line-height: 1.4;">${escapeHtml(mat.descripcion || "")}</p>
          </div>
        `;
      });
      html += `</div></div>`;
    }

    if (capasMotor.escalas_intensidad && capasMotor.escalas_intensidad.length > 0) {
      html += `
        <div style="margin-bottom: 1rem;">
          <h3 style="color: var(--accent-purple); font-family: var(--font-epic); font-size: 1.1rem; border-bottom: 1px solid rgba(192, 132, 252, 0.2); padding-bottom: 0.4rem; margin-bottom: 1rem;">
            📏 4. Escalas de Intensidad Tipográfica
          </h3>
          <div class="fx-grid">
      `;
      capasMotor.escalas_intensidad.forEach((esc) => {
        const claseEscala = sanitizeCssClass(esc.clase || `escala-${esc.id}`, "escala-normal");
        const textoEscala = esc.muestra || textoMuestra;
        html += `
          <div class="fx-card">
            <div style="display: flex; justify-content: space-between; align-items: center;">
              <strong style="color: var(--text-main); font-size: 0.9rem;">${escapeHtml(esc.nombre)}</strong>
              <span class="fx-chip-tag">.${escapeHtml(claseEscala)}</span>
            </div>
            <div class="fx-preview-box">
              <span class="${claseEscala} sample-preview-text">${escapeHtml(textoEscala)}</span>
            </div>
          </div>
        `;
      });
      html += `</div></div>`;
    }

    contenedor.innerHTML = html;

    const inputSample = document.getElementById("input-fx-sample-live");
    inputSample?.addEventListener("input", (e) => {
      this.textoMuestraLive = e.target.value || "«Texto de muestra»";
      document.querySelectorAll(".sample-preview-text").forEach((span) => {
        span.textContent = this.textoMuestraLive;
      });
    });
  }
}
