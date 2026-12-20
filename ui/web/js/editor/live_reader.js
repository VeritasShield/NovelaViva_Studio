/**
 * Live Reader Iframe Controller & 60 FPS Client-Side Style Preferences (ES Module).
 */

import {
  PATRON_SLOT_ID,
  generarCssEscalasSlots,
  generarCssOverridesPreview,
  normalizarEscalaPct as normalizarEscalaSlotPct,
} from "./page_preview_controls.js";

export class LiveReaderController {
  constructor({ onNavigateChapter = null } = {}) {
    this.onNavigateChapter = onNavigateChapter;
    this.FONT_SIZE_DEFAULT = 14;
    this.ILUS_ESCALA_DEFAULT = 80;
    this._pendingScrollTop = null;
    this._slugActual = null;
    this._capActual = null;

    const guardadas = this.cargarPreferenciasGuardadas();
    this.fontSizeActual = guardadas.fontSize || this.FONT_SIZE_DEFAULT;
    this.fontFamilyActual = guardadas.fontFamily || "Lora";
    this.themeModeActual = guardadas.themeMode || "dark";
    this.ilustracionEscalaPct = this.normalizarEscalaPct(guardadas.ilustracionEscalaPct);
    this.escalasSlotsActual = {};

    this.liveReader = document.getElementById("live-reader");
    this.btnAbrirHtml = document.getElementById("btn-abrir-html");
    this.btnDescargarPdf = document.getElementById("btn-descargar-pdf");
    this.btnVistaPreviaPaginas = document.getElementById("btn-vista-previa-paginas");
    this.btnFontDec = document.getElementById("btn-font-dec");
    this.btnFontInc = document.getElementById("btn-font-inc");
    this.sliderFontSize = document.getElementById("reader-font-size") || document.getElementById("reader-font-slider");
    this.valFontSize = document.getElementById("val-font-size");
    this.labelFontSize = document.getElementById("reader-font-size-label");
    this.selectFontFamily = document.getElementById("reader-font-family");
    this.btnThemeDark = document.getElementById("btn-theme-dark");
    this.btnThemeOled = document.getElementById("btn-theme-oled");
    this.btnThemeSepia = document.getElementById("btn-theme-sepia");

    this.initEventListeners();
    this.restaurarValoresUI();
  }

  normalizarEscalaPct(valor) {
    return normalizarEscalaSlotPct(valor, this.ILUS_ESCALA_DEFAULT);
  }

  initEventListeners() {
    this.btnFontDec?.addEventListener("click", () => this.cambiarFontSize(-1));
    this.btnFontInc?.addEventListener("click", () => this.cambiarFontSize(1));

    const handleFontSlider = (e) => {
      const size = parseInt(e.target.value, 10);
      this.setFontSize(size);
    };
    this.sliderFontSize?.addEventListener("input", handleFontSlider);
    this.sliderFontSize?.addEventListener("change", handleFontSlider);

    this.labelFontSize?.addEventListener("click", () => this.setFontSize(this.FONT_SIZE_DEFAULT));
    this.valFontSize?.addEventListener("click", () => this.setFontSize(this.FONT_SIZE_DEFAULT));

    this.selectFontFamily?.addEventListener("change", (e) => {
      this.fontFamilyActual = e.target.value;
      this.guardarPreferencias();
      this.actualizarPreferenciaLector({ fontFamily: e.target.value });
      this.actualizarEnlacePdf();
    });

    this.btnThemeDark?.addEventListener("click", () => this.setTheme("dark"));
    this.btnThemeOled?.addEventListener("click", () => this.setTheme("oled"));
    this.btnThemeSepia?.addEventListener("click", () => this.setTheme("sepia"));

    this.liveReader?.addEventListener("load", () => {
      this.aplicarPreferenciasLector();
      this.aplicarEscalasSlots(this.escalasSlotsActual);
      this.vincularNavegacionIframe();
      if (this._pendingScrollTop !== null && this._pendingScrollTop !== undefined) {
        const doc = this.liveReader?.contentDocument;
        if (doc) {
          doc.documentElement.scrollTop = this._pendingScrollTop;
          doc.body.scrollTop = this._pendingScrollTop;
        }
        this._pendingScrollTop = null;
      }
    });
  }

  restaurarValoresUI() {
    if (this.sliderFontSize) this.sliderFontSize.value = this.fontSizeActual;
    if (this.valFontSize) {
      this.valFontSize.textContent = this.fontSizeActual === this.FONT_SIZE_DEFAULT
        ? `${this.fontSizeActual}pt (Base)`
        : `${this.fontSizeActual}pt`;
    }
    if (this.selectFontFamily) this.selectFontFamily.value = this.fontFamilyActual;
    this.actualizarBotonesTema();
  }

