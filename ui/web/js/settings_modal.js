/**
 * NovelaViva Studio - System Configuration Modal Controller (IA & Compiler) (ES Module).
 */

import { mostrarToast, parseJsonErrorSeguro } from "./dom_utils.js";
import { FallbackModelsSelector } from "./settings_fallback_selector.js";
import { actualizarIndicadorCB } from "./telemetry.js";

export class SettingsModalController {
  constructor({ telemetry = null } = {}) {
    this.telemetry = telemetry;
    this.configIA = null;
    this._prevProvider = "offline";
    this.modalConfigIA = document.getElementById("modal-config-ia");
    this.fallbackSelector = new FallbackModelsSelector();
    this.initEventListeners();
  }

  initEventListeners() {
    document.getElementById("btn-config-ia")?.addEventListener("click", () => this.abrirModalConfigIA());
    document.getElementById("tab-btn-config-ia")?.addEventListener("click", () => this.cambiarTabConfig("ia"));
    document.getElementById("tab-btn-config-compilador")?.addEventListener("click", () => this.cambiarTabConfig("compilador"));
    document.getElementById("btn-cerrar-modal-config-ia")?.addEventListener("click", () => this.cerrarModalConfigIA());
    document.getElementById("btn-cancelar-config-ia")?.addEventListener("click", () => this.cerrarModalConfigIA());
    document.getElementById("btn-guardar-config-ia")?.addEventListener("click", () => this.guardarConfiguracionTotal());
    document.getElementById("btn-probar-fallback")?.addEventListener("click", () => this.probarFallback());

    document.getElementById("select-gemini-model")?.addEventListener("change", (e) => {
      this.fallbackSelector.setPrimaryModel(e.target.value);
    });

    document.getElementById("select-ia-provider")?.addEventListener("change", (e) => {
      const nextProv = e.target.value;
      this._actualizarVisibilidadGemini(nextProv === "gemini");
      const selModoDesc = document.getElementById("select-modo-descubrimiento");
      if (this._prevProvider === "offline" && nextProv === "gemini" && selModoDesc?.value === "offline") {
        selModoDesc.value = "unificado";
      }
      this._prevProvider = nextProv;
    });
  }

  _actualizarVisibilidadGemini(esGemini) {
    for (const idGrp of ["group-gemini-model", "group-gemini-fallback", "group-gemini-key"]) {
      const grp = document.getElementById(idGrp);
      if (grp) grp.style.display = esGemini ? "block" : "none";
    }
  }

  _sincronizarSelectModelos(selMod, availableModels, selectedModel) {
    if (!selMod) return;
    if (Array.isArray(availableModels) && availableModels.length > 0) {
      const opciones = availableModels
        .filter((item) => item && typeof item.id === "string" && item.id.trim())
        .map((item) => {
          const opt = document.createElement("option");
          opt.value = item.id;
          opt.textContent = item.label || item.id;
          return opt;
        });
      if (opciones.length > 0) selMod.replaceChildren(...opciones);
    }
    const deseado = selectedModel || "gemini-3.8-flash";
    const existe = Array.from(selMod.options).some((opt) => opt.value === deseado);
    if (!existe && deseado) {
      const customOpt = document.createElement("option");
      customOpt.value = deseado;
      customOpt.textContent = deseado;
      selMod.appendChild(customOpt);
    }
    selMod.value = deseado;
  }

