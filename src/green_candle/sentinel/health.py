"""Is the data fresh and complete enough to use? No answer counts as no."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from green_candle.config import SentinelSettings
from green_candle.timeutil import ensure_utc, iso, parse_utc
from green_candle.vault.state import State


class Level(StrEnum):
    OK = "ok"
    STALE = "stale"
    MISSING = "missing"
    ERRORS = "errors"
    CLOCK = "clock"
    DISK = "disk"


@dataclass(frozen=True)
class Check:
    name: str
    level: Level
    detail: str


@dataclass(frozen=True)
class HealthReport:
    at: datetime
    checks: tuple[Check, ...]

    @property
    def usable(self) -> bool:
        """True only when something was checked and every check passed."""
        return bool(self.checks) and all(c.level is Level.OK for c in self.checks)


def freshness(
    last: datetime | None, now: datetime, max_age_s: float, max_skew_s: float
) -> tuple[Level, str]:
    if last is None:
        return Level.MISSING, "nothing received yet"
    age = (ensure_utc(now) - ensure_utc(last)).total_seconds()
    if age < -max_skew_s:
        return Level.CLOCK, f"last data is {-age:.1f} s in the future"
    if age > max_age_s:
        return Level.STALE, f"last data is {age:.1f} s old, limit {max_age_s:g} s"
    return Level.OK, f"{max(age, 0):.1f} s old"


def evaluate(
    state: State,
    source_id: str,
    max_age_s: Mapping[str, float],
    settings: SentinelSettings,
    now: datetime,
    *,
    free_gb: float,
    min_free_gb: float,
) -> HealthReport:
    """max_age_s lists the streams that must be alive, with the greatest age allowed for each."""
    beats = {
        r["stream"]: r
        for r in state.db.execute("SELECT * FROM heartbeats WHERE source_id = ?", (source_id,))
    }
    checks = []
    for stream, limit in max_age_s.items():
        beat = beats.get(stream)
        last = parse_utc(beat["last_success_at"]) if beat and beat["last_success_at"] else None
        checks.append(Check(stream, *freshness(last, now, limit, settings.max_clock_skew_s)))
    since = iso(now - timedelta(minutes=15))
    received, errors = state.db.execute(
        "SELECT coalesce(sum(received), 0), coalesce(sum(errors), 0) FROM ingestion_health "
        "WHERE source_id = ? AND minute_at >= ?",
        (source_id, since),
    ).fetchone()
    total = received + errors
    rate = errors / total if total else 1.0
    level = Level.OK if total and rate <= settings.max_error_rate else Level.ERRORS
    checks.append(Check("error_rate", level, f"{errors} of {total} requests in 15 minutes"))
    level = Level.OK if free_gb >= min_free_gb else Level.DISK
    checks.append(Check("disk", level, f"{free_gb:.1f} GB free, minimum {min_free_gb:g}"))
    return HealthReport(now, tuple(checks))
