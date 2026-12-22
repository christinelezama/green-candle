"""Clean-table schemas.

DuckDB DDL is the single definition. Every batch passes through a DuckDB table built from it,
so types, NOT NULL, CHECK and key rules apply before anything reaches Parquet.
"""

from __future__ import annotations

from dataclasses import dataclass

SCHEMA_VERSION = 1

_PROVENANCE = """
  source_id TEXT NOT NULL, raw_file TEXT NOT NULL, raw_line BIGINT NOT NULL,
  ingested_at TIMESTAMPTZ NOT NULL, schema_version INTEGER NOT NULL"""

# event_at:     when it happened, by the exchange's clock
# received_at:  when our machine received it. For downloaded history this is the download time
#               For a price bar, event_at is the start of the bar
# available_at: when a live observer could first have known it. NULL means unknown, and an
#               unknown row can never enter a simulation
_TIMES = """
  received_at TIMESTAMPTZ NOT NULL, available_at TIMESTAMPTZ,
  availability_basis TEXT NOT NULL
    CHECK (availability_basis IN 
      ('live_receive','recorder_receive','assumed_delay','unknown')),
  CHECK ((available_at IS NULL) = (availability_basis = 'unknown')),
  CHECK (available_at IS NULL OR available_at <= received_at)"""


@dataclass(frozen=True)
class Table:
    name: str
    body: str
    key: tuple[str, ...]
    date_column: str | None = None  # partition by this UTC date
    by_asset: bool = False
    observed: bool = True  # has availability and provenance columns. False: loaded from config
    on_change: tuple[str, ...] = ()  # keep a row only when content changes within this group

    @property
    def ddl(self) -> str:
        columns = f"{self.body},{_TIMES},{_PROVENANCE}" if self.observed else self.body
        return f"CREATE TABLE {self.name} ({columns}, PRIMARY KEY ({', '.join(self.key)}))"


