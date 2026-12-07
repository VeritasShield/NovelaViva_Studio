# NovelaViva Studio — Architectural Context & Authoritative Engine Guide

Manual técnico autoritativo de **NovelaViva Studio** (estado consolidado post-`P3` / `Q3`). Toda contribución de código, refactorización o pipeline automatizado debe respetar los contratos, límites arquitectónicos (`<= 350 LOC` por archivo fuente de aplicación) y mandatos descritos en este documento.

---

## 1. Mandato Autónomo Absoluto e Invariantes de Seguridad

> **REGLA INVARIANTE:**
> Está estrictamente prohibido editar manualmente `db_personajes.json`, `db_sitios_y_sistemas.json` o archivos `.html` compilados para maquillar o "corregir" salidas. Toda salida HTML5, PDF y WEBP debe producirse de forma 100% autónoma mediante `StudioEngine.compilar_capitulo(...)`.

1. **Zero Manual Seeding & Zero-State `{}`:** Ningún módulo `core/`, `global_db/`, `ui/` ni `scripts/` puede contener nombres, alias, sitios o frases específicas de una novela concreta. Todo descubrimiento, atribución y estilizado opera de forma universal desde estado `{}` en español e inglés.
2. **Validación de Rutas y Anti-XSS/SSRF:**
   - Validación estricta de slugs, capítulos, rutas UNC y traversal mixto mediante `core/seguridad_rutas.py`.
   - Escape HTML/CSS/SVG obligatorio en `core/sanitizador_html_css.py` y `ui/web/js/dom_utils.js`.
   - Protección SSRF y esquemas HTTP/HTTPS en `scripts/scraping/url_guard.py`.
   - Política CSP en capítulos HTML compilados compatibilizada con `live-reader` y exportación Playwright (`style-src 'self' 'unsafe-inline'`, `frame-ancestors 'self'`), además de CORS restringido a orígenes locales en `ui/server.py`.
3. **Persistencia Atómica, Concurrencia y Resiliencia:**
   - Escrituras RMW protegidas con `filelock.FileLock`, archivo temporal único, `fsync` y reemplazo atómico `os.replace` en `core/repositorio_io.py`.
   - Aislamiento por compilación mediante instancias frescas de parser/NLP/efectos por pasada (`ResultadoCompilacion` inmutable en `core/compilacion_resultado.py`), `RLock` en singletons globales y `threading.local()` en contexto de exportación y caché.
   - Cero bloques `except`/`catch` silenciosos; errores explícitos tipados y logging estructurado en `core/logger_config.py`.
4. **Configuración Local:** `config.json` se mantiene fuera del índice Git (registrado en `.gitignore`); `config.example.json` actúa como plantilla limpia sin credenciales.

---

## 2. Mapa Arquitectónico Real (Post-Q3)

```mermaid
flowchart LR
    CLI["main.py (CLI) / ui/server.py (FastAPI)"] --> Engine["core/studio_engine.py"]
    Scraper["scripts/scraper.py + scripts/scraping/*"] --> Crudos["capitulos_crudos/*.txt"]
    Crudos --> Engine
    Engine --> San["core/sanitizador_*.py + parser_pre_sanitizador.py"]
    San --> IA["core/gestor_ia.py + ia_*.py + motor_traduccion.py"]
    IA --> Val["core/validador_doble_check.py + validador_alineacion_bp.py"]
    Val --> Parser["core/parser_texto.py + parser_*.py + nlp_*.py"]
    Parser --> FX["core/motor_efectos.py + validador_auditorias_dom.py"]
    FX --> Gen["core/generador_html.py + generador_estilos_css.py + exportador_multimedia.py"]
    Engine -.-> Audit["core/auditoria_*.py"]
    Audit -.-> AuditOut[".auditoria/<capitulo>/*.json + *.md"]
    AuditOut -.-> AuditAPI["ui/api/auditoria.py (Solo Lectura)"]
    GlobalDB["global_db/*.json + global_db/css/01..06.css"] --> GlobalRepo["core/repositorio_global.py"]
    GlobalRepo --> Parser
    GlobalRepo --> IA
    GlobalRepo --> Val
    GlobalRepo --> FX
    GlobalRepo --> Gen
    Gen --> Out["HTML5 Standalone / PDF / WEBP A4 + ResultadoCompilacion"]
```

