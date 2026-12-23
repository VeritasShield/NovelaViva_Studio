/**
 * Quick Emoji Palette, Live Badge Preview & Color Auto-Harmonizer (ES Module, Safe-DOM).
 */

import { crearNodo, mostrarToast, sanitizeCssColor } from "../dom_utils.js";

const PALETA_EMOJIS_UNIVERSAL = [
  { categoria: "Roles", iconos: ["👤", "👑", "🧙‍♀️", "🧙", "⚔️", "🛡️", "🎭", "📜", "👁️", "🩺"] },
  { categoria: "Magia", iconos: ["🔮", "✨", "⚡", "🔥", "❄️", "🌙", "☀️", "💀", "🩸", "🌀"] },
  { categoria: "Combate", iconos: ["🗡️", "🏹", "🔨", "🪓", "💣", "☄️", "💥", "⛓️", "🎯", "🏆"] },
  { categoria: "Naturaleza", iconos: ["🐉", "🐺", "🦅", "🦊", "🐍", "🦇", "🕷️", "🌹", "🌿", "🌊"] },
  { categoria: "Objetos", iconos: ["📖", "🗝️", "💎", "🧪", "🕯️", "⚖️", "🔔", "🧭", "⏳", "🪙"] },
];

let _docListenersBound = false;

function _cerrarPopovers(excepto = null) {
  document.querySelectorAll(".emoji-popover.is-open").forEach((pop) => {
    if (pop !== excepto) pop.classList.remove("is-open");
  });
}

function _vincularCierreGlobal() {
  if (_docListenersBound) return;
  _docListenersBound = true;
  document.addEventListener("click", (e) => {
    if (!e.target.closest?.(".emoji-field-row")) _cerrarPopovers();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") _cerrarPopovers();
  });
}

function _parsearHexRgb(hex) {
  if (typeof hex !== "string") return null;
  const limpio = hex.trim();
  const m3 = /^#([0-9a-fA-F])([0-9a-fA-F])([0-9a-fA-F])$/.exec(limpio);
  if (m3) return [parseInt(m3[1] + m3[1], 16), parseInt(m3[2] + m3[2], 16), parseInt(m3[3] + m3[3], 16)];
  const m6 = /^#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})$/.exec(limpio);
  return m6 ? [parseInt(m6[1], 16), parseInt(m6[2], 16), parseInt(m6[3], 16)] : null;
}

export function derivarColoresArmonizados(hexColor) {
  const rgb = _parsearHexRgb(hexColor);
  if (!rgb) return null;
  const [r, g, b] = rgb;
  return {
    fondo: `rgba(${Math.round(r * 0.35)}, ${Math.round(g * 0.35)}, ${Math.round(b * 0.35)}, 0.55)`,
    borde: `rgba(${r}, ${g}, ${b}, 0.55)`,
  };
}

export function sincronizarPreviewPersonaje(card) {
  if (!card) return;
  const preview = card.querySelector(".c-tag-preview");
  if (!preview) return;
  const emojiVal = card.querySelector(".field-emoji")?.value?.trim() || "👤";
  const nombreVal = card.querySelector(".field-nombre")?.value?.trim() || card.getAttribute("data-pid") || "";
  const colorTxt = sanitizeCssColor(card.querySelector(".field-color-txt")?.value || "", "#fef08a");
  const bgInput = card.querySelector(".field-color-bg");
  const bordeInput = card.querySelector(".field-color-borde");
  const colorBg = sanitizeCssColor(bgInput?.value || "", "rgba(45, 26, 14, 0.6)");
  const colorBorde = sanitizeCssColor(bordeInput?.value || "", "rgba(217, 119, 6, 0.4)");

  const emojiEl = preview.querySelector(".c-emoji");
  const nombreEl = preview.querySelector(".c-nombre");
  if (emojiEl) emojiEl.textContent = emojiVal;
  if (nombreEl) nombreEl.textContent = nombreVal;

  preview.style.color = colorTxt;
  preview.style.background = colorBg;
  preview.style.borderColor = colorBorde;
  if (bgInput) bgInput.style.borderLeftColor = colorBg;
  if (bordeInput) bordeInput.style.borderLeftColor = colorBorde;
}

export function notificarGuardadoCacheSeguro(nombre) {
  mostrarToast(`Personaje '${nombre}' guardado ($0 COP: caché de traducción intacta).`, "success");
}

function _construirPopover(onSelect) {
  const popover = crearNodo("div", { className: "emoji-popover", attrs: { role: "dialog", "aria-label": "Selector rápido de emojis" } });
  PALETA_EMOJIS_UNIVERSAL.forEach(({ categoria, iconos }) => {
    const grid = crearNodo("div", { className: "emoji-popover-grid" });
    iconos.forEach((em) => grid.appendChild(crearNodo("button", { className: "emoji-opt-btn", text: em, attrs: { type: "button", title: em, "aria-label": em }, on: { click: () => onSelect(em) } })));
    popover.appendChild(crearNodo("div", { className: "emoji-popover-cat", text: categoria }));
    popover.appendChild(grid);
  });
  return popover;
}

export function vincularPickerPersonaje(card) {
  if (!card || card.dataset.pickerBound === "1") return;
  card.dataset.pickerBound = "1";
  _vincularCierreGlobal();

  const emojiInput = card.querySelector(".field-emoji");
  if (emojiInput && emojiInput.parentElement) {
    const row = crearNodo("div", { className: "emoji-field-row" });
    const popover = _construirPopover((em) => {
      emojiInput.value = em;
      popover.classList.remove("is-open");
      sincronizarPreviewPersonaje(card);
    });
    const btnToggle = crearNodo("button", {
      className: "btn btn-secondary emoji-picker-btn", text: "🎨",
      attrs: { type: "button", title: "Elegir emoji", "aria-label": "Elegir emoji" },
      on: { click: (e) => { e.stopPropagation(); const abrir = !popover.classList.contains("is-open"); _cerrarPopovers(abrir ? popover : null); popover.classList.toggle("is-open", abrir); } },
    });
    emojiInput.parentElement.insertBefore(row, emojiInput);
    row.appendChild(emojiInput);
    row.appendChild(btnToggle);
    row.appendChild(popover);
  }

  const colorRow = card.querySelector(".form-row-3");
  const colorTxtInput = card.querySelector(".field-color-txt");
  const bgInput = card.querySelector(".field-color-bg");
  const bordeInput = card.querySelector(".field-color-borde");
  if (colorRow && colorTxtInput && bgInput && bordeInput) {
    const btnHarmonize = crearNodo("button", {
      className: "btn btn-secondary btn-auto-harmonize",
      text: "✨ Auto-armonizar fondo/borde",
      attrs: { type: "button" },
      on: {
        click: () => {
          const arm = derivarColoresArmonizados(colorTxtInput.value);
          if (!arm) {
            mostrarToast("Selecciona un color hexadecimal válido (#RRGGBB).", "warning");
            return;
          }
          bgInput.value = arm.fondo;
          bordeInput.value = arm.borde;
          sincronizarPreviewPersonaje(card);
        },
      },
    });
    colorRow.insertAdjacentElement("afterend", btnHarmonize);
  }

  [".field-nombre", ".field-emoji", ".field-color-txt", ".field-color-bg", ".field-color-borde"].forEach((sel) => {
    const el = card.querySelector(sel);
    if (!el) return;
    el.addEventListener("input", () => sincronizarPreviewPersonaje(card));
    el.addEventListener("change", () => sincronizarPreviewPersonaje(card));
  });
}
