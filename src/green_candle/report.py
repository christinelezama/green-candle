"""The tables in docs/FEE_COMPARISON.md, computed by the tested fee code."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_EVEN, Decimal

from green_candle import economics
from green_candle.fees import FeeBook, promotion_rebate

PRICES = tuple(Decimal(p) for p in ("0.10", "0.25", "0.50", "0.75", "0.90"))
AS_OF = datetime(2026, 12, 22, 12, tzinfo=UTC)
LOT = Decimal(100)


def cents(value: Decimal | float, places: str = "0.01") -> str:
    return f"{(Decimal(value) * 100).quantize(Decimal(places), ROUND_HALF_EVEN)}¢"


def percent(value: Decimal) -> str:
    return f"{(value * 100).quantize(Decimal('0.01'), ROUND_HALF_EVEN)}%"


def _table(title: str, header: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    lines = [f"### {title}", "", "| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def fee_report(book: FeeBook) -> str:
    us = book.at(AS_OF, exchange_id="polymarket_us", role="taker")
    promo = book.at(AS_OF, exchange_id="polymarket_us", role="taker", kind="promotion")
    app = book.at(AS_OF, exchange_id="polymarket_us", role="taker", channel="app")
    kalshi = book.at(AS_OF, exchange_id="kalshi", role="taker")
    venues = (("Polymarket US, API", us), ("Polymarket US, app", app), ("Kalshi", kalshi))
    fee = economics.fee_per_contract
    head = [f"{int(p * 100)}¢" for p in PRICES]

    rows = [[name, *(cents(fee(s, p, LOT)) for p in PRICES)] for name, s in venues]
    after = [fee(us, p, LOT) - promotion_rebate(promo, fee(us, p, LOT) * LOT) / LOT for p in PRICES]
    rows.append(["Polymarket US, API, after temporary rebate", *(cents(f) for f in after)])
    parts = [_table("Taker fee per contract, 100 contracts", ["Venue", *head], rows)]

    rows = [
        [name, *(percent(economics.break_even_win_rate(p, fee(s, p, LOT))) for p in PRICES)]
        for name, s in venues
    ]
    parts.append(_table("Break-even win rate, buying at this ask", ["Venue", *head], rows))

    half = Decimal("0.50")
    spreads = [Decimal(s) for s in ("0.01", "0.02", "0.04")]
    rows = []
    for name, s in venues:
        hold = [cents(x / 2 + fee(s, half + x / 2, LOT)) for x in spreads]
        trip = [cents(economics.round_trip_cost(s, half, x, LOT)) for x in spreads]
        rows.append([name, *hold, *trip])
    names = [f"{int(x * 100)}¢ spread" for x in spreads]
    header = ["Venue", *(f"Hold, {n}" for n in names), *(f"Round trip, {n}" for n in names)]
    parts.append(_table("Cost per contract around a 50¢ midpoint", header, rows))

    sizes = [Decimal(s) for s in ("1", "5", "10", "100")]
    rows = [[name, *(cents(fee(s, half, n)) for n in sizes)] for name, s in venues]
    header = ["Venue", *(f"{n} per order" for n in sizes)]
    parts.append(_table("Fee per contract at 50¢, by order size", header, rows))

    rows = []
    for name, s in venues:
        whole = economics.fill_fees(s, half, [LOT])
        pieces = economics.fill_fees(s, half, [Decimal(1)] * 100)
        separate = economics.partial_fill_fee(s, half, LOT, 100) * LOT
        rows.append([name, f"${whole:.2f}", f"${pieces:.2f}", f"${separate:.2f}"])
    header = ["Venue", "One fill", "One order, 100 fills of 1", "100 orders of 1"]
    parts.append(_table("Total fee for 100 contracts at 50¢", header, rows))

    edges = [Decimal(e) for e in ("0.01", "0.02", "0.03", "0.04")]
    rows = []
    for name, s in venues:
        for slip in ("0", "0.01"):
            values = [
                economics.expected_value(half + e, half, fee(s, half, LOT), Decimal(slip))
                for e in edges
            ]
            rows.append([name, f"{int(Decimal(slip) * 100)}¢", *(cents(v) for v in values)])
    header = ["Venue", "Slippage", *(f"True edge {int(e * 100)}¢" for e in edges)]
    parts.append(_table("Net value per contract bought at a 50¢ ask", header, rows))

    left = (240, 120, 60, 30)
    rows = [
        [f"{delay} s", *(cents(economics.fair_price_drift_sd(delay, t)) for t in left)]
        for delay in (0.25, 1.0, 5.0)
    ]
    header = ["Delay", *(f"{t} s left" for t in left)]
    parts.append(_table("Typical move of a 50¢ fair price during a delay", header, rows))
    return "\n\n".join(parts)
