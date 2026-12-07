/**
 * Telemetry WebSocket Client & Real-Time Progress HUD Controller (ES Module).
 * Bus WebSocket único global con reconexión acotada, cierre limpio en beforeunload y suscripción por jobId.
 */

import { mostrarToast } from "./dom_utils.js";

export function actualizarIndicadorCB(cbData, options = {}) {
  const cbBadge = document.getElementById("cb-indicator");
  const cbText = document.getElementById("cb-text");
  if (!cbBadge || !cbText) return;

  const { getConfigIA = null, onResetSuccess = null } = options;
  const activeCfg = typeof getConfigIA === "function" ? getConfigIA() : null;

  let rawState = "CLOSED";
  let failures = 0;
  let errorMsg = "";
  let provider = activeCfg?.provider || "gemini";
  let model = activeCfg?.model || "flash-lite-latest";

  if (typeof cbData === "object" && cbData !== null) {
    rawState = cbData.circuit_breaker_state || cbData.cb_state || cbData.estado || cbData.state || "CLOSED";
    failures = cbData.cb_failures || cbData.fallos || 0;
    errorMsg = cbData.ultimo_error || "";
    if (cbData.provider) provider = cbData.provider;
    if (cbData.model) model = cbData.model;
  } else if (typeof cbData === "string") {
    rawState = cbData;
  }

  const st = String(rawState).toUpperCase();
  cbBadge.classList.remove("cb-closed", "cb-half_open", "cb-open", "cb-clickable");

  if (cbBadge._resetHandler) {
    cbBadge.removeEventListener("click", cbBadge._resetHandler);
    cbBadge._resetHandler = null;
  }

  if (provider === "offline") {
    cbBadge.classList.add("cb-half_open");
    cbText.textContent = "🛡️ Modo Gratuito ($0)";
    cbBadge.title = "Modo Gratuito / Offline activo con blindaje de entidades a $0 COP.";
  } else if (st.includes("OPEN") && !st.includes("HALF")) {
    cbBadge.classList.add("cb-open", "cb-clickable");
    cbText.textContent = "🔴 IA Pausada (Reintentar)";
    const det = errorMsg ? ` | Error: ${errorMsg}` : "";
    cbBadge.title = `CircuitBreaker ABIERTO (${failures} fallos)${det}. Haz clic para reiniciar el circuito y reintentar.`;

    cbBadge._resetHandler = async () => {
      try {
        const res = await fetch("/api/config/ia/reset-cb", { method: "POST" });
        if (res.ok) {
          const freshData = await res.json();
          mostrarToast("✓ CircuitBreaker reiniciado. IA reactivada.", "success");
          actualizarIndicadorCB(freshData, options);
          if (typeof onResetSuccess === "function") await onResetSuccess();
        }
      } catch (e) {
        mostrarToast(`Error al reiniciar CB: ${e.message}`, "error");
      }
    };
    cbBadge.addEventListener("click", cbBadge._resetHandler);
  } else if (st.includes("HALF")) {
    cbBadge.classList.add("cb-half_open");
    cbText.textContent = "🟡 IA: Reconectando...";
    cbBadge.title = "CircuitBreaker SEMI-ABIERTO: Probando reconexión con Gemini API...";
  } else {
    cbBadge.classList.add("cb-closed");
    cbText.textContent = `🟢 Gemini Activo (${model})`;
    cbBadge.title = `CircuitBreaker CERRADO: Gemini API (${model}) activo y operando con normalidad.`;
  }
}

export class TelemetryClient {
  constructor(options = {}) {
    this.cbOptions = options;
    this.ws = null;
    this.listeners = new Set();
    this.reconnectAttempts = 0;
    this.maxReconnectAttempts = 12;
    this.reconnectTimer = null;
    this.isClosing = false;
    this.currentJobId = null;
    this.initElements();
    this.connect();
    window.addEventListener("beforeunload", () => this.close());
  }

  setCBOptions(options = {}) {
    this.cbOptions = options;
  }

  initElements() {
    this.cbBadge = document.getElementById("cb-indicator");
    this.cbText = document.getElementById("cb-text");
    this.translationIndicator = document.getElementById("translation-indicator");
    this.translationStatusText = document.getElementById("translation-status-text");
    this.progressFill = document.getElementById("hud-progress-fill");
    this.hudMessage = document.getElementById("hud-message");
    this.stageChips = [
      document.getElementById("chip-1"),
      document.getElementById("chip-2"),
      document.getElementById("chip-3"),
      document.getElementById("chip-4"),
      document.getElementById("chip-5"),
    ];
  }

