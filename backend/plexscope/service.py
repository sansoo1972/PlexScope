from datetime import datetime, timezone
from threading import Lock
from time import monotonic

from .config import Settings
from .metrics import collect_host_metrics
from .models import Snapshot
from .plex import PlexGateway
from .process_metrics import collect_plex_process_metrics


class DashboardService:
    """Coalesce dashboard clients into at most one poll per configured interval."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.gateway = PlexGateway(settings)
        self._lock = Lock()
        self._snapshot: Snapshot | None = None
        self._expires = 0.0

    def snapshot(self) -> Snapshot:
        with self._lock:
            if self._snapshot is None or monotonic() >= self._expires:
                plex = self.gateway.collect()
                self._snapshot = Snapshot(
                    collected_at=datetime.now(timezone.utc),
                    poll_seconds=self.settings.poll_seconds,
                    connection=plex.connection,
                    sessions=plex.sessions, libraries=plex.libraries, recent=plex.recent,
                    plex_process=collect_plex_process_metrics(self.settings, plex.connection.status == "online"),
                    host=collect_host_metrics(self.settings.collect_host_metrics),
                )
                self._expires = monotonic() + self.settings.poll_seconds
            return self._snapshot
