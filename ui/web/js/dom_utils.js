/**
 * NovelaViva Studio - DOM Security, Toast & Button Lifecycle Utilities (ES Module).
 */

const COLOR_CSS_RE = /^(?:#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})|(?:rgb|rgba|hsl|hsla)\(\s*[-+0-9.%\s,/]+\s*\)|var\(\s*--[a-zA-Z0-9_-]+(?:\s*,\s*#[0-9a-fA-F]{3,8})?\s*\))$/i;
const CLASE_TOKEN_RE = /^[a-zA-Z0-9_-]{1,64}$/;
const _toastTimers = new Map();

export function escapeHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

export function sanitizeCssColor(valor, defecto = "#e2e8f0") {
  if (typeof valor !== "string") return defecto;
  const limpio = valor.trim();
  return COLOR_CSS_RE.test(limpio) ? limpio : defecto;
}

export function sanitizeCssClass(valor, defecto = "") {
  if (typeof valor !== "string" || !valor.trim()) return defecto;
  const tokens = valor.trim().split(/\s+/).filter((t) => CLASE_TOKEN_RE.test(t));
  return tokens.length > 0 ? tokens.join(" ") : defecto;
}

export function encodePathSegment(segmento) {
  return encodeURIComponent(String(segmento ?? "").trim());
}

export function parseJsonErrorSeguro(errData, fallbackMsg = "Error al procesar la solicitud.") {
  if (!errData || !errData.detail) return fallbackMsg;
  if (Array.isArray(errData.detail)) {
    return errData.detail
      .map((d) => {
        const loc = Array.isArray(d?.loc) ? d.loc.slice(1).join(".") : "";
        return (loc ? `${loc}: ` : "") + (d?.msg || JSON.stringify(d));
      })
      .join("; ");
  }
  return typeof errData.detail === "string" ? errData.detail : JSON.stringify(errData.detail);
}

export function abrirUrlSegura(url) {
  if (!url || typeof url !== "string") return;
  window.open(url, "_blank", "noopener,noreferrer");
}

export function mostrarToast(mensaje, tipo = "info") {
  const container = document.getElementById("toast-container");
  if (!container) return;
  while (container.childElementCount >= 5) {
    const oldest = container.firstElementChild;
    if (!oldest) break;
    clearTimeout(_toastTimers.get(oldest));
    _toastTimers.delete(oldest);
    oldest.remove();
  }
  const toast = document.createElement("div");
  toast.className = `toast toast-${tipo}`;
  const icon = tipo === "success" ? "✓" : (tipo === "error" || tipo === "warning" ? "⚠️" : "ℹ️");
  toast.innerHTML = `<span>${icon}</span> <span>${escapeHtml(mensaje)}</span>`;
  container.appendChild(toast);
  const timerId = setTimeout(() => {
    toast.style.transition = "opacity 0.4s ease, transform 0.4s ease";
    toast.style.opacity = "0";
    toast.style.transform = "translateX(100%)";
    _toastTimers.set(
      toast,
      setTimeout(() => {
        _toastTimers.delete(toast);
        toast.remove();
      }, 400)
    );
  }, 4000);
  _toastTimers.set(toast, timerId);
}

export async function ejecutarAccionBoton(boton, accionAsync, opciones = {}) {
  if (typeof accionAsync === "string" && typeof opciones === "function") {
    const fn = opciones;
    opciones = { textoCargando: accionAsync };
    accionAsync = fn;
  }
  if (!boton) return await accionAsync();

  const originalHtml = boton.innerHTML;
  boton.classList.add("is-loading");
  boton.disabled = true;
  boton.textContent = opciones.textoCargando || "⏳ Procesando...";

  try {
    const resultado = await accionAsync();
    if (opciones.mensajeExito) {
      mostrarToast(opciones.mensajeExito, "success");
    }
    return resultado;
  } catch (err) {
    const detalle = err?.detail || err?.message || "Error al procesar la solicitud.";
    mostrarToast(detalle, "error");
    if (opciones.lanzarError) throw err;
  } finally {
    boton.classList.remove("is-loading");
    boton.disabled = false;
    boton.innerHTML = originalHtml;
  }
}

const UNSAFE_URL_ATTRS = new Set(["href", "src", "action", "formaction"]);
const UNSAFE_SCHEME_RE = /^\s*(?:javascript|vbscript|data\s*:\s*text\/html):/i;

export function limpiarNodo(nodo) {
  if (!nodo) return;
  if (typeof nodo.replaceChildren === "function") {
    nodo.replaceChildren();
    return;
  }
  while (nodo.firstChild) {
    nodo.removeChild(nodo.firstChild);
  }
}

function appendChildSafe(parent, child) {
  if (child === null || child === undefined || child === false) return;
  if (Array.isArray(child)) {
    for (const item of child) appendChildSafe(parent, item);
    return;
  }
  if (typeof child === "string" || typeof child === "number") {
    parent.appendChild(document.createTextNode(String(child)));
    return;
  }
  parent.appendChild(child);
}

export function crearNodo(tag, opciones = {}, hijos = []) {
  const el = document.createElement(tag);
  if (opciones.className) {
    el.className = opciones.className;
  }
  if (opciones.text !== undefined && opciones.text !== null) {
    el.textContent = String(opciones.text);
  }
  if (opciones.dataset && typeof opciones.dataset === "object") {
    for (const [k, v] of Object.entries(opciones.dataset)) {
      if (v !== undefined && v !== null) el.dataset[k] = String(v);
    }
  }
  if (opciones.attrs && typeof opciones.attrs === "object") {
    for (const [k, v] of Object.entries(opciones.attrs)) {
      if (v === null || v === undefined || v === false) continue;
      const lowerKey = k.toLowerCase();
      if (lowerKey.startsWith("on") || lowerKey === "srcdoc") continue;
      const strVal = v === true ? "" : String(v);
      if (UNSAFE_URL_ATTRS.has(lowerKey) && UNSAFE_SCHEME_RE.test(strVal)) continue;
      el.setAttribute(k, strVal);
    }
  }
  if (opciones.on && typeof opciones.on === "object") {
    for (const [evt, fn] of Object.entries(opciones.on)) {
      if (typeof fn === "function") el.addEventListener(evt, fn);
    }
  }
  appendChildSafe(el, hijos);
  return el;
}
