"""Read side: an in-memory DuckDB over the Parquet files. It cannot change them.

Research code must read through read_as_of(), which is where look-ahead is stopped.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import duckdb
import polars as pl

from green_candle.errors import IntegrityError, LeakageError
from green_candle.fees import FeeBook
from green_candle.records import AVAILABILITY_ASSUMED
from green_candle.timeutil import ensure_utc
from green_candle.vault.schema import SCHEMA_VERSION, TABLES, VIEWS


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    con.execute("SET memory_limit='4GB'")  # the collector host has 8 GB in total
    con.execute("SET autoinstall_known_extensions=false")  # never downloads anything
    return con


def table_files(data_dir: Path, table: str) -> list[str]:
    return sorted(p.as_posix() for p in (data_dir / "clean" / table).rglob("part-*.parquet"))


def file_list(files: Sequence[str]) -> str:
    """A SQL list of paths."""
    return "[" + ", ".join("'" + f.replace("'", "''") + "'" for f in files) + "]"


def open_catalog(data_dir: Path) -> duckdb.DuckDBPyConnection:
    con = connect()
    for table in TABLES.values():
        files = table_files(data_dir, table.name)
        if not files:
            con.execute(table.ddl)
            continue
        source = f"read_parquet({file_list(files)}, hive_partitioning=false)"
        con.execute(f"CREATE VIEW {table.name} AS SELECT * FROM {source}")  # noqa: S608
        newest = con.execute(f"SELECT max(schema_version) FROM {table.name}").fetchone()[0]  # noqa: S608
        if newest > SCHEMA_VERSION:
            raise IntegrityError(f"{table.name} has schema {newest}, newer than this code")
    for name, query in VIEWS.items():
        con.execute(f"CREATE VIEW {name} AS {query}")
    _add_fee_schedules(con, FeeBook.load())
    return con


def _add_fee_schedules(con: duckdb.DuckDBPyConnection, book: FeeBook) -> None:
    """Fees come from the reviewed file in Git, so there is no second copy to drift from it."""
    names = [
        *("fee_id", "exchange_id", "channel", "liquidity_role", "kind", "coefficient"),
        *("rebate_fraction", "rounding", "label", "source_url", "valid_from", "valid_to"),
    ]
    marks = ", ".join("?" for _ in names)
    con.executemany(
        f"INSERT INTO fee_schedules ({', '.join(names)}) VALUES ({marks})",  # noqa: S608
        [[getattr(s, n) for n in names] for s in book.schedules],
    )


def read_as_of(
    con: duckdb.DuckDBPyConnection,
    table: str,
    as_of: datetime,
    *,
    market_id: str | None = None,
    allow_assumed: bool = False,
) -> pl.DataFrame:
    """Only rows that a live observer could have had by as_of.

    Rows of unknown availability are left out. Rows whose availability is an assumed delay are
    left out too, unless asked for, and a result that uses them must say so. For versioned tables,
    returns the version that was the latest at that time, not the latest today.
    """
    spec = TABLES[table]
    if not spec.observed:
        raise LeakageError(f"{table} has no availability time. Select it by its validity dates")
    query = f"SELECT * FROM {table} WHERE available_at <= $as_of"  # noqa: S608 - name from TABLES
    params: dict[str, object] = {"as_of": ensure_utc(as_of)}
    if not allow_assumed:
        query += f" AND availability_basis <> '{AVAILABILITY_ASSUMED}'"
    if market_id is not None:
        if "market_id" not in spec.body:
            raise ValueError(f"{table} has no market_id")
        query += " AND market_id = $market_id"
        params["market_id"] = market_id
    if spec.on_change:
        group = ", ".join(spec.on_change)
        query += (
            f" QUALIFY row_number() OVER (PARTITION BY {group} ORDER BY available_at DESC,"
            " received_at DESC) = 1"
        )
    # A separate cursor, so that a caller's half-read result does not get in the way.
    cursor = con.cursor()
    cursor.execute("SET TimeZone='UTC'")
    return cursor.sql(f"{query} ORDER BY available_at, {', '.join(spec.key)}", params=params).pl()


def assert_available(frame: pl.DataFrame, as_of: datetime) -> pl.DataFrame:
    """Second check, for data that reached a model by any other route."""
    if "available_at" not in frame.columns:
        raise LeakageError("frame has no available_at column")
    late = frame.filter(
        pl.col("available_at").is_null() | (pl.col("available_at") > ensure_utc(as_of))
    )
    if late.height:
        raise LeakageError(f"{late.height} rows were not available at {as_of.isoformat()}")
    return frame
