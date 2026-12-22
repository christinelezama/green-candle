"""Interrupted writes, restart recovery, checksums, manifests, backup and state."""

from __future__ import annotations

import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest
from conftest import START, raw
from helpers import collect_minutes
from test_schema_and_clean import RowsFromBody, trade

from green_candle.errors import GreenCandleError, IntegrityError, InvalidRecord, PermissionBlocked
from green_candle.permissions import Use
from green_candle.records import Problem, RawRecord
from green_candle.scout.polymarket_us import PolymarketUSNormalizer
from green_candle.vault import catalog, clean
from green_candle.vault.backup import STATE_NAME, backup, restore
from green_candle.vault.manifest import build_manifest, verify_manifest, write_manifest
from green_candle.vault.raw import PART, SUFFIX, RawWriter, read_raw, recover
from green_candle.vault.state import MIGRATIONS, State
from green_candle.vault.store import Vault

WRITER = """
import sys
from datetime import UTC, datetime
from pathlib import Path
from green_candle.records import RawRecord
from green_candle.vault.raw import RawWriter

writer = RawWriter(Path(sys.argv[1]), "synthetic", "book", rotate_bytes=20_000)
number = 0
while True:
    now = datetime.now(UTC)
    body = f"{number}:" + "x" * 400
    writer.append([RawRecord("synthetic", "book", "u", 200, body.encode(), now, now)])
    print(number, flush=True)
    number += 1
"""


def raw_bodies(folder: Path) -> list[int]:
    files = sorted((folder / "raw").rglob(f"*{SUFFIX}"))
    return sorted(int(r.text().split(":")[0]) for f in files for _, r in read_raw(f))


def test_killing_the_writer_loses_no_committed_record(tmp_path):
    """SIGKILL at varied moments, across file rotations. This is a process crash, not power loss."""
    script = tmp_path / "writer.py"
    script.write_text(WRITER)
    for repeat in range(int(os.environ.get("GREEN_CANDLE_CRASH_REPEATS", "5"))):
        folder = tmp_path / f"run{repeat}"
        with subprocess.Popen(
            [sys.executable, str(script), str(folder)], stdout=subprocess.PIPE, text=True
        ) as process:
            for _ in range(1 + repeat * 7 % 90):
                process.stdout.readline()
            time.sleep(repeat % 10 / 2000)
            process.send_signal(signal.SIGKILL)
            seen = process.stdout.read().split()
        committed = repeat * 7 % 90 + 1 + len(seen)
        recover(folder)
        assert list(folder.rglob(f"*{PART}")) == []
        found = raw_bodies(folder)
        assert found[:committed] == list(range(committed))
        assert len(found) <= committed + 1  # one may have reached the disk before its report


def test_a_torn_last_line_is_quarantined_and_the_rest_is_kept(tmp_path, clock, permit):
    writer = RawWriter(tmp_path, "synthetic", "book", clock=clock)
    writer.append([raw("book", "0:a"), raw("book", "1:b")])
    writer._handle.close()  # as a crash would: closed by the system, never finalized
    part = next(tmp_path.rglob(f"*{PART}"))
    with part.open("ab") as handle:
        handle.write(raw("book", "2:c").to_line()[:50])
    with Vault(tmp_path, clock=clock) as vault:
        assert len(vault.recovery.torn) == 1
        assert (tmp_path / vault.recovery.torn[0]).stat().st_size == 50
        assert [i["check_name"] for i in vault.state.issues()] == ["torn_write"]
        assert vault.verify() == 1
    assert raw_bodies(tmp_path) == [0, 1]


def test_a_crash_while_compressing_is_repaired(tmp_path, clock):
    writer = RawWriter(tmp_path, "synthetic", "book", clock=clock)
    writer.append([raw("book", "0:a")])
    writer._handle.close()
    part = next(tmp_path.rglob(f"*{PART}"))
    part.with_name(part.name.removesuffix(PART) + SUFFIX + ".tmp").write_bytes(b"half")
    recover(tmp_path)
    assert raw_bodies(tmp_path) == [0]
    assert list(tmp_path.rglob("*.tmp")) == []


