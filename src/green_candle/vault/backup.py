"""Verified backup and restore. Neither one ever deletes or overwrites a data file."""

from __future__ import annotations

import json
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from green_candle.errors import IntegrityError
from green_candle.timeutil import iso
from green_candle.vault.fsutil import publish, sha256_file
from green_candle.vault.manifest import data_files

STATE_NAME = "state.sqlite"


def _copy(source: Path, target: Path, sha256: str) -> bool:
    if target.exists():
        if sha256_file(target) != sha256:
            raise IntegrityError(f"a different file is already at {target}")
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    shutil.copyfile(source, temporary)
    if sha256_file(temporary) != sha256:
        temporary.unlink()
        raise IntegrityError(f"copy of {source} does not match the original")
    publish(temporary, target)
    return True


def backup(data_dir: Path, state_path: Path, destination: Path, now: datetime) -> Path:
    """Copy new files, take a consistent copy of the state, and write a checksum list."""
    if destination.resolve().is_relative_to(data_dir.resolve()):
        raise ValueError("the backup must be outside the data folder")
    listed = {}
    for path in data_files(data_dir):
        relative = path.relative_to(data_dir).as_posix()
        listed[relative] = sha256_file(path)
        _copy(path, destination / "data" / relative, listed[relative])
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    snapshot = destination / "snapshots" / stamp
    snapshot.mkdir(parents=True, exist_ok=False)
    with (
        closing(sqlite3.connect(state_path)) as source,
        closing(sqlite3.connect(snapshot / STATE_NAME)) as target,
    ):
        source.backup(target)
    index = {
        "created_at": iso(now),
        "files": listed,
        "state_sha256": sha256_file(snapshot / STATE_NAME),
    }
    temporary = snapshot / "index.json.tmp"
    temporary.write_text(json.dumps(index, indent=2, sort_keys=True), encoding="utf-8")
    publish(temporary, snapshot / "index.json")  # written last: no index means no backup
    return snapshot


def restore(snapshot: Path, target_dir: Path) -> int:
    """Rebuild a data folder from a snapshot into an empty folder. Returns the file count."""
    index_path = snapshot / "index.json"
    if not index_path.is_file():
        raise IntegrityError(f"{snapshot} is not a finished backup")
    if target_dir.exists() and any(target_dir.iterdir()):
        raise IntegrityError(f"{target_dir} is not empty")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    root = target_dir.resolve()
    for relative, sha256 in index["files"].items():
        target = target_dir / relative
        if not target.resolve().is_relative_to(root):
            raise IntegrityError(f"unsafe path in backup: {relative}")
        _copy(snapshot.parents[1] / "data" / relative, target, sha256)
    _copy(snapshot / STATE_NAME, target_dir / "state" / STATE_NAME, index["state_sha256"])
    return len(index["files"])
