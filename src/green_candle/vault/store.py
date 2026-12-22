"""The one object that writes to VAULT. A lock file keeps it to one process."""

from __future__ import annotations

import fcntl
import shutil
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from green_candle.errors import GreenCandleError, IntegrityError
from green_candle.permissions import Permit, Use
from green_candle.records import Normalizer, Problem, RawRecord
from green_candle.timeutil import Clock, utc_now
from green_candle.vault import raw
from green_candle.vault.backup import STATE_NAME
from green_candle.vault.clean import LoadResult, load_raw_file
from green_candle.vault.state import State


class Vault:
    def __init__(
        self,
        data_dir: Path,
        *,
        clock: Clock = utc_now,
        rotate_seconds: int = 900,
        rotate_bytes: int = 64_000_000,
        min_free_gb: float = 0,
    ) -> None:
        self.data_dir = data_dir
        self.clock = clock
        self._rotation = {"rotate_seconds": rotate_seconds, "rotate_bytes": rotate_bytes}
        self._min_free = min_free_gb * 1e9
        self._writers: dict[tuple[str, str], raw.RawWriter] = {}
        for name in ("raw", "clean", "derived", "state"):
            (data_dir / name).mkdir(parents=True, exist_ok=True)
        self._lock = (data_dir / "state" / "vault.lock").open("w")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self._lock.close()
            raise GreenCandleError("another process is already writing to this vault") from exc
        try:
            self.state = State(data_dir / "state" / STATE_NAME)
            self.recovery = self._recover()
        except BaseException:
            self._lock.close()
            raise

    def __enter__(self) -> Vault:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        for writer in self._writers.values():
            self._register(writer.close())
        self._writers.clear()
        self.state.close()
        self._lock.close()

    def _register(self, files: Sequence[raw.RawFile]) -> None:
        for file in files:
            self.state.add_raw_file(file)

    def _recover(self) -> raw.Recovery:
        """Finish what a crash interrupted, and report it."""
        for temporary in (self.data_dir / "clean").rglob("*.tmp"):
            temporary.unlink()
        recovery = raw.recover(self.data_dir)
        known = {row["path"] for row in self.state.raw_files()}
        for path in sorted((self.data_dir / "raw").rglob(f"*{raw.SUFFIX}")):
            if path.relative_to(self.data_dir).as_posix() not in known:
                self.state.add_raw_file(raw.describe(self.data_dir, path))
        for fragment in recovery.torn:
            problem = Problem("torn_write", f"uncommitted fragment kept at {fragment}", "warning")
            self.state.add_problem("vault", problem, self.clock())
        return recovery

    def check_disk(self) -> None:
        free = shutil.disk_usage(self.data_dir).free
        if free < self._min_free:
            raise GreenCandleError(f"only {free / 1e9:.1f} GB free. Recording stopped")

    def store(self, permit: Permit, records: list[RawRecord]) -> None:
        """Commit records to RAW. On return they are on disk."""
        self.check_disk()
        for record in records:
            permit.check(record.source_id, Use.STORE)
        streams: dict[tuple[str, str], list[RawRecord]] = {}
        for record in records:
            streams.setdefault((record.source_id, record.stream), []).append(record)
        for key, group in streams.items():
            if key not in self._writers:
                self._writers[key] = raw.RawWriter(
                    self.data_dir, *key, clock=self.clock, **self._rotation
                )
            self._register(self._writers[key].append(group))

    def flush(self) -> None:
        """Close the open raw files so that they can be loaded."""
        for writer in self._writers.values():
            self._register(writer.close())

    def load_pending(self, normalizer: Normalizer) -> list[LoadResult]:
        """Load every raw file that this normalizer version has not seen."""
        name = f"{normalizer.source_id}@{normalizer.version}"
        results = []
        for row in self.state.pending_loads(name, normalizer.source_id):
            now = self.clock()
            result = load_raw_file(self.data_dir, row["path"], row["sha256"], normalizer, now)
            with self.state.transaction():
                for line, problem in result.problems:
                    self.state.add_problem(
                        normalizer.source_id, problem, now, raw_file=row["path"], raw_line=line
                    )
                self.state.db.execute(
                    "INSERT INTO loads VALUES (?,?,?,?,?,?,?)",
                    (
                        row["path"],
                        name,
                        now.isoformat(),
                        result.rows_in,
                        result.rows_out,
                        result.duplicates,
                        len(result.problems),
                    ),
                )
            results.append(result)
        return results

    def verify(self) -> int:
        """Re-read every recorded raw file. Returns how many matched."""
        rows = self.state.raw_files()
        for row in rows:
            path = self.data_dir / row["path"]
            if not path.is_file():
                raise IntegrityError(f"raw file is missing: {row['path']}")
            if raw.describe(self.data_dir, path).sha256 != row["sha256"]:
                raise IntegrityError(f"raw file changed: {row['path']}")
        return len(rows)

    def gap_issue(
        self, source_id: str, stream: str, table: str, start: datetime, end: datetime
    ) -> None:
        seconds = int((end - start).total_seconds())
        problem = Problem("collection_gap", f"{stream}: no data for {seconds} s", "error", table)
        self.state.add_problem(source_id, problem, self.clock(), start=start, end=end)
