"""Checks over the clean tables. Each returns problems, and none of them repairs anything."""

from __future__ import annotations

from datetime import datetime, timedelta
from itertools import pairwise

import duckdb

from green_candle.records import Problem
from green_candle.timeutil import iso


def quality_problems(con: duckdb.DuckDBPyConnection, now: datetime) -> list[Problem]:
    problems: list[Problem] = []

    def scan(name: str, table: str, query: str, severity: str = "error") -> None:
        for market_id, detail in con.execute(query).fetchall():
            problems.append(Problem(name, detail, severity, table, market_id))

    for table in ("orderbook_snapshots", "market_trades", "settlements"):
        scan(
            "orphan_market",
            table,
            f"SELECT DISTINCT market_id, 'no market record' FROM {table} "  # noqa: S608
            "WHERE market_id NOT IN (SELECT market_id FROM market_versions)",
        )
    scan(
        "crossed_book",
        "orderbook_snapshots",
        "SELECT market_id, count(*) || ' crossed snapshots' FROM orderbook_snapshots "
        "WHERE book_state = 'crossed' GROUP BY 1",
        "warning",
    )
    scan(
        "event_after_receipt",
        "orderbook_snapshots",
        "SELECT market_id, count(*) || ' books stamped over 5 s after receipt' "
        "FROM orderbook_snapshots WHERE event_at > received_at + INTERVAL 5 SECOND GROUP BY 1",
    )
    scan(
        "settlement_changed",
        "settlements",
        "SELECT market_id, count(*) || ' different results' FROM settlements "
        "GROUP BY 1 HAVING count(*) > 1",
    )
    # The published opening and closing averages must agree with the published result.
    scan(
        "settlement_mismatch",
        "settlements",
        "SELECT m.market_id, 'result ' || s.outcome || ', open ' || m.strike || ', close ' || "
        "m.close_reference FROM final_settlements s JOIN markets m USING (market_id) "
        "WHERE (m.close_reference > m.strike AND s.outcome <> 'yes') "
        "OR (m.close_reference < m.strike AND s.outcome <> 'no')",
    )
    late = iso(now - timedelta(hours=1))
    scan(
        "missing_settlement",
        "settlements",
        "SELECT market_id, 'closed over an hour ago with no result' FROM markets "  # noqa: S608
        f"WHERE close_at < TIMESTAMPTZ '{late}' "
        "AND market_id NOT IN (SELECT market_id FROM settlements)",
    )
    return problems


def observation_gaps(
    con: duckdb.DuckDBPyConnection,
    table: str,
    time_column: str,
    market_id: str,
    max_gap_s: float,
    start: datetime,
    end: datetime,
) -> list[tuple[datetime, datetime]]:
    """Silences longer than max_gap_s in [start, end], including at both edges."""
    if (table, time_column) not in {
        ("orderbook_snapshots", "received_at"),
        ("market_trades", "event_at"),
    }:
        raise ValueError(f"unsupported: {table}.{time_column}")
    rows = con.execute(
        f"SELECT DISTINCT {time_column} FROM {table} WHERE market_id = ? "  # noqa: S608
        f"AND {time_column} BETWEEN ? AND ? ORDER BY 1",
        (market_id, start, end),
    ).fetchall()
    times = [start, *(r[0] for r in rows), end]
    limit = timedelta(seconds=max_gap_s)
    return [(a, b) for a, b in pairwise(times) if b - a > limit]
