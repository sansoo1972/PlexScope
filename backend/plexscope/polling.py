"""Shared wall-clock polling schedule and non-secret local preferences."""
from datetime import datetime, timezone
import json
import logging
from math import floor
import os
from pathlib import Path
import tempfile
from threading import Lock
from time import time
from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, field_validator

from .config import Settings

INTERVALS = (5, 10, 15, 30, 60, 300)


def next_poll_at(interval: float, now: float | None = None) -> float:
    current = time() if now is None else now
    return (floor(current / interval) + 1) * interval


def seconds_until_poll(interval: float, now: float | None = None) -> float:
    current = time() if now is None else now
    return max(0.001, next_poll_at(interval, current) - current)


class PollingPreference(BaseModel):
    model_config = ConfigDict(extra='forbid', hide_input_in_errors=True)
    interval_seconds: int = 60

    @field_validator('interval_seconds', mode='before')
    @classmethod
    def valid_interval(cls, value: object) -> int:
        if type(value) is not int or value not in INTERVALS:
            raise ValueError('Choose 5, 10, 15, 30, 60 or 300 seconds.')
        return value


class PollingStatus(PollingPreference):
    allowed_intervals: list[int]
    next_poll_at: datetime


class PollingController:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = Lock()
        self.changed: Callable[[], None] = lambda: None
        interval = settings.poll_interval_seconds
        try:
            if settings.polling_config_file.exists():
                if settings.polling_config_file.stat().st_size > 1024:
                    raise ValueError('Invalid preferences')
                interval = PollingPreference.model_validate_json(settings.polling_config_file.read_text()).interval_seconds
        except (OSError, ValueError):
            logging.getLogger('plexscope').warning('{"event":"polling_preferences_unavailable"}')
        self._apply(interval)

    def _apply(self, interval: int) -> None:
        self.settings.poll_interval_seconds = interval
        self.settings.poll_seconds = interval
        self.settings.resource_sample_seconds = interval

    def status(self) -> PollingStatus:
        with self._lock:
            return PollingStatus(interval_seconds=self.settings.poll_interval_seconds,
                allowed_intervals=list(INTERVALS),
                next_poll_at=datetime.fromtimestamp(next_poll_at(self.settings.poll_interval_seconds), timezone.utc))

    def save(self, preference: PollingPreference) -> PollingStatus:
        with self._lock:
            path = self.settings.polling_config_file
            path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(prefix='.polling-', suffix='.tmp', dir=path.parent)
            try:
                with os.fdopen(descriptor, 'w') as output:
                    output.write(preference.model_dump_json() + '\n')
                os.replace(temporary, path)
            finally:
                Path(temporary).unlink(missing_ok=True)
            self._apply(preference.interval_seconds)
            self.changed()
        return self.status()
