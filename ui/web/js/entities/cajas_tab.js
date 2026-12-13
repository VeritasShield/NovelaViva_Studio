/**
 * Entity Manager - Cajas Especiales Tab Renderer & CRUD Bindings (ES Module).
 * Construye DOM de forma segura con crearNodo/limpiarNodo (DOM seguro, sin estilos inline).
 */

import { crearNodo, encodePathSegment, limpiarNodo, mostrarToast, parseJsonErrorSeguro } from "../dom_utils.js";

const OPCIONES_TEMA_CAJAS = [
  { value: "default", label: "Automático (IA / Detección)" },
  { value: "sistema", label: "Sistema / Sci-Fi" },
  { value: "pergamino", label: "Pergamino / Fantasía" },
  { value: "expediente", label: "Expediente / Misterio" },
];

function _construirSelectorTemaNovela({ novelaSlug, temaActual, onChanged }) {
  const selectEl = crearNodo("select", {
    className: "select-custom wb-select-compact",
    attrs: { id: "select-tema-cajas-novela", "aria-label": "Tema visual de cajas especiales" },
  }, OPCIONES_TEMA_CAJAS.map((opt) => crearNodo("option", { text: opt.label, attrs: { value: opt.value } })));
  selectEl.value = OPCIONES_TEMA_CAJAS.some((o) => o.value === temaActual) ? temaActual : "default";

  const btnGuardar = crearNodo("button", {
    className: "btn btn-primary btn-sm",
    text: "💾 Aplicar Tema",
    attrs: { id: "btn-guardar-tema-cajas", type: "button" },
    on: {
      click: async () => {
        btnGuardar.disabled = true;
        try {
          const res = await fetch(`/api/novelas/${encodePathSegment(novelaSlug)}/tema`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ tema_cajas: selectEl.value }),
          });
          if (!res.ok) {
            const errData = await res.json().catch(() => ({}));
            throw new Error(parseJsonErrorSeguro(errData, "Error actualizando tema de cajas."));
          }
          mostrarToast(`Tema de cajas actualizado a '${selectEl.value}'.`, "success");
          await onChanged?.();
        } catch (err) {
          mostrarToast(err.message, "error");
        } finally {
          btnGuardar.disabled = false;
        }
      },
    },
  });

  return crearNodo("div", { className: "wb-step-card" }, [
    crearNodo("div", { className: "wb-step-header" }, [
      crearNodo("strong", { text: "🎨 Tema Visual por Defecto (.special-box)" }),
    ]),
    crearNodo("div", { className: "wb-controls-row" }, [
      crearNodo("label", {
        className: "wb-control-label",
        text: "Estilo para la novela:",
        attrs: { for: "select-tema-cajas-novela" },
      }, [selectEl]),
      btnGuardar,
    ]),
    crearNodo("small", {
      className: "fallback-help-text",
      text: "Aplica al compilar/refrescar sin invalidar la caché de traducción; las cajas con data-tema explícito mantienen su estilo.",
    }),
  ]);
}

