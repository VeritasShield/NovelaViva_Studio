/**
 * NovelaViva Studio - Safe DOM Preview & Card Builder for FX Effects (ES Module).
 */

import { crearNodo, sanitizeCssClass } from "./dom_utils.js";

export const ESCALAS_FX = new Set([
  "escala-susurro", "escala-fuerte", "escala-grito", "escala-solemne",
  "escala-rugido", "escala-colosal", "escala-ensordecedor",
]);

export const CAPA_B_FX = new Set([
  "fx-grito", "fx-terror", "fx-impacto", "fx-revelacion", "fx-locura", "fx-susurro",
]);

export const CAPA_C_Y_ATOMICOS_FX = new Set([
  "fx-sangre", "fx-corte", "fx-fuego", "fx-hielo", "fx-veneno", "fx-luz", "fx-oscuridad",
  "fx-aura-oscura", "fx-susurro-mental", "fx-eco-metalico", "fx-resplandor-divino",
  "fx-glamour-fae", "fx-pesadilla-vacio", "fx-calor-magma", "fx-escarcha-artica",
  "fx-chispa-electrica", "fx-intencion-asesina", "fx-inscripcion-liquida",
  "fx-sello-contrato", "fx-impacto-metalico", "fx-delirio-protagonista",
]);

export const CLASES_FX_CONOCIDAS = new Set([
  "fx-dinamico", ...ESCALAS_FX, ...CAPA_B_FX, ...CAPA_C_Y_ATOMICOS_FX,
]);

const FALLBACKS_SEMANTICOS = [
  [["astral", "espiritu", "alma", "cosmos", "estelar", "etereo", "sublim"], "fx-susurro-mental"],
  [["realeza", "imperial", "corona", "majestad", "soberan", "dorado", "divin", "sagrado", "luz"], "fx-resplandor-divino"],
  [["escaneo", "sistema", "digital", "hologram", "matriz", "genet", "tecn", "ciber"], "fx-inscripcion-liquida"],
  [["fuego", "llama", "magma", "ardiente", "infierno", "ceniza", "brasa", "calor"], "fx-calor-magma"],
  [["hielo", "escarcha", "glaciar", "gelid", "congel", "nieve", "invierno"], "fx-escarcha-artica"],
  [["sangre", "letal", "viscer", "organ", "metamor", "carmes", "herida", "pulso"], "fx-intencion-asesina"],
  [["rayo", "electr", "torment", "trueno", "relampag", "chispa", "volt"], "fx-chispa-electrica"],
  [["venen", "acid", "toxic", "plaga", "corros", "ponzon", "esmerald"], "fx-veneno"],
  [["sombra", "abism", "vacio", "oscur", "tiniebl", "locur", "pesadill", "maldic"], "fx-pesadilla-vacio"],
  [["acero", "corte", "metal", "espada", "impact", "golpe", "rugid", "estruend"], "fx-impacto-metalico"],
  [["sello", "runa", "contrat", "ritual", "arcano", "hechiz"], "fx-sello-contrato"],
  [["glamour", "ilusion", "espejism", "seducc", "fae", "encant"], "fx-glamour-fae"],
];

