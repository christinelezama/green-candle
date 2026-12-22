"""The only file in the project that may open a network connection.

It sends GET requests, over HTTPS, to the hosts and paths listed below, with no credentials.
Everything else raises. tools/guard.py fails the build if another file imports a network library.
"""

from __future__ import annotations

import logging
import random
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

import httpx

from green_candle.config import HttpSettings
from green_candle.errors import EndpointRejected, RateLimited, SourceUnavailable
from green_candle.permissions import Permit, Use
from green_candle.records import RawRecord
from green_candle.timeutil import Clock, iso, utc_now

log = logging.getLogger(__name__)

_SLUG = r"[a-z0-9][a-z0-9._-]{0,199}"


@dataclass(frozen=True)
class Allowed:
    host: str
    paths: tuple[re.Pattern[str], ...]


_GATEWAY_PATHS = tuple(
    re.compile(p)
    for p in (
        r"/v1/series",
        r"/v1/events",
        r"/v1/markets",
        rf"/v1/market/slug/{_SLUG}",
        rf"/v1/markets/{_SLUG}/(?:book|bbo|settlement)",
        r"/v1/price-history",
        r"/v1/asset-prices/history",
    )
)

# api.polymarket.us is the trading host. It is not here, and must never be.
ALLOWLIST: Mapping[str, Allowed] = {
    "polymarket_us": Allowed("gateway.polymarket.us", _GATEWAY_PATHS),
    "synthetic": Allowed("synthetic.invalid", _GATEWAY_PATHS),  # .invalid never resolves
}

Params = Mapping[str, str | int | Sequence[str]]


class ReadOnlyClient:
    def __init__(
        self,
        source_id: str,
        permit: Permit,
        settings: HttpSettings,
        *,
        requests_per_second: float,
        transport: httpx.MockTransport | None = None,
        clock: Clock = utc_now,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        if Use.COLLECT not in permit.uses:
            permit.check(source_id, Use.PROBE)
        permit.check(source_id)
        if source_id not in ALLOWLIST:
            raise EndpointRejected(f"no endpoints are allowlisted for {source_id}")
        if transport is not None and not isinstance(transport, httpx.MockTransport):
            raise EndpointRejected("only a mock transport may replace the network")
        self.source_id = source_id
        self.settings = settings
        self._allowed = ALLOWLIST[source_id]
        self._interval = 1.0 / requests_per_second
        self._next_at = 0.0
        self._clock, self._sleep, self._monotonic = clock, sleep, monotonic
        self._jitter = jitter
        self._http = httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(settings.read_timeout_s, connect=settings.connect_timeout_s),
            follow_redirects=False,
            trust_env=False,  # ignores proxy variables and any stored .netrc login
            headers={"User-Agent": "read-only-research-client/0.2", "Accept": "application/json"},
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> ReadOnlyClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def check_path(self, path: str) -> None:
        if not any(p.fullmatch(path) for p in self._allowed.paths) or ".." in path:
            raise EndpointRejected(f"GET {path} is not allowlisted for {self.source_id}")

    def get(
        self,
        stream: str,
        path: str,
        params: Params | None = None,
        context: Mapping[str, str] | None = None,
    ) -> RawRecord:
        """Fetch once, with at most max_attempts tries. A 4xx answer is returned, not hidden."""
        self.check_path(path)
        url = f"https://{self._allowed.host}{path}"
        failure: SourceUnavailable = SourceUnavailable(f"{path}: not attempted")
        for attempt in range(1, self.settings.max_attempts + 1):
            self._wait_turn()
            requested_at = self._clock()
            retry_after = None
            try:
                status, headers, body = self._send(url, params)
            except httpx.RequestError as exc:
                failure = SourceUnavailable(f"{path}: {type(exc).__name__}")
            else:
                if 300 <= status < 400:
                    raise SourceUnavailable(f"{path}: unexpected redirect, HTTP {status}")
                if status != 429 and status < 500:
                    details = {**(context or {}), **_server_date(headers)}
                    full = str(httpx.URL(url, params=dict(params or {})))
                    return RawRecord(
                        self.source_id,
                        stream,
                        full,
                        status,
                        body,
                        requested_at,
                        self._clock(),
                        details,
                    )
                kind = RateLimited if status == 429 else SourceUnavailable
                failure = kind(f"{path}: HTTP {status}")
                retry_after = _retry_after(headers)
            delay = self._delay(attempt, retry_after)
            log.warning(
                "request failed",
                extra={"stream": stream, "attempt": attempt, "reason": str(failure)},
            )
            self._next_at = max(self._next_at, self._monotonic() + delay)
            if delay > self.settings.backoff_max_s:
                break  # told to stay away longer than we wait. The next call still honours it
        raise failure

    def _send(self, url: str, params: Params | None) -> tuple[int, httpx.Headers, bytes]:
        with self._http.stream("GET", url, params=dict(params or {})) as response:
            body = bytearray()
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > self.settings.max_response_bytes:
                    raise SourceUnavailable(f"{url}: response is larger than allowed")
            return response.status_code, response.headers, bytes(body)

    def _delay(self, attempt: int, retry_after: float | None) -> float:
        backoff = min(
            self.settings.backoff_max_s,
            self.settings.backoff_base_s * 2 ** (attempt - 1) * (1 + self._jitter()),
        )
        return max(backoff, retry_after or 0.0)

    def _wait_turn(self) -> None:
        wait = self._next_at - self._monotonic()
        if wait > self.settings.backoff_max_s:
            raise RateLimited(f"{self.source_id} asked for a pause. {wait:.0f} s remain")
        if wait > 0:
            self._sleep(wait)
        self._next_at = max(self._next_at, self._monotonic()) + self._interval


def _retry_after(headers: httpx.Headers) -> float | None:
    value = headers.get("retry-after", "")
    return float(value) if value.isascii() and value.isdigit() else None


def _server_date(headers: httpx.Headers) -> dict[str, str]:
    try:
        return {"server_date": iso(parsedate_to_datetime(headers["date"]))}
    except (KeyError, ValueError, TypeError):
        return {}
