import logging
from typing import Any
from datetime import datetime, timezone
from time import monotonic

from plexapi.exceptions import Unauthorized
from plexapi.server import PlexServer
from pydantic import ValidationError
from requests import RequestException, Session

from .config import Settings
from .models import Collection, Connection, LibrarySummary, Playback, PlexData, RecentMedia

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
