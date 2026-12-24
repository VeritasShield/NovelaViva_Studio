/**
 * NovelaViva Studio - Scoped API client for Estudio FX (ES Module, Safe DOM).
 */

function _querySlug(novelaSlug) {
  return novelaSlug ? `?novela_slug=${encodeURIComponent(novelaSlug)}` : "";
}

async function _parseJsonOrThrow(res, fallbackMsg) {
  if (!res.ok) {
    let detail = fallbackMsg;
    try {
      const err = await res.json();
      if (err && err.detail) detail = String(err.detail);
    } catch (_err) {
      detail = fallbackMsg;
    }
    throw new Error(detail);
  }
  return res.json();
}

export function construirUrlCustomCss(novelaSlug = null) {
  const ts = Date.now();
  if (novelaSlug) {
    return `/api/efectos/custom.css?novela_slug=${encodeURIComponent(novelaSlug)}&t=${ts}`;
  }
  return `/api/efectos/custom.css?t=${ts}`;
}

export async function fetchCatalogoFx(novelaSlug = null) {
  const res = await fetch(`/api/efectos/catalogo${_querySlug(novelaSlug)}`);
  return _parseJsonOrThrow(res, "Error al obtener catálogo de efectos.");
}

export async function aprobarPropuestaFxApi(id, novelaSlug = null, payload = { modo_aplicacion: "etiqueta" }) {
  const res = await fetch(`/api/efectos/propuestas/${encodeURIComponent(id)}/aprobar${_querySlug(novelaSlug)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return _parseJsonOrThrow(res, "Error al aprobar propuesta.");
}

export async function descartarPropuestaFxApi(id, novelaSlug = null) {
  const res = await fetch(`/api/efectos/propuestas/${encodeURIComponent(id)}${_querySlug(novelaSlug)}`, {
    method: "DELETE",
  });
  return _parseJsonOrThrow(res, "Error al descartar propuesta.");
}

export async function guardarReglaFxApi(payload, novelaSlug = null) {
  const res = await fetch(`/api/efectos/regla${_querySlug(novelaSlug)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return _parseJsonOrThrow(res, "Error al guardar regla.");
}

export async function cambiarModoReglaFxApi(id, modoAplicacion, alcance = null, novelaSlug = null) {
  const body = { modo_aplicacion: modoAplicacion };
  if (alcance && alcance !== "base") body.alcance = alcance;
  const res = await fetch(`/api/efectos/regla/${encodeURIComponent(id)}/modo${_querySlug(novelaSlug)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return _parseJsonOrThrow(res, "Error al cambiar modo de aplicación.");
}

export async function promoverReglaGlobalFxApi(id, novelaSlug = null) {
  const res = await fetch(`/api/efectos/regla/${encodeURIComponent(id)}/promover${_querySlug(novelaSlug)}`, {
    method: "POST",
  });
  return _parseJsonOrThrow(res, "Error al promover regla a Global.");
}

export async function asignarLegadoNovelaFxApi(id, novelaSlug) {
  const res = await fetch(`/api/efectos/regla/${encodeURIComponent(id)}/asignar-novela`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ novela_slug: novelaSlug }),
  });
  return _parseJsonOrThrow(res, "Error al asignar regla a la novela.");
}

export async function eliminarReglaFxApi(id, alcance = null, novelaSlug = null) {
  const params = new URLSearchParams();
  if (novelaSlug) params.set("novela_slug", novelaSlug);
  if (alcance && alcance !== "base") params.set("alcance", alcance);
  const qs = params.toString() ? `?${params.toString()}` : "";
  const res = await fetch(`/api/efectos/regla/${encodeURIComponent(id)}${qs}`, {
    method: "DELETE",
  });
  return _parseJsonOrThrow(res, "Error al eliminar regla.");
}

export function leerPayloadReglaManual(slug = null) {
  const inputId = document.getElementById("input-regla-id");
  const id = inputId?.value.trim().toLowerCase().replace(/[^a-z0-9_-]/g, "_");
  if (!id) return null;
  const selAlc = document.getElementById("select-regla-alcance");
  const selModo = document.getElementById("select-regla-modo");
  const clasesRaw = document.getElementById("input-regla-clases")?.value.trim() || `fx-${id}`;
  const frasesRaw = document.getElementById("input-regla-frases")?.value || "";
  const ctxRaw = document.getElementById("input-regla-contexto")?.value || "";
  return {
    id_efecto: id,
    clases_aplicar: clasesRaw.split(/[,\s]+/).filter(Boolean),
    frases_o_palabras_dialogo: frasesRaw.split(",").map((s) => s.trim().toLowerCase()).filter(Boolean),
    contexto_previo_requerido: ctxRaw.split(",").map((s) => s.trim().toLowerCase()).filter(Boolean),
    sumar_grito_si_exclamacion: !!document.getElementById("check-regla-grito")?.checked,
    alcance: selAlc?.value === "global" || !slug ? "global" : "novela",
    modo_aplicacion: selModo?.value === "automatico" ? "automatico" : "etiqueta",
  };
}

export function limpiarFormularioReglaManual() {
  ["input-regla-id", "input-regla-clases", "input-regla-frases", "input-regla-contexto"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.value = "";
  });
  const checkGrito = document.getElementById("check-regla-grito");
  if (checkGrito) checkGrito.checked = false;
}