TABLES: dict[str, Table] = {
    t.name: t
    for t in (
        Table(
            "market_versions",
            """
  market_id TEXT NOT NULL, exchange_id TEXT NOT NULL, native_id TEXT NOT NULL,
  asset_id TEXT NOT NULL, series_native_id TEXT, rule_id TEXT,
  timeframe_seconds INTEGER, open_at TIMESTAMPTZ, close_at TIMESTAMPTZ,
  strike DECIMAL(24,8), close_reference DECIMAL(24,8),
  tick_size DECIMAL(12,8), min_size DECIMAL(18,6), fee_coefficient DECIMAL(12,8),
  status TEXT NOT NULL CHECK (status IN
    ('listed','open','paused','closed','determined','settled','voided','unknown')),
  native_status TEXT, expiry_group TEXT, content_hash TEXT NOT NULL,
  CHECK (close_at IS NULL OR open_at IS NULL OR close_at > open_at),
  CHECK (tick_size IS NULL OR tick_size > 0), CHECK (min_size IS NULL OR min_size > 0)""",
            ("market_id", "received_at"),
            on_change=("market_id",),
        ),
        Table(
            "contract_rules",
            """
  rule_id TEXT NOT NULL, exchange_id TEXT NOT NULL, series_native_id TEXT NOT NULL,
  reference_source TEXT NOT NULL, reference_symbol TEXT, method TEXT NOT NULL,
  window_seconds INTEGER, rounding_decimals INTEGER,
  tie_outcome TEXT NOT NULL CHECK (tie_outcome IN ('yes','no','void','unknown')),
  rule_text TEXT NOT NULL, source_url TEXT NOT NULL""",
            ("rule_id",),
        ),
        Table(
            "fee_schedules",
            """
  fee_id TEXT NOT NULL, exchange_id TEXT NOT NULL, channel TEXT NOT NULL,
  liquidity_role TEXT NOT NULL CHECK (liquidity_role IN ('maker','taker')),
  kind TEXT NOT NULL CHECK (kind IN ('standard','promotion')),
  coefficient DECIMAL(12,8) NOT NULL, rebate_fraction DECIMAL(12,8) NOT NULL,
  rounding TEXT NOT NULL, label TEXT NOT NULL, source_url TEXT NOT NULL,
  valid_from TIMESTAMPTZ NOT NULL, valid_to TIMESTAMPTZ,
  CHECK (valid_to IS NULL OR valid_to > valid_from)""",
            ("fee_id",),
            observed=False,
        ),
        # Each level keeps the exchange's own side name. A book of bids and offers on YES
        # (Polymarket US) and a book of YES bids and NO bids (Kalshi) both fit unchanged.
        Table(
            "orderbook_snapshots",
            """
  snapshot_id TEXT NOT NULL, exchange_id TEXT NOT NULL, market_id TEXT NOT NULL,
  asset_id TEXT NOT NULL, event_at TIMESTAMPTZ,
  book_model TEXT NOT NULL CHECK (book_model IN ('yes_bids_offers','yes_bids_no_bids')),
  levels STRUCT(side TEXT, price DECIMAL(10,6), size DECIMAL(18,6))[] NOT NULL,
  yes_bid DECIMAL(10,6), yes_bid_size DECIMAL(18,6),
  yes_ask DECIMAL(10,6), yes_ask_size DECIMAL(18,6),
  book_state TEXT NOT NULL CHECK (book_state IN ('two_sided','one_sided','empty','crossed')),
  native_state TEXT,
  CHECK (yes_bid IS NULL OR yes_bid BETWEEN 0 AND 1),
  CHECK (yes_ask IS NULL OR yes_ask BETWEEN 0 AND 1)""",
            ("snapshot_id",),
            date_column="received_at",
            by_asset=True,
        ),
        Table(
            "market_trades",
            """
  exchange_id TEXT NOT NULL, native_trade_id TEXT NOT NULL,
  trade_id_basis TEXT NOT NULL CHECK (trade_id_basis IN ('exchange','derived')),
  market_id TEXT NOT NULL, asset_id TEXT NOT NULL, event_at TIMESTAMPTZ NOT NULL,
  yes_price DECIMAL(10,6) NOT NULL CHECK (yes_price BETWEEN 0 AND 1),
  size DECIMAL(18,6) NOT NULL CHECK (size > 0),
  taker_side TEXT CHECK (taker_side IN ('yes','no')),
  collection_mode TEXT NOT NULL CHECK (collection_mode IN ('live','backfill','dataset'))""",
            ("exchange_id", "native_trade_id"),
            date_column="event_at",
            by_asset=True,
        ),
        Table(
            "reference_prices",
            """
  exchange_id TEXT NOT NULL, symbol TEXT NOT NULL, asset_id TEXT NOT NULL,
  event_at TIMESTAMPTZ NOT NULL, interval_seconds INTEGER NOT NULL,
  open DECIMAL(24,10) NOT NULL, high DECIMAL(24,10) NOT NULL,
  low DECIMAL(24,10) NOT NULL, close DECIMAL(24,10) NOT NULL, tick_count BIGINT,
  is_gap_filled BOOLEAN NOT NULL, is_settlement_source BOOLEAN NOT NULL,
  CHECK (low > 0 AND low <= open AND low <= close AND high >= open AND high >= close)""",
            ("exchange_id", "symbol", "interval_seconds", "event_at"),
            date_column="event_at",
            by_asset=True,
        ),
        Table(
            "settlements",
            """
  market_id TEXT NOT NULL, exchange_id TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN ('yes','no','void')),
  payout_yes DECIMAL(10,6) NOT NULL CHECK (payout_yes BETWEEN 0 AND 1),
  content_hash TEXT NOT NULL,
  CHECK (outcome <> 'yes' OR payout_yes = 1), CHECK (outcome <> 'no' OR payout_yes = 0)""",
            ("market_id", "received_at"),
            on_change=("market_id",),
        ),
    )
}

VIEWS = {
    "markets": """
  SELECT * EXCLUDE (n) FROM (SELECT *, row_number() OVER
    (PARTITION BY market_id ORDER BY received_at DESC) AS n FROM market_versions) WHERE n = 1""",
    "final_settlements": """
  SELECT * EXCLUDE (n) FROM (SELECT *, row_number() OVER
    (PARTITION BY market_id ORDER BY received_at DESC) AS n FROM settlements) WHERE n = 1""",
}

# DERIVED: reserved. Only the leakage rule is fixed now, so that nothing can be built without it.
DERIVED_DDL = """
CREATE TABLE feature_snapshots (
  feature_set TEXT NOT NULL, feature_version INTEGER NOT NULL, market_id TEXT NOT NULL,
  as_of TIMESTAMPTZ NOT NULL, max_input_available_at TIMESTAMPTZ NOT NULL,
  features JSON NOT NULL, dataset_version TEXT NOT NULL, code_commit TEXT NOT NULL,
  PRIMARY KEY (feature_set, feature_version, market_id, as_of),
  CHECK (max_input_available_at <= as_of))"""
