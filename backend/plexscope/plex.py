import logging
from typing import Any
from datetime import datetime, timezone
from time import monotonic

from plexapi.exceptions import Unauthorized
from plexapi.server import PlexServer
from pydantic import ValidationError
from requests import RequestException, Session

from .config import Settings
from .models import Collection, Connection, LibrarySummary, Playback, PlexData, RecentMedia, ResourceSample

logger = logging.getLogger("plexscope")


class PlexGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def check(self) -> Connection:
        return self._read(include_collections=False).connection

    def collect(self) -> PlexData:
        return self._read(include_collections=True)

    def _read(self, include_collections: bool) -> PlexData:
        if not self.settings.plex_token.get_secret_value().strip():
            return PlexData(connection=Connection(status="unconfigured", message="Add your Plex token to the server-side .env file."))
        try:
            # No redirects: a misconfigured server must not forward credentials elsewhere.
            with Session() as session:
                session.max_redirects = 0
                server = PlexServer(
                    self.settings.plex_url,
                    token=self.settings.plex_token.get_secret_value(),
                    timeout=self.settings.plex_timeout_seconds,
                    session=session,
                )
                connection = Connection(
                    status="online", message="Authenticated read-only connection established.",
                    name=server.friendlyName, version=server.version,
                    identifier=server.machineIdentifier,
                )
                result = PlexData(connection=connection)
                if include_collections:
                    result.sessions = collect_sessions(server)
                    result.libraries, result.recent = collect_libraries(server)
                return result
        except Unauthorized:
            return PlexData(connection=Connection(status="unauthorized", message="Plex rejected the configured credentials."))
        except RequestException:
            return PlexData(connection=Connection(status="offline", message="Plex could not be reached. Check its address and availability."))
        except (ValidationError, AttributeError, TypeError, ValueError):
            return PlexData(connection=Connection(status="invalid_response", message="Plex returned an unexpected response."))
        except Exception:
            # PlexAPI exceptions can embed token-bearing URLs. Never serialize or log them.
            logger.warning('{"event":"plex_check_failed"}')
            return PlexData(connection=Connection(status="offline", message="Plex connection failed. Check the server configuration."))


def collect_sessions(server: Any) -> Collection[Playback]:
    try:
        items = []
        for session in server.sessions():
            transcode = session.transcodeSession
            decisions = {getattr(transcode, "videoDecision", None), getattr(transcode, "audioDecision", None)}
            mode = "Direct Play" if transcode is None else (
                "Transcoding" if "transcode" in decisions else "Direct Stream" if "copy" in decisions else "Unknown"
            )
            duration = getattr(session, "duration", None)
            offset = getattr(session, "viewOffset", None)
            progress = min(100, max(0, offset / duration * 100)) if duration and offset is not None else None
            player = session.player
            items.append(Playback(
                id=str(session.sessionKey), title=session.title,
                user=next(iter(session.usernames), "Unknown user"),
                player=getattr(player, "title", None) or "Unknown player",
                state=getattr(player, "state", None) or "unknown", mode=mode, progress=progress,
            ))
        return Collection[Playback](status="available", message="Live playback sessions.", items=items)
    except Exception:
        logger.warning('{"event":"plex_sessions_unavailable"}')
        return Collection[Playback](message="Playback sessions could not be read from Plex.")


def collect_libraries(server: Any) -> tuple[Collection[LibrarySummary], Collection[RecentMedia]]:
    try:
        sections = server.library.sections()
        if len(sections) > 100:
            raise ValueError("Library collection limit exceeded")
    except Exception:
        logger.warning('{"event":"plex_libraries_unavailable"}')
        return Collection[LibrarySummary](message="Library list could not be read from Plex."), Collection[RecentMedia]()
    summaries = []
    recent = []
    library_errors = False
    recent_errors = False
    deadline = monotonic() + 10
    for section in sections:
        if monotonic() >= deadline:
            library_errors = recent_errors = True
            break
        try:
            try:
                count = section.totalSize
            except Exception:
                count = None
                library_errors = True
            summaries.append(LibrarySummary(id=str(section.key), title=section.title, type=section.type, count=count))
        except Exception:
            library_errors = True
        try:
            for item in section.recentlyAdded(maxresults=8):
                # Read already-loaded metadata without triggering PlexPartialObject reloads.
                data = vars(item)
                added = data.get("addedAt")
                if isinstance(added, datetime):
                    added = added.astimezone(timezone.utc)
                recent.append(RecentMedia(
                    id=str(data["ratingKey"]), title=data["title"], type=data["type"],
                    year=data.get("year"), added_at=added,
                ))
        except Exception:
            recent_errors = True
    recent.sort(key=lambda item: item.added_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return (
        Collection[LibrarySummary](status="partial" if library_errors else "available",
            message="Some library counts are unavailable." if library_errors else "Top-level counts: movies, shows, artists or photo albums by library type.", items=summaries),
        Collection[RecentMedia](status="partial" if recent_errors else "available",
            message="Some recently added metadata is unavailable." if recent_errors else "Recently added items across your libraries.", items=recent[:8]),
    )


def read_resource_backfill(settings: Settings) -> tuple[str | None, list[ResourceSample], str]:
    """Read documented dashboard resource statistics; never parse token-bearing logs."""
    from math import isfinite

    if not settings.plex_token.get_secret_value().strip():
        return None, [], 'Plex credentials are not configured.'
    try:
        with Session() as session:
            session.max_redirects = 0
            server = PlexServer(settings.plex_url, token=settings.plex_token.get_secret_value(),
                                timeout=settings.plex_timeout_seconds, session=session)
            identity = server.machineIdentifier
            if not isinstance(identity, str) or not identity:
                return None, [], 'Plex did not return a valid server identity.'
            rows = server.resources()
            if len(rows) > 20000:
                return identity, [], 'Plex resource statistics exceeded the safe import limit.'
            points = []
            now = datetime.now(timezone.utc).timestamp()
            for row in rows:
                stamp = getattr(row, 'at', None)
                if not isinstance(stamp, datetime):
                    continue
                stamp = stamp.astimezone(timezone.utc)
                if not now - settings.resource_retention_days * 86400 <= stamp.timestamp() <= now:
                    continue
                def percentage(name: str) -> float | None:
                    value = getattr(row, name, None)
                    if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and 0 <= value <= 100:
                        return float(value)
                    return None
                cpu = percentage('processCpuUtilization')
                memory = percentage('processMemoryUtilization')
                if cpu is None and memory is None:
                    continue
                points.append(ResourceSample(timestamp=stamp, server_id=identity, source='plex_statistics',
                    status='partial', cpu_percent=cpu, memory_percent=memory,
                    memory_basis='plex_reported_percent' if memory is not None else None))
            points.sort(key=lambda point: point.timestamp)
            # Infer the observed timestamp spacing; timespan=6 is a Plex enum, not six seconds.
            spacings = sorted((b.timestamp-a.timestamp).total_seconds() for a,b in zip(points,points[1:]) if b.timestamp>a.timestamp)
            interval = max(1.0, spacings[len(spacings)//2]) if spacings else 5.0
            points = [point.model_copy(update={'interval_seconds': interval}) for point in points]
            return identity, points, 'Imported Plex-reported CPU/RAM percentages; coverage is limited to records Plex returns.'
    except Exception:
        logger.warning('{"event":"plex_resource_backfill_unavailable"}')
        return None, [], 'Plex resource statistics are unavailable or not permitted; local sampling continues.'
