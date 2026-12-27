from collections.abc import Awaitable, Callable
from pathlib import Path
from contextlib import asynccontextmanager
import asyncio
import logging
import sqlite3
import re
from time import time
from typing import Literal

from fastapi import FastAPI, Request, Response, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .config import Settings
from .models import Connection, Snapshot, ResourceHistory, ResourceState, ViewingHistory, PlaybackUserProfile
from .history import HistoryRepository
from .monitor import ResourceMonitor
from .service import DashboardService
from .polling import PollingController, PollingPreference, PollingStatus
from .viewing import ViewingHistoryMonitor


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()
    polling = PollingController(config)
    service = DashboardService(config)

    def polling_changed() -> None:
        service.invalidate()
        if service.monitor:
            service.monitor.schedule_changed()
        if service.viewing_monitor:
            service.viewing_monitor.schedule_changed()

    polling.changed = polling_changed
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        repository = None
        if config.resource_history_enabled or config.viewing_history_enabled:
            try:
                repository = HistoryRepository(config.resource_database)
            except (OSError, sqlite3.Error, RuntimeError):
                logging.getLogger('plexscope').warning('{"event":"history_storage_unavailable"}')
                repository = None
        if config.resource_history_enabled:
            service.monitor = ResourceMonitor(config, repository)
            service.monitor.start()
        if config.viewing_history_enabled:
            service.viewing_monitor = ViewingHistoryMonitor(config, repository)
            service.viewing_monitor.start()
        try:
            yield
        finally:
            if service.monitor:
                await asyncio.to_thread(service.monitor.stop)
                service.monitor = None
            if service.viewing_monitor:
                await asyncio.to_thread(service.viewing_monitor.stop)
                service.viewing_monitor = None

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

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        asset = Path(__file__).resolve().parents[2] / "frontend" / "public" / "favicon.ico"
        return FileResponse(asset, media_type="image/x-icon")

    @app.get("/api/plex/connection", response_model=Connection)
    def connection() -> Connection:
        return service.snapshot().connection

    @app.get("/api/dashboard", response_model=Snapshot)
    def dashboard() -> Snapshot:
        return service.snapshot()

    def viewing_monitor() -> ViewingHistoryMonitor:
        if not service.viewing_monitor or not service.viewing_monitor.repository:
            raise HTTPException(status_code=503, detail="Viewing history is disabled or local history storage is unavailable.")
        return service.viewing_monitor

    @app.get("/api/viewing-history", response_model=ViewingHistory)
    def viewing_history(period: Literal['7d','30d','365d','all'] = '30d',
                        media_filter: Literal['movies','tv','both'] = 'both',
                        sort_by: Literal['watch_time','completed_plays','unique_titles'] = 'watch_time') -> ViewingHistory:
        monitor = viewing_monitor()
        result = monitor.repository.viewing_leaderboard(monitor.target, monitor.server_id, period,
            media_filter, sort_by, time()).copy()
        result.update(monitor.status())
        result['observed_interval_seconds'] = config.poll_seconds
        return ViewingHistory.model_validate(result)

    @app.get("/api/viewing-history/users/{user_id}", response_model=PlaybackUserProfile)
    def viewing_user_profile(user_id: str, period: Literal['7d','30d','365d','all'] = '30d',
                             media_filter: Literal['movies','tv','both'] = 'both') -> PlaybackUserProfile:
        if not re.fullmatch(r'[0-9]{1,20}', user_id):
            raise HTTPException(status_code=404, detail="Viewing history is unavailable for this user.")
        monitor = viewing_monitor()
        result = monitor.repository.playback_profile(monitor.target, monitor.server_id, user_id,
            period, media_filter, time()).copy()
        result.update(monitor.status())
        return PlaybackUserProfile.model_validate(result)

    @app.get("/api/artwork/{rating_key}")
    def artwork(rating_key: str) -> Response:
        if not re.fullmatch(r"[0-9]{1,20}", rating_key):
            raise HTTPException(status_code=404, detail="Artwork is unavailable.")
        snapshot = service.snapshot()
        item = next((entry for entry in snapshot.recent.items if entry.id == rating_key), None)
        recent_allowed = item is not None and item.artwork_available
        monitor = service.viewing_monitor
        history_allowed = bool(monitor and monitor.repository and isinstance(monitor.server_id, str)
            and monitor.server_id == snapshot.connection.identifier
            and monitor.repository.playback_rating_key_allowed(monitor.target, monitor.server_id, rating_key))
        if snapshot.connection.status != "online" or not (recent_allowed or history_allowed):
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
