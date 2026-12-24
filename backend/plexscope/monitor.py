"""One identity checker and resource sampler per application, independent of browsers."""
from collections import deque
from datetime import datetime, timezone
from hashlib import sha256
import logging
from threading import Event, Lock, Thread
from time import monotonic, time

from .config import Settings
from .history import HistoryRepository
from .models import Connection, PlexProcessMetrics, ResourceHistory, ResourceSample, ResourceState
from .plex import PlexGateway, read_resource_backfill
from .process_metrics import collect_plex_process_metrics
from .polling import seconds_until_poll

logger = logging.getLogger('plexscope')


class ResourceMonitor:
    def __init__(self, settings: Settings, repository: HistoryRepository | None) -> None:
        self.settings = settings
        self.repository = repository
        self.target = sha256(settings.plex_url.encode()).hexdigest()
        self._stop = Event()
        self._identity_ready = Event()
        self._identity_wake = Event()
        self._sample_wake = Event()
        self._lock = Lock()
        self._connection = Connection(status='unconfigured', message='Checking Plex.')
        self._checked = 0.0
        self._revision = 0
        self._backfill_status = 'pending'
        self._backfill_message = 'Checking existing Plex resource statistics.'
        self._last_import = 0.0
        self._imported_server: str | None = None
        self._state = ResourceState(latest=None, metrics=PlexProcessMetrics(status='unavailable', message='Waiting for the first resource sample.'), sample_seconds=settings.resource_sample_seconds, storage_available=True)
        self._buffer: deque[ResourceSample] = deque(maxlen=600)
        self._threads: list[Thread] = []

    def start(self) -> None:
        for task in (self._identity_loop, self._sample_loop):
            thread = Thread(target=task, daemon=True, name=f'plexscope-{task.__name__}')
            self._threads.append(thread)
            thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._identity_ready.set()
        self.schedule_changed()
        for thread in self._threads:
            thread.join(timeout=self.settings.plex_timeout_seconds + 1)

    def state(self) -> ResourceState:
        with self._lock:
            return self._state.model_copy(deep=True, update={"history_revision": self._revision, "sample_seconds": self.settings.resource_sample_seconds})

    def _identity_loop(self) -> None:
        gateway = PlexGateway(self.settings)
        while not self._stop.is_set():
            try:
                connection = gateway.check()
            except Exception:
                logger.warning('{"event":"resource_identity_check_failed"}')
                connection = Connection(status='offline', message='Plex identity check is temporarily unavailable.')
            with self._lock:
                self._connection = connection
                self._checked = monotonic()
                if connection.status != 'online':
                    self._backfill_status = 'unavailable'
                    self._backfill_message = 'Connect Plex to import existing resource statistics; saved local history remains available.'
            self._identity_ready.set()
            if not self._stop.is_set() and connection.status == 'online' and (connection.identifier != self._imported_server or monotonic()-self._last_import >= 300):
                self._last_import = monotonic()
                identity, points, message = read_resource_backfill(self.settings)
                if self._stop.is_set():
                    return
                added = 0
                stored = False
                if identity == connection.identifier and points and self.repository:
                    try:
                        added = self.repository.import_points(self.target, points, self.settings.resource_retention_days, time())
                        stored = True
                    except Exception:
                        message = 'Plex statistics were returned but could not be saved; local sampling continues.'
                with self._lock:
                    self._imported_server = connection.identifier
                    self._backfill_status = 'available' if stored else 'unavailable'
                    self._backfill_message = message if stored or not points else 'Plex returned resource statistics, but backfill could not be saved for the current server.'
                    if added:
                        self._revision += 1
            self._wait_for_tick(self._identity_wake, resources=False)

    def sample_once(self) -> None:
        with self._lock:
            connection = self._connection
            fresh = monotonic() - self._checked <= self.settings.poll_seconds + self.settings.plex_timeout_seconds
        try:
            metrics = collect_plex_process_metrics(self.settings, fresh and connection.status == 'online')
        except Exception:
            logger.warning('{"event":"resource_counter_failed"}')
            metrics = PlexProcessMetrics(status='unavailable', message='Plex resource counters are temporarily unavailable.')
        point = ResourceSample(interval_seconds=self.settings.resource_sample_seconds, timestamp=datetime.now(timezone.utc), server_id=connection.identifier,
            **metrics.model_dump(exclude={'message'}))
        storage_available = True
        try:
            if self.repository is None:
                raise OSError("History storage unavailable")
            self.repository.append(self.target, point, self.settings.resource_sample_seconds, self.settings.resource_retention_days)
        except Exception:
            storage_available = False
            if self.state().storage_available:
                logger.warning('{"event":"resource_history_write_failed"}')
        with self._lock:
            self._buffer.append(point)
            self._state = ResourceState(latest=point, metrics=metrics,
                sample_seconds=self.settings.resource_sample_seconds, storage_available=storage_available)

    def _sample_loop(self) -> None:
        self._identity_ready.wait(timeout=self.settings.plex_timeout_seconds + 1)
        while not self._stop.is_set():
            try:
                self.sample_once()
            except Exception:
                logger.warning('{"event":"resource_sample_failed"}')
                with self._lock:
                    self._state = self._state.model_copy(update={'metrics': PlexProcessMetrics(status='unavailable', message='Resource sampling is temporarily unavailable.')})
            self._wait_for_tick(self._sample_wake, resources=True)

    def schedule_changed(self) -> None:
        self._identity_wake.set()
        self._sample_wake.set()

    def _wait_for_tick(self, wake: Event, resources: bool) -> None:
        while not self._stop.is_set():
            wake.clear()
            interval = self.settings.resource_sample_seconds if resources else self.settings.poll_seconds
            if not wake.wait(seconds_until_poll(interval)):
                return

    def history(self, window: int) -> ResourceHistory:
        with self._lock:
            identity = self._connection.identifier
            buffered = list(self._buffer)
            backfill = {'backfill_status': self._backfill_status, 'backfill_message': self._backfill_message}
        if self.repository:
            try:
                return self.repository.history(self.target, identity, window, self.settings.resource_sample_seconds,
                                               self.settings.resource_retention_days, time()).model_copy(update=backfill)
            except Exception:
                logger.warning('{"event":"resource_history_read_failed"}')
        points = [point for point in buffered if point.timestamp.timestamp() >= time()-window
                  and (identity is None or point.server_id in (None, identity))]
        return ResourceHistory(points=points, window_seconds=window,
            bucket_seconds=self.settings.resource_sample_seconds, sample_seconds=self.settings.resource_sample_seconds,
            retention_days=self.settings.resource_retention_days, first_recorded_at=points[0].timestamp if points else None,
            server_id=identity, storage_available=False, **backfill)
