import logging
import re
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
_RATING_KEY = re.compile(r"^[0-9]{1,20}$")
_ARTWORK_PATH = re.compile(r"^/library/metadata/([0-9]{1,20})/thumb(?:/[0-9]{1,20})?$")
_ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
_MAX_ARTWORK_BYTES = 5 * 1024 * 1024


def nonnegative_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


class PlexGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def check(self) -> Connection:
        return self._read(include_collections=False).connection

    def collect(self) -> PlexData:
        return self._read(include_collections=True)

    def viewing_data(self, mindate: datetime | None, limit: int) -> dict[str, Any] | None:
        """Read bounded Plex play history and current movie/TV sessions."""
        if not self.settings.plex_token.get_secret_value().strip():
            return None
        try:
            with Session() as session:
                session.max_redirects = 0
                server = PlexServer(self.settings.plex_url, token=self.settings.plex_token.get_secret_value(),
                                    timeout=self.settings.plex_timeout_seconds, session=session)
                server_id = server.machineIdentifier
                if not isinstance(server_id, str) or not server_id:
                    return None
                try:
                    accounts = server.systemAccounts()
                    names = {account.id: str(account.name) for account in accounts
                             if isinstance(getattr(account, 'id', None), int) and isinstance(getattr(account, 'name', None), str)}
                except Exception:
                    names = {}
                events: list[dict[str, object]] = []
                history_available = True
                history_rows = 0
                try:
                    for item in server.history(maxresults=limit, mindate=mindate):
                        history_rows += 1
                        account_id = getattr(item, 'accountID', None)
                        viewed_at = getattr(item, 'viewedAt', None)
                        rating_key = getattr(item, 'ratingKey', None)
                        item_type = getattr(item, 'type', None)
                        title = getattr(item, 'title', None)
                        if (not isinstance(account_id, int) or not isinstance(viewed_at, datetime)
                                or rating_key is None or not isinstance(title, str) or item_type not in {'movie', 'episode'}):
                            continue
                        viewed_at = (viewed_at.replace(tzinfo=timezone.utc) if viewed_at.tzinfo is None
                                     else viewed_at.astimezone(timezone.utc))
                        item_id = str(rating_key)
                        media_type = 'movie' if item_type == 'movie' else 'tv'
                        event_title = title
                        year = getattr(item, 'year', None)
                        episode_title = None
                        if item_type == 'episode':
                            show_key = getattr(item, 'grandparentRatingKey', None)
                            show_title = getattr(item, 'grandparentTitle', None)
                            if show_key is not None and isinstance(show_title, str):
                                item_id, event_title = str(show_key), show_title
                            year = getattr(item, 'grandparentYear', None) or year
                            episode_title = title
                        events.append({
                            'history_key': getattr(item, 'historyKey', None),
                            'user_id': str(account_id), 'display_name': names.get(account_id, 'Plex user'),
                            'item_id': item_id, 'rating_key': str(rating_key), 'title': event_title,
                            'year': year if isinstance(year, int) and 1800 <= year <= 3000 else None,
                            'media_type': media_type, 'episode_title': episode_title,
                            'viewed_at': viewed_at.timestamp(),
                        })
                except Exception:
                    history_available = False
                    logger.warning('{"event":"plex_play_history_unavailable"}')
                sessions: list[dict[str, object]] | None = []
                try:
                    account_names: dict[str, list[tuple[int, str]]] = {}
                    for account_id, name in names.items():
                        account_names.setdefault(name.casefold(), []).append((account_id, name))
                    for item in server.sessions():
                        item_type = getattr(item, 'type', None)
                        if item_type not in {'movie', 'episode'}:
                            continue
                        names_in_session = getattr(item, 'usernames', [])
                        matched = account_names.get(names_in_session[0].casefold(), []) if names_in_session else []
                        if len(matched) != 1:
                            continue
                        account_id, display_name = matched[0]
                        rating_key = getattr(item, 'ratingKey', None)
                        title = getattr(item, 'title', None)
                        session_key = getattr(item, 'sessionKey', None)
                        if rating_key is None or not isinstance(title, str) or session_key is None:
                            continue
                        media_type = 'movie' if item_type == 'movie' else 'tv'
                        item_id, event_title, episode_title = str(rating_key), title, None
                        year = getattr(item, 'year', None)
                        if item_type == 'episode':
                            show_key = getattr(item, 'grandparentRatingKey', None)
                            show_title = getattr(item, 'grandparentTitle', None)
                            if show_key is not None and isinstance(show_title, str):
                                item_id, event_title = str(show_key), show_title
                            year = getattr(item, 'grandparentYear', None) or year
                            episode_title = title
                        player = getattr(item, 'player', None)
                        sessions.append({
                            'session_key': str(session_key), 'user_id': str(account_id), 'display_name': display_name,
                            'item_id': item_id, 'rating_key': str(rating_key), 'title': event_title,
                            'year': year if isinstance(year, int) and 1800 <= year <= 3000 else None,
                            'media_type': media_type, 'episode_title': episode_title,
                            'state': getattr(player, 'state', 'unknown') or 'unknown',
                            'view_offset_ms': nonnegative_int(getattr(item, 'viewOffset', None)),
                            'duration_ms': nonnegative_int(getattr(item, 'duration', None)),
                        })
                except Exception:
                    sessions = None
                    logger.warning('{"event":"plex_active_sessions_unavailable"}')
                return {'server_id': server_id, 'events': events, 'history_available': history_available,
                        'history_truncated': history_rows >= limit, 'sessions': sessions}
        except Exception:
            logger.warning('{"event":"plex_viewing_data_unavailable"}')
            return None

    def artwork(self, rating_key: str) -> tuple[bytes, str] | None:
        """Read one validated Plex poster without returning a tokenized URL."""
        if not _RATING_KEY.fullmatch(rating_key) or not self.settings.plex_token.get_secret_value().strip():
            return None
        try:
            with Session() as plex_session:
                plex_session.max_redirects = 0
                server = PlexServer(
                    self.settings.plex_url,
                    token=self.settings.plex_token.get_secret_value(),
                    timeout=self.settings.plex_timeout_seconds,
                    session=plex_session,
                )
                item = server.fetchItem(int(rating_key))
                path = getattr(item, "thumb", None)
                match = _ARTWORK_PATH.fullmatch(path) if isinstance(path, str) else None
                if not match or match.group(1) != rating_key:
                    return None
                image_url = server.url(path, includeToken=True)
                with Session() as image_session:
                    image_session.max_redirects = 0
                    response = image_session.get(
                        image_url,
                        timeout=(2, self.settings.plex_timeout_seconds),
                        allow_redirects=False,
                        stream=True,
                        headers={"Accept": "image/jpeg,image/png,image/gif,image/webp"},
                    )
                    with response:
                        if response.status_code != 200:
                            return None
                        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                        if content_type not in _ALLOWED_IMAGE_TYPES:
                            return None
                        length = response.headers.get("Content-Length")
                        if length and (not length.isdigit() or int(length) > _MAX_ARTWORK_BYTES):
                            return None
                        chunks = []
                        total = 0
                        for chunk in response.iter_content(chunk_size=64 * 1024):
                            if not chunk:
                                continue
                            total += len(chunk)
                            if total > _MAX_ARTWORK_BYTES:
                                return None
                            chunks.append(chunk)
                        return (b"".join(chunks), content_type) if total else None
        except Exception:
            # Plex and requests exceptions can contain token-bearing URLs.
            logger.warning('{"event":"plex_artwork_unavailable"}')
            return None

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
                    artwork_available=valid_artwork_path(data.get("thumb"), str(data["ratingKey"])),
                    season_number=data.get("index") if data.get("type") == "season" else None,
                    external_ids=extract_external_ids(getattr(item, "guids", None)),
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


