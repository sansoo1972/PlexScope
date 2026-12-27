from datetime import datetime, timezone
from threading import Lock
from time import time

from .config import Settings
from .metrics import collect_host_metrics
from .models import Snapshot
from .plex import PlexGateway
from .process_metrics import collect_plex_process_metrics
from .monitor import ResourceMonitor
from .polling import next_poll_at


class DashboardService:
    """Coalesce dashboard clients into at most one poll per configured interval."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.monitor: ResourceMonitor | None = None
        self.viewing_monitor = None
        self.gateway = PlexGateway(settings)
        self._lock = Lock()
        self._snapshot: Snapshot | None = None
        self._expires = 0.0

    def invalidate(self) -> None:
        """Expire metadata for the next scheduled/manual read without fetching now."""
        self._expires = 0.0

    def snapshot(self) -> Snapshot:
        with self._lock:
            if self._snapshot is None or time() >= self._expires:
                plex = self.gateway.collect()
                self._snapshot = Snapshot(
                    collected_at=datetime.now(timezone.utc),
                    poll_seconds=self.settings.poll_seconds,
                    connection=plex.connection,
                    sessions=plex.sessions, libraries=plex.libraries, recent=plex.recent,
                    plex_process=self.monitor.state().metrics if self.monitor else collect_plex_process_metrics(self.settings, plex.connection.status == "online"),
                    host=collect_host_metrics(self.settings.collect_host_metrics),
                )
                self._expires = next_poll_at(self.settings.poll_seconds)
            if self.monitor:
                return self._snapshot.model_copy(update={"plex_process": self.monitor.state().metrics, "poll_seconds": self.settings.poll_seconds})
            return self._snapshot.model_copy(update={"poll_seconds": self.settings.poll_seconds})
