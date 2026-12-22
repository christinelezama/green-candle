"""UTC time handling. Naive datetimes are rejected everywhere."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from green_candle.errors import InvalidRecord

Clock = Callable[[], datetime]

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_FRACTION = re.compile(r"\.(\d+)")


def utc_now() -> datetime:
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    """Return the same instant in UTC. A datetime without a zone is an error, not a guess."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidRecord(f"timestamp has no time zone: {value.isoformat()}")
    return value.astimezone(UTC)


def parse_utc(text: str) -> datetime:
    """Parse an ISO 8601 timestamp that states its zone. Digits past microseconds are cut."""
    if not isinstance(text, str) or not text.strip():
        raise InvalidRecord("timestamp is missing")
    trimmed = _FRACTION.sub(lambda m: "." + m.group(1)[:6].ljust(6, "0"), text.strip())
    try:
        return ensure_utc(datetime.fromisoformat(trimmed))
    except ValueError as exc:
        raise InvalidRecord(f"timestamp is not ISO 8601: {text!r}") from exc


def from_epoch(value: int, unit: str) -> datetime:
    """Convert integer epoch time without passing through a float."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidRecord(f"epoch time must be an integer: {value!r}")
    micros = {"s": 1_000_000, "ms": 1_000, "us": 1}[unit]
    return _EPOCH + timedelta(microseconds=value * micros)


def iso(value: datetime) -> str:
    """Fixed-width UTC text, so that text order equals time order."""
    return ensure_utc(value).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
