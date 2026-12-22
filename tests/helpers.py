"""Runs the collector against the synthetic exchange."""

from __future__ import annotations

from pathlib import Path

from conftest import START

from green_candle.config import load_settings
from green_candle.permissions import PermissionRegister
from green_candle.scout.collector import Collector
from green_candle.scout.polymarket_us import PolymarketUSNormalizer
from green_candle.scout.synthetic import ManualClock, SyntheticExchange
from green_candle.vault.store import Vault


def make_collector(vault: Vault, clock: ManualClock, transport, settings=None) -> Collector:
    return Collector(
        vault,
        PermissionRegister.load(),
        settings or load_settings(),
        source_id="synthetic",
        transport=transport,
        sleep=clock.advance,
        monotonic=clock.monotonic,
    )


def collect_minutes(folder: Path, minutes: int) -> Path:
    clock = ManualClock(START)
    exchange = SyntheticExchange(clock)
    with Vault(folder, clock=clock) as vault:
        collector = make_collector(vault, clock, exchange.transport())
        while (clock() - START).total_seconds() < minutes * 60:
            collector.run_cycle()
            clock.advance(20)
        vault.flush()
        vault.load_pending(PolymarketUSNormalizer("synthetic"))
    return folder
