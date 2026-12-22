from __future__ import annotations

import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest

from green_candle.config import Settings, load_settings
from green_candle.permissions import PermissionRegister, Permit, Use
from green_candle.records import RawRecord
from green_candle.scout.synthetic import ManualClock

ROOT = Path(__file__).resolve().parents[1]
START = datetime(2026, 12, 22, 12, 0, 1, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any real connection attempt fails the test."""

    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("a test tried to open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock(START)


@pytest.fixture
def settings() -> Settings:
    return load_settings()


@pytest.fixture
def register() -> PermissionRegister:
    return PermissionRegister.load()


@pytest.fixture
def permit(register: PermissionRegister) -> Permit:
    return register.require("synthetic", Use.COLLECT, Use.STORE)


def raw(
    stream: str,
    body: str | bytes,
    at: datetime = START,
    *,
    status: int = 200,
    mode: str = "live",
    source: str = "synthetic",
    **context: str,
) -> RawRecord:
    data = body.encode() if isinstance(body, str) else body
    return RawRecord(
        source, stream, "https://synthetic.invalid/x", status, data, at, at, context, mode
    )
