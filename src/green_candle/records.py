"""Record types shared by SCOUT and VAULT. Exchange details stay in the adapters."""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

from green_candle.errors import InvalidRecord
from green_candle.timeutil import iso, parse_utc

ENVELOPE_VERSION = 1

# How we know when a record could first have been known. "unknown" can never enter a simulation.
AVAILABILITY_LIVE = "live_receive"  # our own clock, when the response arrived
AVAILABILITY_RECORDER = "recorder_receive"  # a dataset's own receive timestamp
AVAILABILITY_ASSUMED = "assumed_delay"  # event time plus a stated delay. Opt-in when reading
AVAILABILITY_UNKNOWN = "unknown"  # downloaded history without one


def to_decimal(value: object, name: str = "value") -> Decimal:
    """Accept Decimal, int and numeric text. A float has already lost precision, so refuse it."""
    if isinstance(value, bool | float) or not isinstance(value, Decimal | int | str):
        raise InvalidRecord(f"{name} must be a decimal string, got {type(value).__name__}")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise InvalidRecord(f"{name} is not a number: {value!r}") from exc
    if not number.is_finite():
        raise InvalidRecord(f"{name} is not finite: {value!r}")
    return number


def parse_json(text: str) -> Any:
    """Parse JSON keeping every number exact. NaN and Infinity are errors."""

    def reject(token: str) -> None:
        raise InvalidRecord(f"JSON contains {token}")

    try:
        return json.loads(text, parse_float=Decimal, parse_constant=reject)
    except json.JSONDecodeError as exc:
        raise InvalidRecord(f"response is not JSON: {exc}") from exc


def stable_hash(*parts: object) -> str:
    text = json.dumps(parts, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass(frozen=True)
class RawRecord:
    """One response exactly as received, plus where and when it came from."""

    source_id: str
    stream: str
    url: str
    status: int
    body: bytes
    requested_at: datetime
    received_at: datetime
    context: dict[str, str] = field(default_factory=dict)
    collection_mode: str = "live"  # live, backfill or dataset

    @property
    def body_sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()

    def text(self) -> str:
        try:
            return self.body.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise InvalidRecord("body is not UTF-8") from exc

    def to_line(self) -> bytes:
        try:
            body, encoding = self.body.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            body, encoding = base64.b64encode(self.body).decode("ascii"), "base64"
        envelope = {
            "v": ENVELOPE_VERSION,
            "source_id": self.source_id,
            "stream": self.stream,
            "url": self.url,
            "status": self.status,
            "requested_at": iso(self.requested_at),
            "received_at": iso(self.received_at),
            "context": self.context,
            "collection_mode": self.collection_mode,
            "encoding": encoding,
            "body_sha256": self.body_sha256,
            "body": body,
        }
        return json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"

    @classmethod
    def from_line(cls, line: bytes) -> RawRecord:
        try:
            e = json.loads(line)
            if e["v"] != ENVELOPE_VERSION:
                raise InvalidRecord(f"unknown envelope version {e['v']}")
            body = (
                base64.b64decode(e["body"], validate=True)
                if e["encoding"] == "base64"
                else e["body"].encode()
            )
            record = cls(
                e["source_id"],
                e["stream"],
                e["url"],
                e["status"],
                body,
                parse_utc(e["requested_at"]),
                parse_utc(e["received_at"]),
                e["context"],
                e["collection_mode"],
            )
            expected = e["body_sha256"]
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise InvalidRecord(f"damaged raw line: {exc}") from exc
        if record.body_sha256 != expected:
            raise InvalidRecord("raw line body does not match its checksum")
        return record


@dataclass(frozen=True)
class CleanRow:
    """One typed row bound for a clean table. VAULT adds provenance and checks the schema."""

    table: str
    values: dict[str, Any]


@dataclass(frozen=True)
class Problem:
    """Something that could not become a valid row. It is stored, never dropped."""

    check_name: str
    detail: str
    severity: str = "error"
    table: str = ""
    market_id: str | None = None


class Normalizer(Protocol):
    """Raw to clean. Pure and repeatable: no clock, no network, no files."""

    source_id: str
    version: int

    def to_rows(self, record: RawRecord) -> Iterable[CleanRow | Problem]: ...


class MarketDataSource(Protocol):
    """Read-only by design. There is no order method, and there never will be one here."""

    source_id: str

    def discover_markets(self, asset: str, timeframe_s: int) -> Iterator[RawRecord]: ...

    def fetch_market(self, native_id: str) -> RawRecord: ...

    def fetch_orderbook(self, native_id: str) -> RawRecord: ...

    def fetch_settlement(self, native_id: str) -> RawRecord: ...

    def fetch_trades(self, cursor: str | None) -> tuple[list[RawRecord], str | None]: ...

    def fetch_reference_prices(self, asset: str, start: datetime, end: datetime) -> RawRecord: ...
