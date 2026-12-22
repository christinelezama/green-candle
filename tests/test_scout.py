"""Mocked API behaviour: timeouts, rate limits, refused endpoints, collection and imports."""

from __future__ import annotations

import json
import zipfile
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from conftest import START
from helpers import make_collector

from green_candle.errors import (
    EndpointRejected,
    IntegrityError,
    InvalidRecord,
    PermissionBlocked,
    RateLimited,
    SourceUnavailable,
)
from green_candle.permissions import (
    PermissionRegister,
    SourceRule,
    Status,
    Use,
    UseRule,
)
from green_candle.scout.files import BinanceKlineNormalizer, TimeAndSalesNormalizer, import_file
from green_candle.scout.http import ALLOWLIST, ReadOnlyClient
from green_candle.scout.polymarket_us import PolymarketUSNormalizer, PolymarketUSSource
from green_candle.scout.synthetic import SyntheticExchange
from green_candle.sentinel.quality import observation_gaps, quality_problems
from green_candle.vault import catalog
from green_candle.vault.store import Vault

PATH = "/v1/markets/btc-updown-5m-x/book"


class Server:
    """Plays a list of answers, and repeats the last one."""

    def __init__(self, *answers) -> None:
        self.answers, self.requests = list(answers), []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def client_for(permit, settings, clock):
    waits: list[float] = []

    def build(*answers):
        server = Server(*answers)

        def sleep(seconds):
            waits.append(seconds)
            clock.advance(seconds)

        client = ReadOnlyClient(
            "synthetic",
            permit,
            settings.http,
            requests_per_second=2,
            transport=httpx.MockTransport(server),
            clock=clock,
            sleep=sleep,
            monotonic=clock.monotonic,
            jitter=lambda: 0.0,
        )
        return client, server, waits

    return build


def ok(body="{}", **headers):
    return httpx.Response(200, text=body, headers=headers)


@pytest.mark.parametrize(
    "error", [httpx.ConnectTimeout("t"), httpx.ReadTimeout("t"), httpx.ConnectError("c")]
)
def test_a_timeout_is_retried_then_reported(client_for, error):
    client, server, waits = client_for(error)
    with pytest.raises(SourceUnavailable, match=type(error).__name__):
        client.get("book", PATH)
    assert len(server.requests) == 3
    assert waits == [1.0, 2.0]


def test_recovery_after_a_timeout_returns_the_real_answer(client_for):
    client, server, _ = client_for(httpx.ReadTimeout("t"), ok('{"x": 1}'))
    record = client.get("book", PATH)
    assert (record.status, record.text(), len(server.requests)) == (200, '{"x": 1}', 2)
    assert record.requested_at > START  # the time of the attempt that worked


def test_429_waits_as_told_and_then_gives_up(client_for):
    client, server, waits = client_for(httpx.Response(429, headers={"retry-after": "7"}))
    with pytest.raises(RateLimited):
        client.get("book", PATH)
    assert len(server.requests) == 3
    assert waits == [7.0, 7.0]


def test_a_long_429_pause_is_honoured_by_later_calls(client_for, clock):
    client, server, waits = client_for(httpx.Response(429, headers={"retry-after": "600"}), ok())
    for _ in range(3):
        with pytest.raises(RateLimited):
            client.get("book", PATH)
    assert len(server.requests) == 1
    assert waits == []
    clock.advance(600)
    assert client.get("book", PATH).status == 200


def test_server_errors_are_retried_and_client_errors_are_returned(client_for):
    client, server, _ = client_for(httpx.Response(503), ok())
    assert client.get("book", PATH).status == 200
    assert len(server.requests) == 2
    client, server, _ = client_for(httpx.Response(404, text="none"))
    assert client.get("book", PATH).status == 404
    assert len(server.requests) == 1


def test_requests_are_spaced(client_for):
    client, _, waits = client_for(ok())
    for _ in range(4):
        client.get("book", PATH)
    assert waits == pytest.approx([0.5, 0.5, 0.5])


def test_redirects_and_oversized_answers_are_refused(client_for, settings):
    client, server, _ = client_for(httpx.Response(302, headers={"location": "https://example.com"}))
    with pytest.raises(SourceUnavailable, match="redirect"):
        client.get("book", PATH)
    assert len(server.requests) == 1
    client, _, _ = client_for(ok("x" * 100))
    client.settings = settings.http.model_copy(update={"max_response_bytes": 99})
    with pytest.raises(SourceUnavailable, match="larger"):
        client.get("book", PATH)


