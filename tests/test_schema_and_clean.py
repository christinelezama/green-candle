"""Schema creation, decimal precision, duplicates, missing fields and invalid records."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import duckdb
import pytest
from conftest import START, raw

from green_candle.errors import IntegrityError, InvalidRecord
from green_candle.records import CleanRow, parse_json, to_decimal
from green_candle.scout.polymarket_us import PolymarketUSNormalizer
from green_candle.scout.synthetic import ManualClock, SyntheticExchange
from green_candle.vault import catalog
from green_candle.vault.schema import DERIVED_DDL, TABLES
from green_candle.vault.store import Vault

SLUG = "btc-updown-5m-2026-12-22-1200z"


def book(bids, offers, slug=SLUG, **extra) -> str:
    def side(levels):
        return [{"px": {"value": p, "currency": "USD"}, "qty": q} for p, q in levels]

    data = {"marketSlug": slug, "bids": side(bids), "offers": side(offers), **extra}
    return json.dumps({"marketData": data})


def market(slug=SLUG, at=START, **changes) -> dict:
    return SyntheticExchange(ManualClock(at))._market(slug) | changes


def load(vault: Vault, permit, records, normalizer=None):
    vault.store(permit, records)
    vault.flush()
    return vault.load_pending(normalizer or PolymarketUSNormalizer("synthetic"))


@pytest.fixture
def vault(tmp_path, clock):
    with Vault(tmp_path / "data", clock=clock) as v:
        yield v


class RowsFromBody:
    """Turns a JSON list of rows into clean rows, to test the storage layer alone."""

    source_id, version = "synthetic", 1

    def to_rows(self, record):
        for row in json.loads(record.text()):
            values = dict(row)
            values["event_at"] = datetime.fromisoformat(row["event_at"])
            for name in ("yes_price", "size"):
                values[name] = Decimal(row[name])
            yield CleanRow("market_trades", values)


def trade(**changes) -> dict:
    return {
        "exchange_id": "synthetic",
        "native_trade_id": "t1",
        "trade_id_basis": "exchange",
        "market_id": "synthetic:m",
        "asset_id": "BTC",
        "event_at": "2026-12-22T11:59:59+00:00",
        "yes_price": "0.505",
        "size": "0.01",
        "taker_side": "yes",
        "collection_mode": "live",
    } | changes


def test_every_table_and_view_is_created_empty(tmp_path):
    con = catalog.open_catalog(tmp_path)
    for name in TABLES:
        expected = 6 if name == "fee_schedules" else 0
        assert con.execute(f"SELECT count(*) FROM {name}").fetchone()[0] == expected
    con.execute("SELECT * FROM markets")
    con.execute("SELECT * FROM final_settlements")


def test_prices_and_sizes_are_decimal_columns():
    con = catalog.connect()
    for table in TABLES.values():
        con.execute(table.ddl)
    types = con.execute(
        "SELECT table_name, column_name, data_type FROM information_schema.columns"
    ).fetchall()
    assert types
    assert [t for t in types if t[2] in ("DOUBLE", "FLOAT", "REAL")] == []


def test_derived_layer_rejects_a_feature_built_from_the_future():
    con = catalog.connect()
    con.execute(DERIVED_DDL)
    insert = "INSERT INTO feature_snapshots VALUES ('f', 1, 'm', ?, ?, '{}', 'd', 'c')"
    con.execute(insert, [START, START])
    with pytest.raises(duckdb.ConstraintException):
        con.execute(insert, [START + timedelta(1), START + timedelta(days=1, microseconds=1)])


def test_decimals_survive_storage_exactly(vault, permit):
    body = book([("0.501", "0.01"), ("0.5", "123456789.123456")], [("0.509", "7")])
    load(vault, permit, [raw("book", body, slug=SLUG, asset="BTC")])
    row = (
        catalog.open_catalog(vault.data_dir)
        .execute("SELECT yes_bid, yes_bid_size, yes_ask, levels FROM orderbook_snapshots")
        .fetchone()
    )
    assert row[:3] == (Decimal("0.501"), Decimal("0.01"), Decimal("0.509"))
    assert row[3][1]["size"] == Decimal("123456789.123456")


def test_excess_precision_is_refused_and_not_rounded(vault, permit):
    result = load(
        vault, permit, [raw("rows", json.dumps([trade(yes_price="0.1234567")]))], RowsFromBody()
    )
    assert result[0].rows_out == 0
    assert result[0].problems[0][1].check_name == "schema_violation"


@pytest.mark.parametrize("bad", [0.5, True, None, "abc", "NaN", "Infinity", Decimal("NaN")])
def test_floats_and_non_numbers_are_not_decimals(bad):
    with pytest.raises(InvalidRecord):
        to_decimal(bad)


def test_json_numbers_stay_exact_and_nan_is_refused():
    assert parse_json('{"a": 0.1}')["a"] == Decimal("0.1")
    with pytest.raises(InvalidRecord):
        parse_json('{"a": NaN}')


def test_duplicate_records_are_stored_once_across_files(vault, permit):
    body = json.dumps([trade(), trade()])
    first = load(vault, permit, [raw("rows", body)], RowsFromBody())[0]
    second = load(vault, permit, [raw("rows", body)], RowsFromBody())[0]
    assert (first.rows_out, first.duplicates) == (1, 1)
    assert (second.rows_out, second.duplicates) == (0, 2)
    assert not first.problems and not second.problems


@pytest.mark.parametrize("split", [True, False])
def test_conflicting_duplicate_keeps_the_first_and_is_reported(vault, permit, split):
    rows = [trade(), trade(size="5")]
    batches = [[rows[0]], [rows[1]]] if split else [rows]
    for batch in batches:
        load(vault, permit, [raw("rows", json.dumps(batch))], RowsFromBody())
    con = catalog.open_catalog(vault.data_dir)
    assert con.execute("SELECT size FROM market_trades").fetchall() == [(Decimal("0.01"),)]
    assert [i["check_name"] for i in vault.state.issues()] == ["conflicting_duplicate"]


def test_one_bad_row_does_not_discard_the_good_ones(vault, permit):
    rows = [
        trade(native_trade_id="ok"),
        trade(native_trade_id="price", yes_price="1.5"),
        trade(native_trade_id="size", size="0"),
        trade(native_trade_id="side", taker_side="maybe"),
        trade(native_trade_id=None),
    ]
    result = load(vault, permit, [raw("rows", json.dumps(rows))], RowsFromBody())[0]
    assert result.rows_out == 1
    assert len(result.problems) == 4


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        "[]",
        json.dumps({"marketData": {"marketSlug": SLUG, "bids": []}}),
        book([("1.5", "1")], []),
        book([("0.5", "0")], []),
        book([("0.5", "-1")], []),
        book([("0.5", "1"), ("0.50", "2")], []),
        book([("0.5", "1")], [], slug="another-market"),
        json.dumps({"marketData": {"marketSlug": SLUG, "offers": [], "bids": [{"qty": "1"}]}}),
    ],
)
def test_invalid_books_become_problems_not_rows(vault, permit, body):
    result = load(vault, permit, [raw("book", body, slug=SLUG, asset="BTC")])[0]
    assert result.rows_out == 0
    assert [p.check_name for _, p in result.problems] == ["invalid_record"]
    assert vault.state.issues()[0]["raw_line"] == 1


def test_missing_optional_fields_are_null_and_reported():
    m = market()
    del m["orderPriceMinTickSize"], m["feeCoefficient"]
    rows = list(
        PolymarketUSNormalizer("synthetic").to_rows(raw("market", json.dumps({"market": m})))
    )
    problems = [r for r in rows if not isinstance(r, CleanRow)]
    values = rows[-1].values
    assert {p.check_name for p in problems} == {"missing_field"}
    assert values["tick_size"] is None and values["fee_coefficient"] is None


@pytest.mark.parametrize("field", ["windowStart", "windowEnd", "asset", "marketType"])
def test_a_market_without_its_terms_is_refused(field):
    m = market()
    del m["assetPriceTerms"][field]
    rows = list(
        PolymarketUSNormalizer("synthetic").to_rows(raw("market", json.dumps({"market": m})))
    )
    assert [r.check_name for r in rows] == ["invalid_market"]


def test_a_mislabelled_market_is_refused():
    record = raw("market", json.dumps({"market": market()}), asset="ETH", timeframe_s="300")
    rows = list(PolymarketUSNormalizer("synthetic").to_rows(record))
    assert "asset is BTC, not ETH" in rows[0].detail


@pytest.mark.parametrize(
    ("bids", "offers", "state"),
    [
        ([("0.4", "1")], [("0.6", "1")], "two_sided"),
        ([("0.6", "1")], [("0.6", "1")], "crossed"),
        ([], [("0.6", "1")], "one_sided"),
        ([], [], "empty"),
    ],
)
def test_book_state_is_recorded_and_a_missing_side_stays_missing(bids, offers, state):
    record = raw("book", book(bids, offers), slug=SLUG, asset="BTC")
    values = next(iter(PolymarketUSNormalizer("synthetic").to_rows(record))).values
    assert values["book_state"] == state
    assert (values["yes_bid"] is None) == (not bids)


def test_best_prices_do_not_depend_on_the_order_sent():
    body = book([("0.1", "1"), ("0.4", "2"), ("0.3", "3")], [("0.9", "1"), ("0.6", "5")])
    values = next(
        iter(PolymarketUSNormalizer("synthetic").to_rows(raw("book", body, slug=SLUG, asset="BTC")))
    ).values
    assert (values["yes_bid"], values["yes_bid_size"]) == (Decimal("0.4"), Decimal("2"))
    assert (values["yes_ask"], values["yes_ask_size"]) == (Decimal("0.6"), Decimal("5"))


def test_a_two_bid_book_fits_the_same_table():
    """Kalshi publishes YES bids and NO bids. The schema must hold them unchanged."""
    con = catalog.connect()
    con.execute(TABLES["orderbook_snapshots"].ddl)
    con.execute(
        "INSERT INTO orderbook_snapshots (snapshot_id, exchange_id, market_id, asset_id,"
        " book_model, levels,"
        " yes_bid, yes_ask, book_state, received_at, available_at, availability_basis,"
        " source_id, raw_file, raw_line, ingested_at, schema_version) VALUES ('s','kalshi','m',"
        "'BTC','yes_bids_no_bids', [{'side':'yes_bid','price':0.40,'size':1},"
        "{'side':'no_bid','price':0.55,'size':2}], 0.40, 0.45, 'two_sided', now(), now(),"
        " 'live_receive','x','f',1,now(),1)"
    )
    levels = con.execute("SELECT levels FROM orderbook_snapshots").fetchone()[0]
    assert [level["side"] for level in levels] == ["yes_bid", "no_bid"]


@pytest.mark.parametrize("value", ["0.5", "2", "-1"])
def test_an_unusual_settlement_needs_review_and_is_not_guessed(value):
    record = raw("settlement", f'{{"slug": "{SLUG}", "settlement": {value}}}', slug=SLUG)
    with pytest.raises(InvalidRecord, match="neither 0 nor 1"):
        list(PolymarketUSNormalizer("synthetic").to_rows(record))


def test_unsettled_is_not_an_outcome_and_errors_are_not_data():
    normalizer = PolymarketUSNormalizer("synthetic")
    assert list(normalizer.to_rows(raw("settlement", "{}", status=404, slug=SLUG))) == []
    rows = list(normalizer.to_rows(raw("book", "{}", status=400, slug=SLUG)))
    assert [r.check_name for r in rows] == ["http_status"]


def test_rule_versions_follow_wording_and_not_dates():
    def rule(slug, **changes):
        body = json.dumps({"market": market(slug, **changes)})
        return next(iter(PolymarketUSNormalizer("synthetic").to_rows(raw("market", body)))).values

    first = rule(SLUG)
    later = rule("btc-updown-5m-2026-12-25-0905z")
    changed = rule(SLUG, description="SYNTHETIC. Settles on a different source.")
    assert first["rule_id"] == later["rule_id"] != changed["rule_id"]
    assert (first["method"], first["tie_outcome"]) == ("avg_60x1s", "yes")
    eth = rule("eth-updown-5m-2026-12-22-1200z")
    assert (eth["method"], eth["tie_outcome"]) == ("unverified", "unknown")


def test_clean_files_from_a_newer_schema_are_refused(vault, permit):
    load(vault, permit, [raw("rows", json.dumps([trade()]))], RowsFromBody())
    folder = vault.data_dir / "clean" / "market_trades" / "newer"
    folder.mkdir()
    old = catalog.table_files(vault.data_dir, "market_trades")[0]
    duckdb.sql(
        f"COPY (SELECT * REPLACE (99 AS schema_version) FROM '{old}') TO '{folder}/part-x.parquet'"
    )
    with pytest.raises(IntegrityError, match="newer"):
        catalog.open_catalog(vault.data_dir)


def test_reference_candles_skip_the_one_still_forming():
    at = datetime(2026, 12, 22, 12, 0, 2, 500000, tzinfo=UTC)
    base = int(datetime(2026, 12, 22, 12, tzinfo=UTC).timestamp())
    candles = [
        {"timestamp": base + i, "open": "1", "high": "2", "low": "1", "close": "2", "tickCount": i}
        for i in range(3)
    ]
    body = json.dumps({"series": [{"asset": {"symbol": "btc"}, "candles": candles}]})
    record = raw("reference", body, at, asset="BTC", bucket_s="1")
    rows = [r.values for r in PolymarketUSNormalizer("synthetic").to_rows(record)]
    assert [r["event_at"].second for r in rows] == [0, 1]
    assert [r["is_gap_filled"] for r in rows] == [True, False]
