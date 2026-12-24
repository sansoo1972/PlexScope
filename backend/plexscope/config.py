from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PLEXSCOPE_", env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore", hide_input_in_errors=True, validate_assignment=True,
    )
    port: int = Field(default=8000, ge=1, le=65535)
    plex_url: str = "http://127.0.0.1:32400"
    plex_token: SecretStr = SecretStr("")
    poll_seconds: int = Field(default=15, ge=5, le=300)
    plex_timeout_seconds: int = Field(default=5, ge=1, le=30)
    collect_host_metrics: bool = False
    collect_plex_metrics: bool = True
    plex_process_pid: int | None = Field(default=None, ge=1)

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
