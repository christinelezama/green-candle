"""Data freshness, configuration, logging, and the absence of any way to trade."""

from __future__ import annotations

import importlib.util
import json
import logging
import shutil
from datetime import timedelta

import pytest
from conftest import ROOT, START

from green_candle import cli
from green_candle.config import load_settings
from green_candle.errors import ConfigError
from green_candle.logging_setup import configure_logging, redact
from green_candle.permissions import PermissionRegister
from green_candle.sentinel.health import HealthReport, Level, evaluate, freshness
from green_candle.sentinel.quality import quality_problems
from green_candle.vault import catalog
from green_candle.vault.schema import TABLES
from green_candle.vault.state import State


def _load_guard():
    spec = importlib.util.spec_from_file_location("guard", ROOT / "tools" / "guard.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = _load_guard()


# Freshness


@pytest.mark.parametrize(
    ("age", "level"),
    [
        (None, Level.MISSING),
        (0, Level.OK),
        (60, Level.OK),
        (60.001, Level.STALE),
        (-6, Level.CLOCK),
    ],
)
def test_freshness(age, level):
    last = None if age is None else START - timedelta(seconds=age)
    assert freshness(last, START, 60, 5)[0] is level


@pytest.fixture
def state(tmp_path):
    s = State(tmp_path / "s.sqlite")
    yield s
    s.close()


def report(state, settings, now=START, free=100.0) -> HealthReport:
    limits = {"book": 60.0, "discovery": 300.0}
    return evaluate(state, "s", limits, settings.sentinel, now, free_gb=free, min_free_gb=20)


def test_nothing_received_means_not_usable(state, settings):
    assert not report(state, settings).usable
    assert not HealthReport(START, ()).usable


def test_health_needs_every_stream_fresh_and_enough_disk(state, settings):
    state.record_success("s", "book", START)
    assert not report(state, settings).usable
    state.record_success("s", "discovery", START)
    assert report(state, settings).usable
    assert not report(state, settings, free=19.9).usable
    stale = report(state, settings, START + timedelta(seconds=61))
    assert {c.name: c.level for c in stale.checks}["book"] is Level.STALE


def test_a_high_error_rate_is_not_usable(state, settings):
    for stream in ("book", "discovery"):
        state.record_success("s", stream, START)
    state.record_error("s", "book", START, "HTTP 500")
    assert {c.name: c.level for c in report(state, settings).checks}["error_rate"] is Level.ERRORS


def test_missing_minutes_are_found(state):
    for minute in (0, 1, 4):
        state.record_success("s", "book", START + timedelta(minutes=minute))
    base = START.replace(second=0)
    gaps = state.missing_minutes("s", "book", START, START + timedelta(minutes=6))
    minute = timedelta(minutes=1)
    assert gaps == [(base + 2 * minute, base + 4 * minute), (base + 5 * minute, base + 6 * minute)]


def test_a_result_that_contradicts_the_published_prices_is_reported():
    con = catalog.connect()
    for name in ("market_versions", "settlements", "orderbook_snapshots", "market_trades"):
        con.execute(TABLES[name].ddl)
    for name, query in catalog.VIEWS.items():
        con.execute(f"CREATE VIEW {name} AS {query}")
    meta = (
        "received_at, available_at, availability_basis, source_id, raw_file, raw_line,"
        " ingested_at, schema_version"
    )
    values = "now(), now(), 'live_receive', 's', 'f', 1, now(), 1"
    for market, close, outcome in (("good", 11, "yes"), ("bad", 9, "yes"), ("tie", 10, "yes")):
        con.execute(
            "INSERT INTO market_versions (market_id, exchange_id, native_id, asset_id, strike,"
            f" close_reference, status, content_hash, {meta}) VALUES (?, 's', ?, 'BTC', 10, ?,"
            f" 'settled', 'h', {values})",
            [market, market, close],
        )
        con.execute(
            "INSERT INTO settlements (market_id, exchange_id, outcome, payout_yes, content_hash,"
            f" {meta})"
            f" VALUES (?, 's', ?, 1, 'h', {values})",
            [market, outcome],
        )
    problems = quality_problems(con, START)
    assert [(p.check_name, p.market_id) for p in problems] == [("settlement_mismatch", "bad")]


# Configuration and logging


@pytest.mark.parametrize(
    "extra", ["live_trading = true\n", "dry_run = false\n", "[trading]\nenabled = true\n"]
)
def test_unknown_settings_stop_the_program(tmp_path, extra):
    path = tmp_path / "settings.toml"
    path.write_text(extra + (ROOT / "config" / "settings.toml").read_text())
    with pytest.raises(ConfigError):
        load_settings(path)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("max_attempts = 3", "max_attempts = 4"),
        ("requests_per_second = 4.0", "requests_per_second = 20.0"),
        ('"SOL"', '"DOGE"'),
        ("backoff_base_s = 1.0", "backoff_base_s = 0.1"),
    ],
)
def test_unsafe_settings_are_refused(tmp_path, old, new):
    text = (ROOT / "config" / "settings.toml").read_text()
    assert old in text
    path = tmp_path / "settings.toml"
    path.write_text(text.replace(old, new))
    with pytest.raises(ConfigError):
        load_settings(path)