def test_a_crash_between_publishing_and_removing_the_part_is_repaired(tmp_path, clock, monkeypatch):
    writer = RawWriter(tmp_path, "synthetic", "book", clock=clock)
    writer.append([raw("book", "0:a")])
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", lambda *_, **__: (_ for _ in ()).throw(OSError("crash")))
        with pytest.raises(OSError, match="crash"):
            writer.close()
    assert len(list(tmp_path.rglob(f"*{PART}"))) == len(list(tmp_path.rglob(f"*{SUFFIX}"))) == 1
    with Vault(tmp_path, clock=clock) as vault:
        assert len(vault.state.raw_files()) == 1
    assert raw_bodies(tmp_path) == [0]


@pytest.mark.parametrize("fail_at", [1, 2, 3])
def test_an_interrupted_load_is_completed_by_running_it_again(
    tmp_path, clock, monkeypatch, fail_at
):
    """Stop after some Parquet files are written, restart, and compare with a clean run."""
    expected = collect_minutes(tmp_path / "whole", minutes=7)
    broken = collect_minutes(tmp_path / "broken", minutes=7)
    for path in (broken / "clean").rglob("*.parquet"):
        path.unlink()
    with sqlite3.connect(broken / "state" / STATE_NAME) as db:
        db.execute("DELETE FROM loads")
    db.close()
    real, calls = clean.publish, []

    def crash(source, target):
        calls.append(target)
        if len(calls) == fail_at:
            raise OSError("crash")
        real(source, target)

    clock.advance(3600)
    monkeypatch.setattr(clean, "publish", crash)
    with Vault(broken, clock=clock) as vault, pytest.raises(OSError, match="crash"):
        vault.load_pending(PolymarketUSNormalizer("synthetic"))
    monkeypatch.setattr(clean, "publish", real)
    with Vault(broken, clock=clock) as vault:
        vault.load_pending(PolymarketUSNormalizer("synthetic"))
        assert vault.load_pending(PolymarketUSNormalizer("synthetic")) == []
    assert list(broken.rglob("*.tmp")) == []
    one, two = catalog.open_catalog(expected), catalog.open_catalog(broken)
    filled = set()
    for name, table in catalog.TABLES.items():
        columns = "* EXCLUDE (raw_file, raw_line, ingested_at)" if table.observed else "*"
        query = f"SELECT {columns} FROM {name} ORDER BY ALL"
        rows = one.execute(query).fetchall()
        assert rows == two.execute(query).fetchall(), name
        filled |= {name} if rows else set()
    assert filled >= {"market_versions", "contract_rules", "orderbook_snapshots", "settlements"}