  resetear() {
    this._pendingScrollTop = null;
    this._slugActual = null;
    this._capActual = null;
    this.escalasSlotsActual = {};
    if (this.liveReader) this.liveReader.src = "about:blank";
    this.btnAbrirHtml?.classList.add("hidden");
    this.btnDescargarPdf?.classList.add("hidden");
    this.btnVistaPreviaPaginas?.classList.add("hidden");
  }

  vincularNavegacionIframe() {
    try {
      const doc = this.liveReader?.contentDocument || this.liveReader?.contentWindow?.document;
      if (!doc) return;
      doc.querySelectorAll("[data-nav-capitulo]").forEach((enlace) => {
        enlace.addEventListener("click", (e) => {
          e.preventDefault();
          const capDestino = enlace.getAttribute("data-nav-capitulo");
          if (capDestino) this.onNavigateChapter?.(capDestino);
        });
      });
    } catch (err) {
      console.warn("No se pudo vincular la navegación del iframe:", err);
    }
  }

  obtenerOpcionesUI() {
    const salida = {
      fontSize: this.fontSizeActual ? `${this.fontSizeActual}pt` : "14pt",
      fontFamily: this.fontFamilyActual || "Lora",
      themeMode: this.themeModeActual || "dark",
      ilustracionEscalaPct: this.normalizarEscalaPct(this.ilustracionEscalaPct),
    };
    const entradasSlots = Object.entries(this.escalasSlotsActual || {});
    if (entradasSlots.length > 0) {
      salida.escalasSlots = Object.fromEntries(entradasSlots);
    }
    return salida;
  }

  cambiarFontSize(delta) {
    let nuevo = this.fontSizeActual + delta;
    if (nuevo < 14) nuevo = 14;
    if (nuevo > 28) nuevo = 28;
    this.setFontSize(nuevo);
  }

  setFontSize(size) {
    this.fontSizeActual = size;
    if (this.sliderFontSize) this.sliderFontSize.value = size;
    if (this.valFontSize) {
      this.valFontSize.textContent = size === this.FONT_SIZE_DEFAULT
        ? `${size}pt (Base)`
        : `${size}pt`;
    }
    this.guardarPreferencias();
    this.actualizarPreferenciaLector({ fontSize: size });
    this.actualizarEnlacePdf();
  }

  setTheme(theme) {
    this.themeModeActual = theme;
    this.actualizarBotonesTema();
    this.guardarPreferencias();
    this.actualizarPreferenciaLector({ themeMode: theme });
    this.actualizarEnlacePdf();
  }

  setIlustracionEscalaPct(pct) {
    this.ilustracionEscalaPct = this.normalizarEscalaPct(pct);
    this.guardarPreferencias();
    this.actualizarPreferenciaLector({ ilustracionEscalaPct: this.ilustracionEscalaPct });
    this.actualizarEnlacePdf();
    return this.ilustracionEscalaPct;
  }

  construirCssEscalasSlots(mapaSlots = {}) {
    return generarCssEscalasSlots(mapaSlots);
  }

  aplicarEscalasSlots(mapaSlots = {}, docObjetivo = null) {
    const limpio = {};
    for (const [slotId, pct] of Object.entries(mapaSlots || {})) {
      if (!PATRON_SLOT_ID.test(String(slotId || ""))) continue;
      if (pct !== null && pct !== undefined && pct !== "") {
        limpio[slotId] = this.normalizarEscalaPct(pct);
      }
    }
    if (!docObjetivo || docObjetivo === this.liveReader?.contentDocument) {
      this.escalasSlotsActual = limpio;
      this.actualizarEnlacePdf();
    }
    const doc = docObjetivo || this.liveReader?.contentDocument;
    if (!doc || !doc.head) return;
    let st = doc.getElementById("nv-ilustraciones-escalas");
    if (!st) {
      st = doc.createElement("style");
      st.id = "nv-ilustraciones-escalas";
      doc.head.appendChild(st);
    }
    st.textContent = generarCssEscalasSlots(limpio);
  }

  actualizarBotonesTema() {
    [this.btnThemeDark, this.btnThemeOled, this.btnThemeSepia].forEach((b) => b?.classList.remove("active"));
    if (this.themeModeActual === "oled") this.btnThemeOled?.classList.add("active");
    else if (this.themeModeActual === "sepia") this.btnThemeSepia?.classList.add("active");
    else this.btnThemeDark?.classList.add("active");
  }

  cargarPreferenciasGuardadas() {
    try {
      const raw = localStorage.getItem("nv_reader_prefs");
      if (raw) return JSON.parse(raw);
    } catch (err) {
      console.warn("No se pudieron leer preferencias del lector:", err);
    }
    return {
      fontSize: this.FONT_SIZE_DEFAULT,
      fontFamily: "Lora",
      themeMode: "dark",
      ilustracionEscalaPct: this.ILUS_ESCALA_DEFAULT,
    };
  }