  async cargarEstadoIA() {
    try {
      const res = await fetch("/api/config/ia");
      if (!res.ok) return;
      const data = await res.json();
      this.configIA = data;
      this.actualizarIndicadorIA(data);

      const selProv = document.getElementById("select-ia-provider");
      const selMod = document.getElementById("select-gemini-model");
      const keyStatus = document.getElementById("ia-key-status");

      if (selProv) selProv.value = data.provider || "gemini";
      this._prevProvider = selProv ? selProv.value : (data.provider || "offline");
      this._sincronizarSelectModelos(selMod, data.available_models, data.model || "gemini-3.8-flash");
      this.fallbackSelector.setCatalog(data.available_models || []);
      this.fallbackSelector.setPrimaryModel(data.model || "gemini-3.8-flash");
      this.fallbackSelector.setSelected(Array.isArray(data.fallback_models) ? data.fallback_models : []);
      const selModoDesc = document.getElementById("select-modo-descubrimiento");
      if (selModoDesc) {
        const modoAct = data.modo_descubrimiento_entidades || (data.descubrimiento_entidades_solo_offline === true ? "offline" : "unificado");
        selModoDesc.value = modoAct;
      }

      if (keyStatus) {
        if (data.api_key_configured) {
          keyStatus.textContent = `Clave configurada: ${data.api_key_masked || "Sí"}`;
          keyStatus.style.color = "var(--accent-emerald)";
        } else {
          keyStatus.textContent = "No hay clave configurada (se usará motor gratuito por lotes)";
          keyStatus.style.color = "var(--text-dim)";
        }
      }

      const activeProvLabel = document.getElementById("fallback-active-provider-text");
      if (activeProvLabel) {
        if (data.proveedor_activo_traduccion === "gemini") {
          activeProvLabel.textContent = `Google Gemini (${data.model || "Flash"})`;
          activeProvLabel.style.color = "var(--accent-cyan)";
        } else {
          activeProvLabel.textContent = "Motor Gratuito por Lotes (httpx)";
          activeProvLabel.style.color = "var(--accent-emerald)";
        }
      }

      this._actualizarVisibilidadGemini((data.provider || "gemini") === "gemini");
    } catch (e) {
      console.warn("No se pudo cargar estado de IA:", e);
    }
  }

  async probarFallback() {
    const btn = document.getElementById("btn-probar-fallback");
    const spinner = document.getElementById("fallback-test-spinner");
    const resBox = document.getElementById("fallback-test-result");
    const pill = document.getElementById("fallback-status-pill");

    if (btn) btn.disabled = true;
    if (spinner) spinner.style.display = "inline";
    if (resBox) resBox.style.display = "none";

    try {
      const res = await fetch("/api/config/ia/test-fallback", { method: "POST" });
      const data = await res.json();
      if (resBox) {
        resBox.style.display = "block";
        if (data.status === "ok") {
          resBox.style.color = "var(--accent-emerald)";
          resBox.textContent = `✓ [${data.latencia_ms}ms] ${data.mensaje} -> "${data.muestra_traducida}"`;
          if (pill) {
            pill.className = "fallback-pill pill-active";
            pill.innerHTML = `<span class="cb-dot" style="width: 7px; height: 7px; background: #10b981; border-radius: 50%; display: inline-block;"></span> Operativo (${data.latencia_ms}ms)`;
          }
        } else {
          resBox.style.color = "var(--accent-crimson)";
          resBox.textContent = `✕ [${data.latencia_ms}ms] ${data.mensaje}`;
          if (pill) {
            pill.className = "fallback-pill pill-error";
            pill.innerHTML = `<span class="cb-dot" style="width: 7px; height: 7px; background: #ef4444; border-radius: 50%; display: inline-block;"></span> Falla de Conexión`;
          }
        }
      }
    } catch (err) {
      if (resBox) {
        resBox.style.display = "block";
        resBox.style.color = "var(--accent-crimson)";
        resBox.textContent = `✕ Error al invocar test: ${err.message}`;
      }
      if (pill) {
        pill.className = "fallback-pill pill-error";
        pill.innerHTML = `<span class="cb-dot" style="width: 7px; height: 7px; background: #ef4444; border-radius: 50%; display: inline-block;"></span> Error de Red`;
      }
    } finally {
      if (btn) btn.disabled = false;
      if (spinner) spinner.style.display = "none";
    }
  }

  actualizarIndicadorIA(data) {
    actualizarIndicadorCB(data, {
      getConfigIA: () => this.configIA,
      onResetSuccess: () => this.cargarEstadoIA(),
    });
    this.telemetry?.updateTranslationProvider(
      data.proveedor_activo_traduccion || (data.active ? "gemini" : "free_httpx"),
      !data.active,
      data.active ? (data.model || "Online") : "Offline"
    );
  }

  cambiarTabConfig(tab) {
    const tabIA = document.getElementById("tab-btn-config-ia");
    const tabComp = document.getElementById("tab-btn-config-compilador");
    const panelIA = document.getElementById("panel-config-ia");
    const panelComp = document.getElementById("panel-config-compilador");

    if (tab === "ia") {
      tabIA?.classList.add("active");
      tabComp?.classList.remove("active");
      if (panelIA) panelIA.style.display = "block";
      if (panelComp) panelComp.style.display = "none";
    } else {
      tabComp?.classList.add("active");
      tabIA?.classList.remove("active");
      if (panelComp) panelComp.style.display = "block";
      if (panelIA) panelIA.style.display = "none";
    }
  }