def test_every_request_is_a_get_without_credentials(client_for, monkeypatch, tmp_path):
    netrc = tmp_path / ".netrc"
    netrc.write_text("machine synthetic.invalid login me password hidden")
    monkeypatch.setenv("NETRC", str(netrc))
    client, server, _ = client_for(ok())
    client.get("book", PATH)
    request = server.requests[0]
    assert (request.method, request.url.scheme) == ("GET", "https")
    assert not {"authorization", "cookie", "x-api-key"} & set(request.headers)
    assert request.content == b""


@pytest.mark.parametrize(
    "path",
    [
        "/v1/orders",
        "/v1/order/preview",
        "/v1/portfolio/positions",
        "/v1/account/balances",
        "/v1/ws/markets",
        "/v1/rfqs",
        "/v1/markets/../orders/book",
        "/v1/markets/a/b/book",
        "/v1/markets/x/book?side=buy",
        "/v1/markets/x/book\n",
        "/v1/markets/%2e%2e/book",
        "//other.host/v1/markets",
        "https://api.polymarket.us/v1/markets",
        "",
    ],
)
def test_unlisted_endpoints_are_refused_before_any_request(client_for, path):
    client, server, _ = client_for(ok())
    with pytest.raises(EndpointRejected):
        client.get("book", path)
    assert server.requests == []


def test_the_trading_host_is_not_allowlisted():
    assert {a.host for a in ALLOWLIST.values()} == {"gateway.polymarket.us", "synthetic.invalid"}


def test_only_a_mock_may_replace_the_network(permit, settings):
    with pytest.raises(EndpointRejected):
        ReadOnlyClient(
            "synthetic",
            permit,
            settings.http,
            requests_per_second=1,
            transport=httpx.HTTPTransport(),
        )


# Permission gate


def test_no_real_source_may_be_collected_stored_or_modelled(register):
    """A deliberate tripwire. Granting a permission means changing this test in the same review."""
    for source in set(register.sources) - {"synthetic"}:
        for use in Use:
            assert register.status(source, use)[0] is not Status.GRANTED, (source, use)


@pytest.mark.parametrize("source", ["polymarket_us", "kalshi", "binance_vision", "nobody"])
def test_blocked_unknown_and_unlisted_sources_get_no_permit(register, source):
    with pytest.raises(PermissionBlocked):
        register.require(source, Use.COLLECT)
    with pytest.raises(PermissionBlocked):
        register.require("synthetic")


def test_a_permit_cannot_be_forged_or_reused(permit, settings):
    from green_candle.permissions import Permit

    with pytest.raises(PermissionBlocked):
        Permit("polymarket_us", frozenset(Use))
    with pytest.raises(PermissionBlocked):
        ReadOnlyClient("polymarket_us", permit, settings.http, requests_per_second=1)


def test_the_collector_is_refused_before_it_can_connect(tmp_path, clock, register, settings):
    from green_candle.scout.collector import Collector

    made = []
    with Vault(tmp_path, clock=clock) as vault, pytest.raises(PermissionBlocked):
        Collector(vault, register, settings, make_client=lambda *a, **k: made.append(a))
    assert made == []


# Collection


def test_a_full_cycle_records_books_results_and_no_problems(tmp_path, clock):
    exchange = SyntheticExchange(clock)
    with Vault(tmp_path, clock=clock) as vault:
        collector = make_collector(vault, clock, exchange.transport())
        for _ in range(24):
            result = collector.run_cycle()
            assert (result.errors, result.unavailable_series) == (0, [])
            clock.advance(15)
        vault.flush()
        vault.load_pending(PolymarketUSNormalizer("synthetic"))
        con = catalog.open_catalog(tmp_path)
        assert quality_problems(con, clock()) == []
        assert vault.state.issues() == []
        pairs = con.execute(
            "SELECT DISTINCT asset_id, timeframe_seconds FROM markets ORDER BY ALL"
        ).fetchall()
        assert pairs == [(a, t) for a in ("BTC", "ETH", "SOL", "XRP") for t in (300, 900)]
        assert con.execute("SELECT count(*) FROM final_settlements").fetchone()[0] == 4
        settled = con.execute("SELECT count(*) FROM markets WHERE status = 'settled'").fetchone()
        assert settled[0] == 4


def test_a_series_that_does_not_exist_is_reported_and_not_invented(tmp_path, clock):
    exchange = SyntheticExchange(clock, missing_series=("xrp-updown-5m",))
    with Vault(tmp_path, clock=clock) as vault:
        result = make_collector(vault, clock, exchange.transport()).run_cycle()
        vault.flush()
        vault.load_pending(PolymarketUSNormalizer("synthetic"))
        assert result.unavailable_series == ["xrp-updown-5m"]
        assert [i["check_name"] for i in vault.state.issues()] == ["series_not_found"]


