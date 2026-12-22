"""CLEAN layer: raw files become typed, deduplicated Parquet.

Loading is repeatable. A crash at any point is repaired by running the same load again.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa

from green_candle.errors import GreenCandleError, IntegrityError
from green_candle.records import (
    AVAILABILITY_LIVE,
    AVAILABILITY_UNKNOWN,
    CleanRow,
    Normalizer,
    Problem,
    RawRecord,
    stable_hash,
)
from green_candle.vault import catalog
from green_candle.vault.fsutil import publish, sha256_file
from green_candle.vault.raw import read_raw
from green_candle.vault.schema import SCHEMA_VERSION, TABLES, Table

# Columns that say how a row reached us rather than what it says.
_META = {
    "received_at",
    "available_at",
    "availability_basis",
    "source_id",
    "raw_file",
    "raw_line",
    "ingested_at",
    "schema_version",
    "collection_mode",
}


@dataclass
class LoadResult:
    rows_in: int = 0
    rows_out: int = 0
    duplicates: int = 0
    by_table: Counter = field(default_factory=Counter)
    files: list[Path] = field(default_factory=list)
    problems: list[tuple[int, Problem]] = field(default_factory=list)


def load_raw_file(
    data_dir: Path, raw_path: str, sha256: str, normalizer: Normalizer, now: datetime
) -> LoadResult:
    path = data_dir / raw_path
    if sha256_file(path) != sha256:
        raise IntegrityError(f"raw file does not match its recorded checksum: {raw_path}")
    result = LoadResult()
    rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for line, record in read_raw(path):
        result.rows_in += 1
        for item in _normalize(normalizer, record):
            if isinstance(item, Problem):
                result.problems.append((line, item))
                continue
            values = _with_provenance(item, record, raw_path, line, now)
            rows[item.table].append(values)
    con = catalog.connect()
    for name, batch in rows.items():
        _write_table(con, data_dir, TABLES[name], batch, (sha256, normalizer.version), result)
    return result


def _normalize(normalizer: Normalizer, record: RawRecord) -> list[CleanRow | Problem]:
    """All of a record's rows, or a problem. A half-parsed record never becomes data."""
    try:
        return list(normalizer.to_rows(record))
    except GreenCandleError as exc:
        return [Problem("invalid_record", f"{record.stream}: {exc}")]


def _with_provenance(
    row: CleanRow, record: RawRecord, raw_path: str, line: int, now: datetime
) -> dict[str, Any]:
    values = dict(row.values)
    if TABLES[row.table].observed:
        values.setdefault("received_at", record.received_at)
        if "availability_basis" not in values:
            live = record.collection_mode == "live"
            values["availability_basis"] = AVAILABILITY_LIVE if live else AVAILABILITY_UNKNOWN
            values["available_at"] = record.received_at if live else None
    values.update(
        source_id=record.source_id,
        raw_file=raw_path,
        raw_line=line,
        ingested_at=now,
        schema_version=SCHEMA_VERSION,
    )
    return values


def _write_table(
    con: duckdb.DuckDBPyConnection,
    data_dir: Path,
    table: Table,
    batch: list[dict[str, Any]],
    identity: tuple[str, int],
    result: LoadResult,
) -> None:
    con.execute(table.ddl)
    schema = con.sql(f"SELECT * FROM {table.name} LIMIT 0").to_arrow_table().schema  # noqa: S608
    batch = _drop_repeats(table, batch, result)
    good = _insert(con, table, schema, batch, result)
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in good:
        groups[_partition(table, row)].append(row)
    for partition, rows in sorted(groups.items()):
        folder = data_dir / "clean" / table.name / partition
        rows = _drop_stored(con, table, schema, folder, rows, result)
        if not rows:
            continue
        con.execute(f"DELETE FROM {table.name}")  # noqa: S608 - in-memory staging table
        _append(con, table, schema, rows)
        folder.mkdir(parents=True, exist_ok=True)
        part = f"part-{stable_hash(*identity, table.name, partition)[:20]}.parquet"
        temporary = folder / f"{part}.tmp"
        order = ", ".join(table.key)
        options = (
            f"FORMAT parquet, COMPRESSION zstd, KV_METADATA {{schema_version: '{SCHEMA_VERSION}'}}"
        )
        query = f"SELECT * FROM {table.name} ORDER BY {order}"  # noqa: S608
        con.execute(f"COPY ({query}) TO '{_quote(temporary)}' ({options})")
        publish(temporary, folder / part)
        result.files.append(folder / part)
        result.rows_out += len(rows)
        result.by_table[table.name] += len(rows)


def _quote(path: Path) -> str:
    return path.as_posix().replace("'", "''")


def _partition(table: Table, row: dict[str, Any]) -> str:
    parts = [f"exchange={row['exchange_id']}"]
    if table.by_asset:
        parts.append(f"asset={row['asset_id']}")
    if table.date_column:
        parts.append(f"date={row[table.date_column].date().isoformat()}")
    return "/".join(parts)


