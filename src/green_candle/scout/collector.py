"""One collection cycle: discover, record books, fetch results.

Order of writes: raw file first, then the cursor. A crash repeats work and never loses it.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from green_candle.config import Settings
from green_candle.errors import GreenCandleError, RateLimited, SourceUnavailable
from green_candle.permissions import PermissionRegister, Use
from green_candle.records import CleanRow, Problem, RawRecord
from green_candle.scout.http import ReadOnlyClient
from green_candle.scout.polymarket_us import PolymarketUSNormalizer, PolymarketUSSource
from green_candle.timeutil import iso, parse_utc
from green_candle.vault.store import Vault

log = logging.getLogger(__name__)

TRACKED = "tracked_markets"
DISCOVERED = "last_discovery"
OPENS_EARLY = timedelta(seconds=90)  # documented: trading opens about 90 s before the window
GIVE_UP_AFTER = timedelta(hours=24)  # stop polling for a result, and report it


@dataclass
class CycleResult:
    records: int = 0
    errors: int = 0
    discovered: int = 0
    settled: int = 0
    rate_limited: bool = False
    unavailable_series: list[str] = field(default_factory=list)


class Collector:
    def __init__(
        self,
        vault: Vault,
        register: PermissionRegister,
        settings: Settings,
        make_client: Callable[..., ReadOnlyClient] = ReadOnlyClient,
        *,
        source_id: str | None = None,
        **client_options: object,
    ) -> None:
        self.source_id = source_id or settings.scout.source_id
        # The gate comes first. Without a permit there is no client, so no connection.
        self.permit = register.require(self.source_id, Use.COLLECT, Use.STORE)
        self.vault, self.settings = vault, settings
        self.client = make_client(
            self.source_id,
            self.permit,
            settings.http,
            requests_per_second=settings.scout.requests_per_second,
            clock=vault.clock,
            **client_options,
        )
        self.source = PolymarketUSSource(self.client)
        self.normalizer = PolymarketUSNormalizer(self.source_id)
        saved = vault.state.cursor(self.source_id, TRACKED)
        self.tracked: dict[str, dict[str, str]] = json.loads(saved) if saved else {}

    def run_cycle(self) -> CycleResult:
        result = CycleResult()
        try:
            if self._discovery_due():
                self._discover(result)
            for slug, info in list(self.tracked.items()):
                self._follow(slug, info, result)
        except RateLimited as exc:
            # Already recorded. Leave the rest for the next cycle instead of pressing on.
            result.rate_limited = True
            log.warning("cycle stopped early", extra={"reason": str(exc)})
        self._save_tracked()
        return result

    def _discovery_due(self) -> bool:
        last = self.vault.state.cursor(self.source_id, DISCOVERED)
        return last is None or self.vault.clock() - parse_utc(last) >= timedelta(minutes=1)

    def _save_tracked(self) -> None:
        text = json.dumps(self.tracked, sort_keys=True)
        self.vault.state.set_cursor(self.source_id, TRACKED, text, self.vault.clock())

    def _discover(self, result: CycleResult) -> None:
        for asset in self.settings.scout.assets:
            for timeframe in self.settings.scout.timeframes_s:
                pages = self.source.discover_markets(asset, timeframe)
                records = self._record("discovery", pages, result)
                for record in records or []:
                    self._track(record, result)
        # Also after a failure, which is already recorded: try again next minute, not next cycle.
        now = self.vault.clock()
        self.vault.state.set_cursor(self.source_id, DISCOVERED, iso(now), now)

    def _track(self, record: RawRecord, result: CycleResult) -> None:
        for item in self._parsed(record):
            if isinstance(item, Problem):
                if item.check_name == "series_not_found":
                    result.unavailable_series.append(record.context["series"])
                continue
            v = item.values
            if item.table != "market_versions" or v["native_id"] in self.tracked:
                continue
            if v["close_at"] + GIVE_UP_AFTER < self.vault.clock():
                continue
            self.tracked[v["native_id"]] = {
                "asset": v["asset_id"],
                "timeframe_s": str(v["timeframe_seconds"]),
                "open_at": iso(v["open_at"]),
                "close_at": iso(v["close_at"]),
            }
            result.discovered += 1

    def _follow(self, slug: str, info: dict[str, str], result: CycleResult) -> None:
        now = self.vault.clock()
        opens, closes = parse_utc(info["open_at"]), parse_utc(info["close_at"])
        context = {"asset": info["asset"], "timeframe_s": info["timeframe_s"]}
        if opens - OPENS_EARLY <= now < closes:
            self._record("book", self._one(self.source.fetch_orderbook, slug, context), result)
        elif now >= closes:
            pages = self._one(self.source.fetch_settlement, slug, context)
            answers = self._record("settlement", pages, result)
            if answers and any(isinstance(i, CleanRow) for i in self._parsed(answers[0])):
                # Fetch the market once more, for its published opening and closing averages.
                final = self._one(self.source.fetch_market, slug, context)
                if self._record("market", final, result):
                    del self.tracked[slug]
                    result.settled += 1
                    return
            if now - closes > GIVE_UP_AFTER:
                problem = Problem(
                    "missing_settlement",
                    "no result 24 hours after the close",
                    "error",
                    "settlements",
                    f"{self.source_id}:{slug}",
                )
                self.vault.state.add_problem(self.source_id, problem, now, start=closes, end=now)
                del self.tracked[slug]

    @staticmethod
    def _one(
        fetch: Callable[[str, dict[str, str]], RawRecord], slug: str, context: dict[str, str]
    ) -> Iterable[RawRecord]:
        yield fetch(slug, context)

    def _parsed(self, record: RawRecord) -> list[CleanRow | Problem]:
        try:
            return list(self.normalizer.to_rows(record))
        except GreenCandleError as exc:
            return [Problem("invalid_record", str(exc))]

    def _record(
        self, stream: str, records: Iterable[RawRecord], result: CycleResult
    ) -> list[RawRecord] | None:
        """Store each response before using it. None means that the source failed."""
        state, stored = self.vault.state, []
        try:
            for record in records:
                self.vault.store(self.permit, [record])
                stored.append(record)
                result.records += 1
                self._check_clock(record)
                pending = record.stream == "settlement" and record.status == 404
                if record.status == 200 or pending:
                    state.record_success(self.source_id, stream, record.received_at)
                else:
                    self._failed(stream, f"HTTP {record.status} from {record.url}", result)
                    return None
        except SourceUnavailable as exc:
            self._failed(stream, str(exc), result)
            if isinstance(exc, RateLimited):
                raise
            return None
        return stored

    def _failed(self, stream: str, reason: str, result: CycleResult) -> None:
        result.errors += 1
        self.vault.state.record_error(self.source_id, stream, self.vault.clock(), reason)
        log.error("source error", extra={"stream": stream, "reason": reason})

    def _check_clock(self, record: RawRecord) -> None:
        if "server_date" not in record.context:
            return
        offset = (record.received_at - parse_utc(record.context["server_date"])).total_seconds()
        if abs(offset) > self.settings.sentinel.max_clock_skew_s:
            hour: datetime = record.received_at.replace(minute=0, second=0, microsecond=0)
            problem = Problem("clock_offset", "local and exchange clocks disagree", "error")
            self.vault.state.add_problem(self.source_id, problem, record.received_at, start=hour)
            log.error("clock offset", extra={"offset_s": offset})