def valid_artwork_path(path: object, rating_key: str) -> bool:
    if not isinstance(path, str) or not _RATING_KEY.fullmatch(rating_key):
        return False
    match = _ARTWORK_PATH.fullmatch(path)
    return bool(match and match.group(1) == rating_key)


def extract_external_ids(guids: object) -> dict[str, str]:
    """Return only recognized public catalog identifiers already on the Plex object."""
    if not isinstance(guids, (list, tuple)):
        return {}
    result: dict[str, str] = {}
    patterns = {
        "imdb": re.compile(r"tt[0-9]{5,12}", re.IGNORECASE),
        "tmdb": re.compile(r"[0-9]{1,12}"),
        "tvdb": re.compile(r"[0-9]{1,12}"),
    }
    for guid in guids[:32]:
        value = guid if isinstance(guid, str) else getattr(guid, "id", None)
        if not isinstance(value, str) or len(value) > 256:
            continue
        lowered = value.lower()
        for provider, pattern in patterns.items():
            marker = f"{provider}://"
            if marker not in lowered:
                continue
            candidate = value[lowered.rfind(marker) + len(marker):].rstrip("/").rsplit("/", 1)[-1]
            match = pattern.fullmatch(candidate)
            if match:
                result[provider] = match.group(0)
                break
    return result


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
