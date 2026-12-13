/**
 * NovelaViva Studio - Compiler & On-Demand Image API Settings Form Helper (ES Module).
 * Delegación segura DOM para mantener settings_modal.js bajo su techo estricto de líneas.
 */

import { parseJsonErrorSeguro } from "./dom_utils.js";

function _sincronizarOpcionesCatalogo(selectEl, catalogo, valorActual) {
  if (!selectEl) return;
  if (Array.isArray(catalogo) && catalogo.length > 0) {
    const nodos = catalogo.map((item) => {
      const opt = document.createElement("option");
      if (typeof item === "string") {
        opt.value = item;
        opt.textContent = item;
      } else {
        opt.value = item?.id || "";
        opt.textContent = item?.label || item?.id || "";
      }
      return opt;
    }).filter((opt) => opt.value);
    if (nodos.length > 0) {
      selectEl.replaceChildren(...nodos);
    }
  }
  if (valorActual) {
    selectEl.value = valorActual;
  }
}

export async function cargarFormularioCompilador(fetchImpl = null) {
  const fnFetch = fetchImpl || globalThis.fetch;
  try {
    const res = await fnFetch("/api/config/compilador");
    if (!res.ok) return null;
    const data = await res.json();
    const checkGenericas = document.getElementById("check-permitir-vinetas-genericas");
    const inputMaxVinetas = document.getElementById("input-max-vinetas");
    const inputMaxNotas = document.getElementById("input-max-notas");
    const inputMaxIlus = document.getElementById("input-max-ilustraciones");
    const selModeloImg = document.getElementById("select-modelo-imagen-api");
    const selAspect = document.getElementById("select-aspect-ratio-ilustraciones");

    if (checkGenericas) checkGenericas.checked = !!data.permitir_vinetas_decorativas_genericas;
    if (inputMaxVinetas) inputMaxVinetas.value = data.max_vinetas_por_capitulo ?? 0;
    if (inputMaxNotas) inputMaxNotas.value = data.max_notas_editor_por_capitulo ?? 2;
    if (inputMaxIlus) inputMaxIlus.value = data.max_ilustraciones_por_capitulo ?? 2;
    _sincronizarOpcionesCatalogo(
      selModeloImg,
      data.modelos_imagen_disponibles,
      data.modelo_imagen_api || "gemini-2.5-flash-image",
    );
    _sincronizarOpcionesCatalogo(
      selAspect,
      data.aspect_ratios_disponibles,
      data.aspect_ratio_ilustraciones || "3:4",
    );
    return data;
  } catch (err) {
    console.warn("No se pudo cargar configuración del compilador:", err);
    return null;
  }
}

export async function guardarFormularioCompilador(fetchImpl = null) {
  const fnFetch = fetchImpl || globalThis.fetch;
  const num = (id, min, max, def) => {
    const v = parseInt(document.getElementById(id)?.value ?? String(def), 10);
    return Math.min(max, Math.max(min, Number.isNaN(v) ? def : v));
  };
  const selModeloImg = document.getElementById("select-modelo-imagen-api");
  const selAspect = document.getElementById("select-aspect-ratio-ilustraciones");
  const payload = {
    permitir_vinetas_decorativas_genericas: !!document.getElementById("check-permitir-vinetas-genericas")?.checked,
    max_vinetas_por_capitulo: num("input-max-vinetas", 0, 10, 0),
    max_notas_editor_por_capitulo: num("input-max-notas", 0, 5, 2),
    max_ilustraciones_por_capitulo: num("input-max-ilustraciones", 0, 5, 2),
    modelo_imagen_api: selModeloImg?.value || "gemini-2.5-flash-image",
    aspect_ratio_ilustraciones: selAspect?.value || "3:4",
  };
  const res = await fnFetch("/api/config/compilador", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(parseJsonErrorSeguro(errData, "Error al guardar configuración del compilador."));
  }
  return await res.json();
}
