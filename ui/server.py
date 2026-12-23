"""
FastAPI Server Factory & ASGI Application for NovelaViva Studio UI.
Mounts modular API routers, WebSocket hub, and embedded modern web assets.
Lazy initialization prevents import-time side effects in tests and CLI scripts.
"""

from contextlib import asynccontextmanager
import mimetypes
import os
from pathlib import Path
import threading
from typing import AsyncIterator, Optional
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from main import StudioEngine
from ui.api.novelas import router as novelas_router
from ui.api.ilustraciones import router as ilustraciones_router
from ui.api.capitulos_paginacion import router as capitulos_paginacion_router
from ui.api.capitulos import router as capitulos_router
from ui.api.entidades import router as entidades_router
from ui.api.entidades_sistemas import router as entidades_sistemas_router
from ui.api.compilacion import router as compilacion_router
from ui.api.telemetry import router as telemetry_router
from ui.api.configuracion import router as configuracion_router
from ui.api.efectos import router as efectos_router
from ui.api.entidades_propuestas import router as entidades_propuestas_router
from ui.api.scraper_api import router as scraper_router
from ui.api.auditoria import router as auditoria_router
from ui.api.web_bridge import router as web_bridge_router
from ui.web_composer import ensamblar_index_html, leer_css_studio_texto
from core.logger_config import setup_logging


class AppState:
    """Contenedor de estado compartido con inicialización perezosa thread-safe para FastAPI."""

    def __init__(self) -> None:
        self._engine: Optional[StudioEngine] = None
        self._lock = threading.Lock()

    @property
    def engine(self) -> StudioEngine:
        if self._engine is None:
            with self._lock:
                if self._engine is None:
                    self._engine = StudioEngine()
        return self._engine

    @engine.setter
    def engine(self, value: Optional[StudioEngine]) -> None:
        with self._lock:
            self._engine = value

    def reset(self) -> None:
        """Limpia la instancia activa para reinicialización controlada en pruebas o recargas."""
        with self._lock:
            self._engine = None


app_state = AppState()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Inicializa logging y motor bajo demanda al arrancar ASGI (nunca durante import)."""
    if os.environ.get("NOVELAVIVA_TESTING") != "1":
        setup_logging()
    _ = app_state.engine
    yield


def create_app() -> FastAPI:
    """Crea y configura la aplicación FastAPI sin efectos colaterales en disco al importar."""
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("application/javascript", ".mjs")
    app = FastAPI(
        title="NovelaViva Studio - Editorial Workbench",
        description="Hybrid Editorial Engine UI/UX Backend",
        version="1.0.0",
        lifespan=lifespan,
    )

    # Configuración de CORS restringida a orígenes locales
    raw_origins = os.environ.get("NOVELAVIVA_CORS_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000")
    cors_origins = [o.strip() for o in raw_origins.split(",") if o.strip() and o.strip() != "*"]
    if not cors_origins:
        cors_origins = ["http://127.0.0.1:8000", "http://localhost:8000"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    # Registrar routers modulares (SRP)
    app.include_router(novelas_router)
    app.include_router(ilustraciones_router)
    app.include_router(capitulos_paginacion_router)
    app.include_router(capitulos_router)
    app.include_router(entidades_router)
    app.include_router(entidades_sistemas_router)
    app.include_router(entidades_propuestas_router)
    app.include_router(compilacion_router)
    app.include_router(telemetry_router)
    app.include_router(configuracion_router)
    app.include_router(efectos_router)
    app.include_router(scraper_router)
    app.include_router(auditoria_router)
    app.include_router(web_bridge_router)

    @app.get("/.well-known/appspecific/com.chrome.devtools.json", status_code=204)
    async def devtools_probe() -> Response:
        """Silencia las peticiones automáticas de Chrome DevTools sin emitir 404 en consola."""
        return Response(status_code=204)

    global_db_dir = Path(__file__).parent.parent / "global_db"
    if global_db_dir.exists():
        @app.get("/global_db/estilos_base.css")
        async def reader_estilos_base_compat() -> Response:
            """Ensambla los parciales CSS de lectura offline conservando compatibilidad de ruta."""
            from core.generador_html import GeneradorHTML
            css_dir = global_db_dir / "css"
            contenido = GeneradorHTML.leer_css_base_texto(css_dir) if css_dir.exists() else ""
            return Response(content=contenido, media_type="text/css; charset=utf-8")

        app.mount("/global_db", StaticFiles(directory=str(global_db_dir)), name="global_db")

    web_dir = Path(__file__).parent / "web"
    if web_dir.exists():
        @app.get("/")
        @app.get("/index.html")
        async def studio_index() -> Response:
            """Sirve el shell HTML ensamblado síncronamente con sus parciales."""
            return Response(content=ensamblar_index_html(web_dir), media_type="text/html; charset=utf-8")

        @app.get("/css/studio_theme.css")
        @app.get("/ui/web/css/studio_theme.css")
        async def studio_theme_compat() -> Response:
            """Ensambla los parciales CSS de Studio offline conservando compatibilidad de ruta."""
            css_parts = web_dir / "css" / "parts"
            contenido = leer_css_studio_texto(css_parts) if css_parts.is_dir() else ""
            return Response(content=contenido, media_type="text/css; charset=utf-8")

        app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web")

    return app


app = create_app()


def start_server(host: str = "127.0.0.1", port: int = 8000, reload: bool = False) -> None:
    """Inicia el servidor local Uvicorn para la interfaz web."""
    import uvicorn
    setup_logging()
    print(f"\n🚀 NovelaViva Studio UI disponible en: http://{host}:{port}\n")
    uvicorn.run("ui.server:app", host=host, port=port, reload=reload)


if __name__ == "__main__":
    start_server()
