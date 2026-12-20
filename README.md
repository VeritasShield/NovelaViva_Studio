# NovelaViva Studio

Motor Editorial Híbrido Autónomo en Python para ingesta, traducción literaria, atribución determinista de diálogos y pensamientos, estilizado dinámico en 3 capas Zero-Reflow y publicación en **HTML5**, **PDF A4** y **WEBP**.

## Arquitectura

- **Backend ASGI (`Python` + `FastAPI` + `Uvicorn`):** Orquestación en [core/studio_engine.py](core/studio_engine.py) y [ui/server.py](ui/server.py), con persistencia atómica protegida por `FileLock` y separación estricta `<= 350 LOC` por archivo fuente de aplicación.
- **Frontend 100% Offline (`ui/web/`):** Vanilla HTML/CSS modular y ES Modules nativos sin bundlers, sin Node en runtime y sin CDNs externos.
- **Audit Trace Pipeline (`Q1`–`Q3`, Prompt Schema `v2.5`):** Trazabilidad inmutable de 7 etapas (`.json` + `.md`) con redacción recursiva de credenciales, detección de caché legada (`cache_schema_stale`) y visor offline interactivo integrado en el Taller Editorial.
- **Invariante Zero Manual Seeding:** Descubrimiento, atribución y estilizado universales en español e inglés desde estado `{}` sin reglas acopladas a obras concretas.

## Novedades de la versión v2.8.0

- **Continuidad visual por capítulo y deltas permanentes (Ola A):** Esquema evolutivo opcional con `desde_capitulo` (`apariencia_visual`, `rasgos_evolutivos`, `descripcion_visual` y `cambios_visuales`) en [core/ia_entidades_visual.py](core/ia_entidades_visual.py) e inyección acotada por capítulo en prompts de ilustración vía [core/ilustraciones_continuidad.py](core/ilustraciones_continuidad.py); actualización no destructiva `PUT` en [ui/api/entidades.py](ui/api/entidades.py), anclaje nominal de la Regla 14 SSOT en [core/ia_gemini_reglas.py](core/ia_gemini_reglas.py) manteniendo `Prompt Schema v2.5` (`MAX_ILUSTRACIONES_DEFECTO = 2`, `MAX_VINETAS_DEFECTO = 0`) y guardas herméticas `$0 COP` con `NV_ALLOW_LIVE_GEMINI_TESTS=1` en [tests/fixtures_helper.py](tests/fixtures_helper.py), cubiertas por [tests/test_wave_a_illustration_visual_continuity_and_deltas.py](tests/test_wave_a_illustration_visual_continuity_and_deltas.py).
- **Editores visuales seguros sin `innerHTML` y refresco en vivo (Ola B):** Componente reutilizable [ui/web/js/entities/visual_traits_editor.js](ui/web/js/entities/visual_traits_editor.js) integrado en [ui/web/js/entities/personajes_tab.js](ui/web/js/entities/personajes_tab.js) y [ui/web/js/entities/sitios_tab.js](ui/web/js/entities/sitios_tab.js) (`0 innerHTML`, `0 .style.`), chips de continuidad en [ui/web/js/editor/illustrations_card.js](ui/web/js/editor/illustrations_card.js) y sincronización inmediata del lector/modal al editar entidades, verificado por [tests/test_wave_b_visual_entity_ui_and_live_refresh.py](tests/test_wave_b_visual_entity_ui_and_live_refresh.py).
- **Pulido de `atuendo_habitual`, endurecimiento de `manifest.json` y telemetría de Auditoría JSON `P1/P2`:** Extracción modular de filtros ES/EN, truncado por límites de palabra y guarda situacional/efímera para `atuendo_habitual` en [core/ia_entidades_visual_filtros.py](core/ia_entidades_visual_filtros.py), relleno autónomo de `apariencia_visual` en [core/ia_entidades_unificadas.py](core/ia_entidades_unificadas.py), preservación atómica de `manifest.json` en `hotReloadLector()` (`preservar_manifest_si_vacio`) desde [ui/web/js/editor/live_reader.js](ui/web/js/editor/live_reader.js) y [ui/api/compilacion.py](ui/api/compilacion.py), metadatos de procedencia de caché con respaldo `unknown_legacy_cache` en [core/cache_traduccion_meta.py](core/cache_traduccion_meta.py) y orden cronológico de `etapas`, métricas `cambios_visuales_*` / coincidencias de sitio y `ilustracion_meta` compacto en [core/auditoria_hooks.py](core/auditoria_hooks.py) y [core/auditoria_traza.py](core/auditoria_traza.py), cubierto por [tests/test_pre_v280_attire_waveb_hardening_and_audit_json.py](tests/test_pre_v280_attire_waveb_hardening_and_audit_json.py).
- **Activos de marca e íconos multi-resolución:** Incorporación de iconos de aplicación en `assets/` (`novela_viva.ico`, `novela_viva.png`, `icon_32.png`, `icon_180.png`, `icon_192.png`, `icon_512.png`).

