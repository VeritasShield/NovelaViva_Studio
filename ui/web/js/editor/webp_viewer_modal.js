/**
 * Continuous A4 WEBP Export & Gallery Modal Controller (ES Module).
 */

import { abrirUrlSegura, crearNodo, encodePathSegment, limpiarNodo, mostrarToast } from "../dom_utils.js";

const STORAGE_KEY_MODO_WEBP = "nv_export_webp_mode";
const MODOS_WEBP_VALIDOS = new Set(["animado", "estatico"]);

export class WebpViewerModal {
  constructor() {
    this.modalVisorWebp = document.getElementById("modal-visor-webp");
    this.btnCerrarVisorWebp = document.getElementById("btn-cerrar-visor-webp");
    this.visorWebpTitulo = document.getElementById("visor-webp-titulo");
    this.visorWebpSubtitulo = document.getElementById("visor-webp-subtitulo");
    this.visorWebpBadgeInfo = document.getElementById("visor-webp-badge-info");
    this.animadoContainer = document.getElementById("visor-webp-animado-container");
    this.imgVisorAnimada = document.getElementById("img-visor-animada");
    this.visorWebpFeed = document.getElementById("visor-webp-feed");
    this.btnDescargarAnimado = document.getElementById("btn-descargar-animado");
    this.btnDescargarZip = document.getElementById("btn-descargar-zip");
    this.btnDescargarZipTexto = document.getElementById("btn-descargar-zip-texto");
    this.exportScaleSelector = document.getElementById("export-scale-selector");

    this.initEventListeners();
    this.sincronizarSelectoresModoWebp();
  }

  leerModoWebpGuardado() {
    try {
      const val = localStorage.getItem(STORAGE_KEY_MODO_WEBP);
      if (val && MODOS_WEBP_VALIDOS.has(val)) return val;
    } catch (err) {
      console.warn("No se pudo leer preferencia de modo WEBP:", err);
    }
    return "animado";
  }

  guardarModoWebp(modo) {
    const modoNorm = MODOS_WEBP_VALIDOS.has(modo) ? modo : "animado";
    try {
      localStorage.setItem(STORAGE_KEY_MODO_WEBP, modoNorm);
    } catch (err) {
      console.warn("No se pudo guardar preferencia de modo WEBP:", err);
    }
    const selectores = [
      document.getElementById("export-webp-mode-selector"),
      document.getElementById("preview-export-webp-mode"),
    ].filter(Boolean);
    for (const sel of selectores) {
      if (sel.value !== modoNorm) sel.value = modoNorm;
    }
    return modoNorm;
  }

  sincronizarSelectoresModoWebp() {
    const modo = this.leerModoWebpGuardado();
    const selectores = [
      document.getElementById("export-webp-mode-selector"),
      document.getElementById("preview-export-webp-mode"),
    ].filter(Boolean);
    for (const sel of selectores) {
      sel.value = modo;
      if (sel.dataset.nvWebpModeBound !== "1") {
        sel.dataset.nvWebpModeBound = "1";
        sel.addEventListener("change", () => this.guardarModoWebp(sel.value));
      }
    }
    return modo;
  }

