/**
 * Chapter Navigator & Editor Metrics Helper (ES Module, Safe DOM).
 * Centraliza listado/creación correlativa de capítulos, conteo en vivo y guardado crudo.
 */

import { crearNodo, limpiarNodo, mostrarToast } from "../dom_utils.js";

export function poblarSelectCapitulos(selectEl, crudos = [], compilados = []) {
  const todos = Array.from(new Set([...(crudos || []), ...(compilados || [])])).sort((a, b) =>
    a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" }),
  );
  if (!selectEl) return todos;
  limpiarNodo(selectEl);
  selectEl.appendChild(crearNodo("option", { attrs: { value: "" }, text: "-- Nuevo Capítulo --" }));
  todos.forEach((cap) => {
    selectEl.appendChild(crearNodo("option", { attrs: { value: cap }, text: cap }));
  });
  return todos;
}

export function calcularSiguienteCapitulo(capitulosExistentes, nombreActual = "") {
  if (!capitulosExistentes || capitulosExistentes.length === 0) return "capitulo_1";

  const actual = String(nombreActual || "").trim();
  const matchActual = actual.match(/^(.*?)(\d+)$/);
  if (matchActual) {
    const prefix = matchActual[1];
    const digits = matchActual[2];
    const nextNum = parseInt(digits, 10) + 1;
    return `${prefix}${String(nextNum).padStart(digits.length, "0")}`;
  }

  let maxNum = 0;
  let bestPrefix = "capitulo_";
  capitulosExistentes.forEach((cap) => {
    const m = cap.match(/^(.*?)(\d+)$/);
    if (m) {
      const n = parseInt(m[2], 10);
      if (n > maxNum) {
        maxNum = n;
        bestPrefix = m[1];
      }
    }
  });

  return maxNum > 0 ? `${bestPrefix}${maxNum + 1}` : `capitulo_${capitulosExistentes.length + 1}`;
}

export function actualizarDomEstadisticas(texto, { statPalabras = null, statParrafos = null, statTiempo = null } = {}) {
  const contenido = String(texto || "");
  const palabras = contenido.trim() ? contenido.trim().split(/\s+/).length : 0;
  const parrafos = contenido.trim() ? contenido.split(/\n\s*\n/).filter((p) => p.trim()).length : 0;
  const minutos = palabras === 0 ? 0 : Math.max(1, Math.round(palabras / 200));

  if (statPalabras) statPalabras.textContent = palabras.toLocaleString();
  if (statParrafos) statParrafos.textContent = parrafos.toLocaleString();
  if (statTiempo) statTiempo.textContent = `${minutos} min`;
}

export async function guardarCapituloCrudo({ novelaSlug, nombre, texto, novelaData = null, onNuevoCrudo = null }) {
  const capNombre = String(nombre || "").trim() || "capitulo_1";
  const contenido = String(texto || "");
  if (!contenido.trim()) {
    mostrarToast("El texto crudo está vacío.", "error");
    return false;
  }

  try {
    const res = await fetch("/api/capitulos/guardar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        novela_slug: novelaSlug,
        nombre_capitulo: capNombre,
        texto_crudo: contenido,
      }),
    });
    if (!res.ok) throw new Error("Fallo al guardar archivo");
    mostrarToast(`Capítulo '${capNombre}' guardado exitosamente.`, "success");

    if (novelaData && Array.isArray(novelaData.capitulos_crudos) && !novelaData.capitulos_crudos.includes(capNombre)) {
      novelaData.capitulos_crudos.push(capNombre);
      onNuevoCrudo?.(capNombre);
    }
    return true;
  } catch (err) {
    mostrarToast(err.message, "error");
    return false;
  }
}
