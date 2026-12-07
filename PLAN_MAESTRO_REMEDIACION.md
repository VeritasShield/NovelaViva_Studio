# Plan Maestro de Remediación Secuenciado — NovelaViva Studio

> **Documento Arquitectónico Pre-Ejecución (Modo Planificación / Solo Lectura)**
> Derivado de la auditoría integral del repositorio (`397` archivos totales preexistentes; `89` archivos fuente de aplicación) y verificación directa de contratos, rutas, dependencias y pruebas.
> **Regla de Ejecución:** Ningún archivo fuente preexistente debe mutarse hasta la aprobación explícita de este Plan Maestro. Todas las fases respetan estrictamente el **Mandato Autónomo Absoluto**, el límite máximo de **350 LOC** por archivo fuente de aplicación, **DRY**, **SSOT**, **SRP** y **Cero Atajos**.

## Estado de Avance (Progress Tracker)

- [x] **Sprint P0-A (`P0.2–P0.3`):** `.gitignore`, `core/seguridad_rutas.py`, `core/sanitizador_html_css.py`, `scripts/scraping/url_guard.py`, `ui/web/js/dom_utils.js`, CORS local y sanitización XSS/CSS/SVG *(override personal: `config.json` y flujo local de API Key intactos)*.
- [x] **Sprint P0-B (`P0.4–P0.6`):** 14 crashes/contratos `C1–C14`, `requirements.txt` + `requirements-dev.txt`, `ui/server.py` lazy startup y suite 100% hermética (`286/286` PASS, baseline Git `d2c8516`).
- [x] **Sprint P1-A (`P1.1–P1.2`):** Aislamiento por compilación (`ResultadoCompilacion` + instancias frescas por pasada), RMW atómico con `FileLock`/`fsync`, singletons thread-safe, cierre `pymupdf`/Playwright/PIL y bus WebSocket único (`ui/web/js/telemetry.js` + `scraper_ui.js`).
- [x] **Sprint P1-B (`P1.3–P1.4`):** Eliminación de `40+` bloques `except`/`catch` silenciosos, corrección de bugs NLP/motor/ReDoS (`P1-B1`, `199793f`) y restauración del Mandato Autónomo Absoluto (Zero-State `{}`, `P1-B2`).
- [x] **Sprint P2-A:** Splits backend (`main.py`, `ui/api/novelas.py`) y parciales CSS de lectura (`global_db/css/`). *(Completado: módulos `<= 350 LOC`, CSS 100% offline sin `@import`, `estilos_base.css` eliminado).*
- [x] **Sprint P2-B:** Migración frontend a ES Modules nativos (`<script type="module">`), parciales HTML modales y CSS paralelo (`ui/web/css/parts/`). *(Completado `P2-B1` + `P2-B2`: 0 God Objects `> 350 LOC` restantes, `config.json` desenlazado de Git, CSS/HTML 100% offline y todos los scripts migrados a ES Modules nativos).*
- [x] **Sprint P2-C (`P2.2–P2.3`):** Gate de medición LOC post-`P1.4`, consolidación DRY/SSOT y contratos `Protocol`/schemas. *(Cerrado por cumplimiento de compuerta: `0` archivos `> 350 LOC` en todo el repositorio y alivio DRY quirúrgico en `core/parser_narrativa_pensamientos.py` delegando `procesar_cierre_penso_dual`; módulos en `327–334 LOC` preservados sin sobre-fragmentación).*
- [x] **Sprint P3 (`P3.1–P3.3`):** Reescritura final de `AI_CONTEXT.md`, limpieza de artefactos huérfanos y cierre documental. *(Completado: `AI_CONTEXT.md` sincronizado con la arquitectura modular post-`P2`, `config.example.json` sin secretos y artefactos huérfanos en raíz eliminados sin mutar `biblioteca_novelas/*`, `logs/` ni `config.json`).*

---

## 1. Resumen Ejecutivo, Secuenciación e Invariantes Globales

### 1.1 Corrección de Secuenciación y Partición en Sub-Bloques Verificables (QA)
En el diagnóstico inicial se identificó un defecto de ordenamiento: reescribir `AI_CONTEXT.md` en `P1` *antes* de descomponer los 9 God Objects en `P2` volvería a desactualizar la documentación inmediatamente tras los splits de `P2`. Simultáneamente, refactorizar lógica crítica (`P1`) y módulos monolíticos (`P2`) sin una suite de pruebas hermética y operativa incrementaría el riesgo de regresiones silenciosas.

> **Clarificación Exacta de Telemetría Baseline de Pruebas (`pytest` vs. `unittest`):**
> El repositorio cuenta con `25` archivos en `tests/` (`281` casos de prueba recolectados por `pytest`). En ejecución aislada (copia efímera en `%TEMP%` sin tocar el workspace):
> - **`pytest -q` (suite completa de 25 archivos / 281 tests):** reporta **`18` fallos y `263` aprobados** (`11` fallos en `tests/test_novela_viva.py` y `7` fallos en `tests/test_ui_api.py`; los otros `23` archivos de test pasan al 100%).
> - **`python -m unittest` directo sobre `tests/test_novela_viva.py` y `tests/test_ui_api.py`:** reporta **`20` fallos combinados** (`13` fallos / `50` aprobados en `test_novela_viva.py` y `7` fallos / `20` aprobados en `test_ui_api.py`). La diferencia de `2` fallos adicionales bajo `unittest` directo en `test_novela_viva.py` proviene del acoplamiento al estado del event loop / proveedor activo en `test_31_cache_hit_skips_network_scan` y de fixtures ausentes (`sss_class_suicide_hunter` y `lord_of_the_mysteries`). En `P0.6` se unifican y reparan ambos caminos bajo `pytest -q` 100% hermético.

Para evitar ediciones monolíticas parciales durante la implementación, los **4 Sprints** se estructuran en **sub-bloques de ejecución independientemente verificables** con mini-compuertas intermedias:

```mermaid
flowchart LR
    P0A["P0-A (P0.1–P0.3)\nSecretos, .gitignore,\nRutas/CORS/SSRF & XSS/CSP"] --> G0A{"Mini-Gate P0-A\n0 Secretos/Traversal,\nCSP + dom_utils clásico OK"}
    G0A --> P0B["P0-B (P0.4–P0.6)\n14 Crashes C1–C14,\nReqs & Suite Hermética"]
    P0B --> G0{"Gate P0\n295+ Tests 100% Verde,\nPlaywright + Reader CSP OK"}
    G0 --> P1A["P1-A (P1.1–P1.2)\nAislamiento por Compilación,\nLocking Atómico & Recursos/WS"]
    P1A --> G1A{"Mini-Gate P1-A\n0 Race Conditions,\n0 Fugas FD/Browser, <=350 LOC"}
    G1A --> P1B["P1-B (P1.3–P1.4)\n0 Catches Silenciosos,\nBugs NLP/ReDoS & Zero-State {}"]
    P1B --> G1{"Gate P1\n0 Hardcoding Novel-Specific,\nCompilación 0-State {}, <=350 LOC"}
    G1 --> P2A["P2-A (P2.1 Backend/CSS)\nSplits main.py, novelas.py\n& global_db/css/"]
    P2A --> P2B["P2-B (P2.1 Frontend)\nES Modules Nativos, Modales\n& CSS Paralelo <link>"]
    P2B --> P2C["P2-C (P2.2–P2.3)\nGate Medición LOC Post-P1.4,\nSchemas/Protocols & Dead Code"]
    P2C --> G2{"Gate P2\n100% Archivos <= 350 LOC,\n0 window.NV*, 0 @import CSS"}
    G2 --> P3["Sprint P3 (P3.1–P3.3)\nReescritura Final AI_CONTEXT.md,\nLimpieza & Git Init Seguro"]
```

### 1.2 Invariantes Arquitectónicas Transversales
1. **Techo Estricto de Tamaño (Anti-God-Object `<= 350 LOC` en Todos los Sprints):** Todo archivo fuente de aplicación (`.py`, `.js`, `.css`, `.html`, excluyendo `tests/`, `*.json`, `*.md` y `logs/`) debe mantenerse en **`<= 350 LOC`**. Durante `P0` y `P1`, ninguna corrección puede engrosar un God Object legado (`> 350 LOC`) ni empujar un módulo en presión de techo (`330–350 LOC`) por encima de `350 LOC`: **queda expresamente autorizada la extracción temprana de submódulos enfocados (`<= 350 LOC`) en `P1`** siempre que añadir `FileLock`, auto-curación o logging estructurado en un módulo `330–350 LOC` lo requiera.
2. **Mandato Autónomo Absoluto:** Cero seeding manual o automático por novela y cero nombres propios, lugares, facciones, títulos o citas de novelas específicas dentro de `core/`, `global_db/`, `config.json`, `ui/` o `scripts/`. Todo debe operar determinísticamente desde `db_personajes.json = {}` y `db_sitios_y_sistemas.json = {"sitios": {}, "cajas_especiales": {}}`.
3. **Cero Atajos:** Prohibidos bloques `except:`/`catch` vacíos o silenciosos, placeholders `TODO`, supresiones de tipos (`Any` sin `Protocol`/`TypedDict`) y comentarios falsos para engañar pruebas.
4. **Compatibilidad Continua y Frontend Sin Bundlers:** Preservar las 12 flags CLI actuales de `main.py`, los contratos `/api/*` y `/ws/telemetry`, la arquitectura frontend Vanilla ES6+ migrada limpiamente en `P2-B` a **ES Modules nativos del navegador (`<script type="module" src="/js/app.js">` con `import`/`export` explícitos, cero bundlers y cero proliferación de `window.NV*`)**, la entrega CSS por `<link rel="stylesheet">` paralelos sin cascada `@import`, y la emisión de capítulos HTML5 100% autocontenidos offline.

### 1.3 Discrepancias Adicionales Verificadas en Fase 1 (Inspección Directa)
Además de los hallazgos iniciales de auditoría, la verificación directa línea a línea identificó **6 defectos adicionales** incorporados en este plan:

| # | Archivo y Línea | Discrepancia Verificada en Código | Sub-Bloque |
|---|---|---|---|
| **D1** | `core/gestor_ia.py:64-65` | Lee `ia_config.get("model")` en lugar de `ia_config.get("gemini", {}).get("model")`, y lee `ia_config.get("fallback_offline")` en lugar de `fallback_to_offline` (`config.json:10,14`, `main.py:94`). | **P0-B** |
| **D2** | `ui/api/entidades.py:55-78` | `persistir_nueva_entidad()` recibe `datos.tipo` (`personaje`\|`sitio`), pero en `L78` invoca incondicionalmente `persistir_personaje(...)` aunque `datos.tipo == "sitio"`. | **P0-B** |
| **D3** | `ui/web/js/entity_manager.js:302` | `PUT /api/entidades/{slug}/personajes/{pid}` envía hardcoded `fuente_especial: "Cinzel"`, destruyendo fuentes especiales (`"JetBrains Mono"`) de personajes de sistema/emisión al guardar desde la UI. | **P0-B** |
| **D4** | `ui/schemas/entidades_schema.py:13,30` vs `core/migraciones.py:34,107` | Los schemas UI y `entity_manager.js:215` admiten género `"N"`, pero `migrar_db_personajes` solo reconoce `("M", "F", "O")` y sobrescribe `"N"` en cada arranque de `StudioEngine`. | **P1-B** |
| **D5** | `core/generador_estilos_css.py:38` vs `ui/web/js/editor.js:818-824` | El tema oscuro del backend emite `#070a12`/`#e2e8f0` y el override en vivo de `editor.js` aplica `#0a090d`/`#f3f4f6`, causando divergencia visual entre preview live y PDF/WEBP. | **P2-B** |
| **D6** | `ui/api/novelas.py:256` | `shutil.rmtree(novel_dir, onerror=_on_rm_error)` utiliza el parámetro deprecado `onerror` (Python 3.12+ favorece `onexc=`) además de carecer de `os`, `stat` y `time`. | **P0-B** |

---

## 2. Sprint P0 — Blindaje de Seguridad, Crashes Garantizados, Empaquetado y Suite Hermética

**Objetivo:** Cerrar todas las vulnerabilidades críticas de exposición de credenciales (incluyendo `.gitignore` inmediato), traversal de archivos, XSS/CSP, SSRF y DoS; reparar los 14 crashes garantizados en tiempo de ejecución; sincronizar dependencias; y transformar la suite de `25` archivos de test en 100% hermética y verde sin mutar el workspace real.

> **Disciplina Anti-God-Object en P0:** Ninguna tarea de `P0` puede incrementar un archivo legado `> 350 LOC` ni empujar módulos de `330–350 LOC` por encima del límite. Toda lógica nueva de seguridad/redacción/sanitización reside en helpers dedicados `<= 140 LOC`.

### Sub-bloque P0-A: Secretos, `.gitignore`, Seguridad de Rutas/CORS/SSRF y Sanitización XSS/CSP (`P0.1–P0.3`)

#### P0.1 Higiene de Secretos, `.gitignore` Temprano, Cabeceras Gemini y Redacción de Logs
1. **Eliminación de clave en texto plano (`config.json:15`) y aislamiento en `.secrets.local.json`:**
   - Remover el valor literal de `ia.gemini.api_key` en `config.json` dejando `""` (requiere **rotación externa obligatoria** de la clave comprometida en Google AI Studio por parte del usuario antes de `P3.3`).
   - En `ui/api/configuracion.py:164-176`: dejar de persistir `api_key` en texto plano dentro de `config.json`. Almacenar credenciales locales únicamente en variable de entorno del proceso y en archivo local aislado `.secrets.local.json` (con carga segura en `core/ia_cliente_gemini.py:57-78`), permitiendo también borrado explícito cuando se envíe `clear_api_key: bool = False`. Unificar lectura de `api_key_env` entre `L82` y `L167,191`.
   - Validar `datos.model` en `PUT /api/config/ia` contra la lista permitida de modelos Gemini válidos antes de escribir o interpolar en URL.
