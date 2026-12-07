/**
 * Surgical AI Entity Resolution & Alias Linking Controller (ES Module).
 * Provides interactive badge customization and linking to existing characters.
 */

import { escapeHtml, mostrarToast, sanitizeCssColor } from "./dom_utils.js";

export class EntityModalController {
  constructor({ getEditorState = null } = {}) {
    this.getEditorState = getEditorState;
    this.scanModal = document.getElementById("modal-scan-entidades");
    this.vincularModal = document.getElementById("modal-vincular-alias");
    this.reconocidosBox = document.getElementById("scan-reconocidos-box");
    this.reconocidosList = document.getElementById("scan-reconocidos-list");
    this.cardsContainer = document.getElementById("scan-entidades-cards");
    this.selectVincular = document.getElementById("select-vincular-personaje");
    this.aliasNombreLabel = document.getElementById("vincular-alias-nombre");

    this.aliasActualParaVincular = null;
    this.cardElementParaVincular = null;

    this.initEventListeners();
  }

  initEventListeners() {
    document.getElementById("btn-fast-scan")?.addEventListener("click", () => this.ejecutarFastScan());
    document.getElementById("btn-cerrar-modal-scan")?.addEventListener("click", () => this.cerrarScanModal());
    document.getElementById("btn-cerrar-scan-bottom")?.addEventListener("click", () => this.cerrarScanModal());
    document.getElementById("btn-cerrar-modal-vincular")?.addEventListener("click", () => this.cerrarVincularModal());
    document.getElementById("btn-cancelar-vincular")?.addEventListener("click", () => this.cerrarVincularModal());
    document.getElementById("btn-confirmar-vincular")?.addEventListener("click", () => this.confirmarVincular());
  }

