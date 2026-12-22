"""Settings. Strict: a missing file, wrong type or unknown key stops the program."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from green_candle.errors import ConfigError

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class StorageSettings(_Strict):
    data_dir: Path
    min_free_gb: float = Field(gt=0)
    rotate_seconds: int = Field(gt=0, le=3600)
    rotate_bytes: int = Field(gt=0)


class HttpSettings(_Strict):
    connect_timeout_s: float = Field(gt=0, le=60)
    read_timeout_s: float = Field(gt=0, le=60)
    max_attempts: int = Field(ge=1, le=3)
    backoff_base_s: float = Field(ge=1)
    backoff_max_s: float = Field(ge=1, le=3600)
    max_response_bytes: int = Field(gt=0, le=100_000_000)


class ScoutSettings(_Strict):
    source_id: Literal["polymarket_us"]
    assets: tuple[Literal["BTC", "ETH", "SOL", "XRP"], ...] = Field(min_length=1)
    timeframes_s: tuple[Literal[300, 900], ...] = Field(min_length=1)
    requests_per_second: float = Field(gt=0, le=10)  # Half the published limit, at most
    cycle_seconds: float = Field(ge=1)
    book_max_age_s: float = Field(gt=0)


class SentinelSettings(_Strict):
    heartbeat_max_age_s: float = Field(gt=0)
    discovery_max_age_s: float = Field(gt=0)
    max_error_rate: float = Field(ge=0, le=1)
    max_clock_skew_s: float = Field(gt=0)


class Settings(_Strict):
    storage: StorageSettings
    http: HttpSettings
    scout: ScoutSettings
    sentinel: SentinelSettings

    @model_validator(mode="after")
    def _backoff_order(self) -> Settings:
        if self.http.backoff_max_s < self.http.backoff_base_s:
            raise ValueError("backoff_max_s is below backoff_base_s")
        return self


def read_toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc


def load_settings(path: Path | None = None, *, root: Path = PROJECT_ROOT) -> Settings:
    path = path or root / "config" / "settings.toml"
    try:
        settings = Settings.model_validate(read_toml(path))
    except ValidationError as exc:
        raise ConfigError(f"invalid settings in {path}: {exc}") from exc
    if settings.storage.data_dir.is_absolute():
        return settings
    storage = settings.storage.model_copy(
        update={"data_dir": (root / settings.storage.data_dir).resolve()}
    )
    return settings.model_copy(update={"storage": storage})
