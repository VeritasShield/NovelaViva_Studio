/**
 * NovelaViva Studio - FX Visual Catalog View (Zero-Reflow GPU 60 FPS, ES Module).
 */

import { crearNodo, limpiarNodo, sanitizeCssClass } from "./dom_utils.js";
import { construirPreviewBoxFx } from "./fx_preview_builder.js";

export class FxCatalogView {
  constructor() {
    this.textoMuestraLive = "«¡La energía del abismo despertó en su interior!»";
  }

  _crearBarraMuestra() {
    const inputSample = crearNodo("input", {
      className: "input-custom fx-sample-input",
      attrs: { id: "input-fx-sample-live", type: "text", value: this.textoMuestraLive },
      on: {
        input: (e) => {
          this.textoMuestraLive = e.target.value || "«Texto de muestra»";
          document.querySelectorAll(".sample-preview-text").forEach((span) => {
            span.textContent = this.textoMuestraLive;
          });
        },
      },
    });
    return crearNodo("div", { className: "fx-sample-bar" }, [
      crearNodo("label", {
        className: "fx-sample-label",
        attrs: { for: "input-fx-sample-live" },
        text: "✏️ Probar Texto en Vivo (Zero-Reflow a 60 FPS):",
      }),
      inputSample,
    ]);
  }

  _crearSeccionCatalogo(titulo, claseTitulo, items, opciones = {}) {
    const { fallbackPrefix = "fx", viva = true, incluirDesc = true, previewLive = true } = opciones;
    const cards = items.map((item) => {
      const clase = sanitizeCssClass(item.clase || `${fallbackPrefix}-${item.id}`, "fx-dinamico");
      const preview = construirPreviewBoxFx({
        clases: clase,
        texto: viva ? this.textoMuestraLive : (item.muestra || this.textoMuestraLive),
        esMuestraViva: previewLive,
      });
      const hijos = [
        crearNodo("div", { className: "fx-card-header" }, [
          crearNodo("strong", { className: "fx-card-title", text: item.nombre || item.id }),
          crearNodo("span", { className: "fx-chip-tag", text: `.${clase}` }),
        ]),
        preview,
      ];
      if (incluirDesc && item.descripcion) {
        hijos.push(crearNodo("p", { className: "fx-card-desc", text: item.descripcion }));
      }
      return crearNodo("div", { className: "fx-card" }, hijos);
    });

    return crearNodo("div", { className: "fx-section" }, [
      crearNodo("h3", { className: `fx-section-title ${claseTitulo}`, text: titulo }),
      crearNodo("div", { className: "fx-grid" }, cards),
    ]);
  }

  renderizar(contenedor, estilosAtomicos = [], capasMotor = {}, clasesPersonalizadas = null) {
    if (!contenedor) return;
    this.clasesPersonalizadas = clasesPersonalizadas;
    limpiarNodo(contenedor);
    contenedor.appendChild(this._crearBarraMuestra());
    contenedor.appendChild(this._crearSeccionCatalogo(
      "🔮 1. Estilos Dinámicos Atómicos (Zero-Reflow GPU)", "fx-title-cyan", estilosAtomicos,
    ));

    if (Array.isArray(capasMotor.fisica_vocal) && capasMotor.fisica_vocal.length > 0) {
      contenedor.appendChild(this._crearSeccionCatalogo(
        "📢 2. Física Vocal y Modulación", "fx-title-gold", capasMotor.fisica_vocal,
      ));
    }
    if (Array.isArray(capasMotor.manifestacion_materia) && capasMotor.manifestacion_materia.length > 0) {
      contenedor.appendChild(this._crearSeccionCatalogo(
        "🩸 3. Manifestación de Materia y Elementos", "fx-title-crimson", capasMotor.manifestacion_materia,
      ));
    }
    if (Array.isArray(capasMotor.escalas_intensidad) && capasMotor.escalas_intensidad.length > 0) {
      contenedor.appendChild(this._crearSeccionCatalogo(
        "📏 4. Escalas de Intensidad Tipográfica",
        "fx-title-purple",
        capasMotor.escalas_intensidad,
        { fallbackPrefix: "escala", viva: false, incluirDesc: false, previewLive: true },
      ));
    }
  }
}
