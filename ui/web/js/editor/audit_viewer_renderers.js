/**
 * Pure DOM API renderers for Summary, Pipeline, Validator/DOM & Raw tabs (ES Module).
 */

import { crearNodo, limpiarNodo } from "../dom_utils.js";

const KPI_DEFINICIONES = [
  { key: "tag_survival_rate", label: "Supervivencia de Tags", format: "rate", warnBelow: 0.7 },
  { key: "gemini_tag_discard_rate", label: "Descarte de Tags IA", format: "rate", warnAbove: 0.25 },
  { key: "blueprint_alignment_drift", label: "Deriva Blueprint EN/ES", format: "rate", warnAbove: 0.15 },
  { key: "fallback_rate", label: "Tasa de Fallback", format: "rate", warnAbove: 0.01 },
  { key: "orphan_attribution_rate", label: "Atribución Huérfana", format: "rate", warnAbove: 0.1 },
  { key: "unattributed_dialogue_rate", label: "Diálogos Sin Atribuir", format: "rate", warnAbove: 0.15 },
  { key: "vocative_veto_rate", label: "Vetos Vocativos", format: "rate", warnAbove: 0.2 },
  { key: "dom_residual_tag_count", label: "Residuos DOM/Asteriscos", format: "int", errAbove: 0 },
  { key: "pov_flip_density", label: "Densidad Cambios POV (/10¶)", format: "num", warnAbove: 2.0 },
  { key: "fx_anomaly_count", label: "Anomalías FX", format: "int", errAbove: 0 },
];

export function detectarCacheStale(obj) {
  if (!obj || typeof obj !== "object") return false;
  if (obj.cache_schema_stale === true) return true;
  if (obj.metricas_calidad?.cache_schema_stale === true) return true;
  return Array.isArray(obj.llamadas_ia) && obj.llamadas_ia.some((ll) => ll?.cache_schema_stale === true);
}

export function formatearTasa(val) {
  if (val === null || val === undefined || val === "") return "N/A";
  const num = Number(val);
  if (Number.isNaN(num)) return "N/A";
  return `${(num * 100).toFixed(1)}%`;
}

function evaluarTonoKpi(def, val) {
  if (val === null || val === undefined) return "tone-na";
  const num = Number(val);
  if (Number.isNaN(num)) return "tone-na";
  if (def.errAbove !== undefined && num > def.errAbove) return "tone-err";
  if (def.warnAbove !== undefined && num > def.warnAbove) return "tone-warn";
  if (def.warnBelow !== undefined && num < def.warnBelow) return "tone-warn";
  return "tone-ok";
}

function formatearValorKpi(def, val) {
  if (val === null || val === undefined) return "N/A";
  if (def.format === "rate") return formatearTasa(val);
  if (def.format === "int") return String(parseInt(val, 10));
  const num = Number(val);
  return Number.isNaN(num) ? "N/A" : num.toFixed(2);
}

export function renderAuditBanner(slot, banner) {
  if (!slot) return;
  limpiarNodo(slot);
  if (!banner) {
    slot.classList.add("hidden");
    return;
  }
  slot.classList.remove("hidden");
  const content = [
    crearNodo("div", {}, [
      crearNodo("strong", { text: banner.titulo || "Aviso: " }),
      crearNodo("span", { text: banner.detalle || "" }),
    ]),
  ];
  if (typeof banner.onRetry === "function") {
    content.push(crearNodo("button", {
      className: "btn btn-secondary btn-sm",
      text: "Reintentar",
      attrs: { type: "button" },
      on: { click: banner.onRetry },
    }));
  }
  slot.appendChild(crearNodo("div", { className: `audit-banner ${banner.tipo || "info"}` }, content));
}

export function renderLoadingState(container, mensaje = "Cargando auditoría...") {
  limpiarNodo(container);
  container.appendChild(crearNodo("div", { className: "audit-state-box" }, [
    crearNodo("strong", { text: mensaje }),
  ]));
}

export function renderEmptyState(container, { titulo, detalle }) {
  limpiarNodo(container);
  container.appendChild(crearNodo("div", { className: "audit-state-box" }, [
    crearNodo("strong", { text: titulo || "Sin datos disponibles" }),
    crearNodo("span", { text: detalle || "" }),
  ]));
}

export function renderErrorState(container, { titulo, detalle, onRetry }) {
  limpiarNodo(container);
  const hijos = [
    crearNodo("strong", { text: titulo || "Error cargando auditoría" }),
    crearNodo("span", { text: detalle || "" }),
  ];
  if (typeof onRetry === "function") {
    hijos.push(crearNodo("button", {
      className: "btn btn-secondary btn-sm",
      text: "Reintentar",
      attrs: { type: "button" },
      on: { click: onRetry },
    }));
  }
  container.appendChild(crearNodo("div", { className: "audit-state-box" }, hijos));
}