function _construirTarjetaCaja({ cid, caja, novelaSlug, onChanged }) {
  const tituloInp = crearNodo("input", { className: "input-custom field-titulo-caja", attrs: { type: "text", value: caja.titulo_caja || cid } });
  const iconoInp = crearNodo("input", { className: "input-custom field-icono", attrs: { type: "text", value: caja.icono || "📜" } });
  const claseInp = crearNodo("input", { className: "input-custom field-clase-css", attrs: { type: "text", value: caja.clase_css || "special-box" } });
  const fuenteInp = crearNodo("input", { className: "input-custom field-fuente", attrs: { type: "text", value: caja.fuente || "JetBrains Mono" } });
  const gatillosStr = Array.isArray(caja.palabras_gatillo) ? caja.palabras_gatillo.join(", ") : "";
  const gatillosInp = crearNodo("input", { className: "input-custom field-gatillos", attrs: { type: "text", value: gatillosStr } });

  const btnEliminar = crearNodo("button", {
    className: "btn btn-secondary btn-del-caja",
    text: "🗑️ Eliminar",
    attrs: { type: "button" },
    dataset: { cid },
    on: {
      click: async () => {
        if (!confirm(`¿Eliminar la caja '${cid}'?`)) return;
        try {
          const res = await fetch(`/api/entidades/${encodePathSegment(novelaSlug)}/cajas/${encodePathSegment(cid)}`, { method: "DELETE" });
          if (!res.ok) throw new Error("Error eliminando caja.");
          mostrarToast(`Caja '${cid}' eliminada.`, "info");
          await onChanged?.();
        } catch (err) {
          mostrarToast(err.message, "error");
        }
      },
    },
  });

  const btnGuardar = crearNodo("button", {
    className: "btn btn-primary btn-save-caja",
    text: "💾 Guardar",
    attrs: { type: "button" },
    dataset: { cid },
    on: {
      click: async () => {
        const gatillosList = gatillosInp.value.split(",").map((g) => g.trim()).filter(Boolean);
        try {
          const res = await fetch(`/api/entidades/${encodePathSegment(novelaSlug)}/cajas/${encodePathSegment(cid)}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              palabras_gatillo: gatillosList,
              clase_css: claseInp.value.trim(),
              icono: iconoInp.value.trim() || "📜",
              titulo_caja: tituloInp.value.trim(),
              fuente: fuenteInp.value.trim(),
            }),
          });
          if (!res.ok) throw new Error("Error guardando caja especial.");
          mostrarToast(`Caja '${cid}' actualizada.`, "success");
          await onChanged?.();
        } catch (err) {
          mostrarToast(err.message, "error");
        }
      },
    },
  });

  return crearNodo("div", { className: "entity-card glass", dataset: { cid } }, [
    crearNodo("div", { className: "entity-card-header" }, [
      crearNodo("strong", { text: `${caja.icono || "📜"} ${caja.titulo_caja || cid}` }),
      crearNodo("span", { className: "entity-id-badge", text: cid }),
    ]),
    crearNodo("div", { className: "entity-card-form" }, [
      crearNodo("div", { className: "form-row-2" }, [
        crearNodo("div", {}, [crearNodo("label", { className: "form-label-small", text: "Título de Caja" }), tituloInp]),
        crearNodo("div", {}, [crearNodo("label", { className: "form-label-small", text: "Icono" }), iconoInp]),
      ]),
      crearNodo("div", { className: "form-row-2" }, [
        crearNodo("div", {}, [crearNodo("label", { className: "form-label-small", text: "Clase CSS" }), claseInp]),
        crearNodo("div", {}, [crearNodo("label", { className: "form-label-small", text: "Fuente" }), fuenteInp]),
      ]),
      crearNodo("div", {}, [crearNodo("label", { className: "form-label-small", text: "Palabras Gatillo (separadas por coma)" }), gatillosInp]),
      crearNodo("div", { className: "entity-actions" }, [btnEliminar, btnGuardar]),
    ]),
  ]);
}

export function renderCajasTab({ container, novelaSlug, datos, onReload, onChanged }) {
  const cajas = datos.cajas_especiales || {};
  const keys = Object.keys(cajas);
  limpiarNodo(container);

  const btnNueva = crearNodo("button", {
    className: "btn btn-primary btn-sm",
    text: "+ Nueva Caja",
    attrs: { id: "btn-nueva-caja", type: "button" },
    on: {
      click: () => {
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
      },
    },
  });

  const grid = crearNodo(
    "div",
    { className: "entity-cards-grid" },
    keys.length === 0
      ? [crearNodo("div", { className: "fallback-empty-hint", text: "No hay cajas especiales registradas." })]
      : keys.map((cid) => _construirTarjetaCaja({ cid, caja: cajas[cid], novelaSlug, onChanged }))
  );

  container.appendChild(crearNodo("div", { className: "wb-body" }, [
    _construirSelectorTemaNovela({ novelaSlug, temaActual: datos.tema_cajas || "default", onChanged }),
    crearNodo("div", { className: "fallback-status-row" }, [
      crearNodo("span", { className: "fallback-help-text", text: `${keys.length} cajas y sistemas especiales` }),
      btnNueva,
    ]),
    grid,
  ]));
}