## Novedades de la versión v2.7.1

- **Flujo multilínea `fx-flujo` para FX largos en párrafos justificados (sin `!important`):** Clasificación `_es_fx_flujo_multipalabra()` sobre texto plano sin etiquetas HTML (`>= 5` palabras con `> 28` caracteres o `> 33` caracteres) y reserva de `fx-flujo` en [core/parser_fx_tokens.py](core/parser_fx_tokens.py) y [core/generador_estilos_css.py](core/generador_estilos_css.py); emisión `display: inline` con `box-decoration-break: clone` para arquetipos sin `transform` en [core/fx_estilos_dinamicos.py](core/fx_estilos_dinamicos.py) y reglas calificadas `span.fx-dinamico.fx-flujo` / `p.linea-dialogo span.fx-dinamico.fx-flujo` (`0,2,1` / `0,3,2`, cero `!important`) con pulso `text-shadow` en `@keyframes nv-fx-temblor` dentro de [global_db/css/04_efectos_dinamicos.css](global_db/css/04_efectos_dinamicos.css), eliminando huecos estirados en `text-align: justify` y puntos finales huérfanos sin afectar estallidos cortos `inline-block` ni `.fx-bloque`.
- **Blindaje horizontal de separadores de escena `——` y anclaje de rescate vocal ([core/parser_pre_sanitizador_patrones.py](core/parser_pre_sanitizador_patrones.py)):** Restricción estricta a espacio horizontal `[ \t]` y raya simple `—(?!—)` en los 4 patrones (`_PATRON_LEY_3A_UNIVERSAL`, `_PATRON_SEPARAR_STACKED_H_DIALOGO`, `_PATRON_SEPARAR_NARRATIVA_TRAS_GUION_CIERRE` y `_PATRON_RAYA_TRAS_EM_COGNITIVO`) para impedir que consuman `——` entre párrafos o supriman reinicios de POV, más anclaje a inicio de línea en `_PATRON_VOCAL_RESCUE_COLGADO` para evitar partir diálogos con `<em>...</em>` literal ante `—dijo`.
- **Unificación canónica de énfasis léxico literal `<em>` a `enfasis-lexico`:** Preservación segura de `<em>...</em>` literal como `<em class="enfasis-lexico">` en `.editor-note` mediante centinelas resistentes a XSS ([core/nota_editor_formato.py](core/nota_editor_formato.py)), etiquetado uniforme `marcar_enfasis_lexico_em()` en narrativa breve ([core/parser_pensamiento_cierre.py](core/parser_pensamiento_cierre.py) y [core/parser_narrativa_pensamientos.py](core/parser_narrativa_pensamientos.py)) y estilizado neutro de `em` en narrativa, diálogos, `.editor-note`, `.special-box` y `.system-box` ([global_db/css/02_badges_escalas.css](global_db/css/02_badges_escalas.css) y [global_db/css/04b_cajas_y_bloques.css](global_db/css/04b_cajas_y_bloques.css), cero `!important`), reservando el tono púrpura exclusivamente para pensamientos de personaje, con regresión Playwright en [tests/test_v271_fx_flow_scenebreak_and_literal_em.py](tests/test_v271_fx_flow_scenebreak_and_literal_em.py).

## Novedades de la versión v2.7.0