export function renderSummaryTab(container, trace) {
  limpiarNodo(container);
  const met = trace?.metricas_calidad || {};
  const stale = detectarCacheStale(trace);

  const pills = [
    ["Trace", trace.trace_id || "—"],
    ["Fecha UTC", trace.timestamp_utc || "—"],
    ["Idioma", trace.idioma_detectado || "—"],
    ["Validación", trace.modo_validacion || "—"],
    ["Duración", `${trace.duracion_total_ms ?? 0} ms`],
    ["Esquema", `v${trace.schema_version || "1.0"}`],
    ["Elementos", String(met.total_elementos ?? trace.traza_elementos?.length ?? 0)],
    ["Diálogos", String(met.total_dialogos ?? 0)],
    ["Párrafos", String(met.total_parrafos ?? 0)],
  ];
  container.appendChild(crearNodo("div", { className: "audit-meta-strip" }, pills.map(([k, v]) =>
    crearNodo("span", { className: "audit-pill", text: `${k}: ${v}` })
  )));

  const kpiCards = KPI_DEFINICIONES.map((def) => {
    const val = met[def.key];
    return crearNodo("div", { className: `audit-kpi-card ${evaluarTonoKpi(def, val)}` }, [
      crearNodo("span", { className: "audit-kpi-label", text: def.label }),
      crearNodo("span", { className: "audit-kpi-value", text: formatearValorKpi(def, val) }),
    ]);
  });
  kpiCards.push(crearNodo("div", { className: `audit-kpi-card ${stale ? "tone-warn" : "tone-ok"}` }, [
    crearNodo("span", { className: "audit-kpi-label", text: "Caché Legada (Stale)" }),
    crearNodo("span", { className: "audit-kpi-value", text: stale ? "SÍ (Legada)" : "NO (v2)" }),
  ]));
  container.appendChild(crearNodo("div", { className: "audit-kpi-grid" }, kpiCards));

  container.appendChild(crearNodo("h4", { className: "audit-section-title", text: "Errores y Advertencias" }));
  const advs = trace?.errores_y_advertencias || [];
  if (advs.length === 0) {
    container.appendChild(crearNodo("span", { className: "audit-pill tone-ok", text: "Sin advertencias registradas" }));
  } else {
    container.appendChild(crearNodo("ul", { className: "audit-list-plain" }, advs.map((a) => crearNodo("li", { text: String(a) }))));
  }
}

export function renderPipelineTab(container, trace) {
  limpiarNodo(container);
  const sysMap = trace?.system_instructions || {};
  const etapas = trace?.etapas || [];
  const llamadas = trace?.llamadas_ia || [];

  container.appendChild(crearNodo("h4", { className: "audit-section-title", text: `Etapas del Pipeline (${etapas.length})` }));
  if (etapas.length === 0) {
    container.appendChild(crearNodo("span", { className: "audit-pill tone-na", text: "Sin etapas registradas" }));
  } else {
    const rows = etapas.map((et) => crearNodo("tr", {}, [
      crearNodo("td", { text: et.nombre || "" }),
      crearNodo("td", { text: `${et.inicio_ms ?? 0} ms` }),
      crearNodo("td", { text: `${et.duracion_ms ?? 0} ms` }),
      crearNodo("td", { text: Object.entries(et.delta_stats || {}).map(([k, v]) => `${k}=${v}`).join(", ") || "—" }),
    ]));
    container.appendChild(crearNodo("div", { className: "audit-table-wrap audit-table-wrap-flow" }, [
      crearNodo("table", { className: "audit-table" }, [
        crearNodo("thead", {}, [crearNodo("tr", {}, ["Etapa", "Inicio", "Duración", "Delta"].map((h) => crearNodo("th", { text: h })))]),
        crearNodo("tbody", {}, rows),
      ]),
    ]));
  }

  container.appendChild(crearNodo("h4", { className: "audit-section-title", text: `Llamadas IA (${llamadas.length})` }));
  if (llamadas.length === 0) {
    container.appendChild(crearNodo("span", { className: "audit-pill tone-na", text: "Sin llamadas IA (capítulo nativo o sin traducción)" }));
  } else {
    for (const ll of llamadas) {
      const refText = ll.system_instruction_ref ? sysMap[ll.system_instruction_ref] : null;
      const pills = [
        crearNodo("span", { className: "audit-pill", text: `${ll.operacion || "op"} [${(ll.lote_index ?? 0) + 1}/${ll.lotes_total ?? 1}]` }),
        crearNodo("span", { className: "audit-pill", text: `${ll.proveedor || "—"} / ${ll.modelo_efectivo || ll.modelo_solicitado || "—"}` }),
        crearNodo("span", { className: `audit-pill ${ll.cache_hit ? "tone-ok" : ""}`.trim(), text: ll.cache_hit ? "CACHE HIT" : `LIVE (${ll.latencia_ms ?? 0} ms)` }),
        crearNodo("span", { className: `audit-pill ${ll.cache_schema_stale ? "tone-warn" : ""}`.trim(), text: `schema: ${ll.prompt_schema_version || "legado"}${ll.cache_schema_stale ? " (stale)" : ""}` }),
      ];
      if (ll.es_fallback) {
        pills.push(crearNodo("span", { className: "audit-pill tone-warn", text: `Fallback: ${ll.motivo_fallback || "sí"}` }));
      }
      const cardChildren = [crearNodo("div", { className: "audit-meta-strip" }, pills)];
      if (refText) {
        cardChildren.push(crearNodo("details", { className: "audit-details" }, [
          crearNodo("summary", { text: `systemInstruction (${ll.system_instruction_ref})` }),
          crearNodo("pre", { className: "audit-raw-pre", text: refText }),
        ]));
      }
      if (ll.prompt_usuario) {
        cardChildren.push(crearNodo("details", { className: "audit-details" }, [
          crearNodo("summary", { text: "Prompt de usuario" }),
          crearNodo("pre", { className: "audit-raw-pre", text: ll.prompt_usuario }),
        ]));
      }
      if (ll.respuesta_cruda) {
        cardChildren.push(crearNodo("details", { className: "audit-details" }, [
          crearNodo("summary", { text: "Respuesta cruda IA" }),
          crearNodo("pre", { className: "audit-raw-pre", text: ll.respuesta_cruda }),
        ]));
      }
      container.appendChild(crearNodo("div", { className: "audit-ai-card" }, cardChildren));
    }
  }
}