def _key(table: Table, row: dict[str, Any]) -> tuple:
    return tuple(row.get(k) for k in table.key)


def _differences(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    names = (set(old) | set(new)) - _META
    return sorted(n for n in names if old.get(n) != new.get(n))


def _drop_repeats(
    table: Table, batch: list[dict[str, Any]], result: LoadResult
) -> list[dict[str, Any]]:
    """Remove repeats inside one batch. The first wins, and a conflicting repeat is reported."""
    seen: dict[tuple, dict[str, Any]] = {}
    for row in batch:
        first = seen.setdefault(_key(table, row), row)
        if first is not row:
            _count_repeat(table, first, row, result)
    return list(seen.values())


def _count_repeat(
    table: Table, old: dict[str, Any], new: dict[str, Any], result: LoadResult
) -> None:
    result.duplicates += 1
    if changed := _differences(old, new):
        detail = f"key {_key(table, new)} repeated with different {changed}. First one kept"
        problem = Problem("conflicting_duplicate", detail, "error", table.name)
        result.problems.append((new["raw_line"], problem))


def _append(
    con: duckdb.DuckDBPyConnection, table: Table, schema: pa.Schema, rows: Sequence[dict[str, Any]]
) -> None:
    for row in rows:
        if unknown := set(row) - set(schema.names):
            raise ValueError(f"columns not in {table.name}: {sorted(unknown)}")
    # Arrow refuses a Decimal with more places than its column, so nothing is rounded silently.
    arrow = pa.Table.from_pylist(list(rows), schema=pa.schema(schema))
    con.register("incoming", arrow)
    try:
        con.execute(f"INSERT INTO {table.name} SELECT * FROM incoming")  # noqa: S608
    finally:
        con.unregister("incoming")


def _insert(
    con: duckdb.DuckDBPyConnection,
    table: Table,
    schema: pa.Schema,
    batch: list[dict[str, Any]],
    result: LoadResult,
) -> list[dict[str, Any]]:
    """Apply the schema. If the batch fails, retry row by row to isolate the bad ones."""
    errors = (pa.ArrowException, duckdb.Error, ValueError, TypeError, OverflowError)
    try:
        _append(con, table, schema, batch)
        return batch
    except errors:
        good = []
    for row in batch:
        try:
            _append(con, table, schema, [row])
            good.append(row)
        except errors as exc:
            reason = str(exc).splitlines()[0]
            market = row.get("market_id")
            problem = Problem("schema_violation", reason, "error", table.name, market)
            result.problems.append((row["raw_line"], problem))
    return good


def _drop_stored(
    con: duckdb.DuckDBPyConnection,
    table: Table,
    schema: pa.Schema,
    folder: Path,
    rows: list[dict[str, Any]],
    result: LoadResult,
) -> list[dict[str, Any]]:
    """Remove rows that this partition already holds."""
    files = sorted(p.as_posix() for p in folder.glob("part-*.parquet"))
    stored: list[dict[str, Any]] = []
    lookup = table.on_change or table.key
    if files:
        keys = pa.Table.from_pylist(
            [{k: r.get(k) for k in lookup} for r in rows],
            schema=pa.schema([schema.field(k) for k in lookup]),
        )
        con.register("wanted", keys)
        source = f"read_parquet({catalog.file_list(files)}, hive_partitioning=false)"
        match = " AND ".join(f"s.{k} = w.{k}" for k in lookup)
        query = f"SELECT s.* FROM {source} s SEMI JOIN wanted w ON {match}"  # noqa: S608
        stored = con.sql(query).to_arrow_table().to_pylist()
        con.unregister("wanted")
    known = {_key(table, r): r for r in stored}
    fresh = []
    for row in rows:
        old = known.get(_key(table, row))
        if old is None:
            fresh.append(row)
        else:
            _count_repeat(table, old, _as_stored(row, schema), result)
    return _changes_only(table, stored, fresh, result) if table.on_change else fresh


def _as_stored(row: dict[str, Any], schema: pa.Schema) -> dict[str, Any]:
    return pa.Table.from_pylist([row], schema=schema).to_pylist()[0]


def _changes_only(
    table: Table, stored: list[dict[str, Any]], fresh: list[dict[str, Any]], result: LoadResult
) -> list[dict[str, Any]]:
    """Keep a version only when it differs from the one before it in time."""
    history: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for row in stored + fresh:
        history[tuple(row[g] for g in table.on_change)].append(row)
    new = {id(r) for r in fresh}
    keep = []
    for versions in history.values():
        versions.sort(key=lambda r: r["received_at"])
        previous = None
        for row in versions:
            if id(row) in new and row["content_hash"] == previous:
                result.duplicates += 1
                continue
            previous = row["content_hash"]
            if id(row) in new:
                keep.append(row)
    return keep
