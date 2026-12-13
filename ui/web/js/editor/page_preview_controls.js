/**
 * UI Helpers & CSS Generators for Real-Time A4 Page Preview Modal (ES Module).
 */

import { crearNodo, limpiarNodo } from "../dom_utils.js";

export const PATRON_SLOT_ID = /^ilus_(0[1-9]|[1-9]\d)$/;

export function normalizarEscalaPct(valor, defecto = 80) {
  const num = Number(valor);
  if (!Number.isFinite(num) || num <= 0) return defecto;
  return Math.max(40, Math.min(100, Math.round(num)));
}

export function generarCssOverridesPreview(opciones = {}, escalaGlobalPct = 80) {
  const sizeRaw = String(opciones.fontSize || "14pt").trim();
  const sizeCss = /^\d{1,2}pt$/i.test(sizeRaw) ? sizeRaw : "14pt";
  const fam = String(opciones.fontFamily || "Lora").replace(/[^A-Za-z0-9 _-]/g, "").trim() || "Lora";
  const famCss = `'${fam}', Georgia, serif`;
  const tema = String(opciones.themeMode || "dark").toLowerCase();
  const paletas = {
    sepia: { deep: "#1c1610", primary: "#241c15", text: "#e6d7c3" },
    oled: { deep: "#000000", primary: "#050505", text: "#f8fafc" },
    dark: { deep: "#0a090d", primary: "#121118", text: "#f3f4f6" },
  };
  const pal = paletas[tema] || paletas.dark;
  const escalaCss = (normalizarEscalaPct(escalaGlobalPct, 80) / 100).toFixed(2);
  return [
    `:root { --bg-deep: ${pal.deep}; --bg-primary: ${pal.primary}; --bg-color: ${pal.deep}; --text-main: ${pal.text}; --text-color: ${pal.text}; --font-narrativa: ${famCss}; --font-serif: ${famCss}; --font-size-base: ${sizeCss}; --ilus-escala-global: ${escalaCss}; }`,
    `html, body { font-size: ${sizeCss} !important; font-family: ${famCss} !important; background-color: ${pal.deep} !important; color: ${pal.text} !important; }`,
  ].join("\n");
}

export function generarCssEscalasSlots(mapaSlots = {}) {
  const reglas = [];
  for (const [slotId, pct] of Object.entries(mapaSlots || {})) {
    if (!PATRON_SLOT_ID.test(String(slotId || ""))) continue;
    if (pct === null || pct === undefined || pct === "") continue;
    const esc = (normalizarEscalaPct(pct, 80) / 100).toFixed(2);
    reglas.push(`.novela-container figure.ilustracion-editorial[data-slot="${slotId}"] { --ilus-escala: ${esc}; }`);
  }
  return reglas.join("\n");
}

export function renderizarBadgesPaginasAnimadas(contenedor, paginas = []) {
  if (!contenedor) return;
  limpiarNodo(contenedor);
  const animadas = (paginas || []).filter((p) => p && p.animada);
  if (animadas.length === 0) {
    contenedor.appendChild(crearNodo("span", {
      className: "preview-fx-empty",
      text: "Sin animaciones CSS activas en estas hojas.",
    }));
    return;
  }
  for (const p of animadas) {
    contenedor.appendChild(crearNodo("span", {
      className: "preview-fx-chip",
      text: `⚡ Pág. ${p.pagina}`,
      attrs: { title: `La hoja ${p.pagina} contiene animaciones CSS para WEBP animado` },
    }));
  }
}

export function renderizarControlesSlots(
  contenedor,
  slots = [],
  mapaEscalas = {},
  escalaGlobalPct = 80,
  { onSlide = null, onReset = null } = {},
) {
  if (!contenedor) return;
  limpiarNodo(contenedor);
  const globalesPct = normalizarEscalaPct(escalaGlobalPct, 80);
  const activos = (slots || []).filter((s) => s && s.existe_webp);
  if (activos.length === 0) {
    contenedor.appendChild(crearNodo("p", {
      className: "preview-control-hint",
      text: "No hay láminas .webp adjuntas en este capítulo todavía.",
    }));
    return;
  }

  for (const slot of activos) {
    const sid = String(slot.id || "");
    if (!PATRON_SLOT_ID.test(sid)) continue;
    const tienePropia = mapaEscalas[sid] !== undefined && mapaEscalas[sid] !== null;
    const valActual = tienePropia ? normalizarEscalaPct(mapaEscalas[sid], globalesPct) : globalesPct;
    const badgeVal = crearNodo("span", {
      className: "visor-badge-info",
      text: tienePropia ? `${valActual}%` : `Global (${globalesPct}%)`,
    });
    const slider = crearNodo("input", {
      className: "preview-range-slider",
      attrs: {
        type: "range",
        min: "40",
        max: "100",
        step: "2",
        value: String(valActual),
        "aria-label": `Escala de ${sid}`,
      },
      on: {
        input: (e) => {
          const pct = normalizarEscalaPct(e.target.value, globalesPct);
          badgeVal.textContent = `${pct}%`;
          onSlide?.(sid, pct);
        },
      },
    });
    const btnGlobal = crearNodo("button", {
      className: "btn btn-secondary btn-sm",
      text: "Usar Global",
      attrs: { type: "button", disabled: !tienePropia },
      on: {
        click: () => onReset?.(sid),
      },
    });
    const escena = String(slot.escena || sid).slice(0, 72);
    contenedor.appendChild(crearNodo("div", { className: "preview-slot-slider-card" }, [
      crearNodo("div", { className: "preview-control-row" }, [
        crearNodo("strong", { className: "preview-slot-id", text: sid }),
        badgeVal,
      ]),
      crearNodo("p", { className: "preview-slot-scene", text: escena }),
      slider,
      crearNodo("div", { className: "preview-control-actions" }, [btnGlobal]),
    ]));
  }
}
