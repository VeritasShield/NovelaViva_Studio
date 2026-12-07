/**
 * Pure DOM API filterable & paginated renderer for Traza Narrativa tab (ES Module).
 */

import { crearNodo, limpiarNodo } from "../dom_utils.js";

const BATCH_SIZE = 200;
const ORIGENES_HUERFANO = new Set(["huerfano_alternancia", "huerfano_fallback_db"]);

function coincideBusqueda(elem, needle) {
  if (!needle) return true;
  const hay = [
    elem.raw_excerpt,
    elem.personaje_id_final,
    elem.pensador_id_final,
    elem.gemini_tag_raw,
    elem.gemini_tag_resuelto,
    elem.gemini_tag_descartado_razon,
    elem.origen_atribucion,
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
  return hay.includes(needle);
}

function esPovFlip(elem) {
  return Boolean(elem.pov_antes && elem.pov_despues && elem.pov_antes !== elem.pov_despues);
}

function tieneFx(elem) {
  return (
    (Array.isArray(elem.efectos_capa_ab) && elem.efectos_capa_ab.length > 0) ||
    (Array.isArray(elem.efectos_capa_c) && elem.efectos_capa_c.length > 0) ||
    Boolean(elem.onomatopeya_aplicada)
  );
}

function construirCeldaTag(elem) {
  const nodos = [];
  if (elem.gemini_tag_raw) {
    nodos.push(crearNodo("span", { className: "audit-pill", text: elem.gemini_tag_raw }));
  }
  if (elem.gemini_tag_resuelto && elem.gemini_tag_resuelto !== elem.gemini_tag_raw) {
    nodos.push(crearNodo("span", { className: "audit-pill tone-ok", text: `→ ${elem.gemini_tag_resuelto}` }));
  }
  if (elem.gemini_tag_descartado_razon) {
    nodos.push(crearNodo("span", { className: "audit-pill tone-err", text: `✕ ${elem.gemini_tag_descartado_razon}` }));
  }
  return crearNodo("td", {}, nodos.length > 0 ? nodos : [crearNodo("span", { className: "audit-pill tone-na", text: "—" })]);
}

function construirCeldaAtribucion(elem) {
  const nodos = [];
  const actor = elem.personaje_id_final || elem.pensador_id_final;
  if (actor) {
    nodos.push(crearNodo("span", { className: "audit-pill tone-ok", text: actor }));
  }
  if (elem.es_rol_anonimo) {
    nodos.push(crearNodo("span", { className: "audit-pill tone-warn", text: "rol_anonimo" }));
  }
  if (elem.origen_atribucion) {
    const tone = ORIGENES_HUERFANO.has(elem.origen_atribucion) ? "tone-warn" : "";
    nodos.push(crearNodo("span", { className: `audit-pill ${tone}`.trim(), text: elem.origen_atribucion }));
  }
  return crearNodo("td", {}, nodos.length > 0 ? nodos : [crearNodo("span", { className: "audit-pill tone-na", text: "sin_atribuir" })]);
}

function construirFilaElemento(elem) {
  const tipoTxt = elem.tipo_inicial && elem.tipo_inicial !== elem.tipo_final
    ? `${elem.tipo_inicial} → ${elem.tipo_final}`
    : (elem.tipo_final || "—");
  const povFlip = esPovFlip(elem);
  const povTxt = elem.pov_antes || elem.pov_despues
    ? `${elem.pov_antes || "∅"} → ${elem.pov_despues || "∅"}`
    : "—";
  const fxList = [
    ...(elem.efectos_capa_ab || []),
    ...(elem.efectos_capa_c || []),
    ...(elem.onomatopeya_aplicada ? [`sfx:${elem.onomatopeya_aplicada}`] : []),
  ];

  return crearNodo("tr", {}, [
    crearNodo("td", { text: String(elem.indice ?? "") }),
    crearNodo("td", {}, [crearNodo("span", { className: "audit-pill", text: tipoTxt })]),
    crearNodo("td", { text: elem.raw_excerpt || "" }),
    construirCeldaTag(elem),
    construirCeldaAtribucion(elem),
    crearNodo("td", {}, [crearNodo("span", { className: `audit-pill ${povFlip ? "tone-warn" : ""}`.trim(), text: povTxt })]),
    crearNodo("td", { text: fxList.length > 0 ? fxList.join(", ") : "—" }),
  ]);
}

export function renderElementsTab(container, elementos = []) {
  limpiarNodo(container);
  if (!Array.isArray(elementos) || elementos.length === 0) {
    container.appendChild(crearNodo("div", { className: "audit-state-box" }, [
      crearNodo("strong", { text: "Sin trazas de elementos narrativos" }),
      crearNodo("span", { text: "Esta ejecución no registró elementos individuales." }),
    ]));
    return;
  }

  const tipos = Array.from(new Set(elementos.map((e) => e.tipo_final).filter(Boolean))).sort();
  const origenes = Array.from(new Set(elementos.map((e) => e.origen_atribucion).filter(Boolean))).sort();
  const state = {
    tipo: "",
    origen: "",
    soloDescartados: false,
    soloHuerfanos: false,
    soloFx: false,
    soloPovFlip: false,
    query: "",
    limite: BATCH_SIZE,
  };

  const countLabel = crearNodo("span", { className: "audit-pill" });
  const tbody = crearNodo("tbody");
  const pagerSlot = crearNodo("div", { className: "audit-meta-strip" });

  const renderRows = () => {
    const needle = state.query.trim().toLowerCase();
    const filtrados = elementos.filter((elem) => {
      if (state.tipo && elem.tipo_final !== state.tipo) return false;
      if (state.origen && elem.origen_atribucion !== state.origen) return false;
      if (state.soloDescartados && !elem.gemini_tag_descartado_razon) return false;
      if (state.soloHuerfanos && !ORIGENES_HUERFANO.has(elem.origen_atribucion)) return false;
      if (state.soloFx && !tieneFx(elem)) return false;
      if (state.soloPovFlip && !esPovFlip(elem)) return false;
      return coincideBusqueda(elem, needle);
    });

    const visibles = filtrados.slice(0, state.limite);
    countLabel.textContent = `Mostrando ${visibles.length} de ${filtrados.length} (${elementos.length} total)`;
    limpiarNodo(tbody);
    for (const elem of visibles) {
      tbody.appendChild(construirFilaElemento(elem));
    }

    limpiarNodo(pagerSlot);
    if (filtrados.length > visibles.length) {
      const restantes = filtrados.length - visibles.length;
      pagerSlot.appendChild(crearNodo("button", {
        className: "btn btn-secondary btn-sm",
        text: `Cargar más (+${Math.min(BATCH_SIZE, restantes)} de ${restantes} restantes)`,
        attrs: { type: "button" },
        on: {
          click: () => {
            state.limite += BATCH_SIZE;
            renderRows();
          },
        },
      }));
    }
  };

  const selectTipo = crearNodo("select", {
    className: "select-custom",
    attrs: { "aria-label": "Filtrar por tipo de elemento" },
    on: { change: (e) => { state.tipo = e.target.value; state.limite = BATCH_SIZE; renderRows(); } },
  }, [crearNodo("option", { text: "Todos los tipos", attrs: { value: "" } }), ...tipos.map((t) => crearNodo("option", { text: t, attrs: { value: t } }))]);

  const selectOrigen = crearNodo("select", {
    className: "select-custom",
    attrs: { "aria-label": "Filtrar por origen de atribución" },
    on: { change: (e) => { state.origen = e.target.value; state.limite = BATCH_SIZE; renderRows(); } },
  }, [crearNodo("option", { text: "Todos los orígenes", attrs: { value: "" } }), ...origenes.map((o) => crearNodo("option", { text: o, attrs: { value: o } }))]);

  const makeToggle = (label, key) => {
    const btn = crearNodo("button", {
      className: "audit-chip",
      text: label,
      attrs: { type: "button", "aria-pressed": "false" },
    });
    btn.addEventListener("click", () => {
      state[key] = !state[key];
      btn.classList.toggle("active", state[key]);
      btn.setAttribute("aria-pressed", state[key] ? "true" : "false");
      state.limite = BATCH_SIZE;
      renderRows();
    });
    return btn;
  };

  const searchInput = crearNodo("input", {
    className: "input-custom",
    attrs: { type: "search", placeholder: "Buscar texto, personaje o tag...", "aria-label": "Buscar en traza narrativa" },
    on: { input: (e) => { state.query = e.target.value; state.limite = BATCH_SIZE; renderRows(); } },
  });

  const filterBar = crearNodo("div", { className: "audit-filter-bar" }, [
    selectTipo,
    selectOrigen,
    makeToggle("Solo Descartados", "soloDescartados"),
    makeToggle("Solo Huérfanos", "soloHuerfanos"),
    makeToggle("Con FX", "soloFx"),
    makeToggle("Cambio POV", "soloPovFlip"),
    searchInput,
    countLabel,
  ]);

  const thead = crearNodo("thead", {}, [
    crearNodo("tr", {}, ["#", "Tipo", "Extracto", "Etiqueta IA", "Atribución", "POV", "FX"].map((h) => crearNodo("th", { text: h }))),
  ]);

  container.appendChild(filterBar);
  container.appendChild(crearNodo("div", { className: "audit-table-wrap" }, [
    crearNodo("table", { className: "audit-table" }, [thead, tbody]),
  ]));
  container.appendChild(pagerSlot);
  renderRows();
}