export function renderValidatorTab(container, trace) {
  limpiarNodo(container);
  const renderTabla = (titulo, items) => {
    container.appendChild(crearNodo("h4", { className: "audit-section-title", text: `${titulo} (${items.length})` }));
    if (items.length === 0) {
      container.appendChild(crearNodo("span", { className: "audit-pill tone-ok", text: "Sin intervenciones registradas" }));
      return;
    }
    const rows = items.map((d) => {
      const esWarn = /desfase|vocativ|residu|asterisco/i.test(`${d.regla_id || ""} ${d.accion || ""}`);
      return crearNodo("tr", {}, [
        crearNodo("td", { text: d.capa || "" }),
        crearNodo("td", {}, [crearNodo("span", { className: `audit-pill ${esWarn ? "tone-warn" : ""}`.trim(), text: d.regla_id || "" })]),
        crearNodo("td", { text: String(d.linea_o_indice ?? "") }),
        crearNodo("td", { text: d.accion || "" }),
        crearNodo("td", { text: d.razon || "" }),
        crearNodo("td", { text: d.antes_excerpt || "—" }),
        crearNodo("td", { text: d.despues_excerpt || "—" }),
      ]);
    });
    container.appendChild(crearNodo("div", { className: "audit-table-wrap" }, [
      crearNodo("table", { className: "audit-table" }, [
        crearNodo("thead", {}, [crearNodo("tr", {}, ["Capa", "Regla", "Línea/#", "Acción", "Razón", "Antes", "Después"].map((h) => crearNodo("th", { text: h })))]),
        crearNodo("tbody", {}, rows),
      ]),
    ]));
  };

  renderTabla("Decisiones del Validador", trace?.decisiones_validador || []);
  renderTabla("Auditorías DOM", trace?.auditorias_dom || []);
}

export function renderRawTab(container, { trace, markdownText, markdownLoading, markdownError, mode, onSwitchMode, onCopyText, onDownload }) {
  limpiarNodo(container);
  const statusEl = crearNodo("span", { className: "audit-copy-status", attrs: { role: "status", "aria-live": "polite" } });
  const jsonStr = JSON.stringify(trace || {}, null, 2);
  const activeText = mode === "json" ? jsonStr : (markdownText || "");

  const toolbar = crearNodo("div", { className: "audit-raw-toolbar" }, [
    crearNodo("button", {
      className: `audit-chip ${mode === "md" ? "active" : ""}`.trim(),
      text: "Markdown (.md)",
      attrs: { type: "button" },
      on: { click: () => onSwitchMode("md") },
    }),
    crearNodo("button", {
      className: `audit-chip ${mode === "json" ? "active" : ""}`.trim(),
      text: "JSON (.json)",
      attrs: { type: "button" },
      on: { click: () => onSwitchMode("json") },
    }),
    crearNodo("button", {
      className: "btn btn-secondary btn-sm",
      text: "📋 Copiar",
      attrs: { type: "button", disabled: mode === "md" && (markdownLoading || Boolean(markdownError)) },
      on: { click: () => onCopyText(activeText, statusEl) },
    }),
    crearNodo("button", {
      className: "btn btn-secondary btn-sm",
      text: `⬇ Descargar .${mode}`,
      attrs: { type: "button", disabled: mode === "md" && (markdownLoading || Boolean(markdownError)) },
      on: { click: () => onDownload(mode, activeText) },
    }),
    statusEl,
  ]);

  container.appendChild(toolbar);
  if (mode === "md" && markdownLoading) {
    container.appendChild(crearNodo("div", { className: "audit-state-box" }, [crearNodo("span", { text: "Cargando reporte Markdown..." })]));
    return;
  }
  if (mode === "md" && markdownError) {
    container.appendChild(crearNodo("div", { className: "audit-state-box" }, [crearNodo("strong", { text: markdownError })]));
    return;
  }
  container.appendChild(crearNodo("pre", { className: "audit-raw-pre" }, [crearNodo("code", { text: activeText })]));
}
