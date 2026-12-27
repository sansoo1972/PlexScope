from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field


class Connection(BaseModel):
    status: Literal["unconfigured", "online", "offline", "unauthorized", "invalid_response"]
    message: str
    name: str | None = Field(default=None, max_length=256)
    version: str | None = Field(default=None, max_length=128)
    identifier: str | None = Field(default=None, max_length=256)


class HostMetrics(BaseModel):
    status: Literal["available", "disabled", "unavailable"]
    cpu_percent: float | None = Field(default=None, ge=0, le=100)
    memory_percent: float | None = Field(default=None, ge=0, le=100)
    disk_percent: float | None = Field(default=None, ge=0, le=100)
    network_sent_bytes: int | None = Field(default=None, ge=0)
    network_received_bytes: int | None = Field(default=None, ge=0)


class PlexProcessMetrics(BaseModel):
    status: Literal["available", "partial", "disabled", "unavailable"]
    message: str
    process_count: int | None = Field(default=None, ge=1)
    cpu_percent: float | None = Field(default=None, ge=0, le=100)
    memory_bytes: int | None = Field(default=None, ge=0)
    # Summed RSS can exceed physical RAM because shared pages may be counted twice.
    memory_percent: float | None = Field(default=None, ge=0)
    memory_basis: Literal["private_uss", "resident_rss"] | None = None


T = TypeVar("T")


class Collection(BaseModel, Generic[T]):
    status: Literal["available", "partial", "unavailable"] = "unavailable"
    message: str = "Plex data is unavailable until the server is connected."
    items: list[T] = Field(default_factory=list)


class Playback(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=512)
    user: str = Field(max_length=256)
    player: str = Field(max_length=256)
    state: str = Field(max_length=64)
    mode: Literal["Direct Play", "Direct Stream", "Transcoding", "Unknown"]
    progress: float | None = Field(default=None, ge=0, le=100)


class LibrarySummary(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=256)
    type: str = Field(max_length=64)
    count: int | None = Field(default=None, ge=0)


class RecentMedia(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=512)
    type: str = Field(max_length=64)
    year: int | None = Field(default=None, ge=1800, le=3000)
    added_at: datetime | None = None
    artwork_available: bool = False
    season_number: int | None = Field(default=None, ge=0, le=1000)
    external_ids: dict[str, str] = Field(default_factory=dict)


class PlexData(BaseModel):
    connection: Connection
    sessions: Collection[Playback] = Field(default_factory=Collection[Playback])
    libraries: Collection[LibrarySummary] = Field(default_factory=Collection[LibrarySummary])
    recent: Collection[RecentMedia] = Field(default_factory=Collection[RecentMedia])


class Snapshot(BaseModel):
    collected_at: datetime
    poll_seconds: int
    connection: Connection
    host: HostMetrics
    plex_process: PlexProcessMetrics
    sessions: Collection[Playback]
    libraries: Collection[LibrarySummary]
    recent: Collection[RecentMedia]


class ResourceSample(BaseModel):
    source: Literal["plexscope", "plex_statistics"] = "plexscope"
    interval_seconds: float = Field(default=2, ge=1)
    timestamp: datetime
    server_id: str | None = None
    status: Literal["available", "partial", "disabled", "unavailable"]
    cpu_percent: float | None = Field(default=None, ge=0, le=100)
    memory_bytes: int | None = Field(default=None, ge=0)
    memory_percent: float | None = Field(default=None, ge=0)
    memory_basis: Literal["private_uss", "resident_rss", "plex_reported_percent"] | None = None
    process_count: int | None = Field(default=None, ge=1)


class ResourceState(BaseModel):
    history_revision: int = 0
    latest: ResourceSample | None
    metrics: PlexProcessMetrics
    sample_seconds: float
    storage_available: bool


class ResourceHistory(BaseModel):
    backfill_status: Literal["pending", "available", "unavailable"] = "pending"
    backfill_message: str = "Checking existing Plex resource statistics."
    storage_available: bool = True
    points: list[ResourceSample]
    window_seconds: int
    bucket_seconds: float
    sample_seconds: float
    retention_days: int
    first_recorded_at: datetime | None
    server_id: str | None


class PlaybackEvent(BaseModel):
    event_id: str
    item_id: str
    rating_key: str
    title: str
    year: int | None
    media_type: Literal["movie", "tv"]
    episode_title: str | None = None
    viewed_at: datetime
    completion: Literal["completed", "partial", "unknown"]
    observed_seconds: float | None = Field(default=None, ge=0)
    source: Literal["plex_history", "plexscope", "combined"]


class PlaybackUserSummary(BaseModel):
    user_id: str
    display_name: str
    observed_watch_seconds: float
    observed_event_count: int
    recorded_events: int
    completed_plays: int
    unique_titles: int
    last_activity: datetime | None


class PlaybackTitleSummary(BaseModel):
    item_id: str
    rating_key: str
    title: str
    year: int | None
    media_type: Literal["movie", "tv"]
    completed_plays: int
    repeat_plays: int
    observed_watch_seconds: float
    first_watched_at: datetime
    last_watched_at: datetime
    watch_dates: list[datetime]


class ViewingHistory(BaseModel):
    status: Literal["pending", "available", "partial", "unavailable", "disabled"]
    message: str
    period: Literal["7d", "30d", "365d", "all"]
    media_filter: Literal["movies", "tv", "both"]
    sort_by: Literal["watch_time", "completed_plays", "unique_titles"]
    coverage_start: datetime | None
    coverage_complete: bool | None
    last_synced_at: datetime | None
    observed_interval_seconds: float
    users: list[PlaybackUserSummary]


class PlaybackUserProfile(BaseModel):
    status: Literal["pending", "available", "partial", "unavailable", "disabled"]
    message: str
    user_id: str
    display_name: str
    period: Literal["7d", "30d", "365d", "all"]
    media_filter: Literal["movies", "tv", "both"]
    coverage_start: datetime | None
    coverage_complete: bool | None
    recent_events: list[PlaybackEvent]
    most_rewatched: list[PlaybackTitleSummary]
