"""Timestamp correctness, historical availability and leakage prevention."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import polars as pl
import pytest
from conftest import START, raw
from helpers import collect_minutes
from test_schema_and_clean import SLUG, book, load

from green_candle.errors import InvalidRecord, LeakageError
from green_candle.timeutil import ensure_utc, from_epoch, iso, parse_utc
from green_candle.vault import catalog
from green_candle.vault.store import Vault


def test_naive_times_are_refused():
    with pytest.raises(InvalidRecord):
        ensure_utc(datetime(2026, 1, 1))  # noqa: DTZ001
    with pytest.raises(InvalidRecord):
        parse_utc("2026-01-01T00:00:00")


@pytest.mark.parametrize("bad", ["", "yesterday", "2026-13-01T00:00:00Z", None])
def test_unreadable_times_are_refused(bad):
    with pytest.raises(InvalidRecord):
        parse_utc(bad)


def test_times_become_utc_and_keep_microseconds():
    assert parse_utc("2026-12-22T07:00:00.123456789-05:00") == datetime(
        2026, 12, 22, 12, 0, 0, 123456, tzinfo=UTC
    )
    eastern = timezone(timedelta(hours=-5))
    assert iso(datetime(2026, 12, 21, 23, tzinfo=eastern)) == "2026-12-22T04:00:00.000000Z"


def test_epoch_times_are_exact():
    assert from_epoch(1_766_404_800_123_457, "us").microsecond == 123457
    assert from_epoch(1_766_404_800, "s") == from_epoch(1_766_404_800_000, "ms")
    with pytest.raises(InvalidRecord):
        from_epoch(1.5, "s")


def test_iso_text_sorts_in_time_order():
    times = [START + timedelta(microseconds=i * 333_333) for i in range(9)]
    assert sorted(map(iso, times)) == list(map(iso, times))


def test_event_receive_available_and_ingest_times_are_separate(tmp_path, clock, permit):
    with Vault(tmp_path, clock=clock) as vault:
        event = START - timedelta(seconds=2)
        body = book([("0.4", "1")], [("0.5", "1")], transactTime=iso(event))
        vault.store(permit, [raw("book", body, START, slug=SLUG, asset="BTC")])
        clock.advance(3600)
        load(vault, permit, [])
        row = (
            catalog.open_catalog(tmp_path)
            .execute(
                "SELECT event_at, received_at, available_at, ingested_at FROM orderbook_snapshots"
            )
            .fetchone()
        )
    assert row == (event, START, START, START + timedelta(hours=1))


def test_backfilled_rows_never_enter_a_simulation(tmp_path, clock, permit):
    """Downloaded history without a receive time is stored, but no decision can see it."""
    with Vault(tmp_path, clock=clock) as vault:
        body = book([("0.4", "1")], [("0.5", "1")], transactTime=iso(START - timedelta(days=30)))
        load(vault, permit, [raw("book", body, slug=SLUG, asset="BTC", mode="backfill")])
        con = catalog.open_catalog(tmp_path)
        assert con.execute("SELECT count(*) FROM orderbook_snapshots").fetchone()[0] == 1
        future = START + timedelta(days=365)
        assert catalog.read_as_of(con, "orderbook_snapshots", future).is_empty()


def test_a_row_is_visible_from_its_receive_time_and_not_its_event_time(tmp_path, clock, permit):
    with Vault(tmp_path, clock=clock) as vault:
        body = book([("0.4", "1")], [("0.5", "1")], transactTime=iso(START - timedelta(minutes=5)))
        load(vault, permit, [raw("book", body, slug=SLUG, asset="BTC")])
        con = catalog.open_catalog(tmp_path)
        before = START - timedelta(microseconds=1)
        assert catalog.read_as_of(con, "orderbook_snapshots", before).height == 0
        assert catalog.read_as_of(con, "orderbook_snapshots", START).height == 1


@pytest.fixture(scope="module")
def collected(tmp_path_factory):
    return collect_minutes(tmp_path_factory.mktemp("leak"), minutes=12)


def test_the_opening_price_and_result_are_hidden_until_published(collected):
    con = catalog.open_catalog(collected)
    market_id, close = con.execute(
        "SELECT market_id, close_at FROM markets WHERE status = 'settled' ORDER BY 1 LIMIT 1"
    ).fetchone()
    seen = con.execute(
        "SELECT min(available_at) FROM market_versions WHERE market_id = ?", [market_id]
    ).fetchone()[0]
    early = catalog.read_as_of(con, "market_versions", seen, market_id=market_id)
    assert early["strike"].to_list() == [None]
    at_close = catalog.read_as_of(con, "market_versions", close, market_id=market_id)
    assert at_close["close_reference"].to_list() == [None]
    assert at_close["status"].to_list() == ["open"]
    assert catalog.read_as_of(con, "settlements", close, market_id=market_id).is_empty()
    later = close + timedelta(minutes=2)
    assert catalog.read_as_of(con, "settlements", later, market_id=market_id).height == 1


def test_deleting_the_future_changes_nothing_known_earlier(collected, tmp_path):
    """The truncation test in docs/VALIDATION_PROTOCOL.md, on every observed table."""
    con = catalog.open_catalog(collected)
    cut = START + timedelta(minutes=6)
    checked = 0
    for name, table in catalog.TABLES.items():
        if not table.observed:
            continue
        full = catalog.read_as_of(con, name, cut)
        con.execute(
            f"CREATE TEMP TABLE kept AS SELECT * FROM {name} WHERE available_at <= ?", [cut]
        )
        kept = con.execute("SELECT count(*) FROM kept").fetchone()[0]
        total = con.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
        con.execute("DROP TABLE kept")
        checked += total > kept  # proves that there was a future to delete
        other = catalog.connect()
        files = catalog.file_list(catalog.table_files(collected, name))
        source = f"read_parquet({files}, hive_partitioning=false)"
        if total:
            other.execute(
                f"CREATE TABLE {name} AS SELECT * FROM {source} WHERE available_at <= ?", [cut]
            )
            assert catalog.read_as_of(other, name, cut).equals(full)
    assert checked >= 3


def test_second_leakage_check_refuses_late_or_undated_rows():
    ok = pl.DataFrame({"available_at": [START]})
    assert catalog.assert_available(ok, START) is ok
    for frame in (
        pl.DataFrame({"available_at": [START + timedelta(microseconds=1)]}),
        pl.DataFrame({"available_at": [None]}, schema={"available_at": pl.Datetime("us", "UTC")}),
        pl.DataFrame({"price": [1]}),
    ):
        with pytest.raises(LeakageError):
            catalog.assert_available(frame, START)


def test_fee_schedules_cannot_be_read_by_availability(tmp_path):
    with pytest.raises(LeakageError):
        catalog.read_as_of(catalog.open_catalog(tmp_path), "fee_schedules", START)
