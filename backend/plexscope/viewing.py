"""Browser-independent collection of local Plex movie and TV viewing history."""
from datetime import datetime, timezone
from hashlib import sha256
import logging
from threading import Event, Lock, Thread
from time import time

from .config import Settings
from .history import HistoryRepository
from .plex import PlexGateway
from .polling import seconds_until_poll

logger = logging.getLogger('plexscope')
_HISTORY_LIMIT = 10_000


class ViewingHistoryMonitor:
    def __init__(self, settings: Settings, repository: HistoryRepository | None) -> None:
        self.settings = settings
        self.repository = repository
        self.target = sha256(settings.plex_url.encode()).hexdigest()
        self._lock = Lock()
        self._wake = Event()
        self._stop = Event()
        self._server_id: str | None = None
        self._state_status = 'pending'
        self._state_message = 'Waiting for Plex viewing history.'
        self._thread: Thread | None = None

    def start(self) -> None:
        self._thread = Thread(target=self._run, daemon=True, name='plexscope-viewing-history')
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=self.settings.plex_timeout_seconds + 2)

    def schedule_changed(self) -> None:
        self._wake.set()

    @property
    def server_id(self) -> str | None:
        with self._lock:
            return self._server_id

    def status(self) -> dict[str, object]:
        server_id = self.server_id
        if self.repository is None:
            return {'status':'disabled','message':'Viewing history storage is unavailable.',
                    'coverage_complete':None,'last_synced_at':None,'coverage_start':None}
        if server_id:
            return self.repository.playback_status(self.target, server_id)
        with self._lock:
            return {'status':self._state_status,'message':self._state_message,
                    'coverage_complete':None,'last_synced_at':None,'coverage_start':None}

    def collect_once(self) -> None:
        if self.repository is None:
            return
        try:
            cursor_server = self.server_id
            if cursor_server is None:
                cursor_server = self.repository.playback_server_id(self.target)
                if cursor_server:
                    with self._lock:
                        self._server_id = cursor_server
            cursor = self.repository.playback_cursor(self.target, cursor_server) if cursor_server else None
            mindate = datetime.fromtimestamp(max(0, cursor - 60), timezone.utc) if cursor else None
            gateway = PlexGateway(self.settings)
            data = gateway.viewing_data(mindate, _HISTORY_LIMIT)
            if data is None:
                with self._lock:
                    self._state_status = 'unavailable'
                    self._state_message = ('Add a Plex token in the server-side .env file to collect viewing history.'
                        if not self.settings.plex_token.get_secret_value().strip()
                        else 'Plex viewing history is temporarily unavailable; saved history remains available.')
                if cursor_server:
                    self.repository.save_playback_sync(self.target, cursor_server, 'unavailable',
                        'Plex viewing history is temporarily unavailable; saved history remains available.')
                return
            if cursor_server and data['server_id'] != cursor_server:
                # A replacement Plex server has its own history and needs a fresh bounded backfill.
                data = gateway.viewing_data(None, _HISTORY_LIMIT)
                if data is None:
                    with self._lock:
                        self._state_status = 'unavailable'
                        self._state_message = 'Plex viewing history is temporarily unavailable; saved history remains available.'
                    self.repository.save_playback_sync(self.target, cursor_server, 'unavailable',
                        'Plex viewing history is temporarily unavailable; saved history remains available.')
                    return
            server_id = data['server_id']
            with self._lock:
                self._server_id = server_id
            now = time()
            imported = 0
            if data['history_available']:
                imported = self.repository.import_playback_events(self.target, server_id, data['events'])
            closed = 0
            if data['sessions'] is not None:
                closed = self.repository.observe_playback_sessions(
                    self.target, server_id, data['sessions'], now,
                    max_gap_seconds=max(self.settings.poll_seconds * 2.5, 15),
                )
            if data['history_truncated']:
                status = 'partial'
                message = 'Only the newest 10,000 Plex history events were imported; older events may be missing.'
            elif not data['history_available'] or data['sessions'] is None:
                status = 'partial'
                message = 'Some Plex history or live session data is unavailable; missing intervals are not estimated.'
            else:
                status = 'available'
                message = 'Plex play history and locally observed playback are stored on this device.'
            self.repository.save_playback_sync(self.target, server_id, status, message,
                synced_at=now if data['history_available'] else None,
                coverage_complete=not data['history_truncated'] if data['history_available'] else None)
            with self._lock:
                self._state_status = status
                self._state_message = message
            if imported or closed:
                logger.info('{"event":"playback_history_updated"}')
        except Exception:
            # Never serialize Plex responses, URLs, headers or exception text.
            logger.warning('{"event":"playback_history_collection_failed"}')

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            self.collect_once()
            if self._stop.is_set():
                break
            self._wake.wait(seconds_until_poll(self.settings.poll_seconds))
