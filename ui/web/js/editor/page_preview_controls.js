/**
 * UI Helpers & CSS Generators for Real-Time A4 Page Preview Modal (ES Module).
 */

import { crearNodo, encodePathSegment, limpiarNodo, parseJsonErrorSeguro } from "../dom_utils.js";

export const PATRON_SLOT_ID = /^ilus_(0[1-9]|[1-9]\d)$/;

export const CSS_STAGE_PREVIEW_MANHWA = `
html, body {
  width: 100% !important;
  min-width: 0 !important;
  max-width: none !important;
  display: flex !important;
  flex-direction: column !important;
  align-items: center !important;
  padding: 18px 0 36px !important;
}
.novela-container {
  width: 794px !important;
  max-width: 100% !important;
  margin: 0 auto !important;
  display: flex !important;
  flex-direction: column !important;
  gap: 24px !important;
}
section.nv-hoja-a4 {
  margin: 0 auto !important;
  box-shadow: 0 12px 34px rgba(0, 0, 0, 0.55) !important;
  border: 1px solid rgba(148, 163, 184, 0.22) !important;
  border-radius: 6px !important;
}
`;

export function normalizarEscalaPct(valor, defecto = 80) {
  const num = Number(valor);
  if (!Number.isFinite(num) || num <= 0) return defecto;
  return Math.max(40, Math.min(100, Math.round(num)));
}

export function generarCssOverridesPreview(opciones = {}, escalaGlobalPct = 80, { modoEmbebido = false } = {}) {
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
  const cssBase = [
    `:root { --bg-deep: ${pal.deep}; --bg-primary: ${pal.primary}; --bg-color: ${pal.deep}; --text-main: ${pal.text}; --text-color: ${pal.text}; --font-narrativa: ${famCss}; --font-serif: ${famCss}; --font-size-base: ${sizeCss}; --ilus-escala-global: ${escalaCss}; }`,
    `html, body { font-size: ${sizeCss} !important; font-family: ${famCss} !important; background-color: ${pal.deep} !important; color: ${pal.text} !important; }`,
  ].join("\n");
  if (!modoEmbebido) return cssBase;
  return `${cssBase}\n@media screen { body { padding: 0.9rem 1.15rem; } .novela-container { padding: 6px 4px; } }`;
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

export function renderizarBadgesPaginasAnimadas(contenedor, paginas = [], { onSelectPage = null } = {}) {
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
    contenedor.appendChild(crearNodo("button", {
      className: "preview-fx-chip",
      text: `⚡ Pág. ${p.pagina}`,
      attrs: {
        type: "button",
        title: `Ir a la hoja ${p.pagina} con animaciones CSS`,
      },
      on: { click: () => onSelectPage?.(p.pagina) },
    }));
  }
}

export function inyectarEstilosDocumentoPreview(doc, assets, opts, escalaGlobalPct, mapaEscalas) {
  if (!doc || !doc.head) return false;
  const upsert = (id, cssText) => {
    let el = doc.getElementById(id);
    if (!el) {
      el = doc.createElement("style");
      el.id = id;
      doc.head.appendChild(el);
    }
    el.textContent = cssText;
  };
  upsert("nv-preview-hojas-a4-css", `${assets.css_hojas_a4}\n${CSS_STAGE_PREVIEW_MANHWA}`);
  upsert("live-reader-realtime-override", generarCssOverridesPreview(opts, escalaGlobalPct));
  upsert("nv-ilustraciones-escalas", generarCssEscalasSlots(mapaEscalas));
  return true;
}

export async function cargarRuntimePaginacionA4(fetchFn, paginatorLoader = null) {
  const res = await fetchFn("/api/capitulos/paginacion-a4/assets");
  if (!res.ok) throw new Error("No se pudieron cargar los estilos de paginación A4.");
  const assets = await res.json();
  const mod = paginatorLoader ? await paginatorLoader() : await import("/api/capitulos/paginacion-a4/paginator.js");
  if (typeof mod?.paginarHojasA4 !== "function") {
    throw new Error("Paginador A4 inválido recibido desde el servidor.");
  }
  return { assets, paginarHojasA4: mod.paginarHojasA4 };
}

export async function guardarEscalaSlotApi(fetchFn, slug, cap, slotId, escalaPct) {
  const url = `/api/capitulos/${encodePathSegment(slug)}/ilustraciones/${encodePathSegment(cap)}/${encodePathSegment(slotId)}`;
  const res = await fetchFn(url, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ escala_pct: escalaPct }),
  });
  if (!res.ok) throw new Error(await parseJsonErrorSeguro(res, "Error al guardar escala."));
  return await res.json();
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
      on: { click: () => onReset?.(sid) },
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
