/**
 * Safe DOM Slot Card Builder for Nano Banana Local .webp Illustrations (ES Module).
 */

import { crearNodo } from "../dom_utils.js";

function resumirEtiquetaContinuidad(cue, esPersonaje) {
  const texto = String(cue || "").trim();
  if (!texto) return "";
  if (!esPersonaje) {
    return texto.split(/[(:]/)[0].trim() || texto;
  }
  const idxParen = texto.indexOf("(");
  const nombre = (idxParen > 0 ? texto.slice(0, idxParen) : texto.split(":")[0]).trim();
  if (idxParen < 0) return nombre;
  const detalle = texto.slice(idxParen + 1).toLowerCase();
  if (detalle.startsWith("mujer")) return `${nombre} (F)`;
  if (detalle.startsWith("hombre")) return `${nombre} (M)`;
  if (detalle.startsWith("neutro")) return `${nombre} (N)`;
  return nombre;
}

function construirBarraContinuidad(meta) {
  const personajes = Array.isArray(meta?.personajes) ? meta.personajes : [];
  const sitios = Array.isArray(meta?.sitios) ? meta.sitios : [];
  if (personajes.length === 0 && sitios.length === 0) {
    return crearNodo("div", { className: "ilus-continuity-bar" }, [
      crearNodo("span", {
        className: "ilus-continuity-chip is-empty",
        text: "Sin entidades de continuidad detectadas",
      }),
    ]);
  }
  const chips = [crearNodo("span", { className: "ilus-continuity-label", text: "Continuidad:" })];
  personajes.forEach((cue) => {
    const label = resumirEtiquetaContinuidad(cue, true);
    if (label) {
      chips.push(crearNodo("span", {
        className: "ilus-continuity-chip",
        text: label,
        attrs: { title: String(cue) },
      }));
    }
  });
  sitios.forEach((cue) => {
    const label = resumirEtiquetaContinuidad(cue, false);
    if (label) {
      chips.push(crearNodo("span", {
        className: "ilus-continuity-chip",
        text: label,
        attrs: { title: String(cue) },
      }));
    }
  });
  return crearNodo("div", { className: "ilus-continuity-bar" }, chips);
}

export function construirTarjetaSlotIlustracion(
  slot,
  {
    onCopiarPrompt = null,
    onSubirImagen = null,
    onEliminarImagen = null,
    onGenerarApi = null,
    enProgreso = false,
  } = {},
) {
  const existe = Boolean(slot?.existe_webp);
  const tamKb = slot?.tamano_bytes ? `${Math.max(1, Math.round(slot.tamano_bytes / 1024))} KB` : "";
  const statusText = existe ? `✓ .webp adjunta${tamKb ? ` (${tamKb})` : ""}` : "⏳ Pendiente .webp";

  const header = crearNodo("div", { className: "ilus-slot-header" }, [
    crearNodo("span", { className: "visor-pagina-badge", text: slot.id || "ilus" }),
    crearNodo("span", {
      className: `ilus-status-pill ${existe ? "is-attached" : "is-pending"}`,
      text: statusText,
    }),
  ]);

  const descNodes = [
    crearNodo("p", { className: "ilus-scene-text", text: `Escena: ${slot.escena || ""}` }),
  ];
  if (slot.pie) {
    descNodes.push(crearNodo("p", { className: "ilus-caption-text", text: `Pie: ${slot.pie}` }));
  }

  const promptArea = crearNodo("textarea", {
    className: "ilus-prompt-box",
    attrs: { readonly: true, rows: "3", "aria-label": `Prompt Nano Banana para ${slot.id}` },
  });
  promptArea.value = slot.prompt_nano_banana || "";

  const btnCopiar = crearNodo("button", {
    className: "btn btn-secondary btn-sm",
    text: "📋 Copiar Prompt Nano Banana",
    attrs: { type: "button" },
    on: { click: () => onCopiarPrompt?.(promptArea, slot.prompt_nano_banana || "") },
  });

  const inputId = `ilus-file-${slot.id}`;
  const fileInput = crearNodo("input", {
    className: "ilus-file-input",
    attrs: {
      id: inputId,
      type: "file",
      accept: "image/webp,image/png,image/jpeg,image/gif",
      "aria-label": `Subir imagen para ${slot.id}`,
    },
    on: {
      change: (e) => {
        const archivo = e.target?.files?.[0];
        if (archivo) onSubirImagen?.(slot.id, archivo);
      },
    },
  });

  const dropzone = crearNodo("label", {
    className: "ilus-dropzone",
    attrs: { for: inputId },
    on: {
      dragover: (e) => { e.preventDefault(); dropzone.classList.add("is-dragover"); },
      dragleave: () => dropzone.classList.remove("is-dragover"),
      drop: (e) => {
        e.preventDefault();
        dropzone.classList.remove("is-dragover");
        const archivo = e.dataTransfer?.files?.[0];
        if (archivo) onSubirImagen?.(slot.id, archivo);
      },
    },
  }, [
    crearNodo("span", {
      text: existe ? "🖼️ Arrastra otra imagen o haz clic para reemplazar (.webp)" : "🖼️ Arrastra aquí tu imagen de Nano Banana o haz clic (PNG/JPG/WEBP)",
    }),
    fileInput,
  ]);

  const mediaChildren = [];
  if (existe && slot.url_imagen) {
    mediaChildren.push(crearNodo("img", {
      className: "ilus-thumb",
      attrs: { src: `${slot.url_imagen}?t=${Date.now()}`, alt: slot.escena || slot.id, loading: "lazy" },
    }));
  }
  mediaChildren.push(dropzone);

  const btnGenerar = crearNodo("button", {
    className: "btn btn-primary btn-sm ilus-btn-api",
    text: enProgreso ? "⏳ Generando..." : "✨ Generar con API",
    attrs: enProgreso
      ? { type: "button", disabled: "disabled", "aria-busy": "true" }
      : { type: "button" },
    on: { click: () => onGenerarApi?.(slot.id) },
  });

  const actions = [btnGenerar, btnCopiar];
  if (existe) {
    actions.push(crearNodo("button", {
      className: "btn btn-secondary btn-sm",
      text: "🗑️ Eliminar .webp",
      attrs: enProgreso ? { type: "button", disabled: "disabled" } : { type: "button" },
      on: { click: () => onEliminarImagen?.(slot.id) },
    }));
  }

  return crearNodo("article", {
    className: `ilus-slot-card${enProgreso ? " is-generating" : ""}`,
    dataset: { slotId: slot.id || "" },
  }, [
    header,
    ...descNodes,
    construirBarraContinuidad(slot?.continuidad_entidades),
    promptArea,
    crearNodo("div", { className: "ilus-media-row" }, mediaChildren),
    crearNodo("div", { className: "ilus-actions" }, actions),
  ]);
}