def test_a_restarted_collector_continues_with_the_same_markets(tmp_path, clock):
    exchange = SyntheticExchange(clock)
    with Vault(tmp_path, clock=clock) as vault:
        first = make_collector(vault, clock, exchange.transport())
        first.run_cycle()
        tracked = dict(first.tracked)
    clock.advance(400)  # the first windows closed while the collector was down
    with Vault(tmp_path, clock=clock) as vault:
        second = make_collector(vault, clock, exchange.transport())
        assert second.tracked == tracked
        assert second.run_cycle().settled == 4


def test_errors_are_logged_and_other_markets_continue(tmp_path, clock):
    exchange = SyntheticExchange(clock)

    def flaky(request):
        if "eth-updown-5m" in request.url.path:
            raise httpx.ReadTimeout("t")
        return exchange.handle(request)

    with Vault(tmp_path, clock=clock) as vault:
        result = make_collector(vault, clock, httpx.MockTransport(flaky)).run_cycle()
        beat = vault.state.db.execute("SELECT * FROM heartbeats WHERE stream = 'book'").fetchone()
    assert result.errors == 1
    assert "ReadTimeout" in beat["last_error"]
    assert exchange.calls["book"] == 7


def test_a_rate_limit_stops_the_cycle_at_once(tmp_path, clock):
    exchange = SyntheticExchange(clock)
    limited = Server(httpx.Response(429, headers={"retry-after": "600"}))

    def handle(request):
        return limited(request) if request.url.path.endswith("/book") else exchange.handle(request)

    with Vault(tmp_path, clock=clock) as vault:
        result = make_collector(vault, clock, httpx.MockTransport(handle)).run_cycle()
    assert result.rate_limited
    assert len(limited.requests) == 1


def test_a_failed_discovery_waits_a_minute_before_trying_again(tmp_path, clock):
    server = Server(httpx.Response(400))
    with Vault(tmp_path, clock=clock) as vault:
        collector = make_collector(vault, clock, httpx.MockTransport(server))
        assert collector.run_cycle().errors == 8
        clock.advance(5)
        assert collector.run_cycle().errors == 0
        clock.advance(60)
        assert collector.run_cycle().errors == 8


def test_a_clock_difference_is_reported(tmp_path, clock):
    exchange = SyntheticExchange(clock)

    def skewed(request):
        response = exchange.handle(request)
        response.headers["date"] = "Tue, 22 Dec 2026 11:00:00 GMT"
        return response

    with Vault(tmp_path, clock=clock) as vault:
        make_collector(vault, clock, httpx.MockTransport(skewed)).run_cycle()
        assert {i["check_name"] for i in vault.state.issues()} == {"clock_offset"}


def test_discovery_follows_pages(client_for):
    events = json.dumps({"events": [{"markets": []}] * 100})
    client, server, _ = client_for(
        ok('{"series": [{"id": 7, "slug": "btc-updown-5m"}]}'), ok(events), ok('{"events": []}')
    )
    assert len(list(PolymarketUSSource(client).discover_markets("BTC", 300))) == 3
    assert [r.url.params.get("offset") for r in server.requests] == [None, "0", "100"]


def test_there_is_no_public_trade_tape(client_for):
    client, _, _ = client_for(ok())
    with pytest.raises(SourceUnavailable, match="Time and Sales"):
        PolymarketUSSource(client).fetch_trades(None)


def test_reference_price_requests_are_bounded(client_for):
    client, server, _ = client_for(ok())
    source = PolymarketUSSource(client)
    source.fetch_reference_prices("BTC", START, START + timedelta(hours=1))
    assert server.requests[0].url.params["assets"] == "crypto:btc"
    with pytest.raises(ValueError, match="one hour"):
        source.fetch_reference_prices("BTC", START, START + timedelta(hours=2))


def test_gaps_between_observations_include_both_edges(tmp_path, clock):
    exchange = SyntheticExchange(clock)
    with Vault(tmp_path, clock=clock) as vault:
        collector = make_collector(vault, clock, exchange.transport())
        for pause in (10, 10, 120, 10):
            collector.run_cycle()
            clock.advance(pause)
        vault.flush()
        vault.load_pending(PolymarketUSNormalizer("synthetic"))
    con = catalog.open_catalog(tmp_path)
    market = "synthetic:btc-updown-5m-2026-12-22-1200z"
    args = (con, "orderbook_snapshots", "received_at", market, 60)
    gaps = observation_gaps(*args, START, START + timedelta(minutes=5))
    assert len(gaps) == 2
    assert gaps[1][1] == START + timedelta(minutes=5)


# File imports


