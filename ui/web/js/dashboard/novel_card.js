/**
 * Novel Library Card Builder (Safe-DOM, ES Module).
 */

import { crearNodo, encodePathSegment } from "../dom_utils.js";

export function crearTarjetaNuevaNovela(onOpenModal) {
  return crearNodo(
    "div",
    {
      className: "novela-card novela-card-create glass",
      on: { click: () => onOpenModal?.() },
    },
    [
      crearNodo("div", { className: "create-card-content" }, [
        crearNodo("div", { className: "create-card-icon", text: "➕" }),
        crearNodo("div", { className: "create-card-title", text: "Crear Nueva Novela" }),
        crearNodo("div", { className: "create-card-sub", text: "Configura un nuevo universo y taller editorial" }),
      ]),
    ]
  );
}

export function crearTarjetaNovela(nov, handlers = {}) {
  const {
    onOpenNovel,
    onCiclarTema,
    onEditarNovela,
    onReiniciarNovela,
    onEliminarNovela,
    onSubirPortada,
    coverVersion = 0,
  } = handlers;

  const slugEnc = encodePathSegment(nov.id);
  const fallbackSvgUrl = `/api/novelas/${slugEnc}/portada.svg`;
  const basePortada = nov.portada_url || `/api/novelas/${slugEnc}/portada`;
  const portadaSrc = coverVersion ? `${basePortada}${basePortada.includes("?") ? "&" : "?"}t=${coverVersion}` : basePortada;

  const total = Number(nov.capitulos_count || 0);
  const compilados = Number(nov.capitulos_compilados_count || 0);
  const pct = total > 0 ? Math.round((compilados / total) * 100) : 0;

  const coverImg = crearNodo("img", {
    className: "novela-cover-img",
    attrs: {
      src: portadaSrc,
      alt: `Portada ${nov.titulo || nov.id}`,
      "data-fallback-src": fallbackSvgUrl,
    },
  });
  coverImg.addEventListener(
    "error",
    () => {
      if (coverImg.getAttribute("src") !== fallbackSvgUrl) {
        coverImg.setAttribute("src", fallbackSvgUrl);
      }
    },
    { once: true }
  );

  const sinopsisTexto = String(nov.sinopsis || "").trim();
  const charsList = Array.isArray(nov.personajes_resumen) ? nov.personajes_resumen : [];
  const charsRow =
    charsList.length > 0
      ? crearNodo("div", { className: "novela-chars-row" }, [
          crearNodo("span", { className: "novela-chars-label", text: "Personajes destacados:" }),
          crearNodo("div", { className: "novela-char-chips" }, [
            ...charsList.map((p) =>
              crearNodo("span", {
                className: "char-chip",
                text: `${p.emoji || "👤"} ${p.nombre || p.id || ""}`,
                attrs: { title: p.nombre || p.id || "" },
              })
            ),
            Number(nov.personajes_count || 0) > charsList.length
              ? crearNodo("span", {
                  className: "char-chip-more",
                  text: `+${Number(nov.personajes_count) - charsList.length}`,
                })
              : null,
          ]),
        ])
      : null;

  const cache = nov.cache_metrics || {};
  const inputPortada = crearNodo("input", {
    className: "input-portada-file hidden",
    dataset: { slug: nov.id },
    attrs: { type: "file", accept: "image/*" },
  });
  inputPortada.addEventListener("change", async (e) => {
    e.stopPropagation();
    const file = e.target.files?.[0];
    if (!file) return;
    await onSubirPortada?.(nov.id, file, card);
    e.target.value = "";
  });

  const btnEliminar = crearNodo("button", {
    className: "btn btn-danger btn-sm btn-delete-novela",
    text: "🗑️",
    attrs: { type: "button", title: "Eliminar novela y sus archivos" },
    on: {
      click: (e) => {
        e.stopPropagation();
        onEliminarNovela?.(nov.id, nov.titulo, btnEliminar);
      },
    },
  });

  const card = crearNodo(
    "div",
    {
      className: "novela-card glass",
      dataset: { slug: nov.id, tema: nov.estilo_visual || nov.estilo || "holografico_oscuro" },
      on: { click: () => onOpenNovel?.(nov.id) },
    },
    [
      crearNodo("div", { className: "novela-card-banner" }, [
        coverImg,
        crearNodo("div", { className: "novela-banner-overlay" }, [
          crearNodo("span", {
            className: "novela-genre-badge",
            text: nov.genero || "Fantasía",
            attrs: { title: nov.genero || "Fantasía" },
          }),
        ]),
      ]),
      crearNodo("div", { className: "novela-card-body" }, [
        crearNodo("h3", { className: "novela-title", text: nov.titulo || nov.id, attrs: { title: nov.titulo || nov.id } }),
        crearNodo("p", { className: "novela-author", text: `Por ${nov.autor || "Autor Desconocido"}` }),
        sinopsisTexto
          ? crearNodo("p", { className: "novela-synopsis", text: sinopsisTexto, attrs: { title: sinopsisTexto } })
          : null,
        crearNodo("div", { className: "novela-progress-section" }, [
          crearNodo("div", { className: "novela-progress-header" }, [
            crearNodo("span", { text: "Capítulos Compilados" }),
            crearNodo("span", { className: "novela-progress-val", text: `${compilados} / ${total} (${pct}%)` }),
          ]),
          crearNodo("div", { className: "novela-progress-bar" }, [
            crearNodo("progress", { className: "novela-progress-native", attrs: { max: "100", value: String(pct) } }),
          ]),
        ]),
        charsRow,
        crearNodo("div", { className: "novela-card-footer" }, [
          crearNodo("div", { className: "novela-card-footer-meta" }, [
            crearNodo("div", {
              className: "novela-cache-badge",
              attrs: { title: "Fragmentos traducidos almacenados en caché" },
            }, [
              crearNodo("span", { text: "💾 Caché: " }),
              crearNodo("strong", { text: String(Number(cache.fragmentos || 0)) }),
              ` (${Number(cache.tamano_kb || 0)} KB)`,
            ]),
          ]),
          crearNodo("div", { className: "novela-card-actions" }, [
            crearNodo(
              "label",
              {
                className: "btn btn-secondary btn-sm btn-subir-portada",
                attrs: { title: "Subir portada personalizada" },
                on: { click: (e) => e.stopPropagation() },
              },
              ["📷 Portada", inputPortada]
            ),
            crearNodo("button", {
              className: "btn btn-secondary btn-sm btn-ciclar-tema",
              text: "🎨 Tema",
              attrs: { type: "button", title: "Cambiar tema visual" },
              on: {
                click: (e) => {
                  e.stopPropagation();
                  onCiclarTema?.(nov.id, card);
                },
              },
            }),
            crearNodo("button", {
              className: "btn btn-secondary btn-sm btn-editar-novela",
              text: "✏️ Editar",
              attrs: { type: "button", title: "Editar metadatos y portada" },
              on: {
                click: (e) => {
                  e.stopPropagation();
                  onEditarNovela?.(nov);
                },
              },
            }),
            crearNodo("button", {
              className: "btn btn-secondary btn-sm btn-reset-novela",
              text: "♻️ Reiniciar",
              attrs: { type: "button", title: "Reiniciar novela a estado cero" },
              on: {
                click: (e) => {
                  e.stopPropagation();
                  onReiniciarNovela?.(nov);
                },
              },
            }),
            btnEliminar,
            crearNodo("button", {
              className: "btn btn-primary btn-sm btn-abrir-taller",
              text: "Taller Editorial →",
              attrs: { type: "button" },
              on: {
                click: (e) => {
                  e.stopPropagation();
                  onOpenNovel?.(nov.id);
                },
              },
            }),
          ]),
        ]),
      ]),
    ]
  );

  return card;
}