  guardarPreferencias() {
    try {
      localStorage.setItem("nv_reader_prefs", JSON.stringify({
        fontSize: this.fontSizeActual,
        fontFamily: this.fontFamilyActual,
        themeMode: this.themeModeActual,
        ilustracionEscalaPct: this.ilustracionEscalaPct,
      }));
    } catch (err) {
      console.warn("No se pudieron guardar preferencias del lector:", err);
    }
  }

  construirUrlPdf(slug, nombre) {
    const params = new URLSearchParams({
      font_size: `${this.fontSizeActual || this.FONT_SIZE_DEFAULT}pt`,
      font_family: this.fontFamilyActual || "Lora",
      theme: this.themeModeActual || "dark",
      ilus_escala_pct: String(this.normalizarEscalaPct(this.ilustracionEscalaPct)),
    });
    const slotsPairs = Object.entries(this.escalasSlotsActual || {})
      .filter(([sid, pct]) => PATRON_SLOT_ID.test(sid) && pct !== null && pct !== undefined)
      .map(([sid, pct]) => `${sid}:${this.normalizarEscalaPct(pct)}`);
    if (slotsPairs.length > 0) {
      params.set("ilus_slots", slotsPairs.join(","));
    }
    return `/api/capitulos/${encodeURIComponent(slug)}/pdf/${encodeURIComponent(nombre)}?${params.toString()}`;
  }

  actualizarEnlacePdf() {
    if (this.btnDescargarPdf && this._slugActual && this._capActual) {
      this.btnDescargarPdf.href = this.construirUrlPdf(this._slugActual, this._capActual);
    }
  }

  aplicarPreferenciasLector() {
    this.actualizarPreferenciaLector({
      fontSize: this.fontSizeActual,
      fontFamily: this.fontFamilyActual,
      themeMode: this.themeModeActual,
      ilustracionEscalaPct: this.ilustracionEscalaPct,
    });
  }

  cargarLectorHtml(slug, nombre) {
    if (!this.liveReader) return;
    this._slugActual = slug;
    this._capActual = nombre;
    this.escalasSlotsActual = {};
    this.liveReader.src = `/api/capitulos/${slug}/html/${nombre}?t=${Date.now()}`;
    if (this.btnAbrirHtml) {
      this.btnAbrirHtml.href = `/api/capitulos/${slug}/html/${nombre}`;
      this.btnAbrirHtml.classList.remove("hidden");
    }
    if (this.btnDescargarPdf) {
      this.actualizarEnlacePdf();
      this.btnDescargarPdf.classList.remove("hidden");
    }
    this.btnVistaPreviaPaginas?.classList.remove("hidden");
  }

  async hotReloadLector(slug, nombreCap) {
    if (!slug || !nombreCap) return;
    try {
      this._slugActual = slug;
      this._capActual = nombreCap;
      const iframeDoc = this.liveReader?.contentDocument;
      const scrollPos = iframeDoc ? (iframeDoc.documentElement.scrollTop || iframeDoc.body.scrollTop || 0) : 0;

      const res = await fetch("/api/compilar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          novela_slug: slug,
          nombre_capitulo: nombreCap,
          exportar_pdf: false,
          preservar_manifest_si_vacio: true,
          opciones_ui: this.obtenerOpcionesUI(),
        }),
      });

      if (res.ok && this.liveReader) {
        this._pendingScrollTop = scrollPos;
        this.liveReader.src = `/api/capitulos/${slug}/html/${nombreCap}?t=${Date.now()}`;
        this.actualizarEnlacePdf();
      }
    } catch (err) {
      console.warn("Fallo en hot-reload del lector:", err);
    }
  }

  actualizarPreferenciaLector({ fontSize, fontFamily, themeMode, ilustracionEscalaPct } = {}, docObjetivo = null) {
    const doc = docObjetivo || this.liveReader?.contentDocument;
    if (!doc || !doc.body) return;

    let overrideStyle = doc.getElementById("live-reader-realtime-override");
    if (!overrideStyle && doc.head) {
      overrideStyle = doc.createElement("style");
      overrideStyle.id = "live-reader-realtime-override";
      doc.head.appendChild(overrideStyle);
    }
    if (!overrideStyle) return;

    const sizePt = fontSize || this.fontSizeActual || this.FONT_SIZE_DEFAULT;
    const escalaPct = this.normalizarEscalaPct(ilustracionEscalaPct ?? this.ilustracionEscalaPct);
    const esEmbebido = !docObjetivo || docObjetivo === this.liveReader?.contentDocument;
    overrideStyle.textContent = generarCssOverridesPreview({
      fontSize: `${sizePt}pt`,
      fontFamily: fontFamily || this.fontFamilyActual || "Lora",
      themeMode: themeMode || this.themeModeActual || "dark",
    }, escalaPct, { modoEmbebido: esEmbebido });
  }
}