### Entrada CLI (`main.py`)
[main.py](file:///d:/Proyectos/NovelaViva_Studio/main.py) es una fachada ligera (`<= 350 LOC`) que expone `StudioEngine`, `Colores`, `ejecutar_cli_interactivo` y exactamente las **12 flags CLI**:
`--list-novels`, `--create-novel`, `--genre`, `--novel`, `--chapter`, `--compile`, `--auto-confirm`, `--pdf`, `--no-pdf`, `--ui`, `--host`, `--port`.

### Inventario de Módulos `core/` por Dominio (Todos `<= 350 LOC`)
- **Motor, Compilación y CLI:** `core/studio_engine.py`, `core/compilador_capitulo.py`, `core/navegacion_capitulos.py`, `core/cli_interactivo.py`, `core/compilacion_resultado.py`, `core/logger_config.py`.
- **Observabilidad y Audit Trace:** `core/auditoria_redaccion.py`, `core/auditoria_traza.py`, `core/auditoria_exportador.py`, `core/auditoria_hooks.py`.
- **Parser y Estructura:** `core/parser_texto.py`, `core/parser_preprocesador.py`, `core/parser_pre_sanitizador.py`, `core/parser_pre_sanitizador_patrones.py`, `core/parser_bloques_estructurales.py`, `core/parser_dialogo_linea.py`, `core/parser_dialogo_atribucion.py`, `core/parser_dialogo_acotacion.py`, `core/parser_entidades_badges.py`, `core/parser_formato_epico.py`, `core/parser_modelos.py`, `core/parser_narrativa_pensamientos.py`, `core/parser_pensamiento_cierre.py`, `core/parser_sincronizador_pov.py`.
- **NLP y Atribución:** `core/nlp_dialogo.py`, `core/nlp_entidades_menciones.py`, `core/nlp_hablante_intro.py`, `core/nlp_lexico_dialogo.py`, `core/nlp_pensamientos_indirectos.py`, `core/nlp_pensamientos_y_cajas.py`.
- **Sanitización y Seguridad:** `core/sanitizador_comillas.py`, `core/sanitizador_html_css.py`, `core/sanitizador_literario.py`, `core/sanitizador_ocr_scraper.py`, `core/sanitizador_segmentacion.py`, `core/sanitizador_titulos_incisos.py`, `core/seguridad_rutas.py`.
- **IA, Traducción y Descubrimiento:** `core/gestor_ia.py`, `core/gestor_ia_orquestador.py`, `core/ia_arquetipos_paleta.py`, `core/ia_atribucion_huerfanos.py`, `core/ia_circuit_breaker.py`, `core/ia_cliente_gemini.py`, `core/ia_descubrimiento_offline.py`, `core/ia_extractor_sitios_notas.py`, `core/ia_gemini_config.py`, `core/ia_gemini_prompt.py`, `core/ia_identidad_difusa.py`, `core/ia_purga_entidades.py`, `core/ia_terminos_y_cache.py`, `core/ia_traductor_gratuito.py`, `core/motor_traduccion.py`, `core/traduccion_composicional.py`.
- **Efectos, Generación HTML/CSS y Multimedia:** `core/motor_efectos.py`, `core/motor_efectos_html.py`, `core/motor_vinetas_onomatopeyas.py`, `core/generador_html.py`, `core/generador_estilos_css.py`, `core/exportador_multimedia.py`.
- **Repositorios, Validadores y Migraciones:** `core/repositorio_global.py`, `core/repositorio_io.py`, `core/repositorio_novela.py`, `core/repositorio_sitios_cajas.py`, `core/repositorio_cache_traduccion.py`, `core/repositorio_cache_curacion.py`, `core/validador_doble_check.py`, `core/validador_alineacion_bp.py`, `core/validador_blueprint.py`, `core/validador_auditorias_dom.py`, `core/migraciones.py`.

### Protocolo Semántico, `systemInstruction` Nativa y Caché Versionada (Q3)
- **Etiquetas Inline Deterministas:** `⟦H:id⟧` (hablante resuelto), `⟦H:anonimo⟧` (rol anónimo/extra sin secuestro por protagonistas), `⟦H:desconocido⟧` (incertidumbre controlada con fallback contextual), `⟦P:id|texto⟧` (pensamiento atribuido; `<em>` reservado a énfasis léxico o sin emisor), `⟦E:...⟧` (bloque emocional épico), `⟦FX:...⟧` (disparador FX), `⟦PROPUESTA_FX:...⟧` y `⟦PROPUESTA_ENTIDAD:...⟧`. Precedencia estricta: `acotacion_explicita > ⟦H:anonimo⟧ > ⟦H:id⟧ > intro_dos_puntos > autopresentacion > ⟦H:desconocido⟧/heurísticas`.
- **Arquitectura Prompt Gemini (`core/ia_gemini_config.py`, `core/ia_gemini_prompt.py`):** Ensambla `systemInstruction` nativa en Python depurando en memoria directivas legadas de `<figure>`/`<svg>` sin mutar `config.json`, lee `ia.gemini.thinking_budget` (defecto `0`), inyecta micro-glosario estructurado determinista (`id | nombre | genero | alias | rol`) y aplica muestreo determinista multi-ventana (inicio/centro/fin) en descubrimiento de entidades.
- **Caché Versionada y Validación Estricta (`core/repositorio_cache_traduccion.py`, `core/validador_alineacion_bp.py`):** Persiste `PROMPT_SCHEMA_VERSION = "2.0"`, detecta `cache_schema_stale=True` en cachés legadas, actualiza `ultimo_reporte_traduccion` en cache-hits aún sin `api_key`, omite alineación posicional si `dialogos_es != citas_bp` (`omitido_por_desfase`) y acota Audit DOM 4b al elenco presente en escena.

### Subsistema Audit Trace por Capítulo (Q1)
- **Traza Inmutable y Persistencia Atómica:** `ColectorAuditoriaCapitulo` (desactivado por defecto bajo `NOVELAVIVA_TESTING=1`) redacta secretos/tokens/URLs `?key=` recursivamente mediante `core/auditoria_redaccion.py`, deduplica `system_instructions` en raíz, emite métricas honestas (`None` / `N/A` cuando no hubo tags) y persiste pares `.json`/`.md` en `.auditoria/<capitulo>/` con poda acotada (`max_retencion=5`) y rollback atómico.
- **API de Solo Lectura (`ui/api/auditoria.py`):** Expone `GET /api/auditoria/{slug}/{capitulo}` y `GET /api/auditoria/{slug}/{capitulo}/{trace_id}?formato=json|md` con cero efectos secundarios en disco cuando la carpeta `.auditoria` no existe.

---

## 3. Activos Globales (`global_db/`) y CSS Modular de Lectura

- **Léxicos y catálogos JSON (`5` archivos):** `global_db/lexico_efectos.json`, `global_db/lexico_efectos_propuestas.json`, `global_db/verbos_dialogo.json`, `global_db/banco_vinetas_svg.json`, `global_db/falsos_amigos_lexicos.json`.
- **CSS de lectura 100% offline (`global_db/css/`, `6` parciales sin `@import` ni CDN):** `global_db/css/01_tokens_base.css`, `02_badges_escalas.css`, `03_efectos_capas_bc.css`, `04_efectos_dinamicos.css`, `05_contenedores_vinetas.css`, `06_navegacion_print.css`.

---

## 4. Arquitectura Web Studio y Scraper (`ui/` y `scripts/`)

- **Backend ASGI y Schemas:** `ui/server.py`, `ui/orchestrator.py`, `ui/web_composer.py`, `ui/schemas/` (`capitulos_schema.py`, `compilacion_schema.py`, `configuracion_schema.py`, `entidades_schema.py`, `novelas_schema.py`) y `ui/api/` (`dependencies.py`, `auditoria.py`, `novelas.py`, `novelas_metricas.py`, `novelas_portadas.py`, `capitulos.py`, `compilacion.py`, `configuracion.py`, `efectos.py`, `efectos_catalogo_data.py`, `entidades.py`, `entidades_propuestas.py`, `scraper_api.py`, `telemetry.py`).
- **Frontend Modular (`ui/web/`, 100% Offline, Cero Bundlers):** `ui/web/index.html` + `8` parciales en `ui/web/partials/` (incluyendo `ui/web/partials/modal_auditoria.html`), `8` estilos paralelos en `ui/web/css/parts/` (incluyendo `ui/web/css/parts/08_audit_viewer.css`) y `24` ES Modules nativos con entrada única `<script type="module" src="/js/app.js">` en `ui/web/js/app.js` (incluyendo el visor de auditoría `ui/web/js/editor/audit_viewer.js`, `ui/web/js/editor/audit_viewer_renderers.js` y `ui/web/js/editor/audit_viewer_elements.js`).
- **Scraper Web Autónomo (`scripts/`):** `scripts/scraper.py` y `scripts/scraping/` (`cleaner.py`, `client.py`, `models.py`, `strategies.py`, `url_guard.py`, `writer.py`).

---

## 5. Estándares de Pruebas Herméticas, Golden Cases y Techo 350 LOC

- **Ejecución canónica de pruebas (100% hermética en directorio temporal vía `tests/conftest.py` y `tests/fixtures_helper.py`):**
  ```bash
  pytest -q
  ```
- **Suite Golden Cases Q3-C (`$0 COP`):** `tests/fixtures_golden_cases.py` y `tests/test_golden_cases_calidad.py` verifican 10 escenarios sintéticos transversales ES/EN (diálogo rápido, escenas 3+ hablantes, saltos POV, pensamientos vs énfasis, descubrimiento multi-ventana y alias, tags especiales, desfase EN/ES y verbos SSOT, listas no dialogales, caché versionada + `systemInstruction` nativa y FX Capas A/B/C + redacción/retención de auditoría).
- **Regla de aislamiento:** Ninguna prueba puede escribir o mutar `biblioteca_novelas/*`, `logs/` ni `config.json` reales.
- **Compuerta Anti-God-Object (`0` archivos `> 350 LOC`):** Todo archivo fuente de aplicación (`.py`, `.js`, `.css`, `.html` en `main.py`, `core/`, `ui/`, `scripts/`, `global_db/`) debe mantenerse en `<= 350 LOC`.