def test_closed_raw_files_are_read_only_and_tampering_is_detected(tmp_path, clock, permit):
    with Vault(tmp_path, clock=clock) as vault:
        vault.store(permit, [raw("rows", json.dumps([trade()]))])
        vault.flush()
        path = next(tmp_path.rglob(f"*{SUFFIX}"))
        assert path.stat().st_mode & 0o222 == 0
        assert vault.verify() == 1
        path.chmod(0o644)
        data = bytearray(path.read_bytes())
        data[len(data) // 2] ^= 0xFF
        path.write_bytes(data)
        with pytest.raises(IntegrityError):
            vault.verify()
        with pytest.raises(IntegrityError, match="checksum"):
            vault.load_pending(RowsFromBody())


def test_raw_lines_round_trip_exactly_including_binary():
    for body in (b'{"a": 1.10}\n', "é\u2028".encode(), b"\xff\x00\xfe", b""):
        record = raw("book", body, asset="BTC")
        line = record.to_line()
        assert line.count(b"\n") == 1
        assert RawRecord.from_line(line) == record
    with pytest.raises(InvalidRecord):
        RawRecord.from_line(line.replace(b'"body":""', b'"body":"changed"'))


def test_files_rotate_by_age_size_and_date(tmp_path, clock):
    writer = RawWriter(
        tmp_path, "synthetic", "book", rotate_seconds=60, rotate_bytes=10_000, clock=clock
    )
    assert writer.append([raw("book", "a")]) == []
    clock.advance(61)
    assert len(writer.append([raw("book", "b" * 10_000)])) == 1
    assert len(writer.append([raw("book", "c")])) == 1
    clock.now = clock.now.replace(hour=23, minute=59, second=59)
    writer.append([raw("book", "d")])
    clock.advance(2)
    assert len(writer.append([raw("book", "e")])) == 1
    writer.close()
    assert {p.parent.name for p in tmp_path.rglob(f"*{SUFFIX}")} == {
        "date=2026-12-22",
        "date=2026-12-23",
    }


def test_only_one_process_can_write(tmp_path, clock):
    with (
        Vault(tmp_path, clock=clock),
        pytest.raises(GreenCandleError, match="another process"),
    ):
        Vault(tmp_path, clock=clock)
    Vault(tmp_path, clock=clock).close()


def test_storing_needs_a_matching_permit_and_disk_space(tmp_path, clock, permit, register):
    collect_only = register.require("synthetic", Use.COLLECT)
    with Vault(tmp_path, clock=clock) as vault:
        with pytest.raises(PermissionBlocked):
            vault.store(collect_only, [raw("book", "a")])
        with pytest.raises(PermissionBlocked):
            vault.store(permit, [raw("book", "a", source="polymarket_us")])
        assert vault.state.raw_files() == []
    with (
        Vault(tmp_path, clock=clock, min_free_gb=10**9) as vault,
        pytest.raises(GreenCandleError, match="GB free"),
    ):
        vault.store(permit, [raw("book", "a")])


def test_cursors_survive_a_restart(tmp_path, clock):
    with Vault(tmp_path, clock=clock) as vault:
        vault.state.set_cursor("synthetic", "trades", "page-7", START)
    with Vault(tmp_path, clock=clock) as vault:
        assert vault.state.cursor("synthetic", "trades") == "page-7"
        assert vault.state.cursor("synthetic", "other") is None


# Manifests


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    return collect_minutes(tmp_path_factory.mktemp("sample"), minutes=6)


def manifest_of(folder, now=START, **changes):
    options = {"provenance": {"synthetic": "invented"}, "commit": "abc"} | changes
    return build_manifest(folder, "test", now, **options)


def test_a_manifest_lists_every_file_with_rows_times_and_checksums(sample, tmp_path):
    manifest = manifest_of(sample)
    files = manifest["files"]
    assert {f["layer"] for f in files} == {"raw", "clean"}
    assert all(len(f["sha256"]) == 64 and f["rows"] > 0 and f["bytes"] > 0 for f in files)
    assert all(f["first_received_at"] <= f["last_received_at"] for f in files)
    verify_manifest(manifest, sample)
    path = write_manifest(manifest, tmp_path)
    assert manifest["dataset_version"][:12] in path.name
    verify_manifest(json.loads(path.read_text()), sample)


def test_the_version_depends_on_content_and_not_on_when_it_was_written(sample):
    first = manifest_of(sample)["dataset_version"]
    assert manifest_of(sample, START + timedelta(days=1))["dataset_version"] == first
    assert manifest_of(sample, commit="def")["dataset_version"] != first


def test_a_changed_missing_or_edited_dataset_fails_verification(sample, tmp_path):
    manifest = manifest_of(sample)
    copy = tmp_path / "copy"
    state = sample / "state" / STATE_NAME
    restore(backup(sample, state, tmp_path / "b", START), copy)
    verify_manifest(manifest, copy)
    target = copy / manifest["files"][0]["path"]
    target.chmod(0o644)
    target.write_bytes(target.read_bytes() + b"x")
    with pytest.raises(IntegrityError, match="changed"):
        verify_manifest(manifest, copy)
    target.unlink()
    with pytest.raises(IntegrityError, match="missing"):
        verify_manifest(manifest, copy)
    with pytest.raises(IntegrityError, match="edited"):
        verify_manifest({**manifest, "name": "other"}, sample)


def test_an_empty_dataset_has_no_manifest(tmp_path):
    with pytest.raises(IntegrityError):
        manifest_of(tmp_path)


# Backup


def test_backup_and_restore_reproduce_the_vault(sample, tmp_path, clock):
    state = sample / "state" / STATE_NAME
    first = backup(sample, state, tmp_path / "backup", START)
    second = backup(sample, state, tmp_path / "backup", START + timedelta(minutes=1))
    assert first != second
    for number, snapshot in enumerate((first, second)):
        target = tmp_path / f"restored{number}"
        assert restore(snapshot, target) == len(manifest_of(sample)["files"])
        verify_manifest(manifest_of(sample), target)
        with Vault(target, clock=clock) as vault:
            assert vault.verify() > 0


def test_restore_refuses_damage_unfinished_backups_and_full_folders(sample, tmp_path):
    snapshot = backup(sample, sample / "state" / STATE_NAME, tmp_path / "backup", START)
    with pytest.raises(IntegrityError, match="not empty"):
        restore(snapshot, sample)
    stored = next((tmp_path / "backup" / "data").rglob("*.parquet"))
    stored.chmod(0o644)
    stored.write_bytes(b"damaged")
    with pytest.raises(IntegrityError):
        restore(snapshot, tmp_path / "new")
    (snapshot / "index.json").unlink()
    with pytest.raises(IntegrityError, match="not a finished backup"):
        restore(snapshot, tmp_path / "newer")


def test_the_backup_must_be_outside_the_data_folder(sample):
    with pytest.raises(ValueError, match="outside"):
        backup(sample, sample / "state" / STATE_NAME, sample / "backup", START)


# State


def test_state_schema_upgrades_in_order_and_refuses_a_newer_file(tmp_path):
    path = tmp_path / "s.sqlite"
    State(path).close()
    upgraded = State(path, (*MIGRATIONS, "CREATE TABLE extra (x INTEGER)"))
    assert upgraded.version == len(MIGRATIONS) + 1
    upgraded.close()
    with pytest.raises(IntegrityError, match="newer"):
        State(path)


def test_a_failed_upgrade_changes_nothing(tmp_path):
    path = tmp_path / "s.sqlite"
    State(path).close()
    with pytest.raises(sqlite3.Error):
        State(path, (*MIGRATIONS, "CREATE TABLE extra (x INTEGER); NOT SQL"))
    state = State(path)
    names = {r[0] for r in state.db.execute("SELECT name FROM sqlite_master")}
    assert state.version == len(MIGRATIONS)
    assert "extra" not in names
    state.close()


@pytest.fixture
def state(tmp_path):
    s = State(tmp_path / "s.sqlite")
    yield s
    s.close()


def register_one(state: State, hypothesis="H01", **changes) -> str:
    fields = {
        "hypothesis_id": hypothesis,
        "primary_metric": "log_loss_minus_market",
        "code_commit": "abc",
        "dataset_version": "def",
        "dev_range": "a",
        "validation_range": "b",
        "test_range": "c",
    } | changes
    return state.register_experiment(at=START, config={"n": 1}, seed=7, **fields)


def test_the_experiment_registry_is_append_only_and_keeps_failures(state):
    experiment = register_one(state)
    state.experiment_event(experiment, "failed", "no improvement", START)
    for statement in (
        "UPDATE experiment_registry SET seed = 1",
        "DELETE FROM experiment_registry",
        "UPDATE experiment_events SET kind = 'completed'",
        "DELETE FROM experiment_events",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            state.db.execute(statement)
    exported = [json.loads(line) for line in state.export_registry().splitlines()]
    assert exported[1]["kind"] == "failed"


def test_the_test_block_opens_once_per_hypothesis(state):
    first, variant = register_one(state), register_one(state, dataset_version="other")
    state.experiment_event(first, "test_opened", "", START)
    with pytest.raises(sqlite3.IntegrityError, match="already opened"):
        state.experiment_event(variant, "test_opened", "", START)
    state.experiment_event(register_one(state, "H12"), "test_opened", "", START)


def test_an_incomplete_registration_is_refused(state):
    with pytest.raises(ValueError, match="dataset_version"):
        register_one(state, dataset_version="")


def test_a_repeated_problem_is_stored_once(state):
    for _ in range(3):
        state.add_problem("s", Problem("check", "detail"), START, raw_file="f", raw_line=1)
    state.add_problem("s", Problem("check", "detail"), START, raw_file="f", raw_line=2)
    assert len(state.issues()) == 2
