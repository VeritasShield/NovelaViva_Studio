/**
 * Continuous A4 WEBP Export & Gallery Modal Controller (ES Module).
 */

import { abrirUrlSegura, encodePathSegment, escapeHtml, mostrarToast } from "../dom_utils.js";

export class WebpViewerModal {
  constructor() {
    this.modalVisorWebp = document.getElementById("modal-visor-webp");
    this.btnCerrarVisorWebp = document.getElementById("btn-cerrar-visor-webp");
    this.visorWebpTitulo = document.getElementById("visor-webp-titulo");
    this.visorWebpSubtitulo = document.getElementById("visor-webp-subtitulo");
    this.visorWebpBadgeInfo = document.getElementById("visor-webp-badge-info");
    this.imgVisorAnimada = document.getElementById("img-visor-animada");
    this.visorWebpFeed = document.getElementById("visor-webp-feed");
    this.btnDescargarAnimado = document.getElementById("btn-descargar-animado");
    this.btnDescargarZip = document.getElementById("btn-descargar-zip");
    this.btnDescargarZipTexto = document.getElementById("btn-descargar-zip-texto");
    this.exportScaleSelector = document.getElementById("export-scale-selector");

    this.initEventListeners();
  }

  initEventListeners() {
    this.btnCerrarVisorWebp?.addEventListener("click", () => this.cerrar());

    window.addEventListener("keydown", (e) => {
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

    const res = await fetch(`/api/capitulos/${slug}/exportar-imagenes/${nombreCap}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        formato: "WEBP",
        dpi: 150,
        escala: escala,
        calidad: calidad,
        opciones_ui: {
          ...opcionesUI,
          escala: escala,
          calidad: calidad,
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
    if (this.visorWebpTitulo) {
      this.visorWebpTitulo.innerHTML = `<span>🖼️</span> Galería y Visor Continuo WEBP — <i>${escapeHtml(cap)}</i>`;
    }
    if (this.visorWebpSubtitulo) {
      const baseTxt = `${archivos.length} archivos generados para ${slug}/${cap}`;
      this.visorWebpSubtitulo.textContent = tamanoTotal ? `${baseTxt} • ${tamanoTotal} total` : baseTxt;
    }
    if (this.visorWebpBadgeInfo) {
      this.visorWebpBadgeInfo.textContent = `Resolución: ${escala}x (${anchoPx}×${altoPx} px)`;
      this.visorWebpBadgeInfo.style.display = "inline-block";
    }
    if (this.btnDescargarZip) {
      this.btnDescargarZip.href = `/api/capitulos/${slugEnc}/imagenes-zip/${capEnc}`;
      this.btnDescargarZip.setAttribute("download", `${slug}_${cap}_webp.zip`);
      if (this.btnDescargarZipTexto) {
        this.btnDescargarZipTexto.textContent = tamanoTotal ? `Descargar Todas (.ZIP — ${tamanoTotal})` : "Descargar Todas (.ZIP)";
      }
    }

    const animado = archivos.find((f) => f.includes("animado.webp")) || archivos[0];
    if (animado && this.imgVisorAnimada) {
      const animEnc = encodePathSegment(animado);
      this.imgVisorAnimada.src = `/api/capitulos/${slugEnc}/imagenes/${capEnc}/${animEnc}?t=${timestamp}`;
      if (this.btnDescargarAnimado) {
        this.btnDescargarAnimado.href = `/api/capitulos/${slugEnc}/imagenes/${capEnc}/${animEnc}`;
        this.btnDescargarAnimado.download = animado;
      }
    }

    const estaticas = archivos.filter((f) => !f.includes("animado.webp"));
    if (this.visorWebpFeed) {
      this.visorWebpFeed.innerHTML = estaticas.map((archivo, idx) => {
        const archEnc = encodePathSegment(archivo);
        const archEsc = escapeHtml(archivo);
        const imgUrl = `/api/capitulos/${slugEnc}/imagenes/${capEnc}/${archEnc}?t=${timestamp}`;
        const rawImgUrl = `/api/capitulos/${slugEnc}/imagenes/${capEnc}/${archEnc}`;
        const tamanoStr = escapeHtml(mapaTamanos.get(archivo) || "");
        const badgeTamano = tamanoStr ? ` &bull; ${tamanoStr}` : "";
        const btnTamano = tamanoStr ? ` (${tamanoStr})` : "";
        return `<div class="visor-pagina-card">
          <div class="visor-pagina-header">
            <span class="visor-pagina-badge">Página ${idx + 1} &bull; ${archEsc}${badgeTamano}</span>
            <a href="${escapeHtml(rawImgUrl)}" download="${archEsc}" class="btn-descargar-pagina">⬇ Descargar${btnTamano}</a>
          </div>
          <img class="visor-pagina-img" loading="lazy" src="${escapeHtml(imgUrl)}" data-open-url="${escapeHtml(rawImgUrl)}" alt="${archEsc}" title="Click para abrir en tamaño original (${anchoPx}×${altoPx} px)">
        </div>`;
      }).join("");
      this.visorWebpFeed.querySelectorAll(".visor-pagina-img").forEach((img) => {
        img.addEventListener("click", () => abrirUrlSegura(img.dataset.openUrl));
      });
    }

    this.modalVisorWebp.classList.remove("hidden");
    this.modalVisorWebp.classList.add("active");
    this.modalVisorWebp.style.display = "flex";
  }

  cerrar() {
    if (this.modalVisorWebp) {
      this.modalVisorWebp.classList.remove("active");
      this.modalVisorWebp.classList.add("hidden");
      this.modalVisorWebp.style.display = "none";
    }
  }
}