- **Panel GUI Windows modularizado (`scripts/` `<= 340 LOC`):** Desacoplamiento limpio entre [scripts/studio_launcher_runtime.py](scripts/studio_launcher_runtime.py) (`203 LOC`), [scripts/studio_process_manager.py](scripts/studio_process_manager.py) (`242 LOC`) y [scripts/lanzar_studio_windows.py](scripts/lanzar_studio_windows.py) (`322 LOC`) para el panel nativo `tkinter` en tema Obsidian, gestión segura del árbol Uvicorn sin huérfanos e instalador portable de acceso directo, cubierto por [tests/test_windows_launcher_manager.py](tests/test_windows_launcher_manager.py).
- **Ola 1 — Geometría de Badges, Tipografía y Parsers:** Corrección de `.c-tag` y `.thought-badge` ([global_db/css/02_badges_escalas.css](global_db/css/02_badges_escalas.css), [global_db/css/01_tokens_base.css](global_db/css/01_tokens_base.css), [core/parser_dialogo_linea.py](core/parser_dialogo_linea.py)) eliminando la colisión por `text-indent: -1.2em` sobre `—dijo` (`text-indent: 0` defensivo sobre badges y FX en `p.linea-dialogo` y ajuste de margen previo a puntuación final con cero `!important`); conversor SSOT de énfasis Markdown `convertir_asteriscos_markdown_seguro()` ([core/parser_pre_sanitizador_patrones.py](core/parser_pre_sanitizador_patrones.py)) con estilo neutro `em.enfasis-lexico` consistente en narrativa, diálogos, `.editor-note` ([core/nota_editor_formato.py](core/nota_editor_formato.py)) y `.special-box` sin incrementar [core/validador_auditorias_dom.py](core/validador_auditorias_dom.py) (`318 LOC`); restricción de ruptura narrativa ante FX exclusivamente a escalas clímax (`escala-grito`, `escala-rugido`, `escala-colosal`); y limpieza de etiquetas HTML en [core/nlp_dialogo.py](core/nlp_dialogo.py) para evitar falsos positivos de verbos de habla sobre clases CSS, verificados en [tests/test_wave1_rendering_typography_and_parsers.py](tests/test_wave1_rendering_typography_and_parsers.py).
- **Saneamiento Estructural (`parser_sitios_h2.py` y Cero `silent excepts`):** Reinicio determinista de `sitios_ya_presentados_en_escena` entre transiciones de escena en [core/parser_sitios_h2.py](core/parser_sitios_h2.py) y erradicación total de bloques `except` silenciosos en el repositorio (`SILENT_EXCEPTS: []`, `OVER_350_LOC: []`, `OVER_340_SCRIPTS: []`).
- **Ola 2 — Opción 2A (`PROPUESTA_FX` Idempotente y Expresividad del Puente Web):** Renderizado idempotente en primera compilación y recompilaciones para declaraciones `PROPUESTA_FX` del capítulo actual (tope de `4` por capítulo en [core/parser_fx_tokens.py](core/parser_fx_tokens.py) y [core/parser_preprocesador.py](core/parser_preprocesador.py)) con degradación segura de slugs no propuestos y cero fuga desde propuestas pendientes en disco; síntesis CSS dinámica acotada al capítulo (pantalla, `prefers-reduced-motion` y `@media print`) en [core/generador_estilos_css.py](core/generador_estilos_css.py) preservando [core/generador_html.py](core/generador_html.py) en `343 LOC` (`+0 LOC`); prioridad FIFO de reglas FX aprobadas por el usuario (más recientes primero vía `_ids_fx_usuario` en memoria en [core/repositorio_global.py](core/repositorio_global.py) y `MAX_ESTILOS_CUSTOM_PROMPT = 18` en [core/fx_deduplicador.py](core/fx_deduplicador.py)); y clarificación de bloques `.fx-bloque` independientes (`sin ⟦H:...⟧ / ⟦P:...⟧`) y paridad `PROPUESTA_FX` en [core/ia_gemini_reglas.py](core/ia_gemini_reglas.py) manteniendo `Prompt Schema v2.5` (`MAX_ILUSTRACIONES_DEFECTO = 2`, `MAX_VINETAS_DEFECTO = 0`), cubierto por [tests/test_wave2_propuesta_fx_idempotent_and_prompt.py](tests/test_wave2_propuesta_fx_idempotent_and_prompt.py).

