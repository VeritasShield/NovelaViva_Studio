/**
 * scraper_ui.js - Controlador Frontend para el Scraper Web Autónomo (ES Module <= 350 LOC).
 * Reutiliza el bus WebSocket único (`TelemetryClient`) filtrando estrictamente por `activeJobId`.
 */

import { parseJsonErrorSeguro } from "./dom_utils.js";

const MAX_SCRAPER_LOGS = 200;

export class ScraperUIController {
  constructor({ telemetry = null, getCurrentSlug = null, onCompleted = null } = {}) {
    this.telemetry = telemetry;
    this.getCurrentSlug = getCurrentSlug;
    this.onCompleted = onCompleted;
    this.activeJobId = null;
    this.initScraperUI();
  }

  initScraperUI() {
    const btnAbrir = document.getElementById("btn-abrir-scraper");
    const modal = document.getElementById("modal-scraper");
    const btnCerrarHeader = document.getElementById("btn-cerrar-modal-scraper");
    const btnCerrarFooter = document.getElementById("btn-cerrar-scraper-modal");
    const modoSelect = document.getElementById("scraper-modo");
    const btnIniciar = document.getElementById("btn-iniciar-scraping");
    const btnCancelar = document.getElementById("btn-cancelar-scraper-job");
    const selectNovela = document.getElementById("scraper-novela-slug");

    if (!btnAbrir || !modal) return;

    btnAbrir.addEventListener("click", () => {
      this.poblarNovelasDisponibles(selectNovela);
      modal.classList.add("active");
    });

    [btnCerrarHeader, btnCerrarFooter].forEach((btn) => {
      btn?.addEventListener("click", () => modal.classList.remove("active"));
    });

    modoSelect?.addEventListener("change", () => {
      const modo = modoSelect.value;
      const cSingle = document.getElementById("scraper-campos-single");
      const cRange = document.getElementById("scraper-campos-range");
      const cCrawl = document.getElementById("scraper-campos-crawl");
      const urlInput = document.getElementById("scraper-url");
      const urlHelp = document.getElementById("scraper-url-help");

      if (cSingle) cSingle.style.display = modo === "single" ? "grid" : "none";
      if (cRange) cRange.style.display = modo === "range" ? "grid" : "none";
      if (cCrawl) cCrawl.style.display = modo === "crawl" ? "grid" : "none";

      if (urlInput && urlHelp) {
        if (modo === "range") {
          urlInput.placeholder = "https://ejemplo.com/novela/capitulo-{}";
          urlHelp.textContent = "Usa '{}' donde irá el número (ej. https://sitio.com/ch-{})";
        } else if (modo === "crawl") {
          urlInput.placeholder = "https://ejemplo.com/novela/capitulo-1";
          urlHelp.textContent = "URL del primer capítulo. El scraper seguirá los enlaces de siguiente capítulo.";
        } else {
          urlInput.placeholder = "https://ejemplo.com/novela/capitulo-1";
          urlHelp.textContent = "Introduce la URL del capítulo a descargar.";
        }
      }
    });

    btnIniciar?.addEventListener("click", () => this.iniciarScraping());
    btnCancelar?.addEventListener("click", () => this.cancelarScraping());

    this.telemetry?.addListener?.((data) => this.procesarEventoWebSocket(data));
  }

  async poblarNovelasDisponibles(selectElem) {
    if (!selectElem) return;
    try {
      const resp = await fetch("/api/novelas");
      if (!resp.ok) return;
      const novelas = await resp.json();
      selectElem.innerHTML = "";

      const selectDashboard = document.getElementById("select-novela");
      const novelaActual = this.getCurrentSlug?.() || (selectDashboard ? selectDashboard.value : null);

      novelas.forEach((n) => {
        const opt = document.createElement("option");
        opt.value = n.slug || n.id;
        opt.textContent = n.titulo || n.nombre || n.slug;
        if (novelaActual && opt.value === novelaActual) {
          opt.selected = true;
        }
        selectElem.appendChild(opt);
      });
    } catch (e) {
      console.warn("Error al cargar novelas en scraper modal:", e);
    }
  }

  appendLogLine(logList, text, color) {
    while (logList.childElementCount >= MAX_SCRAPER_LOGS) {
      logList.firstElementChild?.remove();
    }
    const item = document.createElement("div");
    item.style.color = color;
    item.textContent = text;
    logList.appendChild(item);
    logList.scrollTop = logList.scrollHeight;
  }