@pytest.fixture
def open_register():
    """A register that grants everything, for invented files only."""
    grant = UseRule(
        status=Status.GRANTED,
        reason="test",
        granted_by="test",
        granted_at=START.date(),
        evidence="test",
    )
    rule = SourceRule(
        description="t", terms_url="t", reviewed_at=START.date(), uses=dict.fromkeys(Use, grant)
    )
    return PermissionRegister({"binance_vision": rule, "polymarket_us_reports": rule})


REPORT = """Transaction Time,Symbol,Last Price,Last Quantity
2026-12-21T00:00:01Z,cpc-btc-updown-5m-2026-12-21-0000z,0.51,10
2026-12-21T00:00:01Z,cpc-btc-updown-5m-2026-12-21-0000z,0.51,10
2026-12-21T00:00:02Z,aec-nfl-kc-phi-2026-12-21,0.40,5
2026-12-21 00:00:03,cpc-eth-updown-15m-2026-12-21-0000z,0.60,1
"""


def import_report(vault, register, path):
    return import_file(
        vault,
        register,
        path,
        source_id="polymarket_us_reports",
        stream="time_and_sales",
        has_header=True,
    )


def test_time_and_sales_import(tmp_path, clock, open_register):
    path = tmp_path / "20261221-time-and-sales.csv"
    path.write_text(REPORT)
    with Vault(tmp_path / "v", clock=clock) as vault:
        assert import_report(vault, open_register, path) == 4
        assert import_report(vault, open_register, path) == 0  # already imported
        result = vault.load_pending(TimeAndSalesNormalizer())[0]
        # Two identical trades are two trades. The time without a zone is refused.
        assert (result.rows_out, result.duplicates, len(result.problems)) == (2, 0, 1)
        path.write_text(REPORT.replace("0.40", "0.41"))
        with pytest.raises(IntegrityError, match="differs"):
            import_report(vault, open_register, path)
        con = catalog.open_catalog(vault.data_dir)
        assert con.execute(
            "SELECT DISTINCT taker_side, available_at FROM market_trades"
        ).fetchall() == [(None, None)]


def kline(start: datetime, unit: int, count=5) -> str:
    first = int(start.timestamp()) * unit
    return f"{first},50000.01,50001,49999.5,50000,1.5,{first + unit - 1},75000,{count},1,2,0\n"


def test_binance_candles_are_never_a_settlement_source(tmp_path, clock, open_register):
    day = datetime(2026, 12, 20, tzinfo=UTC)
    path = tmp_path / "BTCUSDT-1s-2026-12-20.zip"
    with zipfile.ZipFile(path, "w") as archive:
        text = kline(day, 10**6) + kline(day + timedelta(seconds=1), 10**3, 0) + "broken\n"
        archive.writestr("BTCUSDT-1s-2026-12-20.csv", text)
    with Vault(tmp_path / "v", clock=clock) as vault:
        import_file(
            vault,
            open_register,
            path,
            source_id="binance_vision",
            stream="klines",
            has_header=False,
            assumed_delay_ms=2000,
        )
        result = vault.load_pending(BinanceKlineNormalizer())[0]
        assert (result.rows_out, len(result.problems)) == (2, 1)
        con = catalog.open_catalog(vault.data_dir)
        assert con.execute(
            "SELECT open, is_settlement_source, is_gap_filled FROM reference_prices"
            " ORDER BY event_at"
        ).fetchall() == [(Decimal("50000.01"), False, False), (Decimal("50000.01"), False, True)]
        # An assumed availability time must be asked for by name.
        assert catalog.read_as_of(con, "reference_prices", START).is_empty()
        known = day + timedelta(seconds=3)
        for when, rows in ((known - timedelta(microseconds=1), 0), (known, 1)):
            frame = catalog.read_as_of(con, "reference_prices", when, allow_assumed=True)
            assert frame.height == rows


def test_imports_check_permission_checksum_and_size(tmp_path, clock, open_register, register):
    path = tmp_path / "BTCUSDT-1s-2026-12-20.csv"
    path.write_text(kline(START, 10**6))
    options = {"source_id": "binance_vision", "stream": "klines", "has_header": False}
    with Vault(tmp_path / "v", clock=clock) as vault:
        with pytest.raises(PermissionBlocked):
            import_file(vault, register, path, **options)
        with pytest.raises(IntegrityError, match="publisher"):
            import_file(vault, open_register, path, expected_sha256="0" * 64, **options)
        with path.open("wb") as handle:
            handle.truncate(1_000_000_001)
        with pytest.raises(InvalidRecord, match="1 GB"):
            import_file(vault, open_register, path, **options)
        assert vault.state.raw_files() == []
