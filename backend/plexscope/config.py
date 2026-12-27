from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PLEXSCOPE_", env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore", hide_input_in_errors=True, validate_assignment=True,
    )
    poll_interval_seconds: int = Field(default=60, ge=5, le=300)
    polling_config_file: Path = Path(__file__).resolve().parents[2] / "data" / "polling.json"
    resource_history_enabled: bool = True
    viewing_history_enabled: bool = True
    resource_sample_seconds: float = Field(default=60, ge=1, le=300)
    resource_retention_days: int = Field(default=7, ge=1, le=90)
    resource_database: Path = Path(__file__).resolve().parents[2] / "data" / "resources.sqlite3"
    port: int = Field(default=8000, ge=1, le=65535)
    plex_url: str = "http://127.0.0.1:32400"
    plex_token: SecretStr = SecretStr("")
    poll_seconds: int = Field(default=60, ge=5, le=300)
    plex_timeout_seconds: int = Field(default=5, ge=1, le=30)
    collect_host_metrics: bool = False
    collect_plex_metrics: bool = True
    plex_process_pid: int | None = Field(default=None, ge=1)

    @field_validator("poll_interval_seconds")
    @classmethod
    def valid_poll_interval(cls, value: int) -> int:
        if value not in (5, 10, 15, 30, 60, 300):
            raise ValueError("Choose a supported polling interval")
        return value

    @field_validator("plex_url")
    @classmethod
    def valid_url(cls, value: str) -> str:
        url = urlsplit(value)
        if (url.scheme not in {"http", "https"} or not url.hostname or url.username
                or url.password or url.query or url.fragment or url.path not in {"", "/"}):
            raise ValueError("Use an HTTP(S) server origin without credentials, path or query")
        # Accessing port also validates its range and syntax.
        _ = url.port
        return value.rstrip("/")
