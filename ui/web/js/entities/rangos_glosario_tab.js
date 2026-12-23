/**
 * Entity Manager - Rangos de Poder (tier 1..5) & Glosario EN->ES Tab (ES Module, Safe-DOM).
 */

import { crearNodo, encodePathSegment, limpiarNodo, mostrarToast, parseJsonErrorSeguro } from "../dom_utils.js";

const CATEGORIAS_TERMINO = [
  { valor: "concepto", etiqueta: "Concepto" },
  { valor: "faccion", etiqueta: "Facción" },
  { valor: "artefacto", etiqueta: "Artefacto" },
  { valor: "organizacion", etiqueta: "Organización" },
];
const OPCIONES_TIER = [1, 2, 3, 4, 5].map((n) => ({ valor: n, etiqueta: `Tier ${n}` }));

function _slugificarId(texto) {
  return String(texto || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 48);
}

function _parsearClaves(raw) {
  return String(raw || "").split(",").map((s) => s.trim()).filter(Boolean);
}

async function _apiJson(url, opts = {}) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(parseJsonErrorSeguro(data, `Error HTTP ${res.status}`));
  return data;
}

function _crearSelect(opciones, valorActual, className) {
  const sel = crearNodo("select", { className: `select-custom ${className}` });
  opciones.forEach(({ valor, etiqueta }) => {
    const opt = crearNodo("option", { text: etiqueta, attrs: { value: String(valor) } });
    if (String(valor) === String(valorActual)) opt.selected = true;
    sel.appendChild(opt);
  });
  return sel;
}