2. **Creación inmediata de `[NEW] .gitignore` (`<= 45 LOC`):**
   - Crear `.gitignore` en la raíz del proyecto **dentro de `P0.1`** (eliminando cualquier ventana de exposición accidental de `.secrets.local.json` entre `P0` y `P3`).
   - Excluir desde el primer instante: `.env`, `.secrets.local.json`, `logs/`, `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `*.pyc`, `*.lock`, `*.tmp`, `*.bak`, `biblioteca_novelas/*/.cache_traduccion/`, `biblioteca_novelas/*/capitulos_html/`, `biblioteca_novelas/*/portada.*`, `scratch/`, `tests_webp_out/`, `.venv/`, `venv/`.
3. **Autenticación por cabecera HTTP en Gemini (`core/ia_cliente_gemini.py:158,265`):**
   - Eliminar `?key={clave}` de las URLs en `async_consultar_gemini` (`L158`) y `async_traducir_lote_literario` (`L265`).
   - Enviar la credencial mediante cabecera HTTP `headers={"x-goog-api-key": clave}` en `session.post(url, headers=..., json=payload)`.
   - Sanitizar todo mensaje en `ultimo_error` (`L298,303`) y logs (`L177`) antes de asignarlo a `CircuitBreaker.record_failure(...)` o exponerlo por `GET /api/config/ia` (`ui/api/configuracion.py:88,107`).
4. **Filtro centralizado de redacción en logs (`[NEW] core/log_redaction.py <= 90 LOC` + `core/logger_config.py`):**
   - Crear `SensitiveDataFilter(logging.Filter)` en `core/log_redaction.py` con función `redactar_secretos(texto: str) -> str` cubriendo patrones `AIza[0-9A-Za-z_-]{20,}`, `AQ\.Ab8[0-9A-Za-z_-]+`, `([?&]key=)[^&\s"']+`, `(x-goog-api-key['":\s=]+)[^\s,"']+` y `(Bearer\s+)[A-Za-z0-9._-]+`.
   - En `core/logger_config.py`: proteger `_LOGGING_INITIALIZED` con `threading.Lock()`, fijar `parent_logger.propagate = False`, adjuntar `SensitiveDataFilter` al logger raíz `NovelaViva` y a sus handlers, y eliminar el import no usado `os` (`L10`).

#### P0.2 Validación Centralizada de Rutas, CORS, SSRF y Límites de Recursos
1. **Módulo único de seguridad de rutas (`[NEW] core/seguridad_rutas.py <= 140 LOC`):**
   - Definir `RutaInseguraError(ValueError)` y helpers puros:
     - `sanitizar_slug(slug: str) -> str` (valida `^[a-zA-Z0-9][a-zA-Z0-9_-]{0,80}$`, rechaza `.` / `..` / separadores / caracteres de control).
     - `sanitizar_nombre_capitulo(nombre: str) -> str` (valida identificador seguro sin `/` ni `\`, ni segmentos `.` o `..`).
     - `sanitizar_nombre_archivo(nombre: str, extensiones_permitidas: FrozenSet[str]) -> str` (solo basename limpio con extensión validada).
     - `validar_hash_hex(hash_key: str) -> str` (valida `^[a-fA-F0-9]{16,64}$`).
     - `resolver_ruta_segura(base_dir: Path, *partes: str) -> Path` (resuelve canónicamente con `.resolve()` y exige `objetivo.is_relative_to(base_res)` y `objetivo != base_res`).
2. **Cableado en todos los puntos de entrada de disco (Cierre total de Path Traversal):**
   - `ui/api/capitulos.py`: aplicar `resolver_ruta_segura` y `sanitizar_*` en `L30,37,47,53,91,107,124,141,172,220,267,282-284`. En `GET /{slug}/imagenes/{nombre}/{archivo_img}` (`L267`), restringir `extensiones_permitidas={".webp", ".png", ".jpg", ".jpeg"}` (eliminando la lectura arbitraria de `config.json`) y corregir `media_type` en `L271` por diccionario de extensiones `.lower()` (`.webp`, `.png`, `.jpg`/`.jpeg`). En `L282-284` reemplazar `os.path.basename()` (que deja pasar `".."`) por `sanitizar_slug` + `sanitizar_nombre_capitulo`.
   - `ui/api/novelas.py`: validar `slug` en `L270,301,331,389,401`.
   - `ui/api/entidades.py` (`L41,60,95,137,161,193,217,247,273`) y `ui/api/entidades_propuestas.py` (`L65,84,148,169`): validar `novela_slug` y `entity_id`, y exigir que el directorio de novela exista antes de leer/escribir/purgar.
   - `ui/api/compilacion.py` (`L28,42`): validar `novela_slug` y `nombre_capitulo` antes de lanzar compilación.
   - `main.py` (`L195,296,605,685,767`): usar `resolver_ruta_segura` y separar verificación de existencia de creación de directorios.
   - `core/repositorio_novela.py` (`L58-61`): separar `_get_novel_dir(slug, crear: bool = False)` para impedir creación arbitraria de carpetas en lecturas, validando siempre con `resolver_ruta_segura`.
   - `core/repositorio_cache_traduccion.py` (`L52-59,181,281`): validar `slug` y `hash_key` con `validar_hash_hex`.
   - `ui/api/scraper_api.py:50`: inyectar `engine.biblioteca_path` en `NovelScraper(..., biblioteca_dir=engine.biblioteca_path)` en lugar de usar la ruta relativa al CWD `"biblioteca_novelas"`.
3. **Bloqueo CORS (`ui/server.py:44-50`):**
   - Sustituir `allow_origins=["*"]` + `allow_credentials=True` por lista explícita local `["http://127.0.0.1:8000", "http://localhost:8000"]` configurable mediante variable de entorno `NOVELAVIVA_CORS_ORIGINS`, manteniendo `allow_credentials=False`.
4. **Protección SSRF y Format-String DoS en Scraper (`[NEW] scripts/scraping/url_guard.py <= 120 LOC`):**
   - Implementar `validar_url_externa(url: str) -> str` exigiendo esquema `http`/`https`, puerto estándar permitido, resolución DNS previa y rechazo estricto vía `ipaddress` de rangos `is_private`, `is_loopback`, `is_link_local`, `is_multicast`, `is_reserved` o `is_unspecified` (`127.0.0.0/8`, `169.254.169.254`, `10.0.0.0/8`, `::1`, etc.).
   - En `scripts/scraping/client.py:49-81`: desactivar `follow_redirects=True` e implementar bucle manual de hasta 5 redirecciones validando cada `Location` con `validar_url_externa`, además de streaming con tope estricto de `10 MB` por respuesta HTML.
   - En `ui/api/scraper_api.py:90` y `scripts/scraper.py:88`: eliminar `req.url.format(n)` (vector OOM / format injection) reemplazándolo por `req.url.replace("{}", str(n), 1)` tras validar URL base.
   - En `scripts/scraping/strategies.py:48-56`: verificar dominio/esquema en `_find_link` antes de seguir `next_url` hacia otro origen.
5. **Límites de Carga y Exportación (Anti-DoS / OOM):**
   - `ui/api/scraper_api.py:33-36`: acotar `chapter_number >= 1`, `start_chapter` (`1..50000`), `end_chapter` (`1..50000`, con `end - start <= 200`), `max_chapters` (`1..200`), `delay` (`0.2..10.0`).
   - `ui/schemas/compilacion_schema.py:16-21`: acotar `dpi` (`ge=72, le=300`), `escala` (`ge=1.0, le=4.0`), `calidad` (`ge=10, le=100`), `formato` por literal/pattern `^(WEBP|PNG|JPG|JPEG)$`.
   - `ui/api/novelas.py:295-320`: leer portada por chunks con tope máximo `10 MB`, fijar `Image.MAX_IMAGE_PIXELS = 25_000_000`, validar con `img.verify()`, normalizar a RGB y redimensionar máximo `1600x2400` antes de guardar WEBP.
   - `ui/api/capitulos.py:296`: reemplazar `io.BytesIO()` por `tempfile.SpooledTemporaryFile(max_size=8*1024*1024)` en streaming al generar ZIP de páginas.

#### P0.3 Eliminación Integral de XSS Almacenado, Inyección CSS/SVG y Política CSP Verificada
1. **Sanitizador Backend HTML/CSS (`[NEW] core/sanitizador_html_css.py <= 130 LOC`):**
   - `escapar_html(texto: Optional[str]) -> str` (`html.escape(..., quote=True)`).
   - `validar_color_css(valor: str, defecto: str) -> str` (solo `#RGB`, `#RRGGBB`, `#RRGGBBAA`, `rgb(...)`, `rgba(...)`, `hsl(...)`, `hsla(...)` estrictamente numéricos).
   - `validar_fuente_css(valor: str, defecto: str) -> str` (solo `[a-zA-Z0-9\s_-]{1,40}`, rechaza `;`, `{`, `}`, `<`, `>`).
   - `validar_identificador_css(valor: str, defecto: str) -> str` (solo `^[a-zA-Z][a-zA-Z0-9_-]{0,50}$`).
   - `validar_tamano_fuente_css(valor: Any, min_pt: int = 10, max_pt: int = 36) -> str`.
2. **Cableado Backend (Cero interpolación cruda):**
   - `ui/api/novelas.py:22-57` (`_generar_portada_svg_default`): aplicar `escapar_html` a `titulo`, `genero`, `autor` (paridad con `L355-358`).
   - `core/generador_estilos_css.py:20-160`: validar `font_size`, `font_family`, `theme`, `color_*`, `fuente`, `pid`, `short_id` con `sanitizador_html_css.py`; escapar `titulo_novela`, `cap_actual`, `cap_anterior`, `cap_siguiente` en `generar_barra_navegacion`.
   - `core/generador_html.py:155`: escapar `titulo_capitulo` y `titulo_novela` en `<title>`.
   - `core/parser_entidades_badges.py:69,80`, `core/ia_atribucion_huerfanos.py:117`, `core/validador_auditorias_dom.py:111,158,175,233`, `core/ia_circuit_breaker.py:160-163`, `core/motor_vinetas_onomatopeyas.py:42-46,247`, `core/nlp_pensamientos_y_cajas.py:192-264`, `core/parser_bloques_estructurales.py`, `core/parser_formato_epico.py`, `core/parser_texto.py:191`: escapar texto visible y validar identificadores/estilos CSS antes de emitir HTML.
   - `ui/schemas/entidades_schema.py` y `ui/api/efectos.py`: validar formatos de colores, `css_alias`, `fuente_especial`, `clase_css`, `id_efecto` y cada item de `clases_aplicar` (`^[a-zA-Z0-9_-]+$`) mediante Pydantic `@field_validator`.
   - `ui/api/novelas.py:382-394`: validar `tema` contra catálogo permitido (`grimdark_sangriento`, `victoriano_arcano`, `celestial_arcano`, `holografico_oscuro`, `victoriano_oscuro`).
3. **Utilidades Seguras Frontend con Ciclo Clásico -> ES Module (`[NEW] ui/web/js/dom_utils.js <= 120 LOC`):**
   - **Ciclo de vida sin carreras de carga (`P0.3` clásico -> `P2-B` ES Module):** En `P0.3`, los 10 scripts existentes en `ui/web/index.html:702-711` son `<script>` clásicos síncronos. Para evitar `SyntaxError: Unexpected token 'export'` o condiciones de carrera por ejecución diferida (`defer`) al mezclar `<script type="module">` con scripts clásicos, `ui/web/js/dom_utils.js` se introduce en `P0.3` como **script clásico limpio** cargado en primer lugar (`<script src="/js/dom_utils.js"></script>` antes de `telemetry.js`), exponiendo `escapeHtml`, `sanitizeCssColor`, `sanitizeCssClass`, `encodePathSegment`, `parseJsonErrorSeguro` y `ejecutarAccionBoton`. En `Sub-bloque P2-B`, `dom_utils.js` se migra atómicamente junto con toda la capa JS a **ES Modules nativos (`export` / `import`)**.
   - Eliminar las **5 funciones de escape duplicadas** (`app.js:350`, `dashboard.js:392`, `entity_modal.js:289`, `entity_proposals.js:215`, `fx_catalog_view.js:149`) y las **10 invocaciones inline `onclick`/`onerror`** (`dashboard.js:154`, `editor.js:499,733,747`, `entity_proposals.js:97,145,148`, `fx_studio.js:182,185,224`), reemplazándolas por delegación de eventos `addEventListener` con `data-*` y `encodeURIComponent`.
   - Escapar el **100%** de interpolaciones en `entity_manager.js` (`L171-567`, actualmente 0% escapado), `fx_studio.js`, `entity_proposals.js`, `editor.js`, `dashboard.js`, `entity_modal.js`, `fx_catalog_view.js` y `app.js`.
   - En `ui/web/index.html:152,155` añadir `rel="noopener noreferrer"` a `#btn-abrir-html` y `#btn-descargar-pdf`, y `autocomplete="off"` en `#input-gemini-api-key` (`L353`). Al abrir imágenes en `editor.js:733,747` usar `window.open(url, "_blank", "noopener,noreferrer")`.
4. **Cabecera CSP en HTML de Capítulos y Compatibilidad Verificada con Live Reader & Playwright (`ui/api/capitulos.py:114-118`):**
   - Servir `GET /api/capitulos/{slug}/html/{nombre}` con la cabecera:
     `Content-Security-Policy: default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; frame-ancestors 'self'; form-action 'none'; base-uri 'none';`
   - **Garantía de compatibilidad verificada contra el código fuente:**
     - **Live Reader (`<iframe id="live-reader" sandbox="allow-same-origin">` en `ui/web/index.html:180` y `ui/web/js/editor.js`):** `frame-ancestors 'self'` autoriza el encuadre same-origin; `script-src` cae en `'none'` bloqueando cualquier `<script>` o handler inline inyectado en el capítulo; la barra `<nav class="nav-capitulo-bar">` (`core/generador_estilos_css.py:140-160`) utiliza enlaces `<a href="{cap}.html" data-nav-capitulo="{cap}">` puros sin JS inline; y el documento padre (`editor.js`) opera desde el contexto CSP del padre sobre `iframe.contentDocument` para delegar clics en `[data-nav-capitulo]` e inyectar `<style id="live-reader-theme-override">` (permitido por `style-src 'self' 'unsafe-inline'`). Al abrirse en pestaña nueva (`#btn-abrir-html`), los enlaces `<a href>` navegan nativamente entre capítulos.
     - **Playwright Headless (`core/exportador_multimedia.py:73,146,217` y `core/generador_estilos_css.py:227,233,237`):** `exportar_a_pdf`, `capturar_frames_animados_live` y `exportar_paginas_a_imagenes` cargan `ruta_html.resolve().as_uri()` (`file://`), inyectan CSS con `page.add_style_tag(content=...)` (`preparar_dom_exportacion` e `inyectar_paginacion_a4_screen`) y congelan animaciones vía evaluación CDP `page.evaluate(...)` (`document.getAnimations({ subtree: true })` y `a.currentTime`). Tanto por `file://` como si se invoca contra `GET /api/capitulos/{slug}/html/{nombre}` con CSP activa, `style-src 'self' 'unsafe-inline'` y la evaluación CDP de Playwright funcionan sin bloqueo.

> **Mini-Compuerta Sub-bloque P0-A:** `.gitignore` activo en raíz; `0` ocurrencias de `?key=` en `core/`; `0` claves literales en `config.json`; `core/seguridad_rutas.py`, `core/log_redaction.py`, `core/sanitizador_html_css.py`, `scripts/scraping/url_guard.py` y `ui/web/js/dom_utils.js` (clásico) operativos y verificados por sintaxis AST / `node --check`.

---

### Sub-bloque P0-B: Reparación de los 14 Crashes Garantizados, Empaquetado y Suite Hermética (`P0.4–P0.6`)

#### P0.4 Reparación de los 14 Crashes Garantizados y Contratos Rotos

| # | Archivo y Línea(s) | Defecto Verificado | Corrección Exacta en P0-B |
|---|---|---|---|
| **C1** | `main.py:464-487` | `permitir_fallback` solo se asigna dentro del `else:` (`L470`); cuando `tiene_vinetas_estructuradas` es `True`, `L484` lanza `UnboundLocalError`. | Inicializar `cfg_comp`, `cfg_ia` y `permitir_fallback` *antes* del `if tiene_vinetas_estructuradas:`. |
| **C2** | `main.py:708-712` | En CLI interactivo el bucle itera con variable `n`, pero `L712` pasa `nueva` (no definida -> `NameError`). | Reemplazar `nueva` por `n` en `L712` y despachar por `n.tipo == "sitio"` vs `"personaje"`. |
| **C3** | `main.py:574-575` | Diagnóstico X-Ray lee claves inexistentes `icono_emoji` y `color_hex` en vez de `emoji` y `color_texto`. | Cambiar a `pdata.get("emoji", "👤")` y `pdata.get("color_texto", "#c4b5fd")`. |
| **C4** | `ui/api/novelas.py:248-260` | `_on_rm_error` usa `os`, `stat` y `shutil.rmtree(..., onerror=...)` (D6) y el reintento usa `time.sleep` sin importar `os`, `stat`, `time` (`NameError`). | Importar `os`, `stat`, `time` a nivel de módulo y usar callback compatible `onexc` (con fallback Python `<3.12`) registrando fallos reales en logger. |
| **C5** | `core/repositorio_cache_traduccion.py:28-30,116-117` | `PATRON_SPANGLISH_INSTITUCION_INVERTIDA` tiene 0 grupos de captura (`(?:...)`), pero `L117` invoca `m.group(2)` y `m.group(1)` -> `IndexError`. | Añadir grupos de captura nombrados/posicionales `(mod1) (tipo) de (mod2)` o delegar directo a `PATRON_SPANGLISH_INSTITUCION_REP` de `traduccion_composicional.py`. |
| **C6** | `core/sanitizador_segmentacion.py:110-121` | `(?P<hid>[^⟧]+)` desplaza los grupos posicionales: sin marcador `group(1)` es `None` (`AttributeError: 'NoneType' object has no attribute 'strip'`), y con marcador borra el grupo 3. | Nombrar todos los grupos (`?P<hid>`, `?P<habla>`, `?P<accion>`) y verificar `patron_verbo_habla` sobre `accion`, emitiendo ambos párrafos intactos. |
| **C7** | `core/gestor_ia.py:64-65` | Lee `ia_config.get("model")` en vez de `ia_config.get("gemini", {}).get("model")` y `fallback_offline` en vez de `fallback_to_offline` (D1). | Resolver ambos desde su ruta canónica en `config.json` con fallback seguro. |
| **C8** | `ui/api/entidades.py:78` | `persistir_nueva_entidad()` guarda sitios como personajes vía `persistir_personaje` (D2). | Enrutar `if datos.tipo == "sitio": engine.gestor_ia.persistir_sitio(...)` y `else: persistir_personaje(...)`. |
| **C9** | `ui/api/entidades_propuestas.py:100-108` | Aprobar propuesta `sitio` guarda `{nombre, descripcion, emoji, color_*}` incompatibles con `db_sitios_y_sistemas.json` y `entity_manager.js`. | Persistir esquema canónico de sitio: `nombres_clave`, `subtitulo_escena`, `titulo_ornamental`, `cita_impacto`, `svg_predeterminado`, `color_atmosfera`, `clase_extra`. |
| **C10** | `ui/web/js/entity_manager.js:196-281,302` | Los 3 pickers tienen `field-color-txt` -> `null.value` `TypeError` al guardar; `<input type="color">` corrompe `rgba(...)`; `e.target` falla en hijos; `L302` sobrescribe `fuente_especial` con `"Cinzel"` (D3). | Asignar clases `.field-color-txt`, `.field-color-bg`, `.field-color-borde`, usar inputs text/rgba + preview seguro para fondo/borde, usar `e.currentTarget`, y preservar `p.fuente_especial`. |
| **C11** | `ui/web/js/dashboard.js:120,240-262` & `ui/api/novelas.py:382-394` | `dashboard.js` lee `nov.estilo` en vez de `nov.estilo_visual`, envía `{ tema }` JSON cuando el backend espera query param `tema` (422 silencioso) y cicla 4 temas inexistentes. | Leer `nov.estilo_visual`, unificar catálogo de temas entre `index.html`, `novelas.py` y `dashboard.js`, y aceptar `TemaUpdateRequest` en body JSON en `POST /api/novelas/{slug}/tema` (con compatibilidad query opcional). |
| **C12** | `ui/web/js/entity_modal.js:267-268` | `cerrarVincularModal()` pone `this.cardElementParaVincular = null` antes de ejecutar `this.cardElementParaVincular?.remove()`. | Capturar `const card = this.cardElementParaVincular;` antes de cerrar el modal y ejecutar `card?.remove()`. |
| **C13** | `ui/web/js/scraper_ui.js:84,202,207,265-273` | Consulta `#select-novela` inexistente, `parseFloat(...) \|\| 1.0` impide `delay = 0`, llama a `window.cargarCapitulos()` inexistente y emite `scraper:completed` sin listeners. | Seleccionar `window.editorWorkbench?.novelaActual \|\| window.app?.novelaActual`, respetar `isNaN` en `delay`, y suscribir `editorWorkbench` al refresco tras scraping. |
| **C14** | `ui/web/index.html:410,418` & `ui/web/js/app.js:256,284` | `<input max="20">` excede límites Pydantic (`le=10` y `le=5`) -> HTTP 422; `app.js` renderiza arrays 422 como `[object Object]`. | Sincronizar `max="10"` (`#input-max-vinetas`) y `max="5"` (`#input-max-notas`), proteger `NaN`, y formatear errores Pydantic `Array.isArray(errData.detail)` en `dom_utils.js`. |

#### P0.5 Sincronización de Dependencias (`requirements.txt` y `requirements-dev.txt`)
- **`requirements.txt`:** Agregar las 4 dependencias de runtime actualmente importadas sin declarar (`Pillow>=11.0.0`, `beautifulsoup4>=4.12.0`, `PyMuPDF>=1.25.0`, `python-multipart>=0.0.20`); retirar `jinja2>=3.1.5` (0 usos en todo el código).
- **`[NEW] requirements-dev.txt`:** Declarar `pytest>=8.0.0`, `numpy>=2.0.0` para pruebas y validaciones.

#### P0.6 Suite de Tests Hermética, Eliminación de Test-Gaming y Verificación Integral CSP
1. **Arranque perezoso sin side effects (`ui/server.py:24-30,82`):**
   - Mover la instanciación de `StudioEngine()` y `setup_logging()` al `lifespan` de FastAPI o a `get_engine()` bajo `threading.Lock`, eliminando efectos colaterales al importar `ui.server` en tests (evitando migraciones y escrituras en `logs/` o `biblioteca_novelas/` real).
2. **Aislamiento hermético de fixtures (`[NEW] tests/conftest.py` y `[NEW] tests/fixtures_helper.py <= 180 LOC`):**
   - Redirigir `engine.biblioteca_path`, `config_path` y `logs/` hacia `TemporaryDirectory` / `tmp_path` en todos los tests, incluyendo `test_ui_api.py`, `test_logging_and_proposals.py`, `test_capitulos_reales_7_11_12_13.py` y `test_capitulos_reales_14_15_16.py` (estos últimos copiarán solo los `.txt` y `.cache_traduccion` de entrada en `tmp_path` como solo lectura sin escribir jamás sobre el workspace real).
   - Proveer constructores deterministas de novelas sintéticas temporales para reparar tanto los **18 fallos de `pytest`** (`11` en `tests/test_novela_viva.py` + `7` en `tests/test_ui_api.py`) como los **20 fallos de `unittest` directo** (`13` en `tests/test_novela_viva.py`, incluyendo el aislamiento del event loop y proveedor en `test_31_cache_hit_skips_network_scan`, + `7` en `tests/test_ui_api.py` causados por la ausencia de `sss_class_suicide_hunter` y `lord_of_the_mysteries`).
3. **Eliminación de Test-Gaming (`core/generador_html.py:35-38` vs `tests/test_ui_sync_and_webp_dimensions.py:450-453`):**
   - Borrar los 4 comentarios falsos de `core/generador_html.py:35-38` colocados únicamente para aprobar aserciones textuales.
   - Actualizar `test_12` en `tests/test_ui_sync_and_webp_dimensions.py:450-453` para validar la presencia real de `document.getAnimations({ subtree: true })` y `a.currentTime` en `core/exportador_multimedia.py` y `body > svg` en `core/generador_estilos_css.py`.
4. **Nuevas pruebas de regresión P0 (`[NEW] tests/test_security_and_p0_regressions.py`):**
   - Pruebas automatizadas para: path traversal en `capitulos.py`/`novelas.py`/`entidades*.py`, redacción de API key en `logs` y cabeceras `x-goog-api-key`, CORS restringido, SSRF (IP privadas/loopback/redirecciones/`{}` OOM), XSS en SVG/HTML/CSS/DOM, y cada uno de los 14 crashes C1–C14.
   - **Test de Integración Obligatorio CSP + Live Reader + Playwright:** Verificar con la cabecera `Content-Security-Policy` activa en `GET /api/capitulos/{slug}/html/{nombre}` que:
     1. Cualquier `<script>` o atributo `onclick`/`onerror` dentro del HTML del capítulo queda bloqueado.
     2. Dentro de `<iframe id="live-reader" sandbox="allow-same-origin">`, la inyección dinámica de `<style id="live-reader-theme-override">` desde el padre y la navegación entre capítulos mediante enlaces `<a href="{cap}.html" data-nav-capitulo="{cap}">` funcionan sin violaciones CSP.
     3. El renderizado headless Playwright (`file://` y HTTP) ejecuta `preparar_dom_exportacion` (`page.add_style_tag`), `inyectar_paginacion_a4_screen` y congelación de animaciones `page.evaluate` (`document.getAnimations({ subtree: true })` / `a.currentTime`) generando PDF y WEBP válidos.

### Compuerta de Salida Sprint P0
- `pytest -q` (suite completa `26` archivos de test, `>= 295` tests) **100% PASS, 0 fallos, 0 skips injustificados** (y `python -m unittest` sobre `test_novela_viva.py` y `test_ui_api.py` igualmente **100% PASS**).
- `python -B` check de estado limpio: **0 archivos modificados** en `biblioteca_novelas/`, `logs/` o `config.json` por la ejecución de tests.
- `.gitignore` presente en raíz cubriendo `.secrets.local.json`; búsqueda negativa garantizada: `0` ocurrencias de `?key=` en `core/` y `0` literales `api_key` reales en `config.json` o `logs/`.

---

## 3. Sprint P1 — Concurrencia, Recursos, Correcciones de Motor y Mandato Autónomo Absoluto

**Objetivo:** Garantizar seguridad thread/process-safe con aislamiento total de procesadores por compilación y sin fugas de descriptores; eliminar los `40+` bloques `except`/`catch` silenciosos; corregir los bugs de lógica NLP/traducción/scraper y los 5 riesgos ReDoS; y restaurar al 100% el Mandato Autónomo Absoluto en `core/` y `global_db/`.

> **Regla Anti-God-Object y Extracción Temprana Autorizada en Sprint P1 (`<= 350 LOC`):**
> Varios módulos que reciben `FileLock`, auto-curación atómica y logging estructurado en `P1` se encuentran actualmente en presión de techo (`330–350 LOC`), especialmente `core/repositorio_cache_traduccion.py` (`349 LOC`), `core/ia_cliente_gemini.py` (`346 LOC`), `ui/web/js/fx_studio.js` (`342 LOC`), `core/repositorio_novela.py` (`339 LOC`) y `core/gestor_ia.py` (`336 LOC`).
> **Queda expresamente prohibido superar `350 LOC` durante `P1`:** antes o durante la instrumentación de locks y logging en cualquiera de estos archivos, se adelantará la extracción de su submódulo enfocado previsto en `P2.2` (p. ej. `core/repositorio_cache_curacion.py`, `core/ia_gemini_prompts.py`, `core/repositorio_sitios_cajas.py`, `core/gestor_ia_orquestador.py`) de modo que tanto el módulo origen como el helper extraído permanezcan estrictamente `<= 350 LOC` al cierre de `P1-A` y `P1-B`.

### Sub-bloque P1-A: Aislamiento por Compilación, Locking Atómico y Ciclo de Vida de Recursos / WebSocket (`P1.1–P1.2`)

#### P1.1 Concurrencia, Aislamiento de Procesadores por Compilación y Persistencia Atómica
1. **Aislamiento total de estado y procesadores por compilación (`main.py:398-590`, `core/parser_texto.py`, `ui/orchestrator.py:95-110`):**
   - Crear dataclass inmutable `ResultadoCompilacion(ruta_html, ruta_pdf, markdown_block, reporte_traduccion, parrafos_curados_memoria, diagnostico_motor)` devuelta por cada ejecución de `compilar_capitulo`, eliminando por completo las lecturas/escrituras sobre atributos mutables compartidos de singletons (`self.ultimo_diagnostico_motor` en `main.py:581`, `self.gestor_ia.ultimo_reporte_traduccion` en `main.py:553` y `self.repositorio.ultimos_parrafos_curados_memoria` en `main.py:579`).
   - **Instanciación fresca por pasada de compilación (`ParserTexto`, `GestorDialogoNLP`, `GestorPensamientosYCajasNLP`, `MotorEfectos`):**
     - Garantizar que cada llamada a `compilar_capitulo` —**incluida la segunda pasada de re-parseo en español cuando se descubren entidades nuevas (`main.py:421-426`)**— instancie un `ParserTexto` nuevo (con su propio `GestorDialogoNLP` limpio: `interlocutores_activos`, `cola_ping_pong`, `ultimo_texto_hablado`; su propio `GestorPensamientosYCajasNLP`; y sus 15 atributos de escena/POV inicializados desde cero) y un `MotorEfectos` nuevo, prohibiendo reutilizar una instancia `parser` ya mutada por la primera pasada.
     - Pasar a `ParserTexto` y `MotorEfectos` snapshots desacoplados (`copy.deepcopy` o vistas inmutables por compilación) de `db_personajes`, `db_sitios_y_sistemas` y de los léxicos de `RepositorioGlobal` (`verbos_dialogo`, `lexico_efectos`, `banco_vinetas`), impidiendo que dos compilaciones concurrentes o una edición CRUD simultánea corrompan diccionarios en mitad del parseo.
   - Proteger `StudioEngine.recargar_configuracion()` con `threading.RLock()`, propagando cambios a `self.generador_html.config` y recargando `repositorio_global.inicializar(self.global_db_path, force_reload=True)`.
2. **Actualizaciones Read-Modify-Write atómicas (`core/repositorio_io.py` + consumidores):**
   - En `core/repositorio_io.py`: usar temporales únicos `{name}.{pid}.{tid}.{uuid4().hex[:8]}.tmp`, invocar `f.flush(); os.fsync(f.fileno())` antes de `os.replace`, comprobar `exists()` *dentro* del `FileLock`, lanzar `RepositorioError` ante JSON corrupto o error de lectura (prohibido devolver `{}` silenciosamente y arriesgar pérdida total de DB), y añadir `leer_y_actualizar_json_atomico(json_path, lock_path, mutador_fn)` que mantenga un único `FileLock` durante todo el ciclo lectura-mutación-escritura.
   - Migrar a `leer_y_actualizar_json_atomico` todas las mutaciones con carrera TOCTOU o sin lock: `core/repositorio_novela.py:76-87,160-208` (extrayendo `core/repositorio_sitios_cajas.py` si el conteo se acerca a `350 LOC`), `ui/api/entidades.py:281-294`, `ui/api/entidades_propuestas.py:84-158`, `ui/api/configuracion.py:141-176,296-311`, `ui/api/efectos.py:104-232` (además derivar `global_db` desde `engine.global_db_path` en lugar de `biblioteca_path.parent`, y llamar `repositorio_global.inicializar(..., force_reload=True)` tras guardar), `core/parser_entidades_badges.py:98-157`, `core/migraciones.py:93`, `ui/api/capitulos.py:38-39`, `ui/api/novelas.py:312,392-393`, `main.py:524-540` (actualización recíproca de navegación con lock por capítulo), y `scripts/scraping/writer.py:85` (añadir `threading.get_ident()` + `uuid` al `.tmp`).
   - En `core/repositorio_cache_traduccion.py:57-295` (`349 LOC`): extraer `core/repositorio_cache_curacion.py` (`<= 180 LOC`) para alojar la auto-curación determinista en memoria y proteger lecturas, curación, borrados y `guardar_traduccion_cache` con `FileLock` por slot/hash vía `repositorio_io`; desacoplar el monkey-patch circular `self._cache_gestor._traducir_parrafo_ingles = lambda ...` (`core/repositorio_novela.py:47-48`) mediante inyección explícita de callable sin ciclo de referencias, y devolver `(texto_curado, parrafos_curados)` por valor en vez de mutar `self.ultimos_parrafos_curados_memoria`.
3. **Seguridad Thread-Safe en Singletons y Event Loop:**
   - `core/repositorio_global.py:36-103`: proteger los 4 getters (`get_*`) con `self._lock`, realizar recarga en variables locales antes de reemplazar el estado interno atómicamente, y detectar cambio de `global_db_path`.
   - `core/ia_purga_entidades.py:81-116`: eliminar el caché global sin lock `_falsos_amigos_cache` y consultar siempre `repositorio_global.get_falsos_amigos_lexicos()` (con fallback seguro solo si no inicializado).
   - `core/ia_circuit_breaker.py:47-113`: añadir `self._lock = threading.Lock()` cubriendo `can_execute`, `record_success`, `record_failure` y `reset`.
   - `core/gestor_ia.py:70-77,121-135,198-223` (`336 LOC`): añadir `threading.Lock` para `_cache_traduccion`, `_pacing_claves` e `_indice_clave_actual`; corregir `_ejecutar_corutina_sync` (`L211-223`) sacando `if err_box: raise err_box[0]` fuera del `try` que atrapa `RuntimeError` (evitando re-ejecutar corrutina ya consumida); y devolver el reporte de traducción por ejecución sin sobrescribir atributo global compartido (extrayendo `core/gestor_ia_orquestador.py` si supera `340 LOC`).
   - Offloading de I/O síncrono en `async def`: convertir a `def` o envolver en `asyncio.to_thread(...)` las rutas bloqueantes de `ui/api/novelas.py` (`L182,232,295,324,383`), `ui/api/configuracion.py` (`L72,117,132,254,286`) y `ui/api/efectos.py` (`L60,91,161,185,213`).
   - `ui/api/scraper_api.py:24,210`: almacenar `asyncio.Task` en conjunto fuerte con `add_done_callback` para evitar recolección prematura y aplicar límite LRU (`OrderedDict`, máx. 50 tareas) sobre `_TAREAS_SCRAPER`.
   - `ui/api/telemetry.py:20-99` y `ui/orchestrator.py:73-74`: proteger `active_connections` y `get_history` con `self._lock`; mantener mapa de suscripciones `Dict[WebSocket, Set[str]]` para enrutar eventos solo a suscriptores del `job_id` (y broadcast global únicamente para eventos de sistema); validar `isinstance(datos, dict)` antes de `datos.get("action")`; registrar errores y asegurar drenaje del `Future` de `run_coroutine_threadsafe` en `orchestrator.py`.

#### P1.2 Ciclo de Vida de Recursos y Bus Único de Telemetría Frontend
1. **Cierre garantizado en `core/exportador_multimedia.py:122-322`:**
   - Envolver `pymupdf.open(str(ruta_pdf))` en `with pymupdf.open(str(ruta_pdf)) as doc:` (eliminando fugas de FDs y bloqueo de PDF en Windows).
   - Envolver `browser.close()` en `try/finally` dentro de `capturar_frames_animados_live` (`L142-156`) y `exportar_paginas_a_imagenes` (`L213-290`).
   - Liberar frames `Image` por página en `pil_images` cuando se exportan imágenes individuales para contener el pico de RAM.
2. **Bus WebSocket único y limpieza de listeners en `ui/web/js/`:**
   - `ui/web/js/scraper_ui.js:101-121`: eliminar por completo `wsConnection` duplicado y suscribirse al singleton `window.telemetry.addListener(...)` filtrando estrictamente por `activeJobId` (y en `telemetry.js`, evitar que eventos `etapa === "SCRAPING"` sobrescriban la barra inferior de compilación de capítulos).
   - `ui/web/js/telemetry.js`: almacenar `reconnectTimer`, establecer tope máximo de reintentos con backoff y cerrar el socket limpiamente en `beforeunload`.
   - `ui/web/js/editor.js`: eliminar la doble descarga de imágenes borrando la renderización duplicada en `#visor-webp-galeria` (`L740-754`, permanentemente oculta), usar `loading="lazy"` en el feed continuo, reemplazar listener acumulativo de `hotReloadLector` (`L606-615`) por estado único de scroll pendiente en el listener `load` principal, aplicar debounce (150ms) en `actualizarEstadisticas()`, resetear estado (`capituloActual`, `liveReader.src`, `#xray-diagnostic-bar`, `qualityBadge`) al cambiar de novela (`L143`), limpiar `rawTextarea` en 404 de capítulo crudo (`L282`), corregir `minutos` (`palabras === 0 ? "0 min"`) y unificar `obtenerOpcionesUI()` fallback a `"14pt"`.
   - `ui/web/js/app.js` & `scraper_ui.js`: limitar DOM máximo a 5 toasts simultáneos con timers limpiables y máx. 200 líneas en `#scraper-log-list`; evitar conflictos mutuos entre `app.js:173-181` y `telemetry.js:99-110` sobre `#translation-indicator`.

> **Mini-Compuerta Sub-bloque P1-A:** Test de concurrencia multi-hilo (2 compilaciones paralelas + CRUD simultáneo de entidades) pasando al 100% sin contaminación de `interlocutores_activos`/`pov_actual_id`/`ResultadoCompilacion`, `0` descriptores PDF bloqueados y ningún archivo modificado en `P1-A` por encima de `350 LOC`.

---

### Sub-bloque P1-B: Erradicación de 40+ Catches Silenciosos, Bugs NLP/Motor/ReDoS y Mandato Autónomo (`P1.3–P1.4`)

#### P1.3 Eliminación de los 40+ Bloques `except`/`catch` Silenciosos y Bugs de Motor/NLP/Scraper
1. **Erradicación sistemática de `except`/`catch` silenciosos (con extracción preventiva si `LOC > 350`):**
   Instrumentar logging estructurado (`logger.warning`/`error`) o propagación explícita en los **40+ puntos auditados**: `core/repositorio_cache_traduccion.py` (14 sitios: `L64,80,134,205,220,230,244,252,293,316,318,330,336,345` — tras extraer `core/repositorio_cache_curacion.py`), `ui/api/novelas.py` (5 sitios: `L118,209,250,283,332`), `ui/web/js/*` (4 `catch (_) {}` vacíos en `dashboard.js:373`, `editor.js:546,557`, `entity_manager.js:40` + 6 promesas silenciadas), `core/ia_traductor_gratuito.py` (3 sitios: `L92,118,130`), `core/parser_texto.py` (2 sitios: `L87,187`), `core/ia_purga_entidades.py` (2 sitios: `L98,112`), `core/traduccion_composicional.py` (2 sitios: `L74,113`), `core/exportador_multimedia.py` (2 sitios: `L42,191`), `core/migraciones.py` (2 sitios: `L135,228`), `core/repositorio_io.py` (2 sitios: `L59,68`), `core/motor_traduccion.py` (`L122`), `scripts/scraper.py` (`L35`) y `scripts/scraping/writer.py` (`L94`).
2. **Corrección de bugs de lógica en `core/` y `scripts/`:**
   - **NLP Diálogo y Ping-Pong (`core/nlp_dialogo.py`, `parser_dialogo_acotacion.py`, `parser_dialogo_linea.py`):**
     - `nlp_dialogo.py:113-121`: priorizar la ventana estricta de 2 hablantes `interlocutores_activos` sobre `cola_ping_pong`, excluir `__ROL_ANONIMO__` de la cola de alternancia y limpiar `ultimo_texto_hablado` en `reiniciar_cola_ping_pong`.
     - `nlp_dialogo.py:143-179`: precompilar `es_texto_acotacion` en `_compilar_reglas()` y eliminar raíces ambiguas (`le`, `ment` sin desinencia verbal) que capturaban `"le importa"`, `"su mente"`, `"mira esto"`.
     - `parser_dialogo_acotacion.py:121-127` & `core/parser_texto.py:141`: pasar `fin` a `es_objeto_preposicional(texto, ini, fin)` y nunca promover menciones `es_obj=True` a hablante; no mutar `ultimo_hablante_por_genero` durante lookahead en `procesar_coro_transeuntes` (`L297,309`).
     - `parser_dialogo_linea.py`: excluir líneas de diálogo en el lookahead (`L197`), comprobar `b_viejo != ""` y limpiar el hablante vetado de la cola en Veto Vocativo (`L315-324`), evaluar salida de escena solo fuera del habla (`L327-340`), corregir regex `[¿e]res` (`L289`) y guardas contra `nombre_mostrar == ""` (`L218`).
   - **Pensamientos, POV y Formato (`core/parser_narrativa_pensamientos.py`, `parser_sincronizador_pov.py`, `parser_bloques_estructurales.py`, `parser_texto.py`):**
     - `parser_narrativa_pensamientos.py:121-123`: leer `m_sal[0][3]` (`personaje_id`) en vez de `m_sal[0][2]` (`texto_coincidencia`) respetando `not es_o`; conservar tokens formateados de `procesar_linea_dialogo` en Vocal Rescue (`L157-159`); eliminar `re.sub(r'\by\s+se\s+sentía\b', 'y se sentó', ...)` (`L156`); añadir `re.IGNORECASE` en `patron_accion_tras` (`L301`).
     - `parser_sincronizador_pov.py`: corregir typo `abanz` (`L121`), acotar inhabilitación/salida a cláusula del sujeto agente (`L67-74,99-107`) y arreglar orden de `consecutivos_narracion` (`L134`).
     - `parser_bloques_estructurales.py:65-80`: contar profundidad de `<div>...</div>` en lugar de truncar en el primer cierre.
     - `parser_texto.py`: arreglar conjugación enclítica (`L70`: `dijome -> le dijo`, etc.), compatibilizar f-string de `L191` con Python `<= 3.11`, resetear estado de instancia al inicio de `parsear_capitulo()` (`L206-210`), no eliminar silenciosamente reacciones mudas con espacios o acotaciones puras (`L302-309`), y eliminar el `</em>` suelto en `L196` + las ejecuciones redundantes (`2x`–`3x`) de sanitizadores en `_preprocesar_texto`.
   - **Sanitizadores (`core/sanitizador_ocr_scraper.py`, `sanitizador_comillas.py`, `sanitizador_titulos_incisos.py`, `parser_pre_sanitizador.py`):**
     - `sanitizador_ocr_scraper.py`: eliminar fusiones falsas (`was able -> wasable`, `Rank S -> RankS`, `Siglo X -> SigloX`) exigiendo señal clara de fractura intra-palabra, y eliminar `If you find any errors[\s\S]*$` sin ancla de pie de capítulo.
     - `sanitizador_comillas.py`: corregir detección de apertura multipárrafo en `L167` (contar comillas en el párrafo en lugar de `[“"][^”"\n]*$`), proteger atributos HTML `<...>` antes de `L148` y conservar `(` en `L141-145`.
     - `parser_pre_sanitizador.py` & `sanitizador_titulos_incisos.py`: quitar `re.IGNORECASE` en grupos `[A-ZÁÉÍÓÚ]`, preservar `?`/`!` en acotación post-diálogo (`L21-26`), impedir fusión de párrafos separados por línea en blanco (`L63-65`), eliminar reescritura corrupta `</em> text <em> -> «text»` (`L287`) y el reemplazo `estaba -> estás` (`sanitizador_titulos_incisos.py:134-147`).
   - **IA, Caché, Efectos y Scraper (`gestor_ia.py`, `ia_cliente_gemini.py`, `ia_arquetipos_paleta.py`, `motor_efectos.py`, `validador_doble_check.py`, `traduccion_composicional.py`, `scripts/scraper*`):**
     - `gestor_ia.py:122,130,260,295`: incluir `tier` en `lru_k`, pasar `nombre_capitulo` al guardar en LRU, unificar `"free_httpx"` vs `"fallback"`, formatear `glosario` como texto estructurado en vez de `repr(dict)` (`L269`).
     - `ia_cliente_gemini.py:24-31,299-301` (`346 LOC`, extrayendo `core/ia_gemini_prompts.py` si supera `345 LOC`): rotar claves en HTTP `429` (no hacer `break` prematuro al primer `429`), depurar lista de modelos Gemini inexistentes (`3.5`, `3.6`), añadir paths Linux/macOS en fallback headless de `exportador_multimedia.py:99`.
     - `ia_arquetipos_paleta.py:176-182`: romper bucle infinito si `len(colores_usados) >= 360` variando luminosidad/saturación o índice acotado, y normalizar colores a minúsculas en comparaciones.
     - `ia_terminos_y_cache.py:155-157`: usar igualdad exacta `re.fullmatch` o `k == f"⟦ENT_{num}⟧"` en lugar de `f"_{num}" in k` (colisión `ENT_1` vs `ENT_10`).
     - `motor_efectos.py:266,291-327`: activar `sumar_grito_si_exclamacion` solo cuando la regla correspondiente hizo match (`_evaluar_capa_c`), evaluar todos los tokens `HABLA` y preservar badges ya adjuntos al reconstruir HTML.
     - `traduccion_composicional.py:70-114`: cachear vista de lectura sin invocar `copy.deepcopy()` por cada coincidencia regex, y eliminar `re.IGNORECASE` sobre `[A-Z]` en `PATRON_INSTITUCION_OF` (`L55-58`).
     - `validador_doble_check.py`: corregir `NotaEditor.texto` (`L328`), quitar filtro muerto `es_fallback_generico` (`L331`), quitar `re.IGNORECASE` en `L95,99`, preservar `⟦H:...⟧` en `L218-229`.
     - `migraciones.py:34,107`: conservar `"N"` como género válido junto a `("M", "F", "O")` (D4).
     - `scripts/scraper.py:82,106` & `scripts/scraping/strategies.py:102-103,187-192`: reenviar `delay` en `scrape_range`/`scrape_crawl`, extraer `next_url`/`prev_url` *antes* de `ContentCleaner.clean_element(container)`, cambiar `:contains(...)` por `:-soup-contains(...)`, e insertar estrategias `priority=False` *antes* de `GenericStrategy`.
   - **Cierre de 5 riesgos ReDoS:** Refactorizar sin backtracking exponencial `core/nlp_pensamientos_indirectos.py:113`, `core/parser_modelos.py:62,82,93,108` y `core/parser_pre_sanitizador.py:345`.

#### P1.4 Restauración Integral del Mandato Autónomo Absoluto (Reglas #1 y #2)
Eliminar por completo el hardcoding específico de novelas (*I'm Really Not the Demon God's Lackey*, *Lord of the Mysteries*, *SSS-Class Revival Hunter*, *Legendary Moonlight Sculptor*) reemplazándolo por heurísticas lingüísticas universales y configuración declarativa en `global_db/`:

| Archivo(s) Afectado(s) | Violación Actual (Líneas) | Remediación Universal Zero-State (`{}`) |
|---|---|---|
| `core/repositorio_novela.py` | `L170-179` auto-siembra `"Diario de Roselle"` en `leer_sitios_y_sistemas` si `estilo_visual == "victoriano_oscuro"`. | **Eliminar auto-seeding en lectura.** Toda caja especial debe descubrirse desde el texto o configurarse por el usuario. |
| `config.json` & `core/ia_cliente_gemini.py` | `config.json:31` hardcodea `Lin Jie = Masculino, Ji Zhixiu = Femenino`; `ia_cliente_gemini.py:241` hardcodea `⟦H:lin_jie⟧` / `Lin Jie`. | Reemplazar por instrucciones agnósticas basadas en `{glosario}` y marcadores genéricos (`⟦H:personaje_id⟧` / `Personaje`). |
| `core/validador_auditorias_dom.py` | `L67,108,173,208,229` hardcodean alias `"lin"`/`"ji"`; `L198-214` invierte hardcoded `lin_jie <-> ji_zhixiu`. | Usar resolución dinámica contra `db_personajes` e interlocutores activos en escena (si no hay candidato inequívoco en `db`, no inventar alias ni invertir a un ID fijo). |
| `core/parser_formato_epico.py` | `L220-242` resetea POV y cae en fallback hardcoded `or "lin_jie"` / `"lin"`. | Eliminar `"lin_jie"`/`"lin"`; si no hay hablante resuelto, emitir diálogo huérfano (`personaje_id=None`, clase base `.dialogo-habla`). |
| `core/validador_doble_check.py` | `L45-47` (`transmigrator lin jie`, 7 títulos exactos), `L192-193` (`ji_zhixiu`, emojis librero), `L205` (regex Ruen), `L248` (frases cap.). | Eliminar diccionarios y exclusiones por novela; traducir títulos en inglés usando `MotorTraduccionLiteraria` / `SanitizadorLiterario` genérico y detectar interlocutores exclusivamente desde metadatos lingüísticos/blueprint. |
| `core/migraciones.py` | `L47-58` hardcodea `audrey`, `ester`, `preta`, `gongja`, `klein`, `alger`, `moriarty`, `sparrow`, `dantes`, `wilson`; `L194-199` fuerza emoji `🐀`. | Deducir género únicamente por títulos/roles léxicos universales (`reina`, `lady`, `rey`, `lord`, etc.) y eliminar regla ad-hoc de rata. |
| `core/ia_purga_entidades.py` | `L37-45,223,291` hardcodea `sky_wolf`, `sirius`, `norzin`, `azir`, `walpurgis`, `tienda_vecina`, `china`, `earth`, `blood_and_beast`, `principito`. | Mover categorías genéricas (sustantivos comunes de criaturas/artefactos/títulos de obra) a tablas taxonómicas universales en `global_db/falsos_amigos_lexicos.json` y evaluar topónimos por contexto sintáctico universal (`PATRON_CONTEXTO_LOCATIVO_UNIVERSAL` sin `IGNORECASE` roto). |
| `core/ia_extractor_sitios_notas.py` | `L50-95` hardcodea escenas Ch.1 (`callejon_ensangrentado`, `refugio_tormenta`, `torre_del_rito_secreto`); `L188-191` hardcodea `centro_meteorologico`. | Reemplazar por extractor universal de sintagmas locativos + contexto atmosférico sin IDs prefabricados ni citas estáticas de una novela. |
| `core/ia_arquetipos_paleta.py` & `core/ia_descubrimiento_offline.py` | `ia_arquetipos_paleta.py:57,144-145` (`emperador_espada`, `wilde`, `escamas negras`); `ia_descubrimiento_offline.py:273,283,295,298,310-322` (`am i the most useless`, `Old {ap[:3]}`, `Mago Negro`, `tv`). | Usar reglas morfológicas y arquetipos genéricos independientes de cualquier obra; derivar alias abreviados solo si coinciden en el texto completo sin truncado mágico `[:3]`. |
| `core/nlp_hablante_intro.py`, `nlp_lexico_dialogo.py`, `parser_dialogo_acotacion.py`, `parser_dialogo_linea.py`, `parser_sincronizador_pov.py`, `parser_bloques_estructurales.py`, `parser_modelos.py` | Heurísticas de `"dueño de la librería"`, `"mago negro"`, `"estafador"`, `"manchas de agua"`, `Old {ap[:3]}`, extractos literales de Rousseau (`parser_modelos.py:21`), `pandemonio\|destructivo` (`L56`), `pez gordo\|renovar la librería` (`parser_bloques_estructurales.py:151`). | Sustituir por detección universal basada en concordancia gramatical, verbos dicendi/cognitivos/perceptivos, y resolución genérica de descripciones de rol mediante `personalidad` / `alias` cargados dinámicamente desde `db_personajes`. |
| `core/parser_pre_sanitizador.py`, `sanitizador_segmentacion.py`, `sanitizador_comillas.py`, `sanitizador_ocr_scraper.py`, `parser_narrativa_pensamientos.py` | Parches numerados `(Capítulo 7/13/14)`, `Norzin City`, `White Wolves`, `Blood and Beast`, `Solo bondad / Only Good`, `manchas de agua`. | Eliminar todas las sustituciones específicas por novela y sustituir la detección de inscripciones efímeras por patrón sintáctico universal (`<superficie/elemento> + <verbo de formación/aparición> + <cita>`). |
| `core/motor_traduccion.py`, `traduccion_composicional.py`, `ia_terminos_y_cache.py`, `repositorio_cache_traduccion.py`, `motor_vinetas_onomatopeyas.py` | `Rites and Ceremonies`, `Corpse Devouring Sect`, `La sabiduría es el único refugio`, `de Earth`, `en China`, `torre del rito secreto`, `Un libro y una taza de té caliente`, bloqueo bilingüe inglés. | Dejar únicamente traducción composicional universal y eliminar el descarte de citas en inglés (`motor_vinetas_onomatopeyas.py:156`, `repositorio_novela.py:194`) para soportar novelas en inglés y español indistintamente. |
| `global_db/lexico_efectos.json`, `falsos_amigos_lexicos.json`, `banco_vinetas_svg.json`, `estilos_base.css` | Reglas literales Ch.1–Ch.7 (`inscripcion_liquida`, `delirio_protagonista`, `sello_contrato`, `impacto_metalico`, `gárgola`, `Bosque Oscuro de Acacias`, comentario `Lord of the Mysteries`). | Generalizar triggers y nombres de catálogo a arquetipos de fantasía/acción/misterio reutilizables en cualquier obra; limpiar comentarios y ejemplos literarios en `ui/api/configuracion.py:229`, `ui/api/scraper_api.py:29`, `ui/schemas/configuracion_schema.py:12` y `scripts/scraper.py:151`. |

### Compuerta de Salida Sprint P1
- Test de compilación desde **estado cero (`{}`)** para dos novelas sintéticas inéditas (1 en español, 1 en inglés) ejecutando 2 compilaciones consecutivas idempotentes.
- Test de estrés concurrente (múltiples compilaciones + ediciones CRUD simultáneas) con `0` pérdidas de actualización, `0` contaminación entre instancias `ParserTexto`/`GestorDialogoNLP`/`MotorEfectos` y `0` `WinError 32` / FDs abiertos.
- Verificación LOC de Sprint P1: ningún módulo de `core/`, `ui/` o `scripts/` modificado en `P1` supera `350 LOC` (solo persisten los 9 God Objects legados pendientes de `P2.1`).
- Grep automatizado sobre `core/`, `global_db/`, `config.json`, `ui/` y `scripts/` devolviendo **0 coincidencias** de `lin_jie`, `ji_zhixiu`, `norzin`, `gongja`, `klein`, `audrey`, `wilde`, `roselle`, `walpurgis`, `sirius`, `mecanismo antirrobo`.

---

## 4. Sprint P2 — Descomposición de los 9 God Objects (`> 350 LOC`), Alivio Condicional de Módulos en Techo, Design Tokens CSS y Consolidación DRY/SSOT

**Objetivo:** Llevar al **100%** de los archivos fuente de aplicación estrictamente a **`<= 350 LOC`** (apuntando a `<= 280 LOC` en módulos críticos), migrar el frontend a **ES Modules nativos (`<script type="module">`)**, entregar el CSS del Studio mediante `<link rel="stylesheet">` paralelos sin cascada `@import` (eliminando los 2 monolitos CSS obsoletos), y consolidar duplicaciones DRY/SSOT.

### P2.1 Plan de Descomposición de los 9 God Objects (`> 350 LOC`)

#### Sub-bloque P2-A: Splits Backend y CSS de Lectura (`main.py`, `ui/api/novelas.py` y `global_db/estilos_base.css`)

##### 1. `main.py` (`794 LOC` -> 5 módulos, máximo `~240 LOC`)
| Archivo Destino | Estado | Responsabilidad Única (SRP) y Contenidos | Contrato / Exportación | LOC Est. |
|---|---|---|---|---:|
| `core/navegacion_capitulos.py` | `[NEW]` | Ordenamiento numérico natural, vecinos (`obtener_vecinos_capitulo`) y actualización recíproca atómica de barras `<nav>` HTML. | `obtener_vecinos_capitulo`, `actualizar_navegacion_vecinos` | ~120 |
| `core/compilador_capitulo.py` | `[NEW]` | Pipeline completo de 7 etapas (sanitización, traducción/caché, descubrimiento, `ValidadorDobleCheck`, instanciación fresca por pasada de `ParserTexto` y `MotorEfectos`, `GeneradorHTML`, exportación PDF/WEBP y construcción de `ResultadoCompilacion`). | `ejecutar_compilacion_capitulo(...) -> ResultadoCompilacion` | ~240 |
| `core/studio_engine.py` | `[NEW]` | Clase `StudioEngine` (`__init__`, `recargar_configuracion` con `RLock`, `crear_novela`, `cargar_datos_novela`, `escanear_capitulo`, `listar_novelas`, delegadores a `compilador_capitulo`). | `class StudioEngine` | ~220 |
| `core/cli_interactivo.py` | `[NEW]` | `Colores` ANSI y `ejecutar_cli_interactivo(studio)`. | `ejecutar_cli_interactivo` | ~130 |
| `main.py` | `[MODIFY]` | Entrypoint CLI `argparse` (conserva las 12 flags exactas `--list-novels`..`--port` y re-exporta `StudioEngine` para compatibilidad `from main import StudioEngine`). | `main()`, re-export `StudioEngine` | ~95 |

##### 2. `ui/api/novelas.py` (`415 LOC` -> 4 módulos, máximo `~180 LOC`)
| Archivo Destino | Estado | Responsabilidad Única (SRP) y Contenidos | Contrato / Exportación | LOC Est. |
|---|---|---|---|---:|
| `ui/api/dependencies.py` | `[NEW]` | SSOT compartido de inyección FastAPI (`get_engine`, `get_repositorio`, `validar_novela_o_404`) eliminando las **7 copias** de `get_engine()` y **2 copias** de `get_repositorio()` en `ui/api/*`. | `get_engine`, `get_repositorio` | ~45 |
| `ui/api/novelas_portadas.py` | `[NEW]` | Sub-router de portadas: generador SVG único parametrizado y escapado (unifica las 2 copias divergentes `_generar_portada_svg_default` y `obtener_portada_novela_svg`), `GET /{slug}/portada`, `POST /{slug}/portada` (chunked/PIL safe), `GET /{slug}/portada.svg`. | `router` incluido en `novelas` | ~150 |
| `ui/api/novelas_metricas.py` | `[NEW]` | Helper unificado de conteo de capítulos/caché (`_calcular_resumen_disco`), `_sugerir_siguiente_cap`, `GET /api/novelas/metricas`. | `router` + helper compartido | ~110 |
| `ui/api/novelas.py` | `[MODIFY]` | CRUD núcleo: `listar_novelas`, `crear_novela`, `eliminar_novela_endpoint`, `cambiar_tema_novela`, `obtener_detalle_novela`. | `router` (`/api/novelas`) | ~180 |

##### 9. `global_db/estilos_base.css` (`1,388 LOC` -> `[DELETE]` monolito + 6 parciales `global_db/css/*.css <= 280 LOC`)
- **Desacoplamiento Crítico del Shell vs. Lector Standalone:**
  1. Dividir `global_db/estilos_base.css` en `6` archivos dentro de `global_db/css/` y **eliminar (`[DELETE]`) el monolito obsoleto `global_db/estilos_base.css`** para impedir hojas de estilo sombra desincronizadas:
     - `global_db/css/01_tokens_base.css` (`~160 LOC`): tokens `:root` unificados (elimina alias redundantes `--bg-primary`/`--bg-deep`, define faltantes `--font-primary`/`--color-oro`, sin `@import url('https://fonts.googleapis.com/...')` para garantizar **HTML5 100% offline** con pila local elegante `Cinzel, Georgia, serif`), tipografía base y reset del lector.
     - `global_db/css/02_badges_escalas.css` (`~180 LOC`): `.c-tag`, `.acotacion`, `.thought-badge`, Capa A (`.escala-*`, sin `.fx-*` muertos).
     - `global_db/css/03_efectos_capas_bc.css` (`~270 LOC`): Capa B (`@keyframes` voz) y Capa C (`.fx-sangre`, `.fx-corte`, `.fx-fuego`, `.fx-hielo`, `.fx-veneno`, `.fx-luz`, `.fx-oscuridad` añadiendo `background-clip: text` estándar junto a `-webkit-background-clip`).
     - `global_db/css/04_efectos_dinamicos.css` (`~280 LOC`): estilos atómicos Zero-Reflow del catálogo FX sincronizados 1:1 con `efectos_catalogo_data.py`.
     - `global_db/css/05_contenedores_vinetas.css` (`~260 LOC`): `.special-box`, `.system-box`, `.editor-note`, `.fx-portada-libro`, `.fx-letania-dogma`, `.fx-escritura-efimera`, `figure.vineta-escena` y única `.separador-escena` (elimina duplicado `L151/983`).
     - `global_db/css/06_navegacion_print.css` (`~150 LOC`): `.nav-capitulo-bar`, único bloque `@page` y `@media print` consolidado (elimina duplicados `L33/1316` y `L1322/1384`).
  2. **Ensamblado exclusivo en `GeneradorHTML` para capítulos HTML5 offline (`core/generador_html.py`):** `GeneradorHTML` concatena y cachea por `max(st_mtime)` los 6 parciales de `global_db/css/` dentro del `<style>` embebido de cada capítulo compilado (soportando tanto un directorio `global_db/css/` como una ruta `.css` individual si un test unitario inyecta un archivo temporal).
  3. **Actualización de pruebas dependientes del monolito antiguo:** actualizar `tests/test_ui_sync_and_webp_dimensions.py:428-448` y cualquier fixture que lea `global_db/estilos_base.css` para inspeccionar `global_db/css/*.css` o la salida CSS ensamblada por `GeneradorHTML`.

> **Mini-Compuerta Sub-bloque P2-A:** `main.py`, `ui/api/novelas.py` y los 6 archivos de `global_db/css/` estrictamente `<= 280 LOC`; `global_db/estilos_base.css` eliminado; `pytest -q` 100% PASS.

---

#### Sub-bloque P2-B: Splits Frontend con ES Modules Nativos, Parciales HTML y CSS Paralelo (`editor.js`, `entity_manager.js`, `app.js`, `dashboard.js`, `index.html`, `studio_theme.css`)

> **Arquitectura Frontend ES Modules Nativos (`<script type="module">`, Cero Bundlers, Cero `window.NV*`):**
> En `Sub-bloque P2-B`, toda la capa JavaScript de `ui/web/js/` (incluyendo `dom_utils.js` creado como clásico en `P0.3` y los controladores existentes `telemetry.js`, `fx_catalog_view.js`, `fx_studio.js`, `entity_modal.js`, `entity_proposals.js` y `scraper_ui.js`) se migra atómicamente a **ES Modules nativos del navegador** con `export` / `import` explícitos y un único punto de entrada `<script type="module" src="/js/app.js"></script>` al final de `ui/web/index.html`. Esto elimina el ordenamiento manual frágil de etiquetas `<script>` y evita contaminar `window` con `~18` globales `window.NV*`.

##### 3. `ui/web/js/editor.js` (`829 LOC` -> 5 módulos ES6, máximo `~210 LOC`)
| Archivo Destino | Estado | Responsabilidad Única (SRP) y Contenidos | Contrato ES Module (`export`) | LOC Est. |
|---|---|---|---|---:|
| `ui/web/js/editor/chapter_editor.js` | `[NEW]` | Carga de novela, orden natural, `calcularSiguienteCapitulo`, `avanzarSiguienteCapitulo`, carga/guardado de `.txt`, estadísticas con debounce. | `export class ChapterEditor` | ~210 |
| `ui/web/js/editor/compiler_panel.js` | `[NEW]` | `compilar()`, badge de calidad IA, barra diagnóstica X-Ray con delegación de eventos (sin `onclick` inline). | `export class CompilerPanel` | ~190 |
| `ui/web/js/editor/live_reader.js` | `[NEW]` | `<iframe>` live, `localStorage` (`nv_reader_prefs`), controles de fuente/tema 60 FPS (paleta oscura `#070a12`/`#e2e8f0` alineada con `core/generador_estilos_css.py:38`, cerrando **D5**), navegación intra-iframe y `hotReloadLector()` sin stack de listeners. | `export class LiveReader` | ~200 |
| `ui/web/js/editor/webp_viewer_modal.js` | `[NEW]` | Exportación WEBP, modal visor continuo A4, descarga ZIP, sin galería oculta duplicada ni `window.open` inline. | `export class WebpViewerModal` | ~195 |
| `ui/web/js/editor.js` | `[MODIFY]` | Fachada `EditorWorkbenchController` que importa y coordina los 4 submódulos ES6. | `export class EditorWorkbenchController` | ~95 |

##### 4. `ui/web/js/entity_manager.js` (`641 LOC` -> 5 módulos ES6, máximo `~185 LOC`)
| Archivo Destino | Estado | Responsabilidad Única (SRP) y Contenidos | Contrato ES Module (`export`) | LOC Est. |
|---|---|---|---|---:|
| `ui/web/js/entities/entity_api.js` | `[NEW]` | Cliente HTTP único `/api/entidades/*` + helper compartido de tarjetas/formularios y delegación segura sin `prompt()`/`innerHTML` crudo. | `export class EntityApi` | ~110 |
| `ui/web/js/entities/personajes_tab.js` | `[NEW]` | Render escapado + CRUD de personajes (pickers `.field-color-*`, `rgba`, `fuente_especial`). | `export class PersonajesTab` | ~185 |
| `ui/web/js/entities/sitios_tab.js` | `[NEW]` | Render escapado + CRUD de sitios y escenarios. | `export class SitiosTab` | ~160 |
| `ui/web/js/entities/cajas_tab.js` | `[NEW]` | Render escapado + CRUD de cajas especiales. | `export class CajasTab` | ~145 |
| `ui/web/js/entity_manager.js` | `[MODIFY]` | Controlador del modal que importa las 3 pestañas + `EntityProposals` y gestiona hot-reload. | `export class EntityManagerController` | ~125 |

##### 5. `ui/web/js/app.js` (`433 LOC` -> 3 módulos ES6, máximo `~210 LOC`)
| Archivo Destino | Estado | Responsabilidad Única (SRP) y Contenidos | Contrato ES Module (`export`) | LOC Est. |
|---|---|---|---|---:|
| `ui/web/js/dom_utils.js` | `[MODIFY]` | Creado en `P0.3` como script clásico; en `P2-B` pasa a ES Module nativo exportando `escapeHtml`, `sanitizeCssColor`, `sanitizeCssClass`, `encodePathSegment`, `parseJsonErrorSeguro`, `mostrarToast` y `ejecutarAccionBoton` único (elimina duplicado `L361` vs `L398`). | `export { escapeHtml, sanitizeCssColor, sanitizeCssClass, encodePathSegment, parseJsonErrorSeguro, mostrarToast, ejecutarAccionBoton }` | ~120 |
| `ui/web/js/settings_modal.js` | `[NEW]` | Controlador modal IA + Compilador (`cargarEstadoIA`, `probarFallback`, `cargarConfigCompilador`, `guardarConfiguracionTotal`). | `export class SettingsModalController` | ~210 |
| `ui/web/js/app.js` | `[MODIFY]` | Entrypoint único `<script type="module" src="/js/app.js">`: importa e inicializa los controladores de vista y modales en `DOMContentLoaded`. | `export class AppRouter` | ~110 |

##### 6. `ui/web/js/dashboard.js` (`400 LOC` -> 4 módulos ES6, máximo `~160 LOC`)
| Archivo Destino | Estado | Responsabilidad Única (SRP) y Contenidos | Contrato ES Module (`export`) | LOC Est. |
|---|---|---|---|---:|
| `ui/web/js/dashboard/metrics_bar.js` | `[NEW]` | Renderizado del ribbon de métricas globales (`#dashboard-metrics-bar`). | `export class DashboardMetricsBar` | ~75 |
| `ui/web/js/dashboard/novel_card.js` | `[NEW]` | Construcción segura de tarjetas de novela, chips, portada fallback por listener `error` (sin `onerror` inline), menú de tema y acciones. | `export class NovelCardRenderer` | ~160 |
| `ui/web/js/dashboard/create_novel_modal.js` | `[NEW]` | Ciclo de vida, validación y envío del modal `#modal-nueva-novela`. | `export class CreateNovelModal` | ~115 |
| `ui/web/js/dashboard.js` | `[MODIFY]` | `DashboardController`: carga paralela, mutaciones (`subirPortada`, `ciclarTema`, `eliminarNovela`) y coordinación con `AppRouter`. | `export class DashboardController` | ~110 |

##### 7. `ui/web/index.html` (`713 LOC` -> Shell `~230 LOC` + 7 parciales de modal + compositor HTML puro)
Para mantener 0 bundlers externos y conservar el 100% de los IDs del DOM intactos en el HTML servido en `/`, `ui/web_composer.py` se dedica **exclusivamente** a ensamblar el shell HTML + los 7 parciales de modales (con caché por `st_mtime`), sin interceptar rutas CSS de `StaticFiles`:
| Archivo Destino | Estado | Responsabilidad Única (SRP) | LOC Est. |
|---|---|---|---|
| `ui/web_composer.py` | `[NEW]` | Ensambla `ui/web/index.html` sustituyendo marcadores `<!-- @include:modals/... -->` en memoria con caché `max(st_mtime)`, servido únicamente en `GET /` dentro de `ui/server.py` (cero colisiones con `StaticFiles`). | ~80 |
| `ui/web/index.html` | `[MODIFY]` | Shell principal: `<head>` con `<link rel="stylesheet">` paralelos hacia `/global_db/css/02..04` y `/css/parts/01..07`, navbar, `#view-dashboard`, `#view-workbench`, HUD inferior, toast container y `<script type="module" src="/js/app.js"></script>`. Elimina los 166 atributos `style=` inline. | ~230 |
| `ui/web/templates/modals/modal_nueva_novela.html` | `[NEW]` | Modal Crear Nuevo Universo (`role="dialog"`, `aria-modal="true"`). | ~45 |
| `ui/web/templates/modals/modal_scan_entidades.html` | `[NEW]` | Modales Fast Scan (`#modal-scan-entidades`) y Vincular Alias (`#modal-vincular-alias`). | ~55 |
| `ui/web/templates/modals/modal_config_sistema.html` | `[NEW]` | Modal Configuración IA + Compilador (`autocomplete="off"`, `max="10"`/`max="5"`). | ~125 |
| `ui/web/templates/modals/modal_gestor_entidades.html` | `[NEW]` | Modal Gestor Universal de Entidades + Propuestas (`role="tablist"`). | ~45 |
| `ui/web/templates/modals/modal_visor_webp.html` | `[NEW]` | Modal Visor Continuo WEBP (sin `#visor-webp-galeria` muerto). | ~45 |
| `ui/web/templates/modals/modal_estudio_fx.html` | `[NEW]` | Modal Estudio FX y formulario de reglas manuales. | ~90 |
| `ui/web/templates/modals/modal_scraper.html` | `[NEW]` | Modal Scraper Web Autónomo (con clases form consistentes). | ~115 |

##### 8. `ui/web/css/studio_theme.css` (`1,596 LOC` -> `[DELETE]` monolito + 7 módulos CSS `<= 270 LOC` cargados en paralelo por `<link>`)
- **Entrega CSS Paralela sin Cascada `@import` y sin Rutas Extra en Servidor:**
  - En lugar de encadenar 7 reglas `@import` secuenciales o añadir ensamblado CSS en `ui/web_composer.py`, `ui/web/index.html` declara en `<head>` etiquetas `<link rel="stylesheet">` paralelas para los 3 parciales de previsualización FX (`/global_db/css/02_badges_escalas.css`, `/global_db/css/03_efectos_capas_bc.css`, `/global_db/css/04_efectos_dinamicos.css`, excluyendo `01_tokens_base.css` para no contaminar `body`/`h1`/`p` del Studio) seguidas de los 7 módulos de `ui/web/css/parts/01_tokens.css`..`07_fx_webp.css`. El navegador descarga todas las hojas en paralelo en una sola ronda HTTP local, y el monolito antiguo `ui/web/css/studio_theme.css` se **elimina (`[DELETE]`)** tras actualizar `tests/test_ui_sync_and_webp_dimensions.py`.

| Archivo Destino | Estado | Contenido y Correcciones de Design Tokens | LOC Est. |
|---|---|---|---|
| `ui/web/css/studio_theme.css` | `[DELETE]` | Monolito de `1,596 LOC` eliminado una vez extraídos los 7 módulos en `ui/web/css/parts/` y enlazados en paralelo desde `ui/web/index.html`. | 0 |
| `ui/web/css/parts/01_tokens.css` | `[NEW]` | `:root` completo: añade tokens de espaciado (`--space-*`), tipografía (`--text-*`), radios (`--radius-*`), z-index (`--z-*`), transiciones, y define las **6 variables rotas** (`--bg-hover`, `--font-sans`, `--accent-light`, `--accent`, `--accent-gradient`, `--accent-amber`). | ~110 |
| `ui/web/css/parts/02_base_layout.css` | `[NEW]` | Reset limpio (eliminando los `11 !important` de `body` al desacoplar `01_tokens_base.css`), `.studio-nav`, `.view-container` (con `padding-bottom` para que `.telemetry-hud` no tape el pie), y `@media` responsivos. | ~170 |
| `ui/web/css/parts/03_components.css` | `[NEW]` | Botones (incluyendo `.btn-sm`, `.btn-danger`, `.btn-close`), inputs/selects (añadiendo `input[type="url"]` y `.form-control`), badges, toasts, tarjetas fallback, `.hidden`. | ~260 |
| `ui/web/css/parts/04_dashboard.css` | `[NEW]` | Metrics ribbon (`.metric-icon`, `.metric-info`), `.novelas-grid`, tarjetas de creación (`.create-card-*` reemplazando muertos `.novela-create-inner`/`.create-icon`), portada y acciones. | ~260 |
| `ui/web/css/parts/05_workbench.css` | `[NEW]` | `.workbench-container` responsivo (`@media`), editor controls, única regla `.reader-controls-bar` y `.reader-prefs-group` (elimina duplicados `L720/1152`), `.xray-diagnostic-bar`, `.telemetry-hud` (`.hud-percent`). | ~270 |
| `ui/web/css/parts/06_modals_entities.css` | `[NEW]` | `.modal-overlay`, `.modal-box`, única definición `.entity-card` (elimina duplicado `L869/1067`), tabs (`.config-nav-tabs`, `.gestor-nav-tabs`), eliminando clases inline repetidas y reglas muertas (`.pill-standby`). | ~250 |
| `ui/web/css/parts/07_fx_webp.css` | `[NEW]` | Visor WEBP continuo (elimina tarjetas muertas de galería oculta), Estudio FX cards, eliminando todos los hex/rgba literales fuera de `01_tokens.css`. | ~240 |

> **Mini-Compuerta Sub-bloque P2-B:** 100% de archivos en `ui/web/js/`, `ui/web/templates/modals/` y `ui/web/css/parts/` `<= 270 LOC`; `ui/web/css/studio_theme.css` eliminado; `<script type="module" src="/js/app.js">` operativo sin errores de consola; `0` estilos `style=` estáticos en `index.html`/modales.

---

#### Sub-bloque P2-C: Compuerta de Medición LOC Post-`P1.4` (`P2.2`) y Consolidación DRY/SSOT, Schemas y Tipado (`P2.3`)

### P2.2 Plan Condicional de Alivio para los 13 Módulos en Presión de Techo (`330–350 LOC`)
> **Compuerta Obligatoria de Medición LOC Post-`P1.4` (Prevención de Sobre-Fragmentación):**
> Al eliminar en `P1.4` los diccionarios, regexes y parches hardcoded por novela específica (y tras haber extraído en `P1` los helpers requeridos por `FileLock`/logging), varios de los 13 módulos que hoy miden `330–350 LOC` reducirán su tamaño de forma natural.
> **Regla de Ejecución en `P2.2`:** Antes de dividir cualquiera de los 13 módulos listados abajo (salvo aquellos ya extraídos en `P1`), ejecutar el script de medición LOC post-`P1.4`:
> - Si el módulo ya mide **`<= 310 LOC`** y cumple **SRP** con una única responsabilidad cohesiva, **NO se divide** (evitando fragmentación artificial).
> - Si el módulo permanece **`> 310 LOC`** (o fue requerido en `P1` para no cruzar `350 LOC`, o retiene responsabilidades SRP mixtas), se ejecuta la extracción especificada en la tabla siguiente para dejar todos los módulos resultantes en **`<= 220 LOC`**:

| # | Archivo Actual (LOC Baseline) | Condición / Momento de Extracción | Submódulo(s) Extraído(s) (`[NEW]` Condicional) | LOC Proyectados (Origen / Nuevo[s]) |
|---|---|---|---|---|
| 1 | `core/parser_pre_sanitizador.py` (`350`) | Post-`P1.4` si `> 310 LOC` | `core/parser_pre_sanitizador_reglas.py` (patrones compilados y reglas universales de limpieza) | `~210` / `~170` |
| 2 | `core/repositorio_cache_traduccion.py` (`349`) | Adelantado en `P1-A` (requerido por `FileLock` + 14 `except`) | `core/repositorio_cache_curacion.py` (curación determinista en memoria y consolidación de slots) | `~200` / `~175` |
| 3 | `core/parser_texto.py` (`347`) | Post-`P1.4` si `> 310 LOC` o SRP mixto | `core/parser_preprocesador.py` (pipeline `_preprocesar_texto` + extracción de propuestas) y limpieza de delegadores redundantes | `~220` / `~150` |
| 4 | `core/ia_cliente_gemini.py` (`346`) | Adelantado en `P1-B` o en `P2-C` si `> 310 LOC` | `core/ia_gemini_prompts.py` (payloads, modelos válidos, schemas JSON y parsing de respuestas) | `~220` / `~150` |
| 5 | `core/motor_efectos.py` (`345`) | Post-`P1.4` si `> 310 LOC` | `core/motor_efectos_capas.py` (evaluación pura de Capas A/B/C y envoltura de spans) | `~205` / `~165` |
| 6 | `core/parser_narrativa_pensamientos.py` (`345`) | Post-`P1.4` si `> 310 LOC` | `core/parser_escritura_efimera.py` (detección/emisión de escritura efímera sobre superficies) y `core/parser_subordinadas.py` (análisis de cláusulas subordinadas y rescate vocal) | **`~165` (origen) / `~95` (`escritura_efimera`) / `~105` (`subordinadas`)** |
| 7 | `core/parser_dialogo_linea.py` (`343`) | Post-`P1.4` si `> 310 LOC` | `core/parser_dialogo_resolucion.py` (lookahead, sándwich, continuación y veto vocativo) | `~185` / `~180` |
| 8 | `core/validador_doble_check.py` (`342`) | Post-`P1.4` si `> 310 LOC` | `core/validador_blueprint.py` (`SegmentoOrigen` y `extraer_blueprint_origen`) | `~200` / `~155` |
| 9 | `ui/web/js/fx_studio.js` (`342`) | En `P2-B`/`P2-C` si `> 310 LOC` tras ES Module | `ui/web/js/fx_disparadores_view.js` (formulario manual, filtrado y lista de disparadores) | `~200` / `~160` |
| 10 | `core/repositorio_novela.py` (`339`) | Adelantado en `P1-A` o en `P2-C` si `> 310 LOC` | `core/repositorio_sitios_cajas.py` (operaciones CRUD atómicas sobre `db_sitios_y_sistemas.json`) | `~195` / `~165` |
| 11 | `core/gestor_ia.py` (`336`) | Adelantado en `P1-A` o en `P2-C` si `> 310 LOC` | `core/gestor_ia_orquestador.py` (rotación async, ejecución de lotes y reportes por ejecución) | `~200` / `~160` |
| 12 | `ui/api/configuracion.py` (`331`) | En `P2-C` si `> 310 LOC` tras mover schemas a `ui/schemas/` | `ui/api/configuracion_compilador.py` (endpoints `/api/config/compilador` e historial) | `~215` / `~125` |
| 13 | `core/ia_purga_entidades.py` (`330`) | Post-`P1.4` si `> 310 LOC` | `core/ia_purga_sitios.py` (`purgar_sitios_polucionados` y filtros geográficos/locativos) | `~195` / `~155` |

### P2.3 Consolidación DRY/SSOT, Tipado Estricto y Limpieza de Código Muerto
1. **SSOT de Schemas Pydantic (`ui/schemas/` — `2` nuevos archivos obligatorios `[NEW] ui/schemas/efectos_schema.py` y `[NEW] ui/schemas/scraper_schema.py`):**
   - Mover los **10 modelos inline** desde `ui/api/configuracion.py`, `efectos.py`, `entidades_propuestas.py` y `scraper_api.py` hacia `ui/schemas/` (`efectos_schema.py`, `scraper_schema.py`, y completar `configuracion_schema.py` y `entidades_schema.py`).
   - Eliminar el modelo muerto `PropuestaEntidadItem` (`entidades_propuestas.py:32-43`), reemplazar defaults mutables `=[]`/`={}` (`compilacion_schema.py:37`, `novelas_schema.py:73,75`, `efectos.py:29-30`) por `Field(default_factory=...)`, tipar retornos de todos los endpoints (`Dict[str, Any]` -> modelos Pydantic estrictos) y re-exportar la totalidad desde `ui/schemas/__init__.py`.
2. **SSOT de Léxicos y Catálogo FX (`global_db/`):**
   - `global_db/verbos_dialogo.json`: unificar `morfologia.espanol` y `morfologia` raíz en una sola fuente canónica (corregir typo `"repusé"` -> `"repuse"`, eliminar duplicados entre `mando`/`fuerte`/`normal`).
   - Eliminar las listas de verbos hardcoded duplicadas en **9 módulos `core/`** (`nlp_lexico_dialogo.py`, `nlp_dialogo.py`, `sanitizador_comillas.py`, `sanitizador_segmentacion.py`, `sanitizador_titulos_incisos.py`, `parser_pre_sanitizador.py`, `parser_texto.py`, `parser_bloques_estructurales.py`, `nlp_pensamientos_y_cajas.py`) leyendo siempre desde `RepositorioGlobal.get_verbos_dialogo()` y `get_lexico_efectos()` (eliminando también la lectura directa de disco en `parser_texto.py:75-87`).
   - Sincronizar `ui/api/efectos_catalogo_data.py:128` con `global_db/css/` (alinear `.escala-rugido`, `.escala-colosal`, `.escala-solemne` vs inexistente `.escala-ensordecedor`, y remover regla rota `.fx-vacio` / `vibracion_vacio` de `lexico_efectos.json:388`).
3. **Tipado Estricto (`[NEW] core/parser_protocols.py <= 90 LOC`) y Limpieza de Código Muerto:**
   - Definir `Protocol` y `TypedDict` (`ContextoParserProtocol`, `PersonajeData`, `SitioData`, `ElementoProtocol`) eliminando el abuso de `Any` en los 7 subprocesadores `parser_*`, `nlp_hablante_intro.py`, `exportador_multimedia.py`, `generador_estilos_css.py`, `gestor_ia.py`, `ia_cliente_gemini.py`, `validador_*.py`.
   - Eliminar todo símbolo muerto confirmado: `PATRON_INSCRIPCION_O_MENSAJE_MENTAL`, `PATRON_CONTEXTO_RECITACION_UNIVERSAL`, `TextParserError`, `MotorEfectosError`, `ResultadoEfecto`, `PersistenciaConcurrenteError`, `ModoValidacion`, `ParserTexto.ultimo_hablante_id` / `_extraer_hablante_introduccion_dos_puntos`, `capturar_frames_animados_live`, `import *` en `parser_texto.py:25`, re-export E402 en `parser_modelos.py:189`, los **12 loggers no usados**, y todos los imports sin uso en `core/` y `ui/api/`.
   - Evaluar consolidación de clientes HTTP (`httpx` async + sync) para retirar `aiohttp` si no quedan dependencias exclusivas.

### Compuerta de Salida Sprint P2
- Script de auditoría LOC: **`max(LOC)` sobre el 100% de los archivos fuente de aplicación (`core/`, `ui/`, `scripts/`, `main.py`, `global_db/css/`) `<= 350 LOC`** (`0` excepciones), y todos los módulos tocados por `P2.2` en `<= 310 LOC`.
- Auditor CSS y JS automatizado: `0` archivos `studio_theme.css` o `estilos_base.css` monolíticos residuales, `0` reglas `@import` en CSS, `0` variables `var(--*)` sin definir, `0` selectores duplicados conflictivos, `0` atributos `style=` estáticos en HTML/JS, `0` variables `window.NV*` acopladas entre módulos ES6, y comprobación de renderizado offline de capítulos HTML5 sin red en navegador headless Playwright.
- Suite completa `pytest -q` + Playwright E2E **100% PASS**.

---

## 5. Sprint P3 — Reescritura Final de `AI_CONTEXT.md`, Limpieza de Artefactos e Inicialización Segura de Git

**Objetivo:** Actualizar la documentación arquitectónica oficial exactamente al estado final consolidado tras `P2`; limpiar los residuos fuera de ámbito; validar/regenerar las novelas existentes exclusivamente de manera autónoma; e inicializar control de versiones Git seguro verificando el `.gitignore` creado en `P0.1`.

### P3.1 Especificación de la Reescritura Final de `AI_CONTEXT.md`
Reemplazar íntegramente `AI_CONTEXT.md` manteniendo su función como manual autoritativo en **5 secciones exactas**:
1. **Mandato Autónomo Absoluto y Seguridad:** Reglas invariantes #1–#3 + invariantes de seguridad (cero secretos en `config.json`/logs, `.secrets.local.json` protegido por `.gitignore` desde `P0.1`, validación de rutas `seguridad_rutas.py`, escape HTML/CSS obligatorio, cabecera CSP en capítulos HTML y SSRF guard).
2. **Mapa Arquitectónico Real (Post-P2):**
   - Diagrama Mermaid actualizado reflejando el flujo completo de 7 etapas (`Scraper -> Sanitizadores -> Descubrimiento/Traducción/Caché -> ValidadorDobleCheck -> ParserTexto + NLP [instanciación aislada por pasada] -> MotorEfectos + AuditoriasDOM -> GeneradorHTML/CSS/Multimedia -> ResultadoCompilacion`).
   - Inventario real de módulos `core/` agrupados por dominio (`Motor & CLI`, `Parser`, `Sanitizadores`, `NLP`, `IA & Traducción`, `Efectos & Viñetas`, `Generación & Exportación`, `Repositorios & Seguridad`, `Validadores & Migraciones`), incluyendo el **protocolo de etiquetas semánticas inline Gemini** (`⟦H:...⟧`, `⟦P:...⟧`, `⟦E:...⟧`, `⟦FX:...⟧`, `⟦PROPUESTA_FX:...⟧`, `⟦PROPUESTA_ENTIDAD:...⟧`) y las 12 flags CLI de `main.py`.
3. **Activos Globales (`global_db/`):** Documentación de los 5 JSON (`lexico_efectos.json`, `lexico_efectos_propuestas.json`, `verbos_dialogo.json`, `banco_vinetas_svg.json`, `falsos_amigos_lexicos.json`) y la arquitectura modular `global_db/css/01_tokens_base.css`..`06_navegacion_print.css` ensamblada con caché `max(st_mtime)` por `GeneradorHTML` para capítulos HTML5 offline (sin `global_db/estilos_base.css`).
4. **Arquitectura Web Studio & Scraper:** Inventario exacto de `ui/server.py`, `ui/orchestrator.py`, `ui/web_composer.py` (ensamblador exclusivo de parciales HTML de modales en `GET /`), `ui/schemas/*`, todos los routers en `ui/api/*` (incluyendo `dependencies.py`, `novelas_portadas.py`, `novelas_metricas.py`), el hub único `/ws/telemetry`, el subsistema `scripts/scraping/*` (con `url_guard.py`), la arquitectura de **ES Modules nativos (`<script type="module" src="/js/app.js">`)** en `ui/web/js/*`, los 7 parciales en `ui/web/templates/modals/*` y las 7 hojas `ui/web/css/parts/*` cargadas por `<link rel="stylesheet">` paralelos (eliminando toda referencia obsoleta a `studio.js`, `entities.js`, `studio_theme.css` o `estilos_base.css`).
5. **Estándares de Pruebas Herméticas y Techo 350 LOC:** Comando canónico único (`pytest -q`), regla hermética obligatoria (`tmp_path` / `TemporaryDirectory`, prohibido tocar `biblioteca_novelas/` o `logs/` reales), y comando de verificación de techo `<= 350 LOC`.

### P3.2 Checklist de Limpieza de Artefactos Huérfanos y Anomalías de `biblioteca_novelas/` (Requiere Confirmación del Usuario)
1. **Basura en raíz del proyecto:** Eliminar archivos huérfanos detectados en auditoría (`temp_1_100.txt`, `temp_base_pre.txt`, `scratch/test_regex.py`, `.pytest_cache/`).
2. **Directorios vacíos duplicados/erróneos:** Eliminar `no_soy_vasallo_del_dios_demonio/` (raíz), `biblioteca_novelas/biblioteca_novelas/` y `tests_webp_out/`.
3. **Saneamiento autónomo de `biblioteca_novelas/` (Sin edición manual de JSON/HTML):**
   - `hiding_tunnels_in_xianxia`: verificar `capitulo_2.txt` faltante y segmentación de `capitulo_9.txt` (1 línea, 20.5 KB); resetear `db_personajes.json` / `db_sitios_y_sistemas.json` a `{}` (bajo confirmación explícita del usuario) y recompilar autónomamente vía `StudioEngine.compilar_capitulo` para purgar falsos positivos (`edge_art`, `primordial`, `shovel_sword`, `pala`, `ley`, `el_cultivador`) y claves no-ASCII (`príncipe_heredero`), eliminando `.bak` obsoletos.
   - `no_soy_vasallo_del_dios_demonio`: recompilar autónomamente desde estado limpio para eliminar duplicado `kaiyi`/`black_rose`, placeholders (`anonimo`, `entidad_misteriosa`, `justicia`), referencia rota `caceria_sangre` -> `ecos_caceria`, y consolidar las 56 entradas en `.cache_traduccion/`.

### P3.3 Checklist de Inicialización Segura de Git y Verificación de `.gitignore`
1. **Pre-condición bloqueante (Hard Gate):** Verificar confirmación del usuario de haber **rotado la Gemini API Key** comprometida previamente en `config.json:15` y confirmar `config.json` libre de secretos.
2. **Auditar `.gitignore` (creado en `P0.1`):** Verificar que `.gitignore` cubra cualquier archivo temporal o ruta nueva introducida durante `P1`–`P2` (`.env`, `.secrets.local.json`, `logs/`, `__pycache__/`, `.pytest_cache/`, `*.pyc`, `*.lock`, `*.tmp`, `*.bak`, `biblioteca_novelas/*/.cache_traduccion/`, `biblioteca_novelas/*/capitulos_html/`, `biblioteca_novelas/*/portada.*`, `scratch/`, `tests_webp_out/`, `.venv/`, `venv/`).
3. **Crear `[NEW] config.example.json`:** Plantilla limpia de configuración sin credenciales.
4. **Inicializar repositorio:** `git init`, verificar `git status --short --untracked-files=all` y ejecutar escaneo anti-secretos antes del commit inicial.

### Compuerta de Salida Sprint P3
- Script automatizado de **cero deriva documental**: comprueba que cada ruta `.py`, `.js`, `.css`, `.html`, `.json`, ruta `/api/*` y comando citado en `AI_CONTEXT.md` existe literalmente en disco y responde/ejecuta.
- `pytest -q` **100% PASS** + Gate `LOC <= 350` **100% PASS** + `git status` limpio sin secretos ni artefactos temporales.

---

## 6. Matriz de Trazabilidad Completa, Conteo Reconciliado y Registro de Riesgos

### 6.1 Cobertura Integral de Hallazgos y Correcciones QA (0 Huérfanos)
| Categoría de Auditoría / Observación QA | Hallazgos Cubiertos | Sprint / Sub-Bloque | Subsección(es) |
|---|---|---|---|
| Secretos (`config.json`, `?key=`, logs sin redacción) y `.gitignore` temprano | 100% | **P0-A / P3** | P0.1, P3.3 |
| Path Traversal (`capitulos`, `novelas`, `entidades`, `core`, `main`) | 100% | **P0-A** | P0.2 |
| CORS `*`, SSRF, `{}` DoS, Upload/ZIP/DPI DoS | 100% | **P0-A** | P0.2 |
| XSS Almacenado, `dom_utils.js` (ciclo clásico -> ES Module) y CSP verificada (Live Reader + Playwright) | 100% | **P0-A / P0-B / P2-B** | P0.3, P0.6, P2.1 |
| 14 Crashes Garantizados y Contratos Rotos (incl. D1, D2, D3, D6) | 100% | **P0-B** | P0.4 |
| Dependencias faltantes/sobrantes en `requirements.txt` + `requirements-dev.txt` | 100% | **P0-B** | P0.5 |
| Suite hermética (`18` fallos `pytest` / `20` fallos `unittest`), side effects de `ui.server`, test-gaming | 100% | **P0-B** | P0.6 |
| Aislamiento por compilación (`ResultadoCompilacion` + `ParserTexto`/`GestorDialogoNLP`/`MotorEfectos` por pasada), TOCTOU, locks y extracción temprana `<= 350 LOC` | 100% | **P1-A** | P1.1 |
| Fugas `pymupdf`/Playwright, 2× WebSocket, doble fetch WEBP, timers/listeners | 100% | **P1-A** | P1.2 |
| 40+ bloques `except`/`catch` silenciosos + bugs NLP/traducción/scraper + 5 ReDoS + D4 | 100% | **P1-B** | P1.3 |
| Mandato Autónomo Absoluto (20+ archivos + `"Diario de Roselle"`) | 100% | **P1-B** | P1.4 |
| 9 God Objects (`> 350 LOC`), ES Modules nativos, CSS paralelo `<link>`, eliminación de 2 monolitos CSS y D5 | 100% | **P2-A / P2-B** | P2.1 |
| Compuerta de Medición LOC Post-`P1.4` (`> 310 LOC` / SRP) para los 13 módulos techo + presupuesto 3 archivos en `P2.2 #6` | 100% | **P1 / P2-C** | P2.2 |
| DRY/SSOT (7× `get_engine`, 9× verbos, 10× schemas inline, código muerto, `Protocol`) | 100% | **P2-A / P2-C** | P2.1, P2.3 |
| Reescritura `AI_CONTEXT.md`, basura raíz/anomalías `biblioteca_novelas`, verificación `.gitignore` + `git init` | 100% | **P3** | P3.1, P3.2, P3.3 |

### 6.2 Conteo Exacto y Reconciliado de Módulos Nuevos, Eliminados y Condicionales (Todos `<= 350 LOC`)
1. **Archivos Nuevos Obligatorios (`54` archivos nuevos en total):**
   - **Sprint P0 (`10` archivos nuevos obligatorios — `6` en `P0-A` + `4` en `P0-B`):**
     - `P0-A (6)`: `.gitignore`, `core/log_redaction.py`, `core/seguridad_rutas.py`, `scripts/scraping/url_guard.py`, `core/sanitizador_html_css.py`, `ui/web/js/dom_utils.js`.
     - `P0-B (4)`: `requirements-dev.txt`, `tests/conftest.py`, `tests/fixtures_helper.py`, `tests/test_security_and_p0_regressions.py`.
   - **Sprint P2 — Splits de los 9 God Objects en `P2.1` (`40` archivos nuevos obligatorios — `13` en `P2-A` + `27` en `P2-B`):**
     - `P2-A (13)`: `4` en `core/` (`navegacion_capitulos.py`, `compilador_capitulo.py`, `studio_engine.py`, `cli_interactivo.py`), `3` en `ui/api/` (`dependencies.py`, `novelas_portadas.py`, `novelas_metricas.py`) y `6` parciales CSS en `global_db/css/` (`01_tokens_base.css`..`06_navegacion_print.css`).
     - `P2-B (27)`: `12` nuevos submódulos ES6 en `ui/web/js/` (`editor/*` [4], `entities/*` [4], `settings_modal.js` [1], `dashboard/*` [3] — `dom_utils.js` ya contabilizado en `P0-A` y migrado en `P2-B`), `1` compositor HTML (`ui/web_composer.py`), `7` parciales HTML en `ui/web/templates/modals/` y `7` hojas CSS en `ui/web/css/parts/` (`01_tokens.css`..`07_fx_webp.css`).
   - **Sprint P2 — Tipado y Schemas SSOT en `P2.3` (`3` archivos nuevos obligatorios en `P2-C`):**
     - `core/parser_protocols.py`, `ui/schemas/efectos_schema.py`, `ui/schemas/scraper_schema.py`.
   - **Sprint P3 (`1` archivo nuevo obligatorio de gobernanza):**
     - `config.example.json` (`.gitignore` ya contabilizado en `P0-A`).
2. **Monolitos CSS Obsoletos Eliminados en `P2.1` (`2` archivos `[DELETE]`):**
   - `global_db/estilos_base.css` (en `P2-A`, reemplazado por `global_db/css/01..06.css`) y `ui/web/css/studio_theme.css` (en `P2-B`, reemplazado por `ui/web/css/parts/01..07.css`).
3. **Submódulos Condicionales de Alivio de Techo en `P1` / `P2.2` (`hasta 14` archivos nuevos `0..14`, gobernados por el techo `<= 350 LOC` en `P1` y la Compuerta de Medición LOC Post-`P1.4` `> 310 LOC` / SRP en `P2.2`):**
   - `core/parser_pre_sanitizador_reglas.py`, `core/repositorio_cache_curacion.py`, `core/parser_preprocesador.py`, `core/ia_gemini_prompts.py`, `core/motor_efectos_capas.py`, `core/parser_escritura_efimera.py`, `core/parser_subordinadas.py`, `core/parser_dialogo_resolucion.py`, `core/validador_blueprint.py`, `ui/web/js/fx_disparadores_view.js`, `core/repositorio_sitios_cajas.py`, `core/gestor_ia_orquestador.py`, `ui/api/configuracion_compilador.py`, `core/ia_purga_sitios.py`.
4. **Total General Reconciliado:** **`54` archivos nuevos obligatorios (`10 + 40 + 3 + 1`) + `0..14` submódulos condicionales de alivio de techo = `54..68` archivos nuevos** (y `2` monolitos CSS eliminados), con el **100%** de los archivos fuente de aplicación estrictamente **`<= 350 LOC`**.

### 6.3 Riesgos Principales y Mitigaciones
| Riesgo | Impacto | Mitigación Incorporada en el Plan |
|---|---|---|
| Mezcla transicional de `<script type="module">` (`defer`) con scripts clásicos en `P0`–`P1` | Alto | `ui/web/js/dom_utils.js` se despliega en `P0.3` como script clásico síncrono y se migra atómicamente a ES Module en `P2-B` junto con el resto del frontend (`<script type="module" src="/js/app.js">`). |
| Rotura de atributos/IDs DOM o cascada `@import` CSS al modularizar `index.html` y `studio_theme.css` | Alto | `ui/web_composer.py` ensambla únicamente los 7 modales HTML en `GET /` preservando el 100% de IDs sin colisionar con `StaticFiles`; las hojas de `ui/web/css/parts/` y `global_db/css/` se cargan por `<link rel="stylesheet">` paralelos sin `@import`. |
| Incompatibilidad entre la cabecera CSP de capítulos y Live Reader o Playwright PDF/WEBP | Alto | Política CSP diseñada sobre el flujo real (`style-src 'self' 'unsafe-inline'`, `frame-ancestors 'self'`) y validada por test de integración obligatorio en `P0.6` cubriendo `[data-nav-capitulo]`, `<style id="live-reader-theme-override">` y `page.add_style_tag` / `page.evaluate`. |
| Degradación de precisión en español/inglés al purgar parches hardcoded en `P1.4` | Alto | Cada patrón específico se sustituye por su equivalente estructural universal *y* se bloquea con pruebas de regresión sobre capítulos de control en `tmp_path` antes/después del cambio. |
| Exposición continuada de la API Key ya grabada en `config.json:15` | Crítico | Scrubbing inmediato + creación de `.gitignore` en `P0.1` + rotación externa obligatoria en Google AI Studio como puerta bloqueante antes de `git init` (`P3.3`). |
