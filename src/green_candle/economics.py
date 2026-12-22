"""Unit economics of one binary contract. Pure arithmetic: it says nothing about any edge."""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal

from green_candle.fees import ONE, ZERO, FeeSchedule, Fill, order_fees


def fee_per_contract(schedule: FeeSchedule, price: Decimal, contracts: Decimal) -> Decimal:
    return sum(order_fees(schedule, [Fill(price, contracts)]), ZERO) / contracts


def break_even_win_rate(ask: Decimal, fee: Decimal) -> Decimal:
    """Hold to settlement: the win rate at which the expected profit is zero."""
    return ask + fee


def expected_value(
    win_rate: Decimal, ask: Decimal, fee: Decimal, slippage: Decimal = ZERO
) -> Decimal:
    """Expected dollars per contract bought at the ask and held to settlement."""
    return win_rate - ask - slippage - fee


def round_trip_cost(
    schedule: FeeSchedule, mid: Decimal, spread: Decimal, contracts: Decimal
) -> Decimal:
    """Cost per contract of buying at the ask and selling at the bid with no price change."""
    ask, bid = mid + spread / 2, mid - spread / 2
    if not ZERO < bid <= ask < ONE:
        raise ValueError("the spread does not fit around this price")
    entry = fee_per_contract(schedule, ask, contracts)
    exit_ = fee_per_contract(schedule, bid, contracts)
    return spread + entry + exit_


def partial_fill_fee(
    schedule: FeeSchedule, price: Decimal, contracts: Decimal, orders: int
) -> Decimal:
    """Fee per contract when the same total size needs several separate, equal orders."""
    return fee_per_contract(schedule, price, contracts / orders)


def fill_fees(schedule: FeeSchedule, price: Decimal, sizes: Sequence[Decimal]) -> Decimal:
    """Total fee when one order fills in pieces."""
    return sum(order_fees(schedule, [Fill(price, s) for s in sizes]), ZERO)


def fair_price_drift_sd(latency_s: float, time_left_s: float) -> float:
    """Standard deviation of an at-the-money fair price over a delay, in dollars.

    ASSUMPTION: the reference is a Brownian motion and settles on a single price, so the
    fair price is N(d) and volatility cancels: sd = phi(0) * sqrt(latency / time left).
    """
    if not 0 <= latency_s < time_left_s:
        raise ValueError("the delay must be shorter than the time left")
    return math.sqrt(latency_s / time_left_s) / math.sqrt(2 * math.pi)
