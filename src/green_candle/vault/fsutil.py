"""Durable file operations."""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path


def fsync_fd(fd: int) -> None:
    if sys.platform == "darwin":  # fsync alone may leave data in the drive's own cache
        import fcntl

        fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
    else:
        os.fsync(fd)


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(temporary: Path, final: Path) -> None:
    """Flush a finished file and move it into place in one step. Never overwrites."""
    with temporary.open("rb") as handle:
        fsync_fd(handle.fileno())
    if final.exists():
        raise FileExistsError(final)
    os.replace(temporary, final)
    fsync_dir(final.parent)


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()