  connect() {
    if (this.isClosing) return;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${protocol}//${window.location.host}/ws/telemetry`;

    try {
      this.ws = new WebSocket(url);
    } catch (e) {
      console.warn("No se pudo instanciar WebSocket:", e);
      return;
    }

    this.ws.onopen = () => {
      this.reconnectAttempts = 0;
      if (this.currentJobId) {
        this.subscribe(this.currentJobId);
      }
    };

    this.ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        this.handleMessage(data);
      } catch (err) {
        console.error("Error parseando mensaje WS:", err);
      }
    };

    this.ws.onclose = () => {
      this.ws = null;
      if (this.isClosing || this.reconnectAttempts >= this.maxReconnectAttempts) {
        return;
      }
      const timeout = Math.min(1000 * Math.pow(1.5, this.reconnectAttempts++), 15000);
      this.reconnectTimer = setTimeout(() => this.connect(), timeout);
    };

    this.ws.onerror = (err) => {
      console.warn("WebSocket error:", err);
    };
  }

  close() {
    this.isClosing = true;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws && this.ws.readyState <= WebSocket.OPEN) {
      this.ws.close(1000, "Page unload");
    }
  }

  subscribe(jobId) {
    if (!jobId) return;
    this.currentJobId = jobId;
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ action: "subscribe", job_id: jobId }));
    }
  }

  handleMessage(data) {
    if (!data || typeof data !== "object") return;
    const isScraping = data.etapa === "SCRAPING" || String(data.tipo || "").startsWith("SCRAPER_");

    if (data.circuit_breaker || data.cb_state) {
      this.updateCircuitBreaker(data.circuit_breaker || { estado: data.cb_state });
    }
    if (!isScraping && data.proveedor_traduccion) {
      this.updateTranslationProvider(data.proveedor_traduccion, data.fallback_activo, data.etapa);
    }
    if (!isScraping && typeof data.progreso_porcentaje === "number") {
      this.updateProgress(data.progreso_porcentaje, data.mensaje, data.etapa);
    }
    this.listeners.forEach((fn) => fn(data));
  }

  updateTranslationProvider(proveedor, esFallback, etapa) {
    if (!this.translationIndicator || !this.translationStatusText) {
      this.translationIndicator = document.getElementById("translation-indicator");
      this.translationStatusText = document.getElementById("translation-status-text");
    }
    if (!this.translationIndicator || !this.translationStatusText) return;
    if (esFallback) {
      this.translationIndicator.className = "cb-badge cb-half_open";
      this.translationStatusText.textContent = "🛡️ Traducción: Fallback Gratuito (httpx)";
      this.translationIndicator.title = "Traducción activa mediante el motor gratuito httpx por lotes.";
    } else {
      this.translationIndicator.className = "cb-badge cb-closed";
      this.translationStatusText.textContent = `🌐 Traducción IA: Gemini (${etapa || "Online"})`;
      this.translationIndicator.title = "Traducción literaria asistida por Google Gemini.";
    }
  }

  updateCircuitBreaker(estado) {
    actualizarIndicadorCB(estado, this.cbOptions);
  }

  updateProgress(porcentaje, mensaje, etapa) {
    if (this.progressFill) {
      this.progressFill.style.width = `${Math.min(100, Math.max(0, porcentaje))}%`;
    }
    if (this.hudMessage && mensaje) {
      this.hudMessage.textContent = mensaje;
    }
    const hudPercent = document.getElementById("hud-percent");
    if (hudPercent) {
      hudPercent.textContent = `${Math.round(porcentaje)}%`;
    }

    const stageMap = {
      TRADUCCION: 0, DESCUBRIMIENTO: 0, PARSER_LEXICO: 1, LEXICO: 1,
      ATRIBUCION_PING_PONG: 2, PING_PONG: 2, MOTOR_EFECTOS: 3, EFECTOS: 3,
      GENERADOR_HTML: 4, HTML_PDF: 4, COMPLETADO: 4,
    };

    const currentIdx = stageMap[etapa] ?? -1;
    this.stageChips.forEach((chip, idx) => {
      if (!chip) return;
      chip.classList.remove("active", "done");
      if (idx < currentIdx) {
        chip.classList.add("done");
      } else if (idx === currentIdx) {
        chip.classList.add("active");
      }
    });

    if (porcentaje >= 100) {
      this.stageChips.forEach((chip) => chip?.classList.add("done"));
    }
  }

  addListener(fn) {
    this.listeners.add(fn);
  }

  removeListener(fn) {
    this.listeners.delete(fn);
  }
}
