/**
 * Live Reader Iframe Controller & 60 FPS Client-Side Style Preferences (ES Module).
 */

export class LiveReaderController {
  constructor({ onNavigateChapter = null } = {}) {
    this.onNavigateChapter = onNavigateChapter;
    this.FONT_SIZE_DEFAULT = 14;
    this._pendingScrollTop = null;

    const guardadas = this.cargarPreferenciasGuardadas();
    this.fontSizeActual = guardadas.fontSize || this.FONT_SIZE_DEFAULT;
    this.fontFamilyActual = guardadas.fontFamily || "Lora";
    this.themeModeActual = guardadas.themeMode || "dark";

    this.liveReader = document.getElementById("live-reader");
    this.btnAbrirHtml = document.getElementById("btn-abrir-html");
    this.btnDescargarPdf = document.getElementById("btn-descargar-pdf");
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
    });

    this.btnThemeDark?.addEventListener("click", () => this.setTheme("dark"));
    this.btnThemeOled?.addEventListener("click", () => this.setTheme("oled"));
    this.btnThemeSepia?.addEventListener("click", () => this.setTheme("sepia"));

    this.liveReader?.addEventListener("load", () => {
      this.aplicarPreferenciasLector();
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
    if (this.liveReader) this.liveReader.src = "about:blank";
    if (this.btnAbrirHtml) this.btnAbrirHtml.style.display = "none";
    if (this.btnDescargarPdf) this.btnDescargarPdf.style.display = "none";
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
    return {
      fontSize: this.fontSizeActual ? `${this.fontSizeActual}pt` : "14pt",
      fontFamily: this.fontFamilyActual || "Lora",
      themeMode: this.themeModeActual || "dark",
    };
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
  }

  setTheme(theme) {
    this.themeModeActual = theme;
    this.actualizarBotonesTema();
    this.guardarPreferencias();
    this.actualizarPreferenciaLector({ themeMode: theme });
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
    return { fontSize: this.FONT_SIZE_DEFAULT, fontFamily: "Lora", themeMode: "dark" };
  }

  guardarPreferencias() {
    try {
      localStorage.setItem("nv_reader_prefs", JSON.stringify({
        fontSize: this.fontSizeActual,
        fontFamily: this.fontFamilyActual,
        themeMode: this.themeModeActual,
      }));
    } catch (err) {
      console.warn("No se pudieron guardar preferencias del lector:", err);
    }
  }

  aplicarPreferenciasLector() {
    this.actualizarPreferenciaLector({
      fontSize: this.fontSizeActual,
      fontFamily: this.fontFamilyActual,
      themeMode: this.themeModeActual,
    });
  }

  cargarLectorHtml(slug, nombre) {
    if (!this.liveReader) return;
    this.liveReader.src = `/api/capitulos/${slug}/html/${nombre}?t=${Date.now()}`;
    if (this.btnAbrirHtml) {
      this.btnAbrirHtml.href = `/api/capitulos/${slug}/html/${nombre}`;
      this.btnAbrirHtml.style.display = "inline-flex";
    }
    if (this.btnDescargarPdf) {
      this.btnDescargarPdf.href = `/api/capitulos/${slug}/pdf/${nombre}`;
      this.btnDescargarPdf.style.display = "inline-flex";
    }
  }

  async hotReloadLector(slug, nombreCap) {
    if (!slug || !nombreCap) return;
    try {
      const iframeDoc = this.liveReader?.contentDocument;
      const scrollPos = iframeDoc ? (iframeDoc.documentElement.scrollTop || iframeDoc.body.scrollTop || 0) : 0;

      const res = await fetch("/api/compilar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          novela_slug: slug,
          nombre_capitulo: nombreCap,
          exportar_pdf: false,
          opciones_ui: this.obtenerOpcionesUI(),
        }),
      });

      if (res.ok && this.liveReader) {
        this._pendingScrollTop = scrollPos;
        this.liveReader.src = `/api/capitulos/${slug}/html/${nombreCap}?t=${Date.now()}`;
      }
    } catch (err) {
      console.warn("Fallo en hot-reload del lector:", err);
    }
  }

  actualizarPreferenciaLector({ fontSize, fontFamily, themeMode }) {
    const iframe = document.getElementById("live-reader");
    const doc = iframe?.contentDocument;
    if (!doc || !doc.body) return;

    let overrideStyle = doc.getElementById("live-reader-realtime-override");
    if (!overrideStyle && doc.head) {
      overrideStyle = doc.createElement("style");
      overrideStyle.id = "live-reader-realtime-override";
      doc.head.appendChild(overrideStyle);
    }

    if (fontSize) {
      doc.body.style.setProperty("font-size", `${fontSize}pt`, "important");
      doc.documentElement.style.setProperty("font-size", `${fontSize}pt`, "important");
      doc.documentElement.style.setProperty("--font-size-base", `${fontSize}pt`, "important");
      if (overrideStyle) {
        overrideStyle.textContent = `html, body { font-size: ${fontSize}pt !important; }`;
      }
    }
    if (fontFamily) {
      doc.body.style.fontFamily = `'${fontFamily}', Georgia, serif`;
      doc.documentElement.style.setProperty("--font-narrativa", `'${fontFamily}', Georgia, serif`);
    }

    const themePalettes = {
      sepia: { deep: "#1c1610", primary: "#241c15", text: "#e6d7c3" },
      oled: { deep: "#000000", primary: "#050505", text: "#f8fafc" },
      dark: { deep: "#0a090d", primary: "#121118", text: "#f3f4f6" },
    };
    const pal = themePalettes[themeMode];
    if (pal) {
      doc.documentElement.style.setProperty("--bg-deep", pal.deep);
      doc.documentElement.style.setProperty("--bg-primary", pal.primary);
      doc.documentElement.style.setProperty("--bg-color", pal.deep);
      doc.documentElement.style.setProperty("--text-main", pal.text);
      doc.documentElement.style.setProperty("--text-color", pal.text);
      doc.body.style.backgroundColor = pal.deep;
      doc.body.style.color = pal.text;
    }
  }
}