## Novedades de la versión v2.6.1

- **Conectores españoles intermedios en `es_nombre_valido` ([core/ia_purga_entidades.py](core/ia_purga_entidades.py)):** Soporte SSOT mediante `CONECTORES_NOMBRE_INTERMEDIOS` (`de`, `del`, `el`, `la`, `los`, `las`, `y`) y pares consecutivos permitidos (`de la`, `de las`, `de los`), tope dual de longitud (`1–3` tokens de contenido y máximo `5` tokens totales), guardas estrictas en fronteras (`0` y `-1`), exención intermedia frente a `p[0].isupper()` y `palabras_ignorar_extra`, y limpieza de variable muerta (`cand_flat`).
- **Helper SSOT `es_alias_polucionado` y paridad memoria/disco ([core/ia_purga_entidades.py](core/ia_purga_entidades.py), [core/ia_entidades_unificadas.py](core/ia_entidades_unificadas.py)):** Filtrado simétrico de alias vacíos, conectores sueltos, cadenas de solo conectores, conectores finales colgantes, stopwords no intermedios y roles/colectivos tanto en `purgar_entidades_polucionadas` como en el bucle de fusión de alias en memoria.
- **Unificación SSOT con preservación de partículas extranjeras ([core/ia_entidades_dedup.py](core/ia_entidades_dedup.py), [core/ia_entidades_rescate.py](core/ia_entidades_rescate.py)):** Reutilización directa de `CONECTORES_NOMBRE_INTERMEDIOS` conservando el 100 % de las partículas previas (`the`, `of`, `van`, `von`, `al`) y acotación estricta de partículas a posiciones intermedias (`0 < i < len(palabras) - 1`) en el Rescate Nivel A para impedir conectores finales colgantes.
- **Nueva batería hermética `$0 COP`:** Cobertura determinista de validación de conectores, paridad de alias, anti-colisión Wave B y rescate en [tests/test_v261_spanish_connectors_entity_purge.py](tests/test_v261_spanish_connectors_entity_purge.py).

## Novedades de la versión v2.6.0

- **Hotfix P0 (`es + web_bridge`):** Soporte monolingüe en [core/validador_doble_check.py](core/validador_doble_check.py) y telemetría de idioma en [core/web_bridge_ingesta.py](core/web_bridge_ingesta.py) para preservar íntegramente el texto adaptado y las etiquetas editoriales en capítulos en español ingeridos vía `🌐 Puente Web`.
- **Panel de Control Windows (`tkinter`, tema Obsidian) e Instalador 1-Clic:** Lanzador gráfico nativo ([scripts/lanzar_studio_windows.py](scripts/lanzar_studio_windows.py)) con control del ciclo de vida del servidor Uvicorn (abrir, reiniciar, detener sin huérfanos, visor de log) y regenerador portable de acceso directo en el Escritorio ([scripts/instalar_acceso_directo.cmd](scripts/instalar_acceso_directo.cmd) / [scripts/crear_acceso_directo_windows.ps1](scripts/crear_acceso_directo_windows.ps1)).
- **Olas A–C de Integridad del Pipeline Editorial:**
  - *Ola A (P1):* Protección contra pérdida silenciosa de texto tras `<div class="editor-note">` y `<div class="special-box">` seguidos por separadores `——` ([core/sanitizador_ocr_scraper.py](core/sanitizador_ocr_scraper.py), [core/parser_bloques_estructurales.py](core/parser_bloques_estructurales.py)); propagación SSOT de marcadores `⟦H:id⟧` al dividir diálogos compuestos y clasificación estructural segura en primera persona para `NARRACION_CONTINUA`.
  - *Ola B (P2):* Guardas anti-colisión de glosario (apellidos compartidos, títulos, nombres repetidos con apellido/epíteto distinto, divergencia de género y resolución con límites de palabra en `⟦H:hint⟧`) más extracción modular de encabezados de sitio en [core/parser_sitios_h2.py](core/parser_sitios_h2.py) (reduciendo [core/parser_narrativa_pensamientos.py](core/parser_narrativa_pensamientos.py) a `281/300 LOC`).
  - *Ola C (P3 + DRY):* Bloqueo de `⟦H:desconocido⟧` frente a fallbacks ciegos de `intro_dos_puntos`/POV, comillas multilínea `«...»` con FX y reset ante `«` huérfana, telemetría de propuestas FX deduplicadas y `notas_editor` inline sin crecer [core/compilador_capitulo.py](core/compilador_capitulo.py) (`333/335 LOC`), guarda contra doble capa A/B FX y consolidación DRY SSOT de `resolver_identidad_difusa_universal` en [core/ia_identidad_difusa.py](core/ia_identidad_difusa.py).
