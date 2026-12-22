"""Import of permitted dataset files. They pass through RAW and CLEAN like live data."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import IO

from green_candle.errors import IntegrityError, InvalidRecord
from green_candle.permissions import PermissionRegister, Use
from green_candle.records import (
    AVAILABILITY_ASSUMED,
    AVAILABILITY_UNKNOWN,
    CleanRow,
    Problem,
    RawRecord,
    stable_hash,
    to_decimal,
)
from green_candle.timeutil import from_epoch, parse_utc
from green_candle.vault.fsutil import sha256_file
from green_candle.vault.store import Vault

MAX_BYTES = 1_000_000_000  # Larger datasets need Christine's approval
CHUNK_LINES = 5_000


@contextmanager
def _open_text(path: Path) -> Iterator[IO[bytes]]:
    if path.suffix != ".zip":
        with path.open("rb") as handle:
            yield handle
        return
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) != 1 or not members[0].filename.endswith(".csv"):
            raise InvalidRecord("the archive must hold exactly one CSV file")
        if members[0].file_size > MAX_BYTES:
            raise InvalidRecord("the unpacked file is larger than 1 GB")
        with archive.open(members[0]) as handle:
            yield handle


def import_file(
    vault: Vault,
    register: PermissionRegister,
    path: Path,
    *,
    source_id: str,
    stream: str,
    has_header: bool,
    expected_sha256: str | None = None,
    assumed_delay_ms: int | None = None,
) -> int:
    """Store a local CSV, or a zipped CSV, in RAW. Returns its line count.

    Importing the same file again does nothing. A changed file under a known name is refused.
    """
    permit = register.require(source_id, Use.COLLECT, Use.STORE)
    if path.stat().st_size > MAX_BYTES:
        raise InvalidRecord(f"{path.name} is larger than 1 GB. Ask before importing it")
    sha256 = sha256_file(path)
    if expected_sha256 is not None and sha256 != expected_sha256.lower():
        raise IntegrityError(f"{path.name} does not match the publisher's checksum")
    cursor = f"file:{stream}:{path.name}"
    known = vault.state.cursor(source_id, cursor)
    if known == sha256:
        return 0
    if known is not None:
        raise IntegrityError(f"{path.name} differs from the file already imported under that name")
    context = {"file": path.name, "file_sha256": sha256}
    if assumed_delay_ms is not None:
        context["assumed_delay_ms"] = str(assumed_delay_ms)
    lines = 0
    with _open_text(path) as handle:
        header = handle.readline() if has_header else b""
        first = 2 if has_header else 1
        while chunk := [line for _, line in zip(range(CHUNK_LINES), handle, strict=False)]:
            now = vault.clock()
            record = RawRecord(
                source_id,
                stream,
                f"file:{path.name}",
                200,
                header + b"".join(chunk),
                now,
                now,
                {**context, "first_line": str(first + lines)},
                "dataset",
            )
            vault.store(permit, [record])
            lines += len(chunk)
    vault.flush()
    vault.state.set_cursor(source_id, cursor, sha256, vault.clock())
    return lines


_REPORT = re.compile(r"^\d{8}-time-and-sales\.csv$")
_UPDOWN = re.compile(r"^(?:[a-z]+-)?(btc|eth|sol|xrp)-updown-(?:5m|15m)-")


class TimeAndSalesNormalizer:
    """Polymarket US daily Time and Sales report.

    The report has no trade id and no side. The id is therefore the report name and line number,
    the side stays unknown, and the time at which a live observer saw the trade is unknown too.
    """

    source_id = "polymarket_us_reports"
    version = 1

    def to_rows(self, record: RawRecord) -> Iterable[CleanRow | Problem]:
        name = record.context["file"]
        if not _REPORT.match(name):
            raise InvalidRecord(f"unexpected report name {name}")
        reader = csv.DictReader(io.StringIO(record.text()))
        needed = {"Transaction Time", "Symbol", "Last Price", "Last Quantity"}
        if not needed <= set(reader.fieldnames or ()):
            raise InvalidRecord(f"{name}: columns are {reader.fieldnames}")
        first = int(record.context["first_line"])
        for offset, row in enumerate(reader):
            match = _UPDOWN.match(row["Symbol"] or "")
            if match is None:
                continue  # the report covers every contract on the exchange
            line = first + offset
            try:
                values = {
                    "event_at": parse_utc(row["Transaction Time"]),
                    "yes_price": to_decimal(row["Last Price"], "Last Price"),
                    "size": to_decimal(row["Last Quantity"], "Last Quantity"),
                }
            except InvalidRecord as exc:
                yield Problem("invalid_trade", f"{name} line {line}: {exc}", table="market_trades")
                continue
            yield CleanRow(
                "market_trades",
                {
                    "exchange_id": "polymarket_us",
                    "native_trade_id": stable_hash(name, line),
                    "trade_id_basis": "derived",
                    "market_id": f"polymarket_us:{row['Symbol']}",
                    "asset_id": match.group(1).upper(),
                    "taker_side": None,
                    "collection_mode": "dataset",
                    "availability_basis": AVAILABILITY_UNKNOWN,
                    "available_at": None,
                    **values,
                },
            )


_KLINE = re.compile(r"^(BTC|ETH|SOL|XRP)USDT-(1s|1m)-\d{4}-\d{2}(?:-\d{2})?\.(?:csv|zip)$")


class BinanceKlineNormalizer:
    """Binance Vision spot candles. A feature input only, never the settlement price."""

    source_id = "binance_vision"
    version = 1

    def to_rows(self, record: RawRecord) -> Iterable[CleanRow | Problem]:
        name = record.context["file"]
        match = _KLINE.match(name)
        if match is None:
            raise InvalidRecord(f"unexpected file name {name}")
        asset, seconds = match.group(1), {"1s": 1, "1m": 60}[match.group(2)]
        delay = record.context.get("assumed_delay_ms")
        for number, row in enumerate(csv.reader(io.StringIO(record.text()))):
            line = int(record.context["first_line"]) + number
            try:
                if len(row) != 12:
                    raise InvalidRecord(f"{len(row)} columns, expected 12")
                # Spot files changed from milliseconds to microseconds on 2025-01-01.
                unit = {13: "ms", 16: "us"}.get(len(row[0]))
                if unit is None or not row[0].isdigit() or not row[8].isdigit():
                    raise InvalidRecord(f"unreadable time or count: {row[0]!r}, {row[8]!r}")
                start = from_epoch(int(row[0]), unit)
                prices = dict(
                    zip(
                        ("open", "high", "low", "close"),
                        (to_decimal(v) for v in row[1:5]),
                        strict=True,
                    )
                )
            except InvalidRecord as exc:
                detail = f"{name} line {line}: {exc}"
                yield Problem("invalid_candle", detail, table="reference_prices")
                continue
            known = None
            if delay is not None:
                known = start + timedelta(seconds=seconds, milliseconds=int(delay))
            yield CleanRow(
                "reference_prices",
                {
                    "exchange_id": "binance",
                    "symbol": f"{asset}USDT",
                    "asset_id": asset,
                    "event_at": start,
                    "interval_seconds": seconds,
                    **prices,
                    "tick_count": int(row[8]),
                    "is_gap_filled": int(row[8]) == 0,
                    "is_settlement_source": False,
                    "available_at": known,
                    "availability_basis": AVAILABILITY_ASSUMED if known else AVAILABILITY_UNKNOWN,
                },
            )
