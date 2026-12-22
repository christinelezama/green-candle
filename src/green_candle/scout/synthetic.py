"""A deterministic imitation of the Polymarket US public gateway, for tests and the demo.

Everything it returns is invented. It is stored under the source name "synthetic" so that it can
never be mistaken for market data, and it can never support a claim about profit.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx

from green_candle.timeutil import iso

OPEN_PRICE = {"BTC": "50000.00", "ETH": "2000.00", "SOL": "60.0000", "XRP": "0.7400"}


class ManualClock:
    """Time that moves only when told to."""

    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)

    def monotonic(self) -> float:
        return (self.now - datetime(2026, 1, 1, tzinfo=UTC)).total_seconds()


class SyntheticExchange:
    def __init__(self, clock: ManualClock, missing_series: tuple[str, ...] = ()) -> None:
        self.clock = clock
        self.missing_series = missing_series
        self.calls: Counter[str] = Counter()

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path, query = request.url.path, request.url.params
        if path == "/v1/series":
            slug = query["slug"]
            found = [] if slug in self.missing_series else [{"id": slug, "slug": slug}]
            return self._json("series", {"series": found})
        if path == "/v1/events":
            markets = self._open_markets(query["seriesId"]) if query["offset"] == "0" else []
            return self._json("events", {"events": [{"markets": [m]} for m in markets]})
        slug = path.split("/")[4] if "/slug/" in path else path.split("/")[3]
        if path.endswith("/book"):
            return self._json("book", self._book(slug))
        if path.endswith("/settlement"):
            if self.clock() < _window(slug)[2] + timedelta(seconds=30):
                return self._json("settlement", {"message": "not settled"}, 404)
            return self._json("settlement", {"slug": slug, "settlement": int(self._up(slug))})
        return self._json("market", {"market": self._market(slug)})

    def _json(self, name: str, body: dict, status: int = 200) -> httpx.Response:
        self.calls[name] += 1
        date = self.clock().strftime("%a, %d %b %Y %H:%M:%S GMT")
        return httpx.Response(status, text=json.dumps(body), headers={"date": date})

    def _open_markets(self, series: str) -> list[dict]:
        _, _, frame = series.split("-")
        seconds = int(frame[:-1]) * 60
        epoch = int(self.clock().timestamp()) // seconds * seconds
        starts = [datetime.fromtimestamp(epoch + i * seconds, UTC) for i in range(3)]
        return [self._market(f"{series}-{s:%Y-%m-%d-%H%M}z") for s in starts]

    def _market(self, slug: str) -> dict:
        asset, start, end = _window(slug)
        now, places = self.clock(), len(OPEN_PRICE[asset].split(".")[1])
        begun = now >= start + timedelta(seconds=5)
        settled = now >= end + timedelta(seconds=30)
        step = Decimal(1).scaleb(-places) * (1 if self._up(slug) else -1)
        close = str(Decimal(OPEN_PRICE[asset]) + step)
        price = {"value": OPEN_PRICE[asset], "currency": "USD"}
        return {
            "id": slug,
            "slug": slug,
            "description": f"SYNTHETIC. {asset} up or down, window starting {start:%B %d, %H:%M}.",
            "status": "MARKET_STATUS_RESOLVED" if settled else "MARKET_STATUS_OPEN",
            "orderPriceMinTickSize": 0.01,
            "minimumTradeQty": 0.01,
            "feeCoefficient": 0.0695,
            "assetPriceTerms": {
                "marketType": "UP_DOWN",
                "asset": {"assetClass": "CRYPTO", "symbol": asset.lower()},
                "indexSymbol": "BRTI" if asset == "BTC" else f"{asset}USD_RTI",
                "windowStart": iso(start),
                "windowEnd": iso(end),
                "priceToBeat": price if begun else None,
                "settlementPrice": {"value": close, "currency": "USD"} if settled else None,
                "priceDecimals": places,
            },
        }

    def _book(self, slug: str) -> dict:
        mid = 30 + _number(slug, self.clock().isoformat()) % 40

        def level(cents: int, size: int) -> dict:
            return {"px": {"value": f"{cents / 100:.2f}", "currency": "USD"}, "qty": str(size)}

        return {
            "marketData": {
                "marketSlug": slug,
                "bids": [level(mid - 1 - i, 100 + 10 * i) for i in range(3)],
                "offers": [level(mid + 1 + i, 90 + 10 * i) for i in range(3)],
                "state": "MARKET_STATE_OPEN",
                "transactTime": iso(self.clock() - timedelta(milliseconds=50)),
            }
        }

    @staticmethod
    def _up(slug: str) -> bool:
        return _number(slug) % 2 == 0


def _window(slug: str) -> tuple[str, datetime, datetime]:
    asset, _, frame, stamp = slug.split("-", 3)
    start = datetime.strptime(stamp, "%Y-%m-%d-%H%Mz").replace(tzinfo=UTC)
    return asset.upper(), start, start + timedelta(minutes=int(frame[:-1]))


def _number(*parts: str) -> int:
    return int(hashlib.sha256("|".join(parts).encode()).hexdigest()[:12], 16)
