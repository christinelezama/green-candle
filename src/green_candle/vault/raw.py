"""RAW layer: exact responses, append-only, crash-safe.

A line counts as committed when append() returns, because it has been flushed to disk by then.
Open files end in .part. Closed files are compressed, checksummed and made read-only.
"""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import zstandard

from green_candle.errors import IntegrityError, InvalidRecord
from green_candle.records import RawRecord
from green_candle.timeutil import Clock, utc_now
from green_candle.vault.fsutil import fsync_dir, fsync_fd, publish, sha256_file

_NAME = re.compile(r"^[a-z0-9_]+$")
SUFFIX = ".ndjson.zst"
PART = ".ndjson.part"


@dataclass(frozen=True)
class RawFile:
    path: str  # relative to the data folder
    sha256: str
    bytes: int
    rows: int
    first_received_at: datetime
    last_received_at: datetime


class RawWriter:
    """Writes one stream of one source. Not shared between processes."""

    def __init__(
        self,
        data_dir: Path,
        source_id: str,
        stream: str,
        *,
        rotate_seconds: int = 900,
        rotate_bytes: int = 64_000_000,
        clock: Clock = utc_now,
    ) -> None:
        for name in (source_id, stream):
            if not _NAME.match(name):
                raise ValueError(f"unsafe name: {name!r}")
        self.data_dir = data_dir
        self.source_id, self.stream = source_id, stream
        self.rotate_seconds, self.rotate_bytes = rotate_seconds, rotate_bytes
        self.clock = clock
        self._handle = None
        self._path: Path | None = None
        self._opened_at: datetime | None = None
        self._size = 0

    def append(self, records: list[RawRecord]) -> list[RawFile]:
        """Store records durably. Returns any files that this call closed."""
        for record in records:
            if (record.source_id, record.stream) != (self.source_id, self.stream):
                raise ValueError("record belongs to another source or stream")
        if not records:
            return []
        closed = self.rotate_if_due()
        if self._handle is None:
            self._open()
        data = b"".join(r.to_line() for r in records)
        self._handle.write(data)
        self._handle.flush()
        fsync_fd(self._handle.fileno())
        self._size += len(data)
        return closed

    def rotate_if_due(self) -> list[RawFile]:
        if self._handle is None or self._opened_at is None:
            return []
        now = self.clock()
        due = (
            (now - self._opened_at).total_seconds() >= self.rotate_seconds
            or self._size >= self.rotate_bytes
            or now.date() != self._opened_at.date()
        )
        return self.close() if due else []

    def close(self) -> list[RawFile]:
        if self._handle is None or self._path is None:
            return []
        self._handle.close()
        self._handle = None
        return [finalize(self.data_dir, self._path)]

    def _open(self) -> None:
        now = self.clock()
        folder = (
            self.data_dir / "raw" / self.source_id / self.stream / f"date={now.date().isoformat()}"
        )
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{now.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:12]}{PART}"
        self._path = folder / name
        self._handle = self._path.open("xb")
        fsync_dir(folder)
        self._opened_at, self._size = now, 0


def finalize(data_dir: Path, part: Path) -> RawFile:
    """Compress a finished .part file, verify the copy, then remove the .part."""
    final = part.with_name(part.name.removesuffix(PART) + SUFFIX)
    if not final.exists():
        temporary = final.with_name(final.name + ".tmp")
        with part.open("rb") as source, temporary.open("wb") as target:
            zstandard.ZstdCompressor(level=9, write_checksum=True).copy_stream(source, target)
        publish(temporary, final)
    info = describe(data_dir, final)
    with part.open("rb") as handle:
        lines = sum(1 for _ in handle)
    if info.rows != lines:
        raise IntegrityError(f"compressed copy of {part.name} has {info.rows} of {lines} lines")
    part.unlink()
    fsync_dir(final.parent)
    final.chmod(0o444)
    return info


def describe(data_dir: Path, path: Path) -> RawFile:
    rows, first, last = 0, None, None
    for _, record in read_raw(path):
        rows += 1
        first = record.received_at if first is None else min(first, record.received_at)
        last = record.received_at if last is None else max(last, record.received_at)
    if first is None or last is None:
        raise IntegrityError(f"raw file is empty: {path}")
    return RawFile(
        path.relative_to(data_dir).as_posix(),
        sha256_file(path),
        path.stat().st_size,
        rows,
        first,
        last,
    )


def read_raw(path: Path) -> Iterator[tuple[int, RawRecord]]:
    """Yield (line number from 1, record). Any damage raises."""
    try:
        with path.open("rb") as handle:
            reader = zstandard.ZstdDecompressor().stream_reader(handle, read_across_frames=True)
            pending, number = b"", 0
            while chunk := reader.read(1 << 20):
                *lines, pending = (pending + chunk).split(b"\n")
                for line in lines:
                    number += 1
                    yield number, RawRecord.from_line(line)
            if pending:
                raise IntegrityError(f"{path} ends in the middle of a line")
    except zstandard.ZstdError as exc:
        raise IntegrityError(f"{path} is damaged: {exc}") from exc


@dataclass(frozen=True)
class Recovery:
    files: list[RawFile]
    torn: list[str]  # quarantined fragments of lines that were never committed


def recover(data_dir: Path) -> Recovery:
    """Close files left open by a crash. Run at start-up, before any writer opens."""
    files: list[RawFile] = []
    torn: list[str] = []
    root = data_dir / "raw"
    for temporary in sorted(root.rglob("*.tmp")):
        temporary.unlink()  # an unfinished copy; its .part is still complete
    for part in sorted(root.rglob(f"*{PART}")):
        good = 0
        with part.open("rb") as handle:
            for line in handle:
                if not line.endswith(b"\n"):
                    break
                try:
                    RawRecord.from_line(line)
                except InvalidRecord:
                    break
                good += len(line)
            handle.seek(good)
            tail = handle.read()
        if tail:
            folder = data_dir / "quarantine"
            folder.mkdir(parents=True, exist_ok=True)
            fragment = folder / f"{part.name}.torn"
            fragment.write_bytes(tail)
            with part.open("rb+") as handle:
                handle.truncate(good)
                os.fsync(handle.fileno())
            torn.append(fragment.relative_to(data_dir).as_posix())
        if good:
            files.append(finalize(data_dir, part))
        else:
            part.unlink()
    return Recovery(files, torn)