  abrirModalConfigIA() {
    if (this.modalConfigIA) {
      this.modalConfigIA.classList.add("active");
      this.cambiarTabConfig("ia");
      this.cargarEstadoIA();
      this.cargarConfigCompilador();
    }
  }

  cerrarModalConfigIA() {
    this.modalConfigIA?.classList.remove("active");
  }

  async cargarConfigCompilador() {
    try {
      const res = await fetch("/api/config/compilador");
      if (!res.ok) return;
      const data = await res.json();
      const checkGenericas = document.getElementById("check-permitir-vinetas-genericas");
      const inputMaxVinetas = document.getElementById("input-max-vinetas");
      const inputMaxNotas = document.getElementById("input-max-notas");

      if (checkGenericas) checkGenericas.checked = !!data.permitir_vinetas_decorativas_genericas;
      if (inputMaxVinetas) inputMaxVinetas.value = data.max_vinetas_por_capitulo ?? 3;
      if (inputMaxNotas) inputMaxNotas.value = data.max_notas_editor_por_capitulo ?? 2;
    } catch (e) {
      console.warn("No se pudo cargar configuración del compilador:", e);
    }
  }

  async guardarConfigIA() {
    const selProv = document.getElementById("select-ia-provider");
    const selMod = document.getElementById("select-gemini-model");
    const inputKey = document.getElementById("input-gemini-api-key");
    const selModoDesc = document.getElementById("select-modo-descubrimiento");
    const modoDesc = selModoDesc ? selModoDesc.value : "unificado";

    const fallbackModels = this.fallbackSelector.getSelected();

    const payload = {
      provider: selProv ? selProv.value : "gemini",
      model: selMod ? selMod.value : "gemini-3.8-flash",
      fallback_models: fallbackModels,
      api_key: inputKey && inputKey.value.trim() ? inputKey.value.trim() : null,
      modo_descubrimiento_entidades: modoDesc,
      descubrimiento_entidades_solo_offline: modoDesc === "offline",
    };

    const res = await fetch("/api/config/ia", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(parseJsonErrorSeguro(errData, "Error al guardar configuración de IA."));
    }

    const data = await res.json();
    this.configIA = data;
    this.actualizarIndicadorIA(data);
    if (inputKey) inputKey.value = "";
    return data;
  }

  async guardarConfigCompilador() {
    const checkGenericas = document.getElementById("check-permitir-vinetas-genericas");
    const inputMaxVinetas = document.getElementById("input-max-vinetas");
    const inputMaxNotas = document.getElementById("input-max-notas");
    const rawVinetas = parseInt(inputMaxVinetas?.value ?? "3", 10);
    const rawNotas = parseInt(inputMaxNotas?.value ?? "2", 10);

    const payload = {
      permitir_vinetas_decorativas_genericas: !!checkGenericas?.checked,
      max_vinetas_por_capitulo: Math.min(10, Math.max(0, Number.isNaN(rawVinetas) ? 3 : rawVinetas)),
      max_notas_editor_por_capitulo: Math.min(5, Math.max(0, Number.isNaN(rawNotas) ? 2 : rawNotas)),
    };

    const res = await fetch("/api/config/compilador", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(parseJsonErrorSeguro(errData, "Error al guardar configuración del compilador."));
    }
    return await res.json();
  }

  async guardarConfiguracionTotal() {
    const btnGuardar = document.getElementById("btn-guardar-config-ia");
    try {
      if (btnGuardar) {
        btnGuardar.disabled = true;
        btnGuardar.textContent = "Guardando...";
      }

      await this.guardarConfigIA();
      await this.guardarConfigCompilador();

      mostrarToast("Configuración del sistema (IA y Compilador) actualizada con éxito.", "success");
      this.cerrarModalConfigIA();
    } catch (err) {
      mostrarToast(`Error: ${err.message}`, "error");
    } finally {
      if (btnGuardar) {
        btnGuardar.disabled = false;
        btnGuardar.textContent = "Guardar Configuración";
      }
    }
  }
}