  initEventListeners() {
    this.btnCerrarVisorWebp?.addEventListener("click", () => this.cerrar());

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.modalVisorWebp?.classList.contains("active")) {
        this.cerrar();
      }
    });

    this.modalVisorWebp?.addEventListener("click", (e) => {
      if (e.target === this.modalVisorWebp) {
        this.cerrar();
      }
    });
  }

  async exportarImagenesCapitulo({ slug, nombreCap, opcionesUI }) {
    if (!slug) {
      mostrarToast("Selecciona una novela primero.", "warning");
      return;
    }
    if (!nombreCap) {
      mostrarToast("No hay capítulo seleccionado.", "warning");
      return;
    }

    const opt = this.exportScaleSelector?.selectedOptions[0];
    const escala = parseFloat(this.exportScaleSelector?.value || 1.0);
    const calidad = parseInt(opt?.dataset?.calidad || 90, 10);
    const modoWebp = this.sincronizarSelectoresModoWebp();

    const res = await fetch(`/api/capitulos/${slug}/exportar-imagenes/${nombreCap}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        formato: "WEBP",
        dpi: 150,
        escala: escala,
        calidad: calidad,
        modo_webp: modoWebp,
        opciones_ui: {
          ...opcionesUI,
          escala: escala,
          calidad: calidad,
          modo_webp: modoWebp,
        },
      }),
    });
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || "Error al exportar imágenes.");
    }
    const data = await res.json();
    this.abrir(data, { slugFallback: slug, capFallback: nombreCap });
    return data;
  }

  abrir(data, { slugFallback = "", capFallback = "capitulo" } = {}) {
    if (!this.modalVisorWebp) return;
    this.sincronizarSelectoresModoWebp();
    this.animadoContainer = this.animadoContainer || document.getElementById("visor-webp-animado-container");

    const slug = data.slug || slugFallback;
    const cap = data.capitulo || capFallback;
    const archivos = data.archivos || data.imagenes || [];
    const timestamp = Date.now();
    const archivosInfo = data.archivos_info || [];
    const tamanoTotal = data.tamano_total_formateado || "";
    const escala = data.escala || (this.exportScaleSelector ? parseFloat(this.exportScaleSelector.value) : 1.0);
    const anchoPx = Math.round(794 * escala);
    const altoPx = Math.round(1123 * escala);

    const mapaTamanos = new Map();
    for (const item of archivosInfo) {
      if (item && item.nombre) mapaTamanos.set(item.nombre, item.tamano_formateado);
    }

    const slugEnc = encodePathSegment(slug);
    const capEnc = encodePathSegment(cap);
    const tieneAnimProp = Object.prototype.hasOwnProperty.call(data, "animado_url");
    let animadoUrl = null;
    let animadoNombre = "";
    if (tieneAnimProp) {
      animadoUrl = data.animado_url || null;
      animadoNombre = animadoUrl ? decodeURIComponent(animadoUrl.split("/").pop() || "animado.webp") : "";
    } else {
      const encontrado = archivos.find((f) => f.includes("animado.webp"));
      if (encontrado) {
        animadoNombre = encontrado;
        animadoUrl = `/api/capitulos/${slugEnc}/imagenes/${capEnc}/${encodePathSegment(encontrado)}`;
      }
    }
    const esEstatico = data.modo_webp === "estatico" || !animadoUrl;

    if (this.visorWebpTitulo) {
      limpiarNodo(this.visorWebpTitulo);
      this.visorWebpTitulo.appendChild(crearNodo("span", { text: "🖼️" }));
      this.visorWebpTitulo.appendChild(document.createTextNode(" Galería y Visor Continuo WEBP — "));
      this.visorWebpTitulo.appendChild(crearNodo("i", { text: cap }));
    }
    if (this.visorWebpSubtitulo) {
      const baseTxt = `${archivos.length} archivos generados para ${slug}/${cap}`;
      this.visorWebpSubtitulo.textContent = tamanoTotal ? `${baseTxt} • ${tamanoTotal} total` : baseTxt;
    }
    if (this.visorWebpBadgeInfo) {
      const etiquetaModo = esEstatico ? "Estático 1-frame (ManhwaWeb)" : "Animado (FX)";
      this.visorWebpBadgeInfo.textContent = `${etiquetaModo} • ${escala}x (${anchoPx}×${altoPx} px)`;
      this.visorWebpBadgeInfo.classList.remove("hidden");
    }
    if (this.btnDescargarZip) {
      this.btnDescargarZip.href = `/api/capitulos/${slugEnc}/imagenes-zip/${capEnc}`;
      this.btnDescargarZip.setAttribute("download", `${slug}_${cap}_webp.zip`);
      if (this.btnDescargarZipTexto) {
        this.btnDescargarZipTexto.textContent = tamanoTotal ? `Descargar Todas (.ZIP — ${tamanoTotal})` : "Descargar Todas (.ZIP)";
      }
    }

    if (esEstatico) {
      this.animadoContainer?.classList.add("hidden");
      this.btnDescargarAnimado?.classList.add("hidden");
      this.imgVisorAnimada?.removeAttribute("src");
    } else {
      this.animadoContainer?.classList.remove("hidden");
      this.btnDescargarAnimado?.classList.remove("hidden");
      if (this.imgVisorAnimada) {
        this.imgVisorAnimada.src = `${animadoUrl}?t=${timestamp}`;
      }
      if (this.btnDescargarAnimado) {
        this.btnDescargarAnimado.href = animadoUrl;
        this.btnDescargarAnimado.download = animadoNombre || `${cap}_animado.webp`;
      }
    }

    const estaticas = archivos.filter((f) => !f.includes("animado.webp"));
    if (this.visorWebpFeed) {
      limpiarNodo(this.visorWebpFeed);
      estaticas.forEach((archivo, idx) => {
        const archEnc = encodePathSegment(archivo);
        const imgUrl = `/api/capitulos/${slugEnc}/imagenes/${capEnc}/${archEnc}?t=${timestamp}`;
        const rawImgUrl = `/api/capitulos/${slugEnc}/imagenes/${capEnc}/${archEnc}`;
        const tamanoStr = mapaTamanos.get(archivo) || "";
        const badgeTexto = tamanoStr ? `Página ${idx + 1} • ${archivo} • ${tamanoStr}` : `Página ${idx + 1} • ${archivo}`;
        const btnTexto = tamanoStr ? `⬇ Descargar (${tamanoStr})` : "⬇ Descargar";

        const header = crearNodo("div", { className: "visor-pagina-header" }, [
          crearNodo("span", { className: "visor-pagina-badge", text: badgeTexto }),
          crearNodo("a", {
            className: "btn-descargar-pagina",
            text: btnTexto,
            attrs: { href: rawImgUrl, download: archivo },
          }),
        ]);
        const img = crearNodo("img", {
          className: "visor-pagina-img",
          attrs: {
            loading: "lazy",
            src: imgUrl,
            alt: archivo,
            title: `Click para abrir en tamaño original (${anchoPx}×${altoPx} px)`,
          },
          on: { click: () => abrirUrlSegura(rawImgUrl) },
        });
        this.visorWebpFeed.appendChild(crearNodo("div", { className: "visor-pagina-card" }, [header, img]));
      });
    }

    this.modalVisorWebp.classList.remove("hidden");
    this.modalVisorWebp.classList.add("active");
  }

  cerrar() {
    if (this.modalVisorWebp) {
      this.modalVisorWebp.classList.remove("active");
      this.modalVisorWebp.classList.add("hidden");
    }
  }
}
