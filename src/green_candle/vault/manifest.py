"""Dataset manifests: which exact files a result was computed from."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from green_candle.config import PROJECT_ROOT
from green_candle.errors import IntegrityError
from green_candle.records import stable_hash
from green_candle.timeutil import iso
from green_candle.vault.fsutil import sha256_file
from green_candle.vault.raw import SUFFIX, describe
from green_candle.vault.schema import SCHEMA_VERSION

MANIFEST_VERSION = 1


def data_files(data_dir: Path) -> list[Path]:
    """Every finished data file. Open and temporary files are left out."""
    raw = (data_dir / "raw").rglob(f"*{SUFFIX}")
    clean = (data_dir / "clean").rglob("part-*.parquet")
    return sorted([*raw, *clean])


def code_commit(root: Path = PROJECT_ROOT) -> str:
    """The current commit, marked if there are uncommitted changes."""

    def git(*args: str) -> str:
        done = subprocess.run(  # noqa: S603 - fixed arguments, no shell
            ["git", "-C", str(root), *args],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()

    try:
        return git("rev-parse", "HEAD") + ("-dirty" if git("status", "--porcelain") else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _entry(data_dir: Path, path: Path) -> dict[str, Any]:
    relative = path.relative_to(data_dir).as_posix()
    if path.name.endswith(SUFFIX):
        info = describe(data_dir, path)
        times = (info.first_received_at, info.last_received_at)
        rows, layer = info.rows, "raw"
    else:
        meta = pq.ParquetFile(path)
        rows, layer = meta.metadata.num_rows, "clean"
        column = "received_at" if "received_at" in meta.schema_arrow.names else "ingested_at"
        values = meta.read(columns=[column]).column(column)
        found = values.to_pylist()
        times = (min(found), max(found))
    return {
        "path": relative,
        "layer": layer,
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
        "rows": rows,
        "first_received_at": iso(times[0]),
        "last_received_at": iso(times[1]),
    }


def build_manifest(
    data_dir: Path,
    name: str,
    now: datetime,
    *,
    provenance: dict[str, Any],
    commit: str | None = None,
    files: Iterable[Path] | None = None,
) -> dict[str, Any]:
    """provenance maps each source to its description, terms and permission status."""
    entries = [_entry(data_dir, p) for p in (files if files is not None else data_files(data_dir))]
    if not entries:
        raise IntegrityError("there are no finished files to list")
    content = {
        "manifest_version": MANIFEST_VERSION,
        "name": name,
        "schema_version": SCHEMA_VERSION,
        "code_commit": commit or code_commit(),
        "provenance": provenance,
        "files": entries,
    }
    return {**content, "created_at": iso(now), "dataset_version": stable_hash(content)}


def write_manifest(manifest: dict[str, Any], folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{manifest['name']}-{manifest['dataset_version'][:12]}.json"
    if not path.exists():
        path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def verify_manifest(manifest: dict[str, Any], data_dir: Path) -> None:
    """Raise unless the manifest and every file it names are unchanged."""
    content = {k: v for k, v in manifest.items() if k not in ("created_at", "dataset_version")}
    if stable_hash(content) != manifest["dataset_version"]:
        raise IntegrityError("the manifest was edited after it was written")
    root = data_dir.resolve()
    problems = []
    for entry in manifest["files"]:
        path = (data_dir / entry["path"]).resolve()
        if not path.is_relative_to(root):
            problems.append(f"outside the data folder: {entry['path']}")
        elif not path.is_file():
            problems.append(f"missing: {entry['path']}")
        elif sha256_file(path) != entry["sha256"]:
            problems.append(f"changed: {entry['path']}")
    if problems:
        raise IntegrityError("; ".join(problems))
