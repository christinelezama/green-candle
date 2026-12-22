"""Command line. Every command is read-only towards the outside world."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from green_candle import __version__
from green_candle.config import PROJECT_ROOT, Settings, load_settings
from green_candle.errors import GreenCandleError, PermissionBlocked
from green_candle.fees import FeeBook
from green_candle.logging_setup import configure_logging
from green_candle.permissions import PermissionRegister, Use
from green_candle.report import fee_report
from green_candle.scout.collector import Collector
from green_candle.scout.files import BinanceKlineNormalizer, TimeAndSalesNormalizer, import_file
from green_candle.scout.polymarket_us import PolymarketUSNormalizer
from green_candle.scout.synthetic import ManualClock, SyntheticExchange
from green_candle.sentinel.health import HealthReport, evaluate
from green_candle.sentinel.quality import quality_problems
from green_candle.vault.backup import STATE_NAME, backup, restore
from green_candle.vault.catalog import open_catalog
from green_candle.vault.manifest import build_manifest, verify_manifest, write_manifest
from green_candle.vault.schema import TABLES
from green_candle.vault.store import Vault

REFUSED = 3


def open_vault(settings: Settings, **options: object) -> Vault:
    storage = settings.storage
    return Vault(
        storage.data_dir,
        rotate_seconds=storage.rotate_seconds,
        rotate_bytes=storage.rotate_bytes,
        min_free_gb=storage.min_free_gb,
        **options,
    )


def provenance(register: PermissionRegister, vault: Vault) -> dict:
    """For a manifest: what the register said about each source that the files came from."""
    used = sorted({row["path"].split("/")[1] for row in vault.state.raw_files()})
    known = {s: register.sources[s].model_dump(mode="json") for s in used if s in register.sources}
    return {s: known.get(s, "NOT IN REGISTER") for s in used}


def health(settings: Settings, vault: Vault, source_id: str) -> HealthReport:
    return evaluate(
        vault.state,
        source_id,
        {
            "discovery": settings.sentinel.discovery_max_age_s,
            "book": settings.sentinel.heartbeat_max_age_s,
        },
        settings.sentinel,
        vault.clock(),
        free_gb=shutil.disk_usage(vault.data_dir).free / 1e9,
        min_free_gb=settings.storage.min_free_gb,
    )


def print_health(report: HealthReport) -> None:
    for check in report.checks:
        print(f"  {check.level.value:8} {check.name:12} {check.detail}")
    print(f"  data usable: {'yes' if report.usable else 'NO'}")


def cmd_doctor(settings: Settings, _: argparse.Namespace) -> int:
    register = PermissionRegister.load()
    storage = settings.storage
    storage.data_dir.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(storage.data_dir).free / 1e9
    print(f"Green Candle {__version__}, Python {sys.version.split()[0]}")
    print(f"data folder  {storage.data_dir}")
    print(f"free disk    {free:.1f} GB, minimum {storage.min_free_gb:g} GB")
    print(f"fee rows     {len(FeeBook.load().schedules)}")
    print("trading      no such code exists")
    status, reason = register.status(settings.scout.source_id, Use.COLLECT)
    print(f"collection   {settings.scout.source_id}: {status.value}. {reason}")
    return 0 if free >= storage.min_free_gb else 1


def cmd_permissions(_: Settings, __: argparse.Namespace) -> int:
    register = PermissionRegister.load()
    for source_id, source in register.sources.items():
        print(f"{source_id}: {source.description}")
        for use in Use:
            status, reason = register.status(source_id, use)
            print(f"  {use.value:8} {status.value:8} {reason}")
    return 0


def cmd_fees(_: Settings, __: argparse.Namespace) -> int:
    print(fee_report(FeeBook.load()))
    return 0


def cmd_collect(settings: Settings, args: argparse.Namespace) -> int:
    register = PermissionRegister.load()
    # Checked before the vault is opened, so a refusal leaves no trace on disk.
    register.require(settings.scout.source_id, Use.COLLECT, Use.STORE)
    with open_vault(settings) as vault:
        collector = Collector(vault, register, settings)
        for number in range(args.cycles):
            began = time.monotonic()
            print(collector.run_cycle())
            vault.load_pending(collector.normalizer)
            if number + 1 < args.cycles:
                rest = settings.scout.cycle_seconds - (time.monotonic() - began)
                time.sleep(max(0.0, rest))
        vault.flush()
        vault.load_pending(collector.normalizer)
    return 0


def cmd_import(settings: Settings, args: argparse.Namespace) -> int:
    register = PermissionRegister.load()
    kinds = {
        "binance-klines": (BinanceKlineNormalizer(), "klines", False),
        "time-and-sales": (TimeAndSalesNormalizer(), "time_and_sales", True),
    }
    normalizer, stream, has_header = kinds[args.kind]
    register.require(normalizer.source_id, Use.COLLECT, Use.STORE)
    with open_vault(settings) as vault:
        lines = import_file(
            vault,
            register,
            args.file,
            source_id=normalizer.source_id,
            stream=stream,
            has_header=has_header,
            expected_sha256=args.sha256,
            assumed_delay_ms=args.assumed_delay_ms,
        )
        results = vault.load_pending(normalizer)
    problems = sum(len(r.problems) for r in results)
    print(f"{lines} lines, {sum(r.rows_out for r in results)} rows, {problems} problems")
    return 0


def cmd_status(settings: Settings, args: argparse.Namespace) -> int:
    with open_vault(settings) as vault:
        con = open_catalog(vault.data_dir)
        print("clean tables")
        for name in TABLES:
            count = con.execute(f"SELECT count(*) FROM {name}").fetchone()[0]  # noqa: S608
            print(f"  {count:10,} {name}")
        for problem in quality_problems(con, vault.clock()):
            vault.state.add_problem("vault", problem, vault.clock())
        print(f"quality issues: {len(vault.state.issues())}")
        print(f"health of {args.source}")
        report = health(settings, vault, args.source)
        print_health(report)
    return 0 if report.usable else 1


def cmd_verify(settings: Settings, args: argparse.Namespace) -> int:
    if args.manifest:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        verify_manifest(manifest, settings.storage.data_dir)
        print(f"{len(manifest['files'])} files match {manifest['dataset_version'][:12]}")
        return 0
    with open_vault(settings) as vault:
        print(f"{vault.verify()} raw files match their checksums")
    return 0


def cmd_manifest(settings: Settings, args: argparse.Namespace) -> int:
    register = PermissionRegister.load()
    with open_vault(settings) as vault:
        manifest = build_manifest(
            vault.data_dir, args.name, vault.clock(), provenance=provenance(register, vault)
        )
    print(write_manifest(manifest, PROJECT_ROOT / "manifests"))
    return 0


def cmd_backup(settings: Settings, args: argparse.Namespace) -> int:
    with open_vault(settings) as vault:
        state = vault.data_dir / "state" / STATE_NAME
        print(backup(vault.data_dir, state, args.destination, vault.clock()))
    return 0


def cmd_restore(_: Settings, args: argparse.Namespace) -> int:
    print(f"{restore(args.snapshot, args.target)} files restored to {args.target}")
    return 0


def cmd_demo(settings: Settings, args: argparse.Namespace) -> int:
    """Run the whole pipeline on invented data, with a simulated clock and no network."""
    folder = Path(tempfile.mkdtemp(prefix="green-candle-demo-"))
    clock = ManualClock(datetime(2026, 12, 22, 12, 0, 1, tzinfo=UTC))
    exchange = SyntheticExchange(clock)
    register = PermissionRegister.load()
    print("SYNTHETIC DATA. Nothing below says anything about a real market.")
    with Vault(folder / "data", clock=clock) as vault:
        collector = Collector(
            vault,
            register,
            settings,
            source_id="synthetic",
            transport=exchange.transport(),
            sleep=clock.advance,
            monotonic=clock.monotonic,
        )
        end = clock() + timedelta(minutes=args.minutes)
        records = errors = settled = 0
        while clock() < end:
            due = clock() + timedelta(seconds=settings.scout.cycle_seconds)
            result = collector.run_cycle()
            records += result.records
            errors += result.errors
            settled += result.settled
            clock.advance(max(0.0, (due - clock()).total_seconds()))
        vault.flush()
        loads = vault.load_pending(PolymarketUSNormalizer("synthetic"))
        print(f"responses {records}, errors {errors}, markets settled {settled}")
        print(f"clean rows {sum(r.rows_out for r in loads)}")
        con = open_catalog(vault.data_dir)
        print(f"quality problems {len(quality_problems(con, clock()))}")
        print_health(health(settings, vault, "synthetic"))
        manifest = build_manifest(
            vault.data_dir, "demo", clock(), provenance=provenance(register, vault)
        )
        verify_manifest(manifest, vault.data_dir)
        print(f"manifest {manifest['dataset_version'][:12]}, {len(manifest['files'])} files")
        snapshot = backup(
            vault.data_dir, vault.data_dir / "state" / STATE_NAME, folder / "backup", clock()
        )
    count = restore(snapshot, folder / "restored")
    verify_manifest(manifest, folder / "restored")
    print(f"backup and restore: {count} files match")
    print(f"demo files are in {folder}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="green-candle", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, function: object, text: str) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(run=function)
        return sub

    add("doctor", cmd_doctor, "Check the installation, disk and permissions")
    add("permissions", cmd_permissions, "Show what each source may be used for")
    add("fees", cmd_fees, "Print the fee comparison tables")
    sub = add("demo", cmd_demo, "Run the whole pipeline on synthetic data, offline")
    sub.add_argument("--minutes", type=int, default=12, choices=range(1, 121), metavar="1-120")
    sub = add("collect", cmd_collect, "Collect from the configured exchange, if permitted")
    sub.add_argument("--cycles", type=int, default=1)
    sub = add("import", cmd_import, "Import a permitted dataset file")
    sub.add_argument("kind", choices=("binance-klines", "time-and-sales"))
    sub.add_argument("file", type=Path)
    sub.add_argument("--sha256", help="the checksum that the publisher gives")
    sub.add_argument("--assumed-delay-ms", type=int, help="recorded as an assumption")
    sub = add("status", cmd_status, "Row counts, quality issues and health")
    sub.add_argument("--source", default="polymarket_us")
    sub = add("verify", cmd_verify, "Check stored files against their checksums")
    sub.add_argument("--manifest", type=Path)
    sub = add("manifest", cmd_manifest, "Write a dataset manifest")
    sub.add_argument("name")
    sub = add("backup", cmd_backup, "Back up to another folder or drive")
    sub.add_argument("destination", type=Path)
    sub = add("restore", cmd_restore, "Restore a snapshot into an empty folder")
    sub.add_argument("snapshot", type=Path)
    sub.add_argument("target", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = load_settings()
        configure_logging("WARNING")
        return args.run(settings, args)
    except PermissionBlocked as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return REFUSED
    except (GreenCandleError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
