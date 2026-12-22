"""Fee calculations, checked against worked numbers in the official documents."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from green_candle import economics
from green_candle.errors import ConfigError, InvalidRecord
from green_candle.fees import FeeBook, FeeSchedule, Fill, order_fees, promotion_rebate
from green_candle.report import AS_OF, cents, fee_report

D = Decimal
BOOK = FeeBook.load()


def at(exchange, role="taker", when=AS_OF, **kw) -> FeeSchedule:
    return BOOK.at(when, exchange_id=exchange, role=role, **kw)


US, KALSHI = at("polymarket_us"), at("kalshi")


@pytest.mark.parametrize(
    ("price", "us", "kalshi"),
    [
        ("0.10", "0.63", "0.63"),
        ("0.25", "1.30", "1.32"),
        ("0.50", "1.74", "1.75"),
        ("0.75", "1.30", "1.32"),
        ("0.90", "0.63", "0.63"),
    ],
)
def test_taker_fee_on_100_contracts(price, us, kalshi):
    fills = [Fill(D(price), D(100))]
    assert order_fees(US, fills) == [D(us)]
    assert order_fees(KALSHI, fills) == [D(kalshi)]


def test_app_rate_differs_from_api_rate():
    assert order_fees(at("polymarket_us", channel="app"), [Fill(D("0.5"), D(100))]) == [D("2.75")]


def test_polymarket_us_rounds_half_to_even():
    schedule = US.model_copy(update={"coefficient": D("0.02")})
    # 0.02 * n * 0.25: n = 1 is half a cent, which goes to 0. n = 3 is 1.5 cents, which goes to 2.
    assert order_fees(schedule, [Fill(D("0.5"), D(1))]) == [D("0.00")]
    assert order_fees(schedule, [Fill(D("0.5"), D(3))]) == [D("0.02")]


def test_many_small_fills_never_cost_more_than_the_rounded_order():
    for size in range(1, 40):
        fees = order_fees(US, [Fill(D("0.5"), D(1))] * size)
        exact = D("0.0695") * size / 4
        assert sum(fees) <= exact.quantize(D("0.01"), "ROUND_HALF_EVEN")
        assert all(f >= 0 for f in fees)


def test_kalshi_published_example():
    """docs.kalshi.com fee rounding: one contract at $0.055 costs $0.005 with cent balances."""
    assert order_fees(KALSHI, [Fill(D("0.055"), D(1))]) == [D("0.005")]


def test_kalshi_refunds_accumulated_rounding():
    fees = order_fees(KALSHI, [Fill(D("0.5"), D(1))] * 100)
    assert D("1.75") <= sum(fees) < D("1.76")
    assert min(fees) >= 0


def test_kalshi_direct_members_round_to_a_hundredth_of_a_cent():
    schedule = KALSHI.model_copy(update={"rounding": "kalshi_balance_centicent"})
    assert order_fees(schedule, [Fill(D("0.5"), D(1))]) == [D("0.0175")]


def test_makers_pay_nothing_and_no_rebate_is_assumed():
    for exchange in ("polymarket_us", "kalshi"):
        assert order_fees(at(exchange, "maker"), [Fill(D("0.5"), D(100))]) == [D(0)]


def test_a_promotion_is_separate_and_ends_on_time():
    promo = at("polymarket_us", kind="promotion")
    assert promotion_rebate(promo, D("1.74")) == D("1.21")
    last = datetime(2027, 1, 1, 4, 59, 59, tzinfo=UTC)
    assert at("polymarket_us", kind="promotion", when=last) is promo
    with pytest.raises(ConfigError):
        at("polymarket_us", kind="promotion", when=last + timedelta(seconds=1))
    assert at("polymarket_us", when=last + timedelta(days=1)).coefficient == D("0.0695")


def test_an_unknown_period_or_exchange_is_an_error_and_not_a_zero_fee():
    with pytest.raises(ConfigError):
        at("polymarket_us", when=datetime(2020, 1, 1, tzinfo=UTC))
    with pytest.raises(ConfigError):
        at("polymarket_intl")
    with pytest.raises(ConfigError, match="2 standard"):
        FeeBook([US, US.model_copy(update={"fee_id": "x"})]).at(
            AS_OF, exchange_id="polymarket_us", role="taker"
        )


def test_schedules_refuse_floats_and_hidden_promotions():
    base = US.model_dump()
    for change in (
        {"coefficient": 0.0695},
        {"rebate_fraction": D("0.7")},
        {"kind": "promotion"},
        {"valid_to": US.valid_from},
        {"surprise": 1},
    ):
        with pytest.raises(ValidationError):
            FeeSchedule.model_validate(base | change)


@pytest.mark.parametrize(
    ("price", "size"),
    [(D("1.01"), D(1)), (D("-0.1"), D(1)), (D("0.5"), D(0)), (D("NaN"), D(1)), (0.5, D(1))],
)
def test_impossible_fills_are_refused(price, size):
    with pytest.raises(InvalidRecord):
        Fill(price, size)


def test_break_even_and_expected_value_agree():
    fee = economics.fee_per_contract(US, D("0.5"), D(100))
    needed = economics.break_even_win_rate(D("0.5"), fee)
    assert needed == D("0.5174")
    assert economics.expected_value(needed, D("0.5"), fee) == 0
    assert economics.expected_value(needed, D("0.5"), fee, D("0.01")) == D("-0.01")


def test_round_trip_pays_the_spread_and_two_fees():
    cost = economics.round_trip_cost(US, D("0.5"), D("0.02"), D(100))
    assert cost == D("0.02") + 2 * D("0.0174")
    with pytest.raises(ValueError, match="does not fit"):
        economics.round_trip_cost(US, D("0.005"), D("0.02"), D(100))


def test_separate_small_orders_cost_more():
    whole = economics.partial_fill_fee(US, D("0.5"), D(100), 1)
    split = economics.partial_fill_fee(US, D("0.5"), D(100), 100)
    assert (whole, split) == (D("0.0174"), D("0.02"))


def test_fair_price_drift_matches_simple_cases():
    assert economics.fair_price_drift_sd(0, 60) == 0
    assert math.isclose(economics.fair_price_drift_sd(1, 100), 0.0398942, rel_tol=1e-5)
    with pytest.raises(ValueError, match="shorter"):
        economics.fair_price_drift_sd(60, 60)


def test_the_published_tables_come_from_this_code():
    from conftest import ROOT

    report = fee_report(BOOK)
    assert cents(D("0.0174")) == "1.74¢"
    document = (ROOT / "docs" / "FEE_COMPARISON.md").read_text(encoding="utf-8")
    for table in report.split("\n\n### "):
        assert table.removeprefix("### ") in document