function normalizarClave(texto) {
  return String(texto || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

export function resolverEstiloFallbackSematico(clasesTokens = [], contextoMeta = {}) {
  const pistas = [
    ...clasesTokens,
    contextoMeta?.id_efecto || "",
    ...(Array.isArray(contextoMeta?.contexto) ? contextoMeta.contexto : [contextoMeta?.contexto || ""]),
    ...(Array.isArray(contextoMeta?.frases) ? contextoMeta.frases : [contextoMeta?.frases || ""]),
  ].join(" ");
  const norm = normalizarClave(pistas);
  for (const [keywords, claseFallback] of FALLBACKS_SEMANTICOS) {
    if (keywords.some((kw) => norm.includes(kw))) {
      return claseFallback;
    }
  }
  let hash = 0;
  for (let i = 0; i < norm.length; i += 1) {
    hash = ((hash * 31) + norm.charCodeAt(i)) >>> 0;
  }
  return FALLBACKS_SEMANTICOS[hash % FALLBACKS_SEMANTICOS.length][1];
}

export function construirPreviewBoxFx({
  clases = "",
  texto = "",
  esMuestraViva = false,
  compacto = false,
  clasesPersonalizadas = null,
  contextoMeta = {},
} = {}) {
  const limpio = sanitizeCssClass(String(clases || ""), "fx-dinamico");
  const tokens = limpio.split(/\s+/).filter(Boolean);
  const capaAB = [];
  const capaC = [];

  let tieneCssConocido = false;
  for (const tok of tokens) {
    if (tok === "fx-dinamico") continue;
    if (CLASES_FX_CONOCIDAS.has(tok) || (clasesPersonalizadas && clasesPersonalizadas.has(tok))) {
      tieneCssConocido = true;
    }
    if (ESCALAS_FX.has(tok) || CAPA_B_FX.has(tok)) {
      if (!capaAB.includes(tok)) capaAB.push(tok);
    } else if (!capaC.includes(tok)) {
      capaC.push(tok);
    }
  }

  if (!tieneCssConocido) {
    capaC.push(resolverEstiloFallbackSematico(tokens, contextoMeta));
  }

  const txtFinal = String(texto || "¡Efecto Visual Activo!");
  let nodoContenido;
  if (capaAB.length > 0 && capaC.length > 0) {
    const innerCls = [...capaC, ...(esMuestraViva ? ["sample-preview-text"] : [])].join(" ");
    nodoContenido = crearNodo(
      "span",
      { className: ["fx-dinamico", ...capaAB].join(" ") },
      crearNodo("span", { className: innerCls, text: txtFinal }),
    );
  } else {
    const soloCls = ["fx-dinamico", ...capaAB, ...capaC, ...(esMuestraViva ? ["sample-preview-text"] : [])].join(" ");
    nodoContenido = crearNodo("span", { className: soloCls, text: txtFinal });
  }

  return crearNodo(
    "div",
    { className: compacto ? "fx-preview-box fx-preview-box-sm" : "fx-preview-box" },
    nodoContenido,
  );
}

export function crearTarjetaPropuestaFx(p, clasesPersonalizadas = null, { novelaActiva = null } = {}) {
  const idRaw = String(p.id_efecto || "efecto_personalizado");
  const clases = sanitizeCssClass(Array.isArray(p.clases_aplicar) ? p.clases_aplicar.join(" ") : `fx-${idRaw}`, "fx-dinamico");
  const frasesArr = Array.isArray(p.frases_o_palabras_dialogo) && p.frases_o_palabras_dialogo.length > 0
    ? p.frases_o_palabras_dialogo.slice(0, 5)
    : (Array.isArray(p.palabras_gatillo) ? p.palabras_gatillo.slice(0, 5) : []);
  const ctxArr = Array.isArray(p.contexto_previo_requerido) && p.contexto_previo_requerido.length > 0
    ? p.contexto_previo_requerido.slice(0, 5)
    : (typeof p.contexto_requerido === "string" ? [p.contexto_requerido] : (Array.isArray(p.contexto_requerido) ? p.contexto_requerido : []));
  const muestra = p.muestra ? String(p.muestra) : (frasesArr[0] ? `«${String(frasesArr[0])}»` : "¡El poder despierta en la oscuridad!");
  const alcance = p.alcance === "global" || !novelaActiva ? "global" : "novela";

  const metaHijos = [];
  if (frasesArr.length > 0) metaHijos.push(crearNodo("div", {}, [crearNodo("strong", { text: "Disparadores: " }), frasesArr.join(", ")]));
  if (ctxArr.length > 0) metaHijos.push(crearNodo("div", {}, [crearNodo("strong", { text: "Contexto: " }), ctxArr.join(", ")]));

  return crearNodo("div", { className: "fx-card" }, [
    crearNodo("div", { className: "fx-card-header" }, crearNodo("div", {}, [
      crearNodo("div", { className: "fx-rule-meta" }, [
        crearNodo("span", { className: "fx-proposal-badge", text: "PROPUESTA IA" }),
        crearNodo("span", {
          className: `fx-chip-tag ${alcance === "novela" ? "fx-chip-novela" : "fx-chip-global"}`,
          text: alcance === "novela" ? "📖 Novela" : "🌐 Global",
        }),
        crearNodo("span", { className: "fx-chip-tag fx-chip-etiqueta", text: "🏷️ Etiqueta" }),
      ]),
      crearNodo("h4", { className: "fx-card-title-gold", text: idRaw }),
      crearNodo("small", { className: "fx-card-class", text: `Clase: .${clases}` }),
    ])),
    construirPreviewBoxFx({
      clases,
      texto: muestra,
      clasesPersonalizadas,
      contextoMeta: { id_efecto: idRaw, contexto: ctxArr, frases: frasesArr },
    }),
    crearNodo("div", { className: "fx-card-meta" }, metaHijos),
    crearNodo("div", { className: "fx-card-actions" }, [
      crearNodo("button", {
        className: "btn btn-secondary fx-btn-flex fx-btn-danger",
        attrs: { type: "button", "data-fx-action": "descartar-propuesta", "data-fx-id": idRaw },
        text: "✕ Descartar",
      }),
      crearNodo("button", {
        className: "btn btn-primary fx-btn-flex",
        attrs: { type: "button", "data-fx-action": "aprobar-propuesta", "data-fx-id": idRaw },
        text: "✓ Aprobar",
      }),
    ]),
  ]);
}

const _BADGE_ALCANCE = {
  novela: ["fx-chip-novela", "📖 Novela"],
  global: ["fx-chip-global", "🌐 Global"],
  legado: ["fx-chip-legado", "🗂️ Legado"],
  base: ["", "⚙️ Base"],
};

export function crearTarjetaReglaFx(r, clasesPersonalizadas = null, { novelaActiva = null } = {}) {
  const idRaw = String(r.id_efecto || "");
  const clasesArr = Array.isArray(r.clases_aplicar) ? r.clases_aplicar : [];
  const frasesArr = Array.isArray(r.frases_o_palabras_dialogo) ? r.frases_o_palabras_dialogo : [];
  const ctxArr = Array.isArray(r.contexto_previo_requerido) ? r.contexto_previo_requerido : [];
  const clasesCss = sanitizeCssClass(clasesArr.join(" "), "fx-dinamico");
  const muestraRegla = frasesArr[0] ? `«${String(frasesArr[0])}»` : `«${idRaw}»`;

  const alcance = _BADGE_ALCANCE[r.alcance] ? r.alcance : "base";
  const modo = r.modo_aplicacion === "etiqueta" ? "etiqueta" : "automatico";
  const [clsAlc, txtAlc] = _BADGE_ALCANCE[alcance];

  const badges = [
    crearNodo("strong", { className: "fx-card-title", text: idRaw }),
    crearNodo("span", { className: `fx-chip-tag ${clsAlc}`.trim(), text: txtAlc }),
    crearNodo("span", {
      className: `fx-chip-tag ${modo === "etiqueta" ? "fx-chip-etiqueta" : "fx-chip-auto"}`,
      text: modo === "etiqueta" ? "🏷️ Etiqueta" : "⚡ Auto",
    }),
    crearNodo("span", { className: "fx-chip-tag", text: `Clases: ${clasesArr.join(", ")}` }),
  ];
  if (r.sumar_grito_si_exclamacion) {
    badges.push(crearNodo("span", { className: "fx-chip-tag fx-chip-amber", text: "+grito en «!»" }));
  }

  const acciones = [];
  if (alcance !== "base") {
    const nextModo = modo === "etiqueta" ? "automatico" : "etiqueta";
    acciones.push(crearNodo("button", {
      className: "btn btn-secondary fx-btn-compact",
      attrs: {
        type: "button",
        "data-fx-action": "toggle-modo-regla",
        "data-fx-id": idRaw,
        "data-fx-modo": nextModo,
        "data-fx-alcance": alcance,
        title: `Cambiar a modo ${nextModo}`,
      },
      text: nextModo === "automatico" ? "⚡ Activar Auto" : "🏷️ Solo Etiqueta",
    }));
    if (alcance === "novela" || alcance === "legado") {
      acciones.push(crearNodo("button", {
        className: "btn btn-secondary fx-btn-compact",
        attrs: { type: "button", "data-fx-action": "promover-regla", "data-fx-id": idRaw, "data-fx-alcance": alcance },
        text: "🌐 Global",
      }));
    }
    if (alcance === "legado" && novelaActiva) {
      acciones.push(crearNodo("button", {
        className: "btn btn-secondary fx-btn-compact",
        attrs: { type: "button", "data-fx-action": "asignar-legado", "data-fx-id": idRaw },
        text: "📖 A Novela",
      }));
    }
    acciones.push(crearNodo("button", {
      className: "btn btn-secondary fx-btn-compact fx-btn-danger",
      attrs: { type: "button", "data-fx-action": "eliminar-regla", "data-fx-id": idRaw, "data-fx-alcance": alcance },
      text: "🗑️ Eliminar",
    }));
  }

  return crearNodo("div", {
    className: "fx-card regla-item",
    dataset: {
      id: idRaw,
      alcance,
      modo,
      search: `${idRaw.toLowerCase()} ${alcance} ${modo} ${frasesArr.join(", ").toLowerCase()} ${ctxArr.join(", ").toLowerCase()}`,
    },
  }, [
    crearNodo("div", { className: "fx-card-header" }, [
      crearNodo("div", { className: "fx-rule-meta" }, badges),
      acciones.length > 0 ? crearNodo("div", { className: "fx-rule-actions" }, acciones) : null,
    ].filter(Boolean)),
    construirPreviewBoxFx({
      clases: clasesCss,
      texto: muestraRegla,
      compacto: true,
      clasesPersonalizadas,
      contextoMeta: { id_efecto: idRaw, contexto: ctxArr, frases: frasesArr },
    }),
    crearNodo("div", { className: "fx-card-meta" }, [
      crearNodo("div", {}, [crearNodo("strong", { text: "Disparadores: " }), frasesArr.join(", ") || "—"]),
      crearNodo("div", {}, [crearNodo("strong", { text: "Contexto requerido: " }), ctxArr.join(", ") || "—"]),
    ]),
  ]);
}