function _construirSeccionSistema({ cfg, novelaSlug, items, onChanged }) {
  const keys = Object.keys(items || {}).sort();
  const baseUrl = `/api/entidades/${encodePathSegment(novelaSlug)}/${cfg.endpoint}`;
  const seccion = crearNodo("section", { className: "sistemas-section" });
  seccion.appendChild(crearNodo("div", { className: "sistemas-section-header" }, [
    crearNodo("h4", { className: "sistemas-section-title", text: cfg.titulo }),
    crearNodo("span", { className: "sistemas-count", text: `${keys.length} ${cfg.contador}` }),
  ]));

  const inNombre = crearNodo("input", { className: `input-custom ${cfg.clsInNombre}`, attrs: { type: "text", maxlength: "80", placeholder: cfg.phNombre } });
  const inId = crearNodo("input", { className: `input-custom ${cfg.clsInId}`, attrs: { type: "text", maxlength: "48", placeholder: "ID opcional (auto-slug)" } });
  const selMeta = _crearSelect(cfg.metaOpciones, cfg.metaDefault, cfg.clsSelMeta);
  const inClaves = crearNodo("input", { className: `input-custom ${cfg.clsInClaves}`, attrs: { type: "text", placeholder: cfg.phClaves } });

  const ejecutarPut = async (id, nombre, metaVal, clavesRaw, msgOk) => {
    const limpio = String(nombre || "").trim();
    if (!limpio || !id) {
      mostrarToast(`Ingresa un ${cfg.etiquetaSingular} válido.`, "warning");
      return;
    }
    try {
      await _apiJson(`${baseUrl}/${encodePathSegment(id)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(cfg.construirPayload(limpio, metaVal, _parsearClaves(clavesRaw))),
      });
      mostrarToast(`${msgOk} '${limpio}'.`, "success");
      await onChanged?.();
    } catch (err) {
      mostrarToast(err.message, "error");
    }
  };

  const ejecutarDelete = async (id) => {
    if (!confirm(`¿Eliminar el ${cfg.etiquetaSingular} '${id}' permanentemente?`)) return;
    try {
      await _apiJson(`${baseUrl}/${encodePathSegment(id)}`, { method: "DELETE" });
      mostrarToast(`${cfg.etiquetaCap} '${id}' eliminado.`, "info");
      await onChanged?.();
    } catch (err) {
      mostrarToast(err.message, "error");
    }
  };

  const btnCrear = crearNodo("button", {
    className: `btn btn-primary ${cfg.clsBtnCrear}`,
    text: cfg.txtCrear,
    attrs: { type: "button" },
    on: { click: () => ejecutarPut(_slugificarId(inId.value.trim() || inNombre.value.trim()), inNombre.value, selMeta.value, inClaves.value, `${cfg.etiquetaCap} creado:`) },
  });
  seccion.appendChild(crearNodo("div", { className: "sistemas-add-form", dataset: { section: cfg.endpoint } }, [inNombre, inId, selMeta, inClaves, btnCrear]));

  if (keys.length === 0) {
    seccion.appendChild(crearNodo("div", { className: "sistemas-empty", text: cfg.textoVacio, dataset: { empty: cfg.endpoint } }));
    return seccion;
  }

  const lista = crearNodo("div", { className: "entity-cards-grid" });
  keys.forEach((id) => {
    const it = items[id] || {};
    const fNombre = crearNodo("input", { className: `input-custom ${cfg.clsFieldNombre}`, attrs: { type: "text", maxlength: "80" } });
    fNombre.value = String(it[cfg.campoNombre] || id);
    const metaActual = cfg.leerMeta(it);
    const fMeta = _crearSelect(cfg.metaOpciones, metaActual, cfg.clsFieldMeta);
    const fClaves = crearNodo("input", { className: `input-custom ${cfg.clsFieldClaves}`, attrs: { type: "text", placeholder: cfg.phClaves } });
    fClaves.value = Array.isArray(it[cfg.campoClaves]) ? it[cfg.campoClaves].join(", ") : "";

    const btnSave = crearNodo("button", {
      className: `btn btn-primary ${cfg.clsBtnSave}`,
      text: "💾 Guardar",
      attrs: { type: "button" },
      on: { click: () => ejecutarPut(id, fNombre.value, fMeta.value, fClaves.value, `${cfg.etiquetaCap} actualizado:`) },
    });
    const btnDel = crearNodo("button", {
      className: `btn btn-secondary ${cfg.clsBtnDel}`,
      text: "🗑️ Eliminar",
      attrs: { type: "button" },
      on: { click: () => ejecutarDelete(id) },
    });

    const card = crearNodo("div", { className: "entity-card sistemas-row", dataset: { [cfg.datasetKey]: id } }, [
      crearNodo("div", { className: "entity-card-header" }, [
        crearNodo("span", { className: cfg.badgeClase(metaActual), text: cfg.badgeTexto(metaActual) }),
        crearNodo("span", { className: "entity-id-badge", text: id }),
      ]),
      crearNodo("div", { className: "form-row-2" }, [
        crearNodo("div", {}, [crearNodo("label", { className: "form-label-small", text: cfg.lblNombre }), fNombre]),
        crearNodo("div", {}, [crearNodo("label", { className: "form-label-small", text: cfg.lblMeta }), fMeta]),
      ]),
      crearNodo("div", {}, [crearNodo("label", { className: "form-label-small", text: cfg.lblClaves }), fClaves]),
      crearNodo("div", { className: "entity-actions" }, [btnDel, btnSave]),
    ]);
    lista.appendChild(card);
  });
  seccion.appendChild(lista);
  return seccion;
}

const CFG_RANGOS = {
  endpoint: "rangos",
  titulo: "🏅 Rangos de poder (tier 1–5)",
  contador: "rangos de poder",
  etiquetaSingular: "rango",
  etiquetaCap: "Rango",
  textoVacio: "Aún no hay rangos de poder registrados en esta novela.",
  clsInNombre: "input-rango-nombre",
  clsInId: "input-rango-id",
  clsSelMeta: "select-rango-tier",
  clsInClaves: "input-rango-claves",
  clsBtnCrear: "btn-crear-rango",
  txtCrear: "+ Añadir Rango",
  phNombre: "Nombre (ej. Rango Arcano)",
  phClaves: "Claves ES/EN separadas por coma",
  metaOpciones: OPCIONES_TIER,
  metaDefault: 1,
  campoNombre: "nombre_mostrar",
  campoClaves: "claves",
  datasetKey: "rangoId",
  clsFieldNombre: "field-rango-nombre",
  clsFieldMeta: "field-rango-tier",
  clsFieldClaves: "field-rango-claves",
  clsBtnSave: "btn-save-rango",
  clsBtnDel: "btn-del-rango",
  lblNombre: "Nombre",
  lblMeta: "Tier (1–5)",
  lblClaves: "Claves ES/EN (coma)",
  leerMeta: (it) => Math.max(1, Math.min(5, parseInt(it.tier, 10) || 1)),
  badgeClase: (tier) => `tier-pill tier-pill-${tier}`,
  badgeTexto: (tier) => `Tier ${tier}`,
  construirPayload: (nombre, tier, claves) => ({ nombre_mostrar: nombre, tier: parseInt(tier, 10) || 1, claves: claves.length ? claves : [nombre] }),
};

const CFG_TERMINOS = {
  endpoint: "terminos",
  titulo: "📖 Glosario terminológico EN→ES (sin color)",
  contador: "términos del glosario",
  etiquetaSingular: "término",
  etiquetaCap: "Término",
  textoVacio: "Aún no hay términos EN→ES registrados en el glosario ligero.",
  clsInNombre: "input-termino-es",
  clsInId: "input-termino-id",
  clsSelMeta: "select-termino-cat",
  clsInClaves: "input-termino-claves",
  clsBtnCrear: "btn-crear-termino",
  txtCrear: "+ Añadir Término",
  phNombre: "Término ES (ej. Orden del Alba)",
  phClaves: "Claves origen EN separadas por coma",
  metaOpciones: CATEGORIAS_TERMINO,
  metaDefault: "concepto",
  campoNombre: "termino_es",
  campoClaves: "claves_origen",
  datasetKey: "terminoId",
  clsFieldNombre: "field-termino-es",
  clsFieldMeta: "field-termino-cat",
  clsFieldClaves: "field-termino-claves",
  clsBtnSave: "btn-save-termino",
  clsBtnDel: "btn-del-termino",
  lblNombre: "Término ES",
  lblMeta: "Categoría",
  lblClaves: "Claves origen EN (coma)",
  leerMeta: (it) => String(it.categoria || "concepto"),
  badgeClase: () => "sistemas-cat-badge",
  badgeTexto: (cat) => String(cat || "concepto"),
  construirPayload: (terminoEs, categoria, clavesOrigen) => ({ termino_es: terminoEs, claves_origen: clavesOrigen, categoria }),
};

export function renderRangosGlosarioTab({ container, novelaSlug, datos, onChanged }) {
  if (!container) return;
  limpiarNodo(container);
  const wrap = crearNodo("div", { className: "sistemas-tab-wrap" });
  wrap.appendChild(_construirSeccionSistema({ cfg: CFG_RANGOS, novelaSlug, items: datos?.rangos || {}, onChanged }));
  wrap.appendChild(_construirSeccionSistema({ cfg: CFG_TERMINOS, novelaSlug, items: datos?.glosario_terminos || {}, onChanged }));
  container.appendChild(wrap);
}
