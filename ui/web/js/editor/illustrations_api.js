/**
 * HTTP, Clipboard, Badge & Diagnostic UI Helpers for Nano Banana Illustrations Modal (ES Module).
 */

import { crearNodo, encodePathSegment, limpiarNodo, parseJsonErrorSeguro } from "../dom_utils.js";

export function construirUrlIlustraciones(slug, capitulo, slotId = null, accion = null) {
  let url = `/api/capitulos/${encodePathSegment(slug)}/ilustraciones/${encodePathSegment(capitulo)}`;
  if (slotId) url += `/${encodePathSegment(slotId)}`;
  if (accion) url += `/${encodePathSegment(accion)}`;
  return url;
}

export async function ejecutarPeticionJsonSegura(fetchFn, url, init, etiqueta, errFallback) {
  const res = await fetchFn(url, init);
  if (!res.ok) {
    let errData = null;
    try {
      errData = await res.json();
    } catch (err) {
      console.error(`Error leyendo JSON (${etiqueta}):`, err);
    }
    throw new Error(parseJsonErrorSeguro(errData, errFallback));
  }
  return await res.json();
}

export async function copiarTextoPortapapelesSeguro(textareaEl, texto, clipboardImpl = null) {
  const clip = clipboardImpl || globalThis.navigator?.clipboard;
  if (clip && typeof clip.writeText === "function") {
    await clip.writeText(texto);
    return;
  }
  textareaEl.focus();
  textareaEl.select();
  const ok = document.execCommand("copy");
  if (!ok) throw new Error("document.execCommand('copy') devolvió false");
}

export function actualizarBadgeIlustracionesDom(badgeEl, slots) {
  if (!badgeEl) return;
  const lista = Array.isArray(slots) ? slots : [];
  if (lista.length === 0) {
    badgeEl.textContent = "0";
    badgeEl.classList.add("hidden");
    badgeEl.removeAttribute("title");
    return;
  }
  const adjuntas = lista.filter((s) => Boolean(s?.existe_webp)).length;
  badgeEl.textContent = `${adjuntas}/${lista.length}`;
  badgeEl.title = `${adjuntas} de ${lista.length} ilustraciones .webp adjuntas`;
  badgeEl.classList.remove("hidden");
}

export async function refrescarBadgeIlustracionesApi(fetchFn, badgeEl, slug, capitulo) {
  if (!slug || !capitulo) {
    actualizarBadgeIlustracionesDom(badgeEl, []);
    return [];
  }
  try {
    const res = await fetchFn(construirUrlIlustraciones(slug, capitulo));
    if (!res.ok) {
      actualizarBadgeIlustracionesDom(badgeEl, []);
      return [];
    }
    const data = await res.json();
    const slots = Array.isArray(data?.slots) ? data.slots : [];
    actualizarBadgeIlustracionesDom(badgeEl, slots);
    return slots;
  } catch (err) {
    console.warn("No se pudo actualizar el contador de ilustraciones:", err);
    actualizarBadgeIlustracionesDom(badgeEl, []);
    return [];
  }
}

export function clasificarErrorImagenUi(mensaje) {
  const txt = String(mensaje || "").trim();
  if (/l[ií]mite\s*0|limit\s*:\s*0|billing|free\s*tier|facturaci[oó]n/i.test(txt)) {
    return { tipo: "billing", etiqueta: "Free Tier (limit: 0 • Billing requerido)" };
  }
  if (/429|cuota|rpm|rpd|circuit\s*breaker|pausa temporal/i.test(txt)) {
    return { tipo: "quota", etiqueta: "Cuota temporal / Pausa HTTP 429" };
  }
  if (/401|403|credencial|api key/i.test(txt)) {
    return { tipo: "auth", etiqueta: "Credencial API inválida o rechazada" };
  }
  return { tipo: "error", etiqueta: "Error API de Ilustraciones" };
}

export function renderizarBannerErrorImagen(bannerEl, mensaje) {
  if (!bannerEl) return;
  const msg = String(mensaje || "").trim();
  bannerEl.classList.remove("is-billing", "is-quota", "is-auth");
  if (!msg) {
    bannerEl.textContent = "";
    bannerEl.classList.add("hidden");
    return;
  }
  const clas = clasificarErrorImagenUi(msg);
  if (clas.tipo === "billing") bannerEl.classList.add("is-billing");
  else if (clas.tipo === "quota") bannerEl.classList.add("is-quota");
  const prefijo = `[${clas.etiqueta}] `;
  bannerEl.textContent = msg.startsWith("[") ? msg : `${prefijo}${msg}`;
  bannerEl.classList.remove("hidden");
}

export function renderizarBarraDiagnosticoApi(contenedor, diag) {
  if (!contenedor) return;
  limpiarNodo(contenedor);
  if (!diag || typeof diag !== "object" || typeof diag.tiene_claves !== "boolean") {
    contenedor.classList.add("hidden");
    return;
  }
  const cbEstado = diag.circuit_breaker_modelo?.estado || "CLOSED";
  const modelo = diag.modelo_imagen_api || "gemini-2.5-flash-image";
  const probeOk = Boolean(diag.probe?.ok);
  const visible = Boolean(diag.probe?.modelo_activo_visible);

  const pills = [
    crearNodo("span", {
      className: `ilus-diag-pill ${diag.tiene_claves ? "is-ok" : "is-warn"}`,
      text: diag.tiene_claves ? `🔑 ${diag.claves_configuradas || 1} clave(s) API` : "⚠️ Sin clave API (solo manual)",
    }),
    crearNodo("span", {
      className: `ilus-diag-pill ${probeOk && visible ? "is-ok" : "is-warn"}`,
      text: probeOk
        ? `🎨 ${modelo} (${visible ? "visible en cuenta" : "no listado en probe"})`
        : `🎨 ${modelo}`,
    }),
  ];
  if (cbEstado !== "CLOSED") {
    pills.push(crearNodo("span", { className: "ilus-diag-pill is-warn", text: `⚡ CB ${cbEstado}` }));
  }
  if (diag.tiene_claves && diag.probe?.error) {
    pills.push(crearNodo("span", {
      className: "ilus-diag-pill is-warn",
      text: "ℹ️ Probe $0 COP: sin respuesta",
      attrs: { title: String(diag.probe.error) },
    }));
  }
  pills.forEach((p) => contenedor.appendChild(p));
  contenedor.classList.remove("hidden");
}

export async function obtenerDiagnosticoApiImagenes(fetchFn, forzarRefresh = false) {
  try {
    const q = forzarRefresh ? "?forzar_refresh=true" : "";
    const res = await fetchFn(`/api/capitulos/ilustraciones/diagnostico-api${q}`);
    if (!res?.ok) return null;
    const data = await res.json();
    if (!data || typeof data.tiene_claves !== "boolean") return null;
    return data;
  } catch (err) {
    console.warn("Probe diagnóstico API de ilustraciones omitido:", err);
    return null;
  }
}
