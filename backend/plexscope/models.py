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