  async ejecutarFastScan() {
    const state = this.getEditorState?.() || {};
    const slug = state.slug;
    const texto = state.texto;
    const nombre = state.nombreCapitulo;

    if (!slug) {
      mostrarToast("Selecciona una novela primero.", "error");
      return;
    }
    if (!texto?.trim()) {
      mostrarToast("Ingresa texto crudo para escanear entidades.", "error");
      return;
    }

    const btn = document.getElementById("btn-fast-scan");
    if (btn) btn.disabled = true;

    try {
      mostrarToast("Ejecutando Fast Scan con IA Quirúrgica...", "info");
      const res = await fetch("/api/capitulos/escanear", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          novela_slug: slug,
          nombre_capitulo: nombre,
          texto_crudo: texto,
        }),
      });

      if (!res.ok) throw new Error("Fallo en el escaneo de entidades");
      const data = await res.json();
      this.renderScanResultados(data);
      this.abrirScanModal();
    } catch (err) {
      mostrarToast(err.message, "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  renderScanResultados(data) {
    if (data.reconocidos && data.reconocidos.length > 0) {
      this.reconocidosBox.style.display = "block";
      this.reconocidosList.innerHTML = data.reconocidos
        .map(
          (r) =>
            `<span style="padding: 0.2rem 0.5rem; background: rgba(16, 185, 129, 0.2); color: #6ee7b7; border-radius: 4px; font-size: 0.75rem;">✓ ${escapeHtml(r)}</span>`
        )
        .join("");
    } else {
      this.reconocidosBox.style.display = "none";
      this.reconocidosList.innerHTML = "";
    }

    this.cardsContainer.innerHTML = "";
    if (!data.nuevas_entidades || data.nuevas_entidades.length === 0) {
      this.cardsContainer.innerHTML = `
        <p style="color: var(--text-muted); font-size: 0.85rem; padding: 1rem; text-align: center;">
          No se descubrieron nuevas entidades en este fragmento. El elenco conocido está completo.
        </p>
      `;
      return;
    }

    data.nuevas_entidades.forEach((ent) => this.renderEntityCard(ent));
  }

  renderEntityCard(ent) {
    const card = document.createElement("div");
    card.className = "entity-card";
    const idEsc = escapeHtml(ent.id);
    const nomEsc = escapeHtml(ent.nombre_mostrar);
    const emojiEsc = escapeHtml(ent.emoji || "👤");
    const colTxt = sanitizeCssColor(ent.color_texto, "#fef08a");
    const colBg = sanitizeCssColor(ent.color_fondo, "rgba(45, 26, 14, 0.6)");
    const colBrd = sanitizeCssColor(ent.color_borde, "rgba(217, 119, 6, 0.4)");

    card.innerHTML = `
      <div style="display: flex; justify-content: space-between; align-items: center;">
        <span class="entity-badge-preview" id="badge-${idEsc}" style="color: ${colTxt}; background: ${colBg}; border-color: ${colBrd};">
          [ <span id="badge-emoji-${idEsc}">${emojiEsc}</span> <span id="badge-name-${idEsc}">${nomEsc}</span> ]
        </span>
        <span style="font-size: 0.72rem; color: var(--text-dim); font-family: var(--font-mono);">ID: ${idEsc}</span>
      </div>

      <div class="entity-controls-grid">
        <div class="form-group">
          <label class="form-label">Nombre</label>
          <input type="text" id="input-name-${idEsc}" class="input-custom" value="${nomEsc}">
        </div>

        <div class="form-group">
          <label class="form-label">Emoji</label>
          <input type="text" id="input-emoji-${idEsc}" class="input-custom" value="${emojiEsc}" style="max-width: 60px; text-align: center;">
        </div>

        <div class="form-group">
          <label class="form-label">Género (Atribución)</label>
          <select id="select-gen-${idEsc}" class="select-custom">
            <option value="M" ${ent.genero === "M" ? "selected" : ""}>M (Masculino)</option>
            <option value="F" ${ent.genero === "F" ? "selected" : ""}>F (Femenino)</option>
            <option value="O" ${ent.genero === "O" ? "selected" : ""}>O (Otro/Neutro)</option>
          </select>
        </div>
      </div>

      <div style="display: flex; gap: 0.5rem; justify-content: flex-end; margin-top: 0.5rem;">
        <button class="btn btn-secondary btn-ignorar" style="padding: 0.3rem 0.6rem; font-size: 0.75rem;">
          ✕ Ignorar
        </button>
        <button class="btn btn-secondary btn-vincular" style="padding: 0.3rem 0.6rem; font-size: 0.75rem;">
          🔗 Vincular a Existente
        </button>
        <button class="btn btn-primary btn-aprobar" style="padding: 0.3rem 0.75rem; font-size: 0.75rem;">
          ✓ Aprobar y Persistir
        </button>
      </div>
    `;

    const inputName = card.querySelector(`#input-name-${ent.id}`);
    const inputEmoji = card.querySelector(`#input-emoji-${ent.id}`);
    const badgeName = card.querySelector(`#badge-name-${ent.id}`);
    const badgeEmoji = card.querySelector(`#badge-emoji-${ent.id}`);

    inputName?.addEventListener("input", (e) => {
      if (badgeName) badgeName.textContent = e.target.value;
    });
    inputEmoji?.addEventListener("input", (e) => {
      if (badgeEmoji) badgeEmoji.textContent = e.target.value;
    });

    card.querySelector(".btn-ignorar")?.addEventListener("click", () => card.remove());
    card.querySelector(".btn-vincular")?.addEventListener("click", () => this.abrirVincularModal(ent.nombre_mostrar, card));
    card.querySelector(".btn-aprobar")?.addEventListener("click", () => this.persistirEntidad(ent, card));

    this.cardsContainer.appendChild(card);
  }

  async persistirEntidad(entOriginal, cardElem) {
    const state = this.getEditorState?.() || {};
    const slug = state.slug;
    const nombre = cardElem.querySelector(`#input-name-${entOriginal.id}`)?.value.trim() || entOriginal.nombre_mostrar;
    const emoji = cardElem.querySelector(`#input-emoji-${entOriginal.id}`)?.value.trim() || entOriginal.emoji;
    const genero = cardElem.querySelector(`#select-gen-${entOriginal.id}`)?.value || entOriginal.genero;

    const payload = {
      novela_slug: slug,
      id: entOriginal.id,
      nombre_mostrar: nombre,
      tipo: entOriginal.tipo,
      alias: entOriginal.alias || [],
      genero: genero,
      emoji: emoji,
      color_texto: entOriginal.color_texto,
      color_fondo: entOriginal.color_fondo,
      color_borde: entOriginal.color_borde,
      fuente_especial: entOriginal.fuente_especial || "Cinzel",
      personalidad: entOriginal.personalidad || "",
    };

    try {
      const res = await fetch("/api/entidades/persistir", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) throw new Error("Fallo al persistir personaje");
      mostrarToast(`Personaje '${nombre}' guardado para siempre.`, "success");
      cardElem.remove();

      if (state.novelaData?.personajes) {
        state.novelaData.personajes[entOriginal.id] = payload;
      }
    } catch (err) {
      mostrarToast(err.message, "error");
    }
  }

  abrirVincularModal(aliasNombre, cardElem) {
    this.aliasActualParaVincular = aliasNombre;
    this.cardElementParaVincular = cardElem;

    if (this.aliasNombreLabel) {
      this.aliasNombreLabel.textContent = `"${aliasNombre}"`;
    }

    if (this.selectVincular) {
      this.selectVincular.innerHTML = "";
      const state = this.getEditorState?.() || {};
      const personajes = state.novelaData?.personajes || {};

      Object.entries(personajes).forEach(([pid, pdata]) => {
        const opt = document.createElement("option");
        opt.value = pid;
        opt.textContent = `${pdata.emoji || "👤"} ${pdata.nombre_mostrar || pid} (${pid})`;
        this.selectVincular.appendChild(opt);
      });
    }

    this.vincularModal?.classList.add("active");
  }

  cerrarVincularModal() {
    this.vincularModal?.classList.remove("active");
    this.aliasActualParaVincular = null;
    this.cardElementParaVincular = null;
  }

  async confirmarVincular() {
    const state = this.getEditorState?.() || {};
    const slug = state.slug;
    const pid = this.selectVincular?.value;
    const alias = this.aliasActualParaVincular;

    if (!slug || !pid || !alias) return;

    try {
      const res = await fetch(`/api/entidades/${slug}/vincular`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          personaje_id: pid,
          nuevo_alias: alias,
        }),
      });

      if (!res.ok) throw new Error("Fallo al vincular alias");
      mostrarToast(`Alias '${alias}' vinculado exitosamente a ${pid}.`, "success");
      const card = this.cardElementParaVincular;
      this.cerrarVincularModal();
      card?.remove();

      const p = state.novelaData?.personajes?.[pid];
      if (p) {
        p.alias = p.alias || [];
        if (!p.alias.includes(alias)) p.alias.push(alias);
      }
    } catch (err) {
      mostrarToast(err.message, "error");
    }
  }

  abrirScanModal() {
    this.scanModal?.classList.add("active");
  }

  cerrarScanModal() {
    this.scanModal?.classList.remove("active");
  }
}
