# NovelaViva Studio

Motor Editorial Híbrido Autónomo en Python para ingesta, traducción literaria, atribución determinista de diálogos y pensamientos, estilizado dinámico en 3 capas Zero-Reflow y publicación en **HTML5**, **PDF A4** y **WEBP**.

## Arquitectura

- **Backend ASGI (`Python` + `FastAPI` + `Uvicorn`):** Orquestación en [core/studio_engine.py](core/studio_engine.py) y [ui/server.py](ui/server.py), con persistencia atómica protegida por `FileLock` y separación estricta `<= 350 LOC` por archivo fuente de aplicación.
- **Frontend 100% Offline (`ui/web/`):** Vanilla HTML/CSS modular y ES Modules nativos sin bundlers, sin Node en runtime y sin CDNs externos.
- **Audit Trace Pipeline (`Q1`–`Q3`, Prompt Schema `v2.3`):** Trazabilidad inmutable de 7 etapas (`.json` + `.md`) con redacción recursiva de credenciales, detección de caché legada (`cache_schema_stale`) y visor offline interactivo integrado en el Taller Editorial.
- **Invariante Zero Manual Seeding:** Descubrimiento, atribución y estilizado universales en español e inglés desde estado `{}` sin reglas acopladas a obras concretas.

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

Consulta las **12 opciones de línea de comandos** (`--ui`, `--host`, `--port`, `--novel`, `--chapter`, `--compile`, `--pdf`, `--no-pdf`, `--list-novels`, `--create-novel`, `--genre`, `--auto-confirm`):

```bash
python main.py --help
```

### Visor de Auditoría (Audit Trace Viewer)

Tras compilar o seleccionar cualquier capítulo en el Taller Editorial, el botón **🔬 Auditoría** consulta en modo de solo lectura `GET /api/auditoria/{slug}/{capitulo}` y abre el modal offline con 5 pestañas (`Resumen`, `Etapas e IA`, `Validador y DOM`, `Traza Narrativa`, `Markdown / JSON`).

## Pruebas Herméticas

Ejecuta la suite completa en directorios temporales aislados (sin mutar `biblioteca_novelas/`, `config.json`, `logs/` ni `global_db/`):

```bash
python -m pytest -q
```

Los tests de integración histórica sobre capítulos locales no rastreados usan guardas `pytest.mark.skipif` para garantizar portabilidad limpia tras clonar el repositorio.
