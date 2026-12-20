/**
 * Reusable Safe-DOM Visual Traits / Changes Editor (ES Module, safe DOM only, CSS classes only).
 * Shared by personajes_tab.js (`rasgos_evolutivos` / `rasgo`) and sitios_tab.js (`cambios_visuales` / `detalle`).
 */

import { crearNodo, limpiarNodo } from "../dom_utils.js";

export const MAX_VISUAL_TRAITS = 8;
export const MAX_VISUAL_TRAIT_LEN = 120;

function normalizarCapitulo(valor) {
  const num = Number.parseInt(valor, 10);
  return Number.isFinite(num) && num >= 0 ? num : 0;
}

function normalizarItemsIniciales(items, fieldKey) {
  if (!Array.isArray(items)) return [];
  const salida = [];
  for (const item of items) {
    if (salida.length >= MAX_VISUAL_TRAITS) break;
    if (!item || typeof item !== "object") continue;
    const texto = String(item[fieldKey] ?? "").trim().slice(0, MAX_VISUAL_TRAIT_LEN);
    if (!texto) continue;
    salida.push({
      [fieldKey]: texto,
      desde_capitulo: normalizarCapitulo(item.desde_capitulo),
    });
  }
  return salida;
}

export function crearEditorRasgosVisuales({
  items = [],
  fieldKey = "rasgo",
  label = "Rasgos evolutivos",
  placeholder = "Ej. Cicatriz en la mejilla",
  emptyText = "Sin cambios permanentes registrados.",
} = {}) {
  const state = normalizarItemsIniciales(items, fieldKey);
  const listEl = crearNodo("div", { className: "visual-traits-list" });
  const btnAdd = crearNodo("button", {
    className: "btn btn-secondary btn-sm visual-traits-add",
    text: "+ Añadir",
    attrs: { type: "button" },
  });

  const header = crearNodo("div", { className: "visual-traits-header" }, [
    crearNodo("label", { className: "form-label-small", text: label }),
    btnAdd,
  ]);

  const element = crearNodo("div", {
    className: "visual-traits-editor",
    dataset: { fieldKey },
  }, [header, listEl]);

  function actualizarEstadoBoton() {
    const lleno = state.length >= MAX_VISUAL_TRAITS;
    btnAdd.disabled = lleno;
    btnAdd.title = lleno ? `Máximo ${MAX_VISUAL_TRAITS} registros` : "Añadir cambio visual permanente";
  }

  function render(enfocarUltimo = false) {
    limpiarNodo(listEl);
    actualizarEstadoBoton();

    if (state.length === 0) {
      listEl.appendChild(crearNodo("div", { className: "visual-traits-empty", text: emptyText }));
      return;
    }

    let ultimoInput = null;
    state.forEach((entry, idx) => {
      const txtInput = crearNodo("input", {
        className: "input-custom visual-trait-text",
        attrs: {
          type: "text",
          maxlength: String(MAX_VISUAL_TRAIT_LEN),
          placeholder,
          "aria-label": `${label} ${idx + 1}`,
        },
        on: {
          input: () => {
            entry[fieldKey] = txtInput.value.slice(0, MAX_VISUAL_TRAIT_LEN);
          },
        },
      });
      txtInput.value = entry[fieldKey] || "";

      const capInput = crearNodo("input", {
        className: "input-custom visual-trait-cap",
        attrs: {
          type: "number",
          min: "0",
          step: "1",
          "aria-label": `Desde capítulo para ${label} ${idx + 1}`,
        },
        on: {
          input: () => {
            entry.desde_capitulo = normalizarCapitulo(capInput.value);
          },
        },
      });
      capInput.value = String(normalizarCapitulo(entry.desde_capitulo));

      const capWrap = crearNodo("label", { className: "visual-trait-cap-wrap" }, [
        crearNodo("span", { text: "Cap." }),
        capInput,
      ]);

      const btnDel = crearNodo("button", {
        className: "btn btn-secondary btn-sm visual-trait-del",
        text: "✕",
        attrs: {
          type: "button",
          "aria-label": `Eliminar registro ${idx + 1}`,
          title: "Eliminar",
        },
        on: {
          click: () => {
            state.splice(idx, 1);
            render(false);
          },
        },
      });

      const row = crearNodo("div", { className: "visual-trait-row" }, [txtInput, capWrap, btnDel]);
      listEl.appendChild(row);
      ultimoInput = txtInput;
    });

    if (enfocarUltimo && ultimoInput) {
      ultimoInput.focus();
    }
  }

  btnAdd.addEventListener("click", () => {
    if (state.length >= MAX_VISUAL_TRAITS) return;
    state.push({ [fieldKey]: "", desde_capitulo: 0 });
    render(true);
  });

  function getValues() {
    const vistos = new Set();
    const resultado = [];
    for (const entry of state) {
      const texto = String(entry[fieldKey] ?? "").trim().slice(0, MAX_VISUAL_TRAIT_LEN);
      if (!texto) continue;
      const clave = texto.toLowerCase();
      if (vistos.has(clave)) continue;
      vistos.add(clave);
      resultado.push({
        [fieldKey]: texto,
        desde_capitulo: normalizarCapitulo(entry.desde_capitulo),
      });
      if (resultado.length >= MAX_VISUAL_TRAITS) break;
    }
    return resultado;
  }

  render(false);
  return { element, getValues };
}
