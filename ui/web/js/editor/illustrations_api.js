/**
 * HTTP & Clipboard Transport Helpers for Nano Banana Illustrations Modal (ES Module).
 */

import { encodePathSegment, parseJsonErrorSeguro } from "../dom_utils.js";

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
