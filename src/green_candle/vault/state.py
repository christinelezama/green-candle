"""STATE and RESEARCH: one small SQLite file in WAL mode.

Holds cursors, heartbeats, the file list, health, quality issues and the experiment registry.
The registry only accepts new rows: triggers refuse updates and deletes.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from green_candle.errors import IntegrityError
from green_candle.records import Problem, stable_hash
from green_candle.timeutil import iso, parse_utc
from green_candle.vault.raw import RawFile

# Append a new step to change the schema. Never edit an old one.
MIGRATIONS: tuple[str, ...] = (
    """
CREATE TABLE raw_files (
  path TEXT PRIMARY KEY, sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, rows INTEGER NOT NULL,
  first_received_at TEXT NOT NULL, last_received_at TEXT NOT NULL);
CREATE TABLE loads (
  raw_path TEXT NOT NULL, normalizer TEXT NOT NULL, loaded_at TEXT NOT NULL,
  rows_in INTEGER NOT NULL, rows_out INTEGER NOT NULL, duplicates INTEGER NOT NULL,
  problems INTEGER NOT NULL, PRIMARY KEY (raw_path, normalizer));
CREATE TABLE cursors (
  source_id TEXT NOT NULL, stream TEXT NOT NULL, value TEXT NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY (source_id, stream));
CREATE TABLE heartbeats (
  source_id TEXT NOT NULL, stream TEXT NOT NULL, last_success_at TEXT, last_event_at TEXT,
  last_error_at TEXT, last_error TEXT, PRIMARY KEY (source_id, stream));
CREATE TABLE ingestion_health (
  source_id TEXT NOT NULL, stream TEXT NOT NULL, minute_at TEXT NOT NULL,
  received INTEGER NOT NULL DEFAULT 0, errors INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (source_id, stream, minute_at));
CREATE TABLE data_quality_issues (
  issue_id TEXT PRIMARY KEY, detected_at TEXT NOT NULL, source_id TEXT NOT NULL,
  check_name TEXT NOT NULL, severity TEXT NOT NULL, table_name TEXT NOT NULL,
  market_id TEXT, range_start TEXT, range_end TEXT, raw_file TEXT, raw_line INTEGER,
  detail TEXT NOT NULL);
CREATE TABLE experiment_registry (
  experiment_id TEXT PRIMARY KEY, hypothesis_id TEXT NOT NULL, parent_id TEXT,
  registered_at TEXT NOT NULL, primary_metric TEXT NOT NULL, config TEXT NOT NULL,
  code_commit TEXT NOT NULL, dataset_version TEXT NOT NULL, dev_range TEXT NOT NULL,
  validation_range TEXT NOT NULL, test_range TEXT NOT NULL, seed INTEGER NOT NULL);
CREATE TABLE experiment_events (
  event_id INTEGER PRIMARY KEY, experiment_id TEXT NOT NULL REFERENCES experiment_registry,
  at TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN
    ('started','completed','failed','abandoned','test_opened','concluded')),
  detail TEXT NOT NULL);
CREATE TRIGGER registry_no_update BEFORE UPDATE ON experiment_registry
  BEGIN SELECT RAISE(ABORT, 'experiment registry is append-only'); END;
CREATE TRIGGER registry_no_delete BEFORE DELETE ON experiment_registry
  BEGIN SELECT RAISE(ABORT, 'experiment registry is append-only'); END;
CREATE TRIGGER events_no_update BEFORE UPDATE ON experiment_events
  BEGIN SELECT RAISE(ABORT, 'experiment events are append-only'); END;
CREATE TRIGGER events_no_delete BEFORE DELETE ON experiment_events
  BEGIN SELECT RAISE(ABORT, 'experiment events are append-only'); END;
CREATE TRIGGER test_opened_once BEFORE INSERT ON experiment_events
  WHEN NEW.kind = 'test_opened' AND EXISTS (
    SELECT 1 FROM experiment_events e JOIN experiment_registry r USING (experiment_id)
    WHERE e.kind = 'test_opened' AND r.hypothesis_id =
      (SELECT hypothesis_id FROM experiment_registry WHERE experiment_id = NEW.experiment_id))
  BEGIN SELECT RAISE(ABORT, 'the test block was already opened for this hypothesis'); END;
