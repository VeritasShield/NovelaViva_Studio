/**
 * Novel Library Card Builder (XSS-Safe, ES Module).
 */

import { encodePathSegment, escapeHtml, sanitizeCssColor } from "../dom_utils.js";

export function crearTarjetaNuevaNovela(onOpenModal) {
  const createCard = document.createElement("div");
  createCard.className = "novela-card novela-card-create glass";
  createCard.innerHTML = `
    <div class="create-card-content">
      <div class="create-card-icon">➕</div>
      <div class="create-card-title">Crear Nueva Novela</div>
      <div class="create-card-sub">Configura un nuevo universo y taller editorial</div>
    </div>
  `;
  createCard.addEventListener("click", () => onOpenModal?.());
  return createCard;
}

export function crearTarjetaNovela(nov, handlers = {}) {
  const { onOpenNovel, onCiclarTema, onEliminarNovela, onSubirPortada } = handlers;
  const card = document.createElement("div");
  card.className = "novela-card glass";
  card.dataset.slug = nov.id;
  card.dataset.tema = nov.estilo_visual || nov.estilo || "holografico_oscuro";

  const total = nov.capitulos_count || 0;
  const compilados = nov.capitulos_compilados_count || 0;
  const pct = total > 0 ? Math.round((compilados / total) * 100) : 0;

  let charsHtml = "";
  if (nov.personajes_resumen && nov.personajes_resumen.length > 0) {
    charsHtml = `
      <div class="novela-chars-row">
        <span class="novela-chars-label">Personajes destacados:</span>
        <div class="novela-char-chips">
          ${nov.personajes_resumen.map((p) => {
            const col = sanitizeCssColor(p.color, "#e2e8f0");
            return `
            <span class="char-chip" style="color: ${col}; border-color: ${col}55; background: ${col}15;" title="${escapeHtml(p.nombre)}">
              ${escapeHtml(p.emoji || "👤")} ${escapeHtml(p.nombre)}
            </span>`;
          }).join("")}
          ${nov.personajes_count > nov.personajes_resumen.length ? `<span class="char-chip-more">+${Number(nov.personajes_count - nov.personajes_resumen.length)}</span>` : ""}
        </div>
      </div>
    `;
  }

  const cache = nov.cache_metrics || {};
  const fragmentos = Number(cache.fragmentos || 0);
  const tamanoKb = Number(cache.tamano_kb || 0);
  const slugEnc = encodePathSegment(nov.id);
  const fallbackSvgUrl = `/api/novelas/${slugEnc}/portada.svg`;
  const portadaUrl = escapeHtml(nov.portada_url || fallbackSvgUrl);

  card.innerHTML = `
    <div class="novela-card-banner">
      <img src="${portadaUrl}" data-fallback-src="${escapeHtml(fallbackSvgUrl)}" alt="Portada ${escapeHtml(nov.titulo)}" class="novela-cover-img">
      <div class="novela-banner-overlay">
        <span class="novela-genre-badge" title="${escapeHtml(nov.genero)}">${escapeHtml(nov.genero)}</span>
      </div>
    </div>
    <div class="novela-card-body">
      <h3 class="novela-title" title="${escapeHtml(nov.titulo)}">${escapeHtml(nov.titulo)}</h3>
      <p class="novela-author">Por ${escapeHtml(nov.autor)}</p>

      <div class="novela-progress-section">
        <div class="novela-progress-header">
          <span>Capítulos Compilados</span>
          <span class="novela-progress-val">${compilados} / ${total} (${pct}%)</span>
        </div>
        <div class="novela-progress-bar">
          <div class="novela-progress-fill" style="width: ${pct}%;"></div>
        </div>
      </div>

      ${charsHtml}

      <div class="novela-card-footer">
        <div class="novela-card-footer-meta">
          <div class="novela-cache-badge" title="Fragmentos traducidos almacenados en caché">
            <span>💾 Caché:</span> <strong>${fragmentos}</strong> (${tamanoKb} KB)
          </div>
        </div>
        <div class="novela-card-actions">
          <label class="btn btn-secondary btn-sm btn-subir-portada" title="Subir portada personalizada">
            📷 Portada
            <input type="file" accept="image/*" class="input-portada-file" data-slug="${escapeHtml(nov.id)}" style="display: none;">
          </label>
          <button class="btn btn-secondary btn-sm btn-ciclar-tema" title="Cambiar tema visual de la portada">
            🎨 Tema
          </button>
          <button class="btn btn-danger btn-sm btn-delete-novela" title="Eliminar novela y sus archivos">
            🗑️
          </button>
          <button class="btn btn-primary btn-sm btn-abrir-taller">
            Taller Editorial →
          </button>
        </div>
      </div>
    </div>
  `;

  const coverImg = card.querySelector(".novela-cover-img");
  coverImg?.addEventListener("error", () => {
    const fb = coverImg.getAttribute("data-fallback-src");
    if (fb && coverImg.getAttribute("src") !== fb) {
      coverImg.setAttribute("src", fb);
    }
  }, { once: true });

  card.addEventListener("click", () => onOpenNovel?.(nov.id));

  card.querySelector(".btn-abrir-taller")?.addEventListener("click", (e) => {
    e.stopPropagation();
    onOpenNovel?.(nov.id);
  });

  card.querySelector(".btn-subir-portada")?.addEventListener("click", (e) => e.stopPropagation());

  card.querySelector(".btn-ciclar-tema")?.addEventListener("click", (e) => {
    e.stopPropagation();
    onCiclarTema?.(nov.id, card);
  });

  const btnEliminar = card.querySelector(".btn-delete-novela");
  btnEliminar?.addEventListener("click", (e) => {
    e.stopPropagation();
    onEliminarNovela?.(nov.id, nov.titulo, btnEliminar);
  });

  const inputCover = card.querySelector(".input-portada-file");
  inputCover?.addEventListener("change", async (e) => {
    e.stopPropagation();
    const file = e.target.files?.[0];
    if (!file) return;
    await onSubirPortada?.(nov.id, file, card);
  });

  return card;
}