- **Recuperación de Layout y Ergonomía UI/UX (`Wave UI-1` & `Wave UI-2`):**
  - Neutralización limpia por orden de cascada de fugas de `/global_db/estilos_base.css` sobre etiquetas desnudas con cero `!important` nuevos (eliminando `11` `!important` legados de `body` en [ui/web/css/parts/02_base_layout.css](ui/web/css/parts/02_base_layout.css)).
  - Taller en FlexFlow nativo reemplazando `calc(100vh - 150px)`, pisos anti-colapso en `<= 1100px`, barra superior/HUD/cabeceras de modales compactos, padding embebido acotado para `.novela-container` en `#live-reader` y pruebas Playwright de ratios de viewport ([tests/test_ui_layout_viewport_ratios.py](tests/test_ui_layout_viewport_ratios.py)).
  - Migración completa (`11/11` parciales HTML en `ui/web/partials/` con `0` atributos `style=` y `0` handlers `on*=`) a tokens Obsidian, franja compartida `.reader-status-strip` en el panel derecho y límite de panel lateral (`155 px`) en Vista Previa A4 para viewports `<= 899px`.

## Novedades de la versión v2.5.0

- **Fase 0 — Descompresión modular preventiva (`<= 350 LOC`):** Separación de responsabilidades en módulos enfocados manteniendo el `100 %` de los archivos fuente de aplicación por debajo de `350 LOC` (`OVER_350_LOC: []`, `CORE_IMPORTS_UI: []`).
- **Fase 1 — Circuito end-to-end de FX narrativos aprobados:** Sidecar personal ignorado por Git (`global_db/lexico_efectos_usuario.json`), lista blanca dinámica `⟦FX:estilo|texto⟧` en el compilador y el puente web, reglas combinadas en [global_db/lexico_efectos.json](global_db/lexico_efectos.json) y emisión automática de estilos dinámicos tanto en lectura HTML como en `@media print`.
- **Fase 2 & Ola 1 — Ilustraciones editoriales API bajo demanda y diagnóstico `limit: 0`:** Generación bajo demanda vía Nano Banana (`gemini-2.5-flash-image`, `gemini-3.1-flash-image-preview`) e `imagen-4.0-fast-generate-001` (`responseModalities: ["TEXT", "IMAGE"]`), clasificador `HTTP 429` (`limit: 0` / billing vs cuota temporal) e inspección `promptFeedback.blockReason`/`finishReason` en [core/ia_imagenes_diagnostico.py](core/ia_imagenes_diagnostico.py), `CircuitBreaker` aislado por modelo con reinicio automático al guardar configuración ([ui/api/configuracion.py](ui/api/configuracion.py)), sonda `$0 COP` cacheada vía `GET /api/capitulos/ilustraciones/diagnostico-api` ([ui/api/ilustraciones.py](ui/api/ilustraciones.py)) y descompresión de [core/ia_generador_imagenes.py](core/ia_generador_imagenes.py) y [ui/web/js/editor/illustrations_modal.js](ui/web/js/editor/illustrations_modal.js), manteniendo intactos el respaldo manual (**Copiar Prompt Nano Banana** + drag-and-drop) y la compilación de capítulos a `$0 COP`.
- **Olas 2, 3 y 3.1 — Paginador canónico `.nv-hoja-a4`, paridad 1:1 PDF/WEBP animado y Vista Previa A4:** Motor JS canónico único ([core/paginacion_hojas.py](core/paginacion_hojas.py) y [core/paginacion_hojas_js.py](core/paginacion_hojas_js.py)) servido vía `GET /api/capitulos/paginacion-a4/paginator.js` y ejecutado por Playwright ([core/exportador_webp.py](core/exportador_webp.py) y [core/exportador_multimedia.py](core/exportador_multimedia.py)) con paridad 1:1 de páginas (`1x` `794×1123` / `2x` `1588×2246`), purga de archivos obsoletos y selección automática de la primera hoja animada; control interactivo 3NF de escala de ilustraciones en 4 vías (`--ilus-escala-global` `80%` por defecto + `PATCH /api/capitulos/{slug}/ilustraciones/{cap}/{slot_id}` `40%–100%`) sincronizado en Live Reader, Vista Previa, PDF (con invalidación automática de caché) y WEBP animado; modales a pantalla completa (`98vw × 96vh`) estilo lector de manhwa (`#modal-preview-paginas` en 2 columnas con panel lateral colapsable y `#modal-visor-webp`), exportación WEBP directa desde la vista previa con *flush* previo de escalas y migración DOM segura (`0 innerHTML`, `0 window.*`, `0 .style.`).

