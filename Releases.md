# NovelaViva Studio v2.5.0

Lanzamiento centrado en **paridad 1:1 de paginación A4** (Vista Previa, PDF y WEBP animado), **control interactivo de tamaño de ilustraciones**, **circuito end-to-end de FX narrativos personalizados** y **diagnóstico inteligente de la API de imágenes**.

## Novedades principales

### Paginación canónica A4 y paridad 1:1 (Vista Previa · PDF · WEBP animado)
- **Motor único `.nv-hoja-a4` (`core/paginacion_hojas.py` + `core/paginacion_hojas_js.py`):** una sola fuente JS/CSS canónica ejecutada tanto en el navegador como en Playwright, con decodificación *eager* (`img.decode()` + `document.fonts.ready`), bloques indivisibles, *keep-with-next* en encabezados y corte por palabras (`Range.extractContents()`) que preserva spans FX anidados sin cortes horizontales.
- **Exportación WEBP animada y PDF sincronizados:** captura discreta por hoja (`1x` `794×1123 px` / `2x` `1588×2246 px`), purga previa de `pagina_*.webp` obsoletos, limpieza determinista de frames PIL y selección automática de la primera página animada para `_animado.webp`.

### Vista Previa A4 en tiempo real y control de tamaño SSOT de 4 vías
- **Modales a pantalla completa estilo lector de manhwa (`98vw × 96vh`):** `#modal-preview-paginas` con diseño de 2 columnas (panel lateral colapsable de `290 px` y escenario A4 a altura completa con scroll vertical continuo), chips clicables para saltar a páginas con FX animado y `#modal-visor-webp` con el mismo formato amplio.
- **Escala de ilustraciones sincronizada (`--ilus-escala-global` y `--ilus-escala`):** sliders en vivo global (`80%` por defecto en A4) y por ranura (`40%–100%`) persistidos en 3NF (`manifest.json` vía `PATCH /api/capitulos/{slug}/ilustraciones/{cap}/{slot_id}`), emitidos en `<style>` sin atributos `style=` inline, con invalidación automática de caché PDF y *flush* de escalas antes de exportar WEBP.

### Circuito end-to-end de FX narrativos aprobados
- **Sidecar personal aislado:** persistencia de reglas aprobadas en `global_db/lexico_efectos_usuario.json` (ignorado por Git), whitelist dinámica `⟦FX:estilo|texto⟧`, reglas combinadas en `lexico_efectos.json` y emisión dinámica de CSS tanto en HTML compilado como en `@media print`.

### Ilustraciones editoriales por API bajo demanda y diagnóstico `limit: 0`
- **Catálogo actualizado y protocolo mejorado:** soporte para Nano Banana (`gemini-2.5-flash-image`, `gemini-3.1-flash-image-preview`) e `imagen-4.0-fast-generate-001` con `responseModalities: ["TEXT", "IMAGE"]` y reporte de `promptFeedback.blockReason` / `finishReason`.
- **Aislamiento de fallos y sonda `$0 COP`:** clasificador `HTTP 429` que distingue `limit: 0` / billing de cuota temporal, `CircuitBreaker` independiente por modelo (con reinicio automático al guardar configuración) y endpoint cacheado `GET /api/capitulos/ilustraciones/diagnostico-api` sin exposición de claves.
- **Respaldo manual intacto:** el flujo *Copiar Prompt Nano Banana + drag-and-drop* y la compilación de capítulos a `$0 COP` permanecen 100 % disponibles.

## Calidad, arquitectura y pruebas
- **Arquitectura modular limpia:** `0` archivos por encima de `350 LOC` (`OVER_350_LOC: []`), separación estricta de capas (`CORE_IMPORTS_UI: []`), `CSS_PARTS_COUNT: 8` y migración DOM segura (`0 innerHTML`, `0 window.*`, `0 .style.`).
- **Suite automatizada:** **`479` pruebas `$0 COP` pasando al 100 %** (`0` fallos, `0` omitidas, `0` warnings).

**Comparación completa:** `v2.4.0...v2.5.0`