""",
)


class State:
    def __init__(self, path: Path, migrations: Sequence[str] = MIGRATIONS) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        for pragma in ("journal_mode=WAL", "synchronous=FULL", "foreign_keys=ON"):
            self.db.execute(f"PRAGMA {pragma}")
        if self.db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            self.db.close()
            raise IntegrityError(f"{path} is damaged. Restore it from a backup")
        self._migrate(migrations)

    def _migrate(self, migrations: Sequence[str]) -> None:
        current = self.version
        if current > len(migrations):
            self.db.close()
            raise IntegrityError(
                f"{self.path} has schema {current}, newer than this code ({len(migrations)})"
            )
        for number in range(current, len(migrations)):
            # executescript commits on its own, so the transaction is part of the script.
            done = f"PRAGMA user_version={number + 1};COMMIT;"
            script = f"BEGIN IMMEDIATE;{migrations[number]};{done}"
            try:
                self.db.executescript(script)
            except sqlite3.Error:
                if self.db.in_transaction:
                    self.db.execute("ROLLBACK")
                self.db.close()
                raise

    @property
    def version(self) -> int:
        return self.db.execute("PRAGMA user_version").fetchone()[0]

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    # Raw files and loads
    def add_raw_file(self, f: RawFile) -> None:
        row = self.db.execute("SELECT sha256 FROM raw_files WHERE path = ?", (f.path,)).fetchone()
        if row is not None:
            if row["sha256"] != f.sha256:
                raise IntegrityError(f"raw file changed after it was recorded: {f.path}")
            return
        self.db.execute(
            "INSERT INTO raw_files VALUES (?,?,?,?,?,?)",
            (
                f.path,
                f.sha256,
                f.bytes,
                f.rows,
                iso(f.first_received_at),
                iso(f.last_received_at),
            ),
        )

    def raw_files(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM raw_files ORDER BY path").fetchall()

    def pending_loads(self, normalizer: str, source_id: str) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM raw_files WHERE substr(path, 1, ?) = ? AND path NOT IN "
            "(SELECT raw_path FROM loads WHERE normalizer = ?) ORDER BY first_received_at, path",
            (len(f"raw/{source_id}/"), f"raw/{source_id}/", normalizer),
        ).fetchall()

    # Cursors and health
    def set_cursor(self, source_id: str, stream: str, value: str, at: datetime) -> None:
        self.db.execute(
            "INSERT INTO cursors VALUES (?,?,?,?) ON CONFLICT DO UPDATE SET "
            "value = excluded.value, updated_at = excluded.updated_at",
            (source_id, stream, value, iso(at)),
        )

    def cursor(self, source_id: str, stream: str) -> str | None:
        row = self.db.execute(
            "SELECT value FROM cursors WHERE source_id = ? AND stream = ?", (source_id, stream)
        ).fetchone()
        return row["value"] if row else None

    def record_success(
        self, source_id: str, stream: str, at: datetime, event_at: datetime | None = None
    ) -> None:
        self.db.execute(
            "INSERT INTO heartbeats (source_id, stream, last_success_at, last_event_at) "
            "VALUES (?,?,?,?) ON CONFLICT DO UPDATE SET last_success_at = excluded.last_success_at,"
            " last_event_at = coalesce(excluded.last_event_at, last_event_at)",
            (source_id, stream, iso(at), iso(event_at) if event_at else None),
        )
        self._count(source_id, stream, at, "received")

    def record_error(self, source_id: str, stream: str, at: datetime, error: str) -> None:
        self.db.execute(
            "INSERT INTO heartbeats (source_id, stream, last_error_at, last_error) "
            "VALUES (?,?,?,?) ON CONFLICT DO UPDATE SET last_error_at = excluded.last_error_at,"
            " last_error = excluded.last_error",
            (source_id, stream, iso(at), error[:500]),
        )
        self._count(source_id, stream, at, "errors")

    def _count(self, source_id: str, stream: str, at: datetime, column: str) -> None:
        received, errors = (1, 0) if column == "received" else (0, 1)
        self.db.execute(
            "INSERT INTO ingestion_health VALUES (?,?,?,?,?) ON CONFLICT DO UPDATE SET "
            "received = received + excluded.received, errors = errors + excluded.errors",
            (source_id, stream, iso(at.replace(second=0, microsecond=0)), received, errors),
        )

    def add_problem(
        self,
        source_id: str,
        problem: Problem,
        at: datetime,
        *,
        raw_file: str | None = None,
        raw_line: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> None:
        """Repeats of the same problem on the same line are stored once."""
        span = (iso(start) if start else None, iso(end) if end else None)
        where = (problem.table, problem.market_id, raw_file, raw_line, *span)
        self.db.execute(
            "INSERT OR IGNORE INTO data_quality_issues VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                stable_hash(source_id, problem.check_name, problem.detail, *where),
                iso(at),
                source_id,
                problem.check_name,
                problem.severity,
                problem.table,
                problem.market_id,
                *span,
                raw_file,
                raw_line,
                problem.detail[:2000],
            ),
        )

    def issues(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM data_quality_issues ORDER BY detected_at").fetchall()

    # Experiments
    def register_experiment(self, *, at: datetime, config: dict, seed: int, **text: str) -> str:
        """Must be called before results exist. Returns the experiment id."""
        fields = (
            "hypothesis_id",
            "primary_metric",
            "code_commit",
            "dataset_version",
            "dev_range",
            "validation_range",
            "test_range",
        )
        missing = [f for f in fields if not text.get(f)]
        unknown = set(text) - {*fields, "parent_id"}
        if missing or unknown:
            raise ValueError(f"experiment fields missing {missing}, unknown {sorted(unknown)}")
        body = json.dumps(config, sort_keys=True)
        experiment_id = stable_hash(iso(at), body, seed, sorted(text.items()))[:16]
        self.db.execute(
            "INSERT INTO experiment_registry VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                experiment_id,
                text["hypothesis_id"],
                text.get("parent_id"),
                iso(at),
                text["primary_metric"],
                body,
                text["code_commit"],
                text["dataset_version"],
                text["dev_range"],
                text["validation_range"],
                text["test_range"],
                seed,
            ),
        )
        return experiment_id

    def experiment_event(self, experiment_id: str, kind: str, detail: str, at: datetime) -> None:
        self.db.execute(
            "INSERT INTO experiment_events (experiment_id, at, kind, detail) VALUES (?,?,?,?)",
            (experiment_id, iso(at), kind, detail),
        )

    def export_registry(self) -> str:
        """The whole registry as JSON lines, for Git."""
        lines = []
        for table, order in (("experiment_registry", "registered_at"), ("experiment_events", "at")):
            query = f"SELECT * FROM {table} ORDER BY {order}"  # noqa: S608 - fixed names
            lines += [
                json.dumps({"table": table, **dict(r)}, sort_keys=True)
                for r in self.db.execute(query)
            ]
        return "".join(line + "\n" for line in lines)

    def minutes_received(
        self, source_id: str, stream: str, start: datetime, end: datetime
    ) -> set[datetime]:
        rows = self.db.execute(
            "SELECT minute_at FROM ingestion_health WHERE source_id = ? AND stream = ? "
            "AND received > 0 AND minute_at >= ? AND minute_at < ?",
            (source_id, stream, iso(start), iso(end)),
        )
        return {parse_utc(r["minute_at"]) for r in rows}

    def missing_minutes(
        self, source_id: str, stream: str, start: datetime, end: datetime
    ) -> list[tuple[datetime, datetime]]:
        """Runs of whole minutes in [start, end) with no successful response."""
        step = timedelta(minutes=1)
        start = start.replace(second=0, microsecond=0)
        have = self.minutes_received(source_id, stream, start, end)
        gaps: list[tuple[datetime, datetime]] = []
        minute = start
        while minute + step <= end:
            if minute not in have:
                if gaps and gaps[-1][1] == minute:
                    gaps[-1] = (gaps[-1][0], minute + step)
                else:
                    gaps.append((minute, minute + step))
            minute += step
        return gaps
