/**
 * NovelaViva Studio - Visual Gemini Fallback Models Selector (ES Module, DOM seguro).
 */

import { crearNodo, limpiarNodo } from "./dom_utils.js";

export class FallbackModelsSelector {
  constructor({
    listId = "fallback-models-list",
    selectId = "select-add-fallback-model",
    addBtnId = "btn-add-fallback-model",
    resetBtnId = "btn-reset-fallback-models",
    helpId = "fallback-models-help",
  } = {}) {
    this._ids = { listId, selectId, addBtnId, resetBtnId, helpId };
    this._catalog = [];
    this._primaryModel = "";
    this._selected = [];
    this._bindEvents();
  }

  _el(id) {
    return typeof document !== "undefined" ? document.getElementById(id) : null;
  }

  _bindEvents() {
    this._el(this._ids.addBtnId)?.addEventListener("click", () => this.addCurrentSelection());
    this._el(this._ids.resetBtnId)?.addEventListener("click", () => this.setSelected([]));
  }

  setCatalog(models) {
    const limpios = [];
    const vistos = new Set();
    if (Array.isArray(models)) {
      for (const item of models) {
        if (!item || typeof item.id !== "string") continue;
        const id = item.id.trim();
        if (!id || vistos.has(id)) continue;
        vistos.add(id);
        limpios.push({ id, label: (item.label || id).trim(), tier: item.tier || "" });
      }
    }
    this._catalog = limpios;
    this._render();
  }

  setPrimaryModel(modelId) {
    const nextPrimary = typeof modelId === "string" ? modelId.trim() : "";
    this._primaryModel = nextPrimary;
    if (nextPrimary) {
      this._selected = this._selected.filter((id) => id !== nextPrimary);
    }
    this._render();
  }

  setSelected(ids) {
    const next = [];
    const vistos = new Set();
    if (Array.isArray(ids)) {
      for (const raw of ids) {
        if (typeof raw !== "string") continue;
        const id = raw.trim();
        if (!id || id === this._primaryModel || vistos.has(id)) continue;
        vistos.add(id);
        next.push(id);
      }
    }
    this._selected = next;
    this._render();
  }

  getSelected() {
    return [...this._selected];
  }

  addCurrentSelection() {
    const selectEl = this._el(this._ids.selectId);
    const val = selectEl && typeof selectEl.value === "string" ? selectEl.value.trim() : "";
    if (!val || val === this._primaryModel || this._selected.includes(val)) return;
    this._selected = [...this._selected, val];
    this._render();
  }

  _mover(index, delta) {
    const destino = index + delta;
    if (destino < 0 || destino >= this._selected.length) return;
    const copia = [...this._selected];
    const [movido] = copia.splice(index, 1);
    copia.splice(destino, 0, movido);
    this._selected = copia;
    this._render();
  }

  _quitar(index) {
    if (index < 0 || index >= this._selected.length) return;
    this._selected = this._selected.filter((_, idx) => idx !== index);
    this._render();
  }

  _renderList() {
    const listEl = this._el(this._ids.listId);
    if (!listEl) return;
    limpiarNodo(listEl);

    if (this._selected.length === 0) {
      const autoIds = this._catalog.map((m) => m.id).filter((id) => id !== this._primaryModel);
      const resumenAuto = autoIds.length > 0
        ? `Cascada automática: ${autoIds.join(" → ")}`
        : "Cascada automática del catálogo oficial.";
      listEl.appendChild(crearNodo("div", { className: "fallback-empty-hint", text: resumenAuto }));
      return;
    }

    const catalogMap = new Map(this._catalog.map((m) => [m.id, m]));
    this._selected.forEach((modelId, idx) => {
      const meta = catalogMap.get(modelId);
      const metaChildren = [
        crearNodo("span", { className: "fallback-label", text: meta ? meta.label : modelId }),
        crearNodo("code", { className: "fallback-id", text: modelId }),
      ];
      if (!meta) {
        metaChildren.push(
          crearNodo("span", {
            className: "fallback-badge-legacy",
            text: "Legado",
            attrs: { title: "Modelo retirado o fuera del catálogo activo" },
          })
        );
      }

      const row = crearNodo(
        "div",
        { className: "fallback-item", attrs: { role: "listitem" }, dataset: { modelId } },
        [
          crearNodo("span", { className: "fallback-rank", text: `#${idx + 1}` }),
          crearNodo("div", { className: "fallback-meta" }, metaChildren),
          crearNodo("div", { className: "fallback-actions" }, [
            crearNodo("button", {
              className: "btn btn-secondary fallback-btn-icon",
              text: "↑",
              attrs: { type: "button", "aria-label": "Subir prioridad", title: "Subir prioridad", disabled: idx === 0 },
              on: { click: () => this._mover(idx, -1) },
            }),
            crearNodo("button", {
              className: "btn btn-secondary fallback-btn-icon",
              text: "↓",
              attrs: {
                type: "button",
                "aria-label": "Bajar prioridad",
                title: "Bajar prioridad",
                disabled: idx === this._selected.length - 1,
              },
              on: { click: () => this._mover(idx, 1) },
            }),
            crearNodo("button", {
              className: "btn btn-secondary fallback-btn-icon fallback-btn-remove",
              text: "✕",
              attrs: { type: "button", "aria-label": "Quitar modelo", title: "Quitar modelo" },
              on: { click: () => this._quitar(idx) },
            }),
          ]),
        ]
      );
      listEl.appendChild(row);
    });
  }

  _renderAdder() {
    const selectEl = this._el(this._ids.selectId);
    const addBtnEl = this._el(this._ids.addBtnId);
    const resetBtnEl = this._el(this._ids.resetBtnId);
    const helpEl = this._el(this._ids.helpId);

    if (selectEl) {
      limpiarNodo(selectEl);
      const disponibles = this._catalog.filter((m) => m.id !== this._primaryModel && !this._selected.includes(m.id));
      if (disponibles.length === 0) {
        selectEl.appendChild(
          crearNodo("option", {
            text: "Todos los modelos del catálogo ya están asignados",
            attrs: { value: "", disabled: true, selected: true },
          })
        );
        selectEl.disabled = true;
        if (addBtnEl) addBtnEl.disabled = true;
      } else {
        for (const item of disponibles) {
          selectEl.appendChild(crearNodo("option", { text: item.label || item.id, attrs: { value: item.id } }));
        }
        selectEl.disabled = false;
        if (addBtnEl) addBtnEl.disabled = false;
      }
    }

    if (resetBtnEl) {
      resetBtnEl.disabled = this._selected.length === 0;
    }
    if (helpEl) {
      helpEl.textContent = this._selected.length > 0
        ? "Orden personalizado de respaldo (#1 se prueba primero). Puedes quitar modelos Legado con ✕."
        : "Sin lista personalizada, el motor usa la cascada automática del catálogo.";
    }
  }

  _render() {
    this._renderList();
    this._renderAdder();
  }
}