## Novedades de la versión v2.4.0

- **Dirección Editorial Viva enriquecida (`Prompt Schema v2.5`) con paridad SSOT en `🌐 Puente Web`:** Pauta expresiva de `8–14` FX variados por capítulo, incentivo activo a `1–2` propuestas creativas `⟦PROPUESTA_FX:...⟧`, notas `.editor-note` cómplices y control directo de `max_ilustraciones` (`0..5`, por defecto `2`) tanto en configuración como en el puente manual.
- **Variantes temáticas tokenizadas de `.special-box` (`Sistema / Sci-Fi`, `Pergamino / Fantasía`, `Expediente / Misterio`):** Selección 100% automática vía `data-tema` explícito o heurística léxica conservadora en [core/caja_especial_formato.py](core/caja_especial_formato.py), con estilos compartidos por variables locales y soporte completo `@media print` en [global_db/css/06_navegacion_print.css](global_db/css/06_navegacion_print.css).
- **Modo Clímax en Bloque (`fx-bloque`):** Promoción determinista de expresiones independientes `⟦FX:escala-grito/rugido/colosal...⟧` en su propia línea ([core/fx_bloque_climax.py](core/fx_bloque_climax.py)) con escalado responsivo `clamp()`, soporte `@media (prefers-reduced-motion: reduce)` y límites de impresión A4, manteniendo intacto el blindaje en diálogos `p.linea-dialogo`.
- **Ilustraciones locales `.webp` para Nano Banana (`⟦ILUSTRACION: escena | pie⟧`):** Parser puro, `manifest.json` atómico en 3NF, conversión endurecida con `Pillow` (`<= 15 MB`, `Image.MAX_IMAGE_PIXELS`, `verify()`, escritura atómica `os.replace`) en [core/ilustraciones_editorial.py](core/ilustraciones_editorial.py), API en [ui/api/ilustraciones.py](ui/api/ilustraciones.py) y modal del taller editorial con copia del prompt en 1 clic, carga drag-and-drop y recarga instantánea `$0 COP`.
- **Separadores escénicos automáticos (`.separador-escena`):** Conversión automática de líneas aisladas de transición (`……`, `...`, `***`, `---`) fuera de bloques `<div>`.
- **Deduplicación SSOT de entidades y guardas de atribución:** Deduplicación Unicode NFKD en `⟦PROPUESTA_ENTIDAD⟧` con títulos legibles para sitios en [core/ia_entidades_dedup.py](core/ia_entidades_dedup.py), Regla 11 endurecida frente a facciones/especies, precedencia estricta de `⟦P:id|...⟧` sobre POV activo o incapacitación en [core/parser_narrativa_pensamientos.py](core/parser_narrativa_pensamientos.py) y guarda contra falsos diálogos en incisos narrativos entre rayas (`—...—`) en [core/parser_dialogo_atribucion.py](core/parser_dialogo_atribucion.py).
- **Vista previa real de efectos en `.fx-preview-box` (Estudio FX):** Síntesis CSS oscura Zero-Reflow vía `GET /api/efectos/custom.css` ([core/fx_estilos_dinamicos.py](core/fx_estilos_dinamicos.py)), filtro SVG `#viscosidad-sangre` embebido en el shell HTML y construcción DOM segura (`0 innerHTML`) desde [ui/web/js/fx_preview_builder.js](ui/web/js/fx_preview_builder.js).
- **Descompresión modular preventiva (`<= 350 LOC`):** Extracción SSOT de [core/ia_gemini_reglas.py](core/ia_gemini_reglas.py), [core/compilador_config.py](core/compilador_config.py), [global_db/css/04b_cajas_y_bloques.css](global_db/css/04b_cajas_y_bloques.css) y [ui/web/js/fx_preview_builder.js](ui/web/js/fx_preview_builder.js).

