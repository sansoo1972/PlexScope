from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .config import Settings
from .models import Connection, Snapshot
from .service import DashboardService


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    service = DashboardService(config)
    app = FastAPI(title="PlexScope", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    # Reject arbitrary Host headers (including DNS rebinding to localhost).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"])
    app.state.service = service

    @app.middleware("http")
    async def response_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/plex/connection", response_model=Connection)
    def connection() -> Connection:
        return service.snapshot().connection

    @app.get("/api/dashboard", response_model=Snapshot)
    def dashboard() -> Snapshot:
        return service.snapshot()

    # Same-origin production UI; API routes are registered first.
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")
    return app


app = create_app()