def test_a_grant_without_evidence_is_refused(tmp_path):
    path = tmp_path / "permissions.toml"
    path.write_text(
        '[sources.x]\ndescription = "d"\nterms_url = "u"\nreviewed_at = 2026-12-22\n'
        '[sources.x.uses]\ncollect = { status = "granted", reason = "because" }\n'
    )
    with pytest.raises(ConfigError, match="granted_by"):
        PermissionRegister.load(path)
    with pytest.raises(ConfigError):
        PermissionRegister.load(tmp_path / "missing.toml")


def test_logs_are_json_and_hide_secrets(tmp_path):
    path = tmp_path / "log" / "green.jsonl"
    logger = configure_logging("INFO", path)
    logger.info("api_key=abc123 Authorization: Bearer xyz789", extra={"stream": "book"})
    for handler in logger.handlers:
        handler.flush()
    entry = json.loads(path.read_text())
    assert entry["stream"] == "book" and entry["at"].endswith("+00:00")
    assert "abc123" not in path.read_text() and "xyz789" not in path.read_text()
    assert redact('"token": "hidden"') == '"token": "[REDACTED]"'
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.propagate = True
    logger.setLevel(logging.NOTSET)


# No way to trade


def test_the_project_passes_its_own_guard():
    assert guard.check(ROOT) == []


@pytest.mark.parametrize(
    "code",
    [
        "def create_order(price): ...",
        "class LiveTrading: ...",
        "client.cancel_all_orders()",
        "def withdraw(amount): ...",
        "import web3",
        "from eth_account import Account",
        "import polymarket_us",
        "import websockets",
        "import requests",
        "from urllib import request",
        "import socket",
        "import importlib",
        "eval('1')",
        "dry_run = True",
        "f(api_key='x')",
        "PRIVATE_KEY = ''",
        "URL = 'https://api.polymarket.us/v1/orders'",
        "URL = f'wss://{host}/ws'",
        "path = '/portfolio/positions'",
    ],
)
def test_the_guard_catches_planted_trading_code(code):
    assert guard.scan_source("src/green_candle/quant/planted.py", code)


@pytest.mark.parametrize(
    "code",
    [
        "client.post(url)",
        "client.request('POST', url)",
        "client.stream('POST', url)",
        "client.stream(method, url)",
    ],
)
def test_the_guard_catches_a_write_request_in_the_network_file(code):
    assert guard.scan_source(guard.NETWORK_FILE, code)
    assert guard.scan_source(guard.NETWORK_FILE, "client.stream('GET', url)") == []


def test_the_guard_catches_forbidden_packages_secrets_and_data(tmp_path):
    assert guard.scan_lock('[[package]]\nname = "eth-account"\nversion = "1"\n')
    (tmp_path / "a.txt").write_text("-----BEGIN " + "PRIVATE KEY-----")
    (tmp_path / "b.parquet").write_bytes(b"x")
    (tmp_path / ".env").write_text("x")
    (tmp_path / "ok.md").write_text("fine")
    found = guard.scan_tracked(tmp_path, ["a.txt", "b.parquet", ".env", "ok.md"])
    assert len(found) == 3


def test_a_planted_order_function_fails_the_whole_guard(tmp_path):
    shutil.copytree(ROOT / "src", tmp_path / "src")
    shutil.copy(ROOT / "uv.lock", tmp_path)
    (tmp_path / "src/green_candle/lab/live.py").write_text("def place_order(): ...\n")
    guard.subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert any("place_order" in p for p in guard.check(tmp_path))


def test_no_command_can_trade():
    commands = cli.build_parser()._subparsers._group_actions[0].choices
    assert set(commands) == {
        *("doctor", "permissions", "fees", "demo", "collect", "import", "status", "verify"),
        *("manifest", "backup", "restore"),
    }


def test_collect_refuses_and_writes_nothing(capsys, monkeypatch, tmp_path):
    settings = load_settings()
    storage = settings.storage.model_copy(update={"data_dir": tmp_path / "data"})
    settings = settings.model_copy(update={"storage": storage})
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    assert cli.main(["collect"]) == cli.REFUSED
    assert "REFUSED" in capsys.readouterr().err
    assert not (tmp_path / "data").exists()
    assert cli.main(["import", "binance-klines", "x.csv"]) == cli.REFUSED


def test_the_demo_runs_end_to_end(capsys):
    assert cli.main(["demo", "--minutes", "6"]) == 0
    output = capsys.readouterr().out
    assert "SYNTHETIC DATA" in output
    assert "backup and restore" in output
    assert "errors 0" in output