## Novedades de la versión v2.3.0

- **Motor Editorial Vivo (`Prompt Schema v2.4`) en 3 bloques secuenciales:** `Fidelidad y Estructura`, `Voces y Personajes` y `Dirección Editorial Viva`, con numeración única. Incluye FX combinables en 3 capas (`Capa A` escala + `Capa B` física de voz/movimiento + `Capa C` materia visceral) validados por lista blanca estricta, y `display: inline-block` para que las animaciones CSS `transform` se ejecuten realmente.
- **14 estilos dinámicos `[FX ACTIVOS]` animados** ([global_db/css/04_efectos_dinamicos.css](global_db/css/04_efectos_dinamicos.css)): auras y resplandores en capas, con accesibilidad `@media (prefers-reduced-motion: reduce)`.
- **Cabecera única SSOT para `.editor-note`** ([core/nota_editor_formato.py](core/nota_editor_formato.py)): emojis de apertura variados y cero cabeceras apiladas.
- **Normalización SSOT de párrafos multilínea en texto plano para `.special-box`** y contenedores temáticos hermanos ([core/caja_especial_formato.py](core/caja_especial_formato.py)): idempotente sobre HTML ya formateado y conserva los `⟦FX:...⟧` en línea.
- **Viñetas SVG contextuales solo-imagen opt-in (`MAX_VINETAS_DEFECTO = 0`):** protegidas por el sanitizador XML estricto [core/sanitizador_svg.py](core/sanitizador_svg.py).
- **Protección de comillas en atributos HTML dentro de pensamientos anidados `⟦P:id|⟦FX:...⟧⟧`** (elimina la corrupción `class=«...»`), más la guarda de énfasis léxico breve `<em>` contra falsos positivos de `soliloquio_pov` ([core/parser_pensamiento_cierre.py](core/parser_pensamiento_cierre.py) y [core/parser_narrativa_pensamientos.py](core/parser_narrativa_pensamientos.py)).
- **Modo Puente Web manual (`🌐 Puente Web`, `0` llamadas API / `$0 COP`):** exportación obligatoria envuelta en ```` ```text ```` para chats web externos, limpieza del cercado exterior al pegar, validación de completitud y reutilización del mismo `cache_hash` (`Prompt Schema v2.4`) que la compilación automática.

## Novedades de la versión v2.2.0

- **Pipeline unificado de 1 sola llamada (`Prompt Schema v2.3`):** Traducción literaria y descubrimiento incremental de personajes, alias y sitios en una única llamada LLM (`modo_descubrimiento_entidades="unificado"` por defecto en instalaciones nuevas, con preámbulo editorial SSOT).
- **Validador de completitud `v2.3` para propuestas finales:** Tolerancia a bloques `⟦PROPUESTA_ENTIDAD:...⟧` y `⟦PROPUESTA_FX:...⟧` al cierre del lote evaluando la proporción mínima sobre prosa limpia, con telemetría explícita de rechazos `HTTP 200` y descarte cross-pass de modelos `HTTP 404`.
- **Selector visual de modelos fallback y retirada de `gemini-2.5-flash`:** Gestión interactiva de prioridad desde **⚙️ Configuración del Sistema** (con insignia `Legado` para modelos retirados en configuraciones existentes) y eliminación de `gemini-2.5-flash` del catálogo y la cascada por defecto.
- **Protección de arranque en frío (`0` personajes) en 2 niveles:** Rescate seguro de entidades omitidas desde etiquetas inline con guardas anti-falsos positivos y respeto a propuestas/rechazos (Nivel A), más respaldo offline limpio sobre prosa sin marcado cuando el roster permanece en `0` (Nivel B).
- **Fast-fail ante `HTTP 401/403`:** Descarte inmediato de claves inválidas sin consumir pacing ni recorrer toda la cascada, con diagnóstico accionable y redactado en español.
- **Viñetas SVG deterministas desactivadas por defecto (`MAX_VINETAS_DEFECTO = 0`):** Control opt-in explícito desde configuración y endurecimiento de disparadores climáticos y de arquetipos.

## Instalación Rápida

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
playwright install chromium
```

