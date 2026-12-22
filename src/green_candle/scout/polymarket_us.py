"""Polymarket US adapter: public gateway requests, and the parser for their responses.

Written from the official documentation. It has not yet met a live response, so any field that
differs from the documentation becomes a recorded problem rather than a guess.

Not here, because the public API does not offer them: a trade tape (WebSocket only, needs a key)
and any form of order entry.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from green_candle.errors import InvalidRecord, SourceUnavailable
from green_candle.records import (
    CleanRow,
    Problem,
    RawRecord,
    parse_json,
    stable_hash,
    to_decimal,
)
from green_candle.scout.http import ReadOnlyClient
from green_candle.timeutil import from_epoch, iso, parse_utc

TIMEFRAMES = {300: "5m", 900: "15m"}
PAGE = 100
MAX_PAGES = 20
RULES_URL = "https://docs.polymarket.us/faqs/crypto-faqs"

_STATUS = {
    "OPEN": "open",
    "CLOSED": "closed",
    "RESOLVING": "determined",
    "RESOLVED": "settled",
    "HALTED": "paused",
}
_CHANGING_WORDS = re.compile(
    r"\d+|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b"
    r"|\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|\b[ap]\.?m\b\.?",
    re.IGNORECASE,
)


def series_slug(asset: str, timeframe_s: int) -> str:
    """Only btc-updown-15m is documented. The other names follow its pattern (ASSUMPTION),
    and discovery reports a series that does not exist instead of inventing it."""
    return f"{asset.lower()}-updown-{TIMEFRAMES[timeframe_s]}"


class PolymarketUSSource:
    def __init__(self, client: ReadOnlyClient) -> None:
        self.client = client
        self.source_id = client.source_id

    def discover_markets(self, asset: str, timeframe_s: int) -> Iterator[RawRecord]:
        """Yield the series lookup, then each page of its open events."""
        slug = series_slug(asset, timeframe_s)
        context = {"asset": asset, "timeframe_s": str(timeframe_s), "series": slug}
        found = self.client.get("series", "/v1/series", {"slug": slug, "limit": PAGE}, context)
        yield found
        series_id = find_series_id(found, slug)
        if series_id is None:
            return
        for page in range(MAX_PAGES):
            record = self.client.get(
                "events",
                "/v1/events",
                {
                    "seriesId": series_id,
                    "active": "true",
                    "closed": "false",
                    "limit": PAGE,
                    "offset": page * PAGE,
                },
                {**context, "page": str(page)},
            )
            yield record
            if record.status != 200 or len(_list(parse_json(record.text()), "events")) < PAGE:
                return
        raise SourceUnavailable(f"{slug}: more than {MAX_PAGES} pages of open events")

    def fetch_market(self, native_id: str, context: dict[str, str] | None = None) -> RawRecord:
        path = f"/v1/market/slug/{native_id}"
        return self.client.get("market", path, context={**(context or {}), "slug": native_id})

    def fetch_orderbook(self, native_id: str, context: dict[str, str] | None = None) -> RawRecord:
        path = f"/v1/markets/{native_id}/book"
        return self.client.get("book", path, context={**(context or {}), "slug": native_id})

    def fetch_settlement(self, native_id: str, context: dict[str, str] | None = None) -> RawRecord:
        """404 means "not settled yet"."""
        path = f"/v1/markets/{native_id}/settlement"
        return self.client.get("settlement", path, context={**(context or {}), "slug": native_id})

    def fetch_trades(self, cursor: str | None) -> tuple[list[RawRecord], str | None]:
        raise SourceUnavailable("Polymarket US has no public trade endpoint. See Time and Sales")

    def fetch_reference_prices(self, asset: str, start: datetime, end: datetime) -> RawRecord:
        """One-second candles of the settlement index, at most an hour at a time."""
        if not timedelta(0) < end - start <= timedelta(hours=1):
            raise ValueError("ask for more than zero and at most one hour")
        params = {
            "assets": f"crypto:{asset.lower()}",
            "from": int(start.timestamp()),
            "to": int(end.timestamp()),
            "bucket": "ASSET_PRICE_BUCKET_1S",
        }
        context = {"asset": asset, "bucket_s": "1"}
        return self.client.get("reference", "/v1/asset-prices/history", params, context)


def find_series_id(record: RawRecord, slug: str) -> str | None:
    if record.status != 200:
        return None
    for series in _list(parse_json(record.text()), "series"):
        if isinstance(series, dict) and series.get("slug") == slug and series.get("id"):
            return str(series["id"])
    return None


class PolymarketUSNormalizer:
    version = 1

    def __init__(self, source_id: str = "polymarket_us") -> None:
        self.source_id = source_id

    def to_rows(self, record: RawRecord) -> Iterable[CleanRow | Problem]:
        if record.status == 404 and record.stream == "settlement":
            return
        if record.status != 200:
            yield Problem("http_status", f"{record.stream}: HTTP {record.status}")
            return
        body = parse_json(record.text())
        if record.stream == "series":
            slug = record.context.get("series", "")
            if find_series_id(record, slug) is None:
                yield Problem("series_not_found", f"no series named {slug}", "warning")
        elif record.stream == "events":
            for event in _list(body, "events"):
                for market in _list(event, "markets"):
                    yield from self._market_or_problem(market, record)
        elif record.stream == "market":
            yield from self._market_or_problem(_dict(body, "market"), record)
        elif record.stream == "book":
            yield self._book(_dict(body, "marketData"), record)
        elif record.stream == "settlement":
            yield self._settlement(body, record)
        elif record.stream == "reference":
            yield from self._reference(body, record)
        else:
            raise InvalidRecord(f"unknown stream {record.stream}")

    def _market_id(self, slug: str) -> str:
        return f"{self.source_id}:{slug}"

    def _market_or_problem(self, m: Any, record: RawRecord) -> list[CleanRow | Problem]:
        """One bad market on a page must not discard the others."""
        try:
            return list(self._market(m, record))
        except InvalidRecord as exc:
            slug = m.get("slug") if isinstance(m, dict) else None
            market_id = self._market_id(slug) if isinstance(slug, str) else None
            return [Problem("invalid_market", str(exc), "error", "market_versions", market_id)]

    def _market(self, m: Any, record: RawRecord) -> Iterator[CleanRow | Problem]:
        slug = _text(m, "slug")
        market_id = self._market_id(slug)
        terms = _dict(m, "assetPriceTerms")
        if not _text(terms, "marketType").endswith("UP_DOWN"):
            raise InvalidRecord(f"{slug} is not an Up/Down market")
        asset = _text(_dict(terms, "asset"), "symbol").upper()
        opens, closes = (parse_utc(_text(terms, k)) for k in ("windowStart", "windowEnd"))
        seconds = int((closes - opens).total_seconds())
        for name, seen in (("asset", asset), ("timeframe_s", str(seconds))):
            if record.context.get(name, seen) != seen:
                raise InvalidRecord(f"{slug}: {name} is {seen}, not {record.context[name]}")

        fields: dict[str, Decimal | None] = {}
        for column, name in (
            ("tick_size", "orderPriceMinTickSize"),
            ("min_size", "minimumTradeQty"),
            ("fee_coefficient", "feeCoefficient"),
        ):
            value = m.get(name)
            fields[column] = None if value is None else to_decimal(value, name)
            if value is None:
                detail = f"{name} is missing. Stored as unknown"
                yield Problem("missing_field", detail, "warning", "market_versions", market_id)

        native = str(m.get("status") or "")
        status = _STATUS.get(native.rsplit("_", 1)[-1], "unknown")
        if status == "unknown":
            detail = f"unrecognised status {native!r}"
            yield Problem("unknown_status", detail, "warning", "market_versions", market_id)

        rule = self._rule(m, terms, asset, seconds)
        values = {
            "native_id": slug,
            "asset_id": asset,
            "series_native_id": rule["series_native_id"],
            "rule_id": rule["rule_id"],
            "timeframe_seconds": seconds,
            "open_at": opens,
            "close_at": closes,
            "strike": _optional_amount(terms, "priceToBeat"),
            "close_reference": _optional_amount(terms, "settlementPrice"),
            "status": status,
            "native_status": native or None,
            "expiry_group": iso(closes),
            **fields,
        }
        canonical = {
            k: str(v.normalize()) if isinstance(v, Decimal) else str(v) for k, v in values.items()
        }
        yield CleanRow("contract_rules", rule)
        yield CleanRow(
            "market_versions",
            {
                "market_id": market_id,
                "exchange_id": self.source_id,
                "content_hash": stable_hash(canonical),
                **values,
            },
        )

    def _rule(self, m: Any, terms: Any, asset: str, seconds: int) -> dict[str, Any]:
        """A new wording, index or precision gives a new rule_id. Dates and numbers do not."""
        # The official page describes Bitcoin only. Other coins stay unverified until we read
        # their own contract terms.
        documented = asset == "BTC"
        index = str(terms.get("indexSymbol") or "") or None
        decimals = terms.get("priceDecimals")
        if decimals is not None and (isinstance(decimals, bool) or not isinstance(decimals, int)):
            raise InvalidRecord("priceDecimals is not an integer")
        template = _CHANGING_WORDS.sub("#", str(m.get("description") or "")).strip()
        rule = {
            "exchange_id": self.source_id,
            "series_native_id": f"{asset.lower()}-updown-{TIMEFRAMES.get(seconds, f'{seconds}s')}",
            "reference_source": "cf_benchmarks" if index else "unknown",
            "reference_symbol": index,
            "method": "avg_60x1s" if documented else "unverified",
            "window_seconds": 60 if documented else None,
            "rounding_decimals": decimals,
            "tie_outcome": "yes" if documented else "unknown",
            "rule_text": template or "not provided",
            "source_url": RULES_URL,
        }
        return {"rule_id": stable_hash(rule), **rule}

    def _book(self, data: Any, record: RawRecord) -> CleanRow:
        slug = _requested_slug(record, _text(data, "marketSlug"))
        levels, best = [], {}
        for name, side, better in (("bids", "bid", max), ("offers", "offer", min)):
            prices: dict[Decimal, Decimal] = {}
            for level in _list(data, name):
                price = _amount(level, "px")
                size = to_decimal(_get(level, "qty"), "qty")
                if not 0 <= price <= 1 or size <= 0 or price in prices:
                    raise InvalidRecord(f"{slug}: impossible {side} level {price} x {size}")
                prices[price] = size
                levels.append({"side": side, "price": price, "size": size})
            if prices:
                top = better(prices)
                best[side] = (top, prices[top])
        bid, ask = best.get("bid"), best.get("offer")
        if bid and ask:
            state = "crossed" if bid[0] >= ask[0] else "two_sided"
        else:
            state = "one_sided" if bid or ask else "empty"
        event = data.get("transactTime")
        return CleanRow(
            "orderbook_snapshots",
            {
                "snapshot_id": stable_hash(
                    self.source_id, slug, iso(record.received_at), record.body_sha256
                ),
                "exchange_id": self.source_id,
                "market_id": self._market_id(slug),
                "asset_id": _context(record, "asset"),
                "event_at": parse_utc(event) if event else None,
                "book_model": "yes_bids_offers",  # one book, always priced on the YES side
                "levels": levels,
                "yes_bid": bid[0] if bid else None,
                "yes_bid_size": bid[1] if bid else None,
                "yes_ask": ask[0] if ask else None,
                "yes_ask_size": ask[1] if ask else None,
                "book_state": state,
                "native_state": data.get("state"),
            },
        )

    def _settlement(self, body: Any, record: RawRecord) -> CleanRow:
        slug = _requested_slug(record, _text(body, "slug"))
        payout = to_decimal(_get(body, "settlement"), "settlement")
        if payout not in (0, 1):
            raise InvalidRecord(f"{slug}: settlement {payout} is neither 0 nor 1. Needs review")
        outcome = "yes" if payout == 1 else "no"
        return CleanRow(
            "settlements",
            {
                "market_id": self._market_id(slug),
                "exchange_id": self.source_id,
                "outcome": outcome,
                "payout_yes": payout,
                "content_hash": stable_hash(outcome),
            },
        )

    def _reference(self, body: Any, record: RawRecord) -> Iterator[CleanRow]:
        asset, bucket = _context(record, "asset"), int(_context(record, "bucket_s"))
        wanted = [
            s for s in _list(body, "series") if _dict(s, "asset").get("symbol") == asset.lower()
        ]
        if len(wanted) != 1:
            raise InvalidRecord(f"expected one {asset} series, found {len(wanted)}")
        for candle in _list(wanted[0], "candles"):
            start = from_epoch(int(_get(candle, "timestamp")), "s")
            if start + timedelta(seconds=bucket) > record.received_at:
                continue  # still forming: its values would change
            ticks = _get(candle, "tickCount")
            yield CleanRow(
                "reference_prices",
                {
                    "exchange_id": self.source_id,
                    "symbol": f"crypto:{asset.lower()}",
                    "asset_id": asset,
                    "event_at": start,
                    "interval_seconds": bucket,
                    **{k: to_decimal(_get(candle, k), k) for k in ("open", "high", "low", "close")},
                    "tick_count": ticks,
                    "is_gap_filled": ticks == 0,
                    "is_settlement_source": True,
                },
            )


def _get(data: Any, key: str) -> Any:
    if not isinstance(data, dict) or data.get(key) is None:
        raise InvalidRecord(f"required field {key} is missing")
    return data[key]


def _text(data: Any, key: str) -> str:
    value = _get(data, key)
    if not isinstance(value, str) or not value:
        raise InvalidRecord(f"{key} is not text")
    return value


def _dict(data: Any, key: str) -> dict[str, Any]:
    value = _get(data, key)
    if not isinstance(value, dict):
        raise InvalidRecord(f"{key} is not an object")
    return value


def _list(data: Any, key: str) -> list[Any]:
    value = _get(data, key)
    if not isinstance(value, list):
        raise InvalidRecord(f"{key} is not a list")
    return value


def _amount(data: Any, key: str) -> Decimal:
    amount = _dict(data, key)
    if amount.get("currency", "USD") != "USD":
        raise InvalidRecord(f"{key} is not in USD")
    return to_decimal(_get(amount, "value"), key)


def _optional_amount(data: dict[str, Any], key: str) -> Decimal | None:
    return None if data.get(key) is None else _amount(data, key)


def _context(record: RawRecord, key: str) -> str:
    if key not in record.context:
        raise InvalidRecord(f"record has no {key} in its context")
    return record.context[key]


def _requested_slug(record: RawRecord, answered: str) -> str:
    asked = _context(record, "slug")
    if asked != answered:
        raise InvalidRecord(f"asked for {asked}, received {answered}")
    return answered
