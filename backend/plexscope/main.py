from collections.abc import Awaitable, Callable
from pathlib import Path
from contextlib import asynccontextmanager
import asyncio
import logging
import sqlite3
import re

from fastapi import FastAPI, Request, Response, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .config import Settings
from .models import Connection, Snapshot, ResourceHistory, ResourceState
from .history import HistoryRepository
from .monitor import ResourceMonitor
from .service import DashboardService
from .polling import PollingController, PollingPreference, PollingStatus


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    polling = PollingController(config)
    service = DashboardService(config)

    def polling_changed() -> None:
        service.invalidate()
        if service.monitor:
            service.monitor.schedule_changed()

    polling.changed = polling_changed
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if config.resource_history_enabled:
            try:
                repository = HistoryRepository(config.resource_database)
            except (OSError, sqlite3.Error, RuntimeError):
                logging.getLogger('plexscope').warning('{"event":"resource_history_storage_unavailable"}')
                repository = None
            service.monitor = ResourceMonitor(config, repository)
            service.monitor.start()
        try:
            yield
        finally:
            if service.monitor:
                await asyncio.to_thread(service.monitor.stop)
                service.monitor = None

    app = FastAPI(lifespan=lifespan, title="PlexScope", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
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

    @app.get("/api/artwork/{rating_key}")
    def artwork(rating_key: str) -> Response:
        if not re.fullmatch(r"[0-9]{1,20}", rating_key):
            raise HTTPException(status_code=404, detail="Artwork is unavailable.")
        snapshot = service.snapshot()
        item = next((entry for entry in snapshot.recent.items if entry.id == rating_key), None)
        if snapshot.connection.status != "online" or item is None or not item.artwork_available:
            raise HTTPException(status_code=404, detail="Artwork is unavailable.")
        result = service.gateway.artwork(rating_key)
        if result is None:
            raise HTTPException(status_code=404, detail="Artwork is unavailable.")
        image, media_type = result
        return Response(content=image, media_type=media_type, headers={"Cache-Control": "no-store"})

    @app.get("/api/settings/polling", response_model=PollingStatus)
    def polling_status() -> PollingStatus:
        return polling.status()

    @app.put("/api/settings/polling", response_model=PollingStatus)
    def save_polling(preference: PollingPreference, request: Request) -> PollingStatus:
        # Local application preferences only; no Plex operations or credentials.
        if request.headers.get("origin") != f"{request.url.scheme}://{request.headers.get('host')}":
            raise HTTPException(status_code=403, detail="A same-origin request is required.")
        try:
            return polling.save(preference)
        except OSError:
            raise HTTPException(status_code=503, detail="Polling preference could not be saved; previous interval is unchanged.") from None

    def monitor() -> ResourceMonitor:
        if not service.monitor:
            raise HTTPException(status_code=503, detail="Resource history is disabled.")
        return service.monitor

    @app.get("/api/resources/current", response_model=ResourceState)
    def resource_current() -> ResourceState:
        return monitor().state()

    @app.get("/api/resources/history", response_model=ResourceHistory)
    def resource_history(window_seconds: int = 300) -> ResourceHistory:
        if window_seconds not in (300, 900, 3600, 86400):
            raise HTTPException(status_code=422, detail="Choose a supported resource history window.")
        try:
            return monitor().history(window_seconds)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=503, detail="Resource history storage is unavailable.") from None

    @app.websocket("/api/resources/ws")
    async def resource_stream(websocket: WebSocket) -> None:
        origin = websocket.headers.get("origin")
        scheme = "https" if websocket.url.scheme == "wss" else "http"
        if origin and origin != f"{scheme}://{websocket.headers.get('host')}":
            await websocket.close(code=1008)
            return
        if not service.monitor:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        previous = None
        try:
            while service.monitor:
                state = service.monitor.state()
                stamp = (state.latest.timestamp if state.latest else None, state.sample_seconds)
                if stamp != previous or previous is None:
                    await websocket.send_json(state.model_dump(mode="json"))
                    previous = stamp
                try:
                    message = await asyncio.wait_for(websocket.receive(), timeout=min(config.resource_sample_seconds, 1))
                    if message["type"] == "websocket.disconnect":
                        break
                except asyncio.TimeoutError:
                    pass
        except (WebSocketDisconnect, OSError, RuntimeError):
            pass

    # Same-origin production UI; API routes are registered first.
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")
    return app


app = create_app()