Copia la plantilla de configuración local (excluida de Git por `.gitignore`):

```bash
cp config.example.json config.json
```

Configura tu clave en `GEMINI_API_KEY` o un pool en `GEMINI_API_KEYS` (o dentro de `config.json`) para traducción en vivo con Gemini, o selecciona `"provider": "offline"` para operar a `$0 COP`.

## Ejecución Web Studio y CLI

Inicia la interfaz gráfica **Web Studio** en `http://127.0.0.1:8000`:

```bash
python main.py --ui
```

### Panel de Control Windows y Acceso Directo (1 Clic)

Para usar Web Studio en Windows sin ventanas de consola y con control completo del servidor local (`http://127.0.0.1:8000`):

- **Panel de Control nativo (`scripts/lanzar_studio_windows.py`):** Ventana compacta en tema oscuro Obsidian (`tkinter`, cero dependencias externas) con estado en vivo, botones **🌐 Abrir Estudio**, **🔄 Reiniciar**, **⏹ Detener y Salir** (cierre limpio del árbol Uvicorn sin procesos huérfanos), visor desplegable de registro y candado de instancia única.
- **Regenerar acceso directo en el Escritorio tras `git clone`:** Haz doble clic en `scripts\instalar_acceso_directo.cmd` (o ejecuta `powershell -ExecutionPolicy Bypass -File scripts\crear_acceso_directo_windows.ps1`). El instalador valida `.venv\Scripts\pythonw.exe` con rutas relativas portables; todos los archivos `*.lnk` están excluidos de Git en `.gitignore`.

Consulta las **12 opciones de línea de comandos** (`--ui`, `--host`, `--port`, `--novel`, `--chapter`, `--compile`, `--pdf`, `--no-pdf`, `--list-novels`, `--create-novel`, `--genre`, `--auto-confirm`):

```bash
python main.py --help
```

### Visor de Auditoría (Audit Trace Viewer)

Tras compilar o seleccionar cualquier capítulo en el Taller Editorial, el botón **🔬 Auditoría** consulta en modo de solo lectura `GET /api/auditoria/{slug}/{capitulo}` y abre el modal offline con 5 pestañas (`Resumen`, `Etapas e IA`, `Validador y DOM`, `Traza Narrativa`, `Markdown / JSON`).

### Modo Puente Web (🌐 Puente Web)

En el Taller Editorial, el botón **🌐 Puente Web** copia el paquete completo de prompt (`Prompt Schema v2.5`: reglas, `[GLOSARIO ESTRUCTURADO]`, `[FX ACTIVOS]`, control directo de `max_ilustraciones` y texto pre-sanitizado) para pegarlo en un chat web externo; luego pegas la respuesta cruda y el estudio compila HTML/PDF con `0` llamadas API.

## Pruebas Herméticas

Ejecuta la suite completa en directorios temporales aislados (sin mutar `biblioteca_novelas/`, `config.json`, `logs/` ni `global_db/`):

```bash
python -m pytest -q
```

La suite completa reúne `548` pruebas automatizadas a `$0 COP` (`548 passed, 0 failed, 0 skipped, 0 warnings` en ejecución completa verificada; en clon limpio sin novelas locales opcionales, los tests de integración histórica usan guardas `pytest.mark.skipif` para garantizar `0` fallos y portabilidad limpia tras clonar el repositorio).