  procesarEventoWebSocket(data) {
    if (!this.activeJobId || !data || data.job_id !== this.activeJobId) return;

    const bar = document.getElementById("scraper-progress-bar");
    const pct = document.getElementById("scraper-progress-pct");
    const msg = document.getElementById("scraper-status-msg");
    const logList = document.getElementById("scraper-log-list");
    const btnIniciar = document.getElementById("btn-iniciar-scraping");
    const btnCancelar = document.getElementById("btn-cancelar-scraper-job");

    if (typeof data.progreso_porcentaje === "number" && bar && pct) {
      const p = Math.min(100, Math.max(0, data.progreso_porcentaje));
      bar.style.width = `${p}%`;
      pct.textContent = `${p}%`;
    }

    if (data.mensaje && msg) {
      msg.textContent = data.mensaje;
    }

    if (logList) {
      if (data.tipo === "SCRAPER_CAPITULO_LISTO" && data.capitulo_guardado) {
        this.appendLogLine(logList, `✔ ${data.capitulo_guardado}: ${data.mensaje}`, "#34d399");
      } else if (data.error) {
        this.appendLogLine(logList, `✖ Error: ${data.error}`, "#f87171");
      }
    }

    if (data.tipo === "SCRAPER_COMPLETADO" || data.tipo === "SCRAPER_ERROR" || data.tipo === "SCRAPER_CANCELADO") {
      if (btnIniciar) btnIniciar.disabled = false;
      if (btnCancelar) btnCancelar.style.display = "none";

      if (data.tipo === "SCRAPER_COMPLETADO") {
        if (msg) msg.style.color = "#34d399";
        this.notificarCompletado();
      } else if (data.tipo === "SCRAPER_ERROR") {
        if (msg) msg.style.color = "#f87171";
      }
    }
  }

  async iniciarScraping() {
    const novelaSlug = document.getElementById("scraper-novela-slug")?.value;
    const url = document.getElementById("scraper-url")?.value?.trim();
    const modo = document.getElementById("scraper-modo")?.value || "single";
    const selector = document.getElementById("scraper-selector")?.value?.trim() || null;
    const overwrite = document.getElementById("scraper-overwrite")?.checked || false;

    if (!novelaSlug) {
      alert("Por favor selecciona una novela destino.");
      return;
    }
    if (!url) {
      alert("Por favor introduce la URL de origen.");
      return;
    }

    const payload = { novela_slug: novelaSlug, url, mode: modo, selector, overwrite };

    if (modo === "single") {
      const capNum = parseInt(document.getElementById("scraper-capitulo-num")?.value, 10);
      payload.chapter_number = isNaN(capNum) ? null : capNum;
    } else if (modo === "range") {
      payload.start_chapter = parseInt(document.getElementById("scraper-rango-inicio")?.value, 10) || 1;
      payload.end_chapter = parseInt(document.getElementById("scraper-rango-fin")?.value, 10) || 10;
      const dRange = parseFloat(document.getElementById("scraper-delay-range")?.value);
      payload.delay = Number.isNaN(dRange) ? 1.0 : Math.max(0, dRange);
    } else if (modo === "crawl") {
      const crawlIni = parseInt(document.getElementById("scraper-crawl-inicio")?.value, 10);
      payload.start_chapter = isNaN(crawlIni) ? null : crawlIni;
      payload.max_chapters = parseInt(document.getElementById("scraper-crawl-max")?.value, 10) || 10;
      const dCrawl = parseFloat(document.getElementById("scraper-delay-crawl")?.value);
      payload.delay = Number.isNaN(dCrawl) ? 1.0 : Math.max(0, dCrawl);
    }

    const btnIniciar = document.getElementById("btn-iniciar-scraping");
    const btnCancelar = document.getElementById("btn-cancelar-scraper-job");
    const telemetria = document.getElementById("scraper-telemetria-container");
    const bar = document.getElementById("scraper-progress-bar");
    const pct = document.getElementById("scraper-progress-pct");
    const msg = document.getElementById("scraper-status-msg");
    const logList = document.getElementById("scraper-log-list");

    if (btnIniciar) btnIniciar.disabled = true;
    if (btnCancelar) btnCancelar.style.display = "inline-block";
    if (telemetria) telemetria.style.display = "block";
    if (bar) bar.style.width = "0%";
    if (pct) pct.textContent = "0%";
    if (msg) {
      msg.textContent = "Contactando servidor...";
      msg.style.color = "var(--accent-light)";
    }
    if (logList) logList.innerHTML = "";

    try {
      const resp = await fetch("/api/scraper/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({ detail: "Error en el servidor" }));
        throw new Error(parseJsonErrorSeguro(errData, "Fallo al iniciar el scraping"));
      }

      const res = await resp.json();
      this.activeJobId = res.job_id;
      this.telemetry?.subscribe(this.activeJobId);
      if (msg) msg.textContent = `Descargando... (Job: ${this.activeJobId})`;
    } catch (err) {
      if (msg) {
        msg.textContent = `Error: ${err.message}`;
        msg.style.color = "#f87171";
      }
      if (btnIniciar) btnIniciar.disabled = false;
      if (btnCancelar) btnCancelar.style.display = "none";
    }
  }

  async cancelarScraping() {
    if (!this.activeJobId) return;
    try {
      await fetch(`/api/scraper/stop/${this.activeJobId}`, { method: "POST" });
      const msg = document.getElementById("scraper-status-msg");
      if (msg) msg.textContent = "Cancelación solicitada...";
    } catch (e) {
      console.warn("Error cancelando job:", e);
    }
  }

  notificarCompletado() {
    const slugDestino = document.getElementById("scraper-novela-slug")?.value;
    this.onCompleted?.(slugDestino);
    document.dispatchEvent(new CustomEvent("scraper:completed", { detail: { jobId: this.activeJobId, novelaSlug: slugDestino } }));
  }
}
