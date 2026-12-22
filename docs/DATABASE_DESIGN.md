# Database design

Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md).

## As built in Phase 2

`src/green_candle/vault/schema.py` is now the definition. The SQL further down is the original proposal. Differences:

| Change | Why |
|---|---|
| `available_at` and `availability_basis` on every observed row | Keeps "when it was knowable" apart from "when we downloaded it". Unknown availability can never enter a simulation, and an assumed delay must be asked for by name |
| `market_versions` instead of `markets`, with `markets` as a view of the latest | Keeps every change, so a simulation sees the status and opening price as they were then |
| `orderbook_snapshots.levels` holds each level with the exchange's own side name | Polymarket US has one book of bids and offers. Kalshi has two lists of bids |
| `market_trades.trade_id_basis` | Time and Sales has no trade id, so one is derived from the file and line |
| Reference prices are bars | That is what the sources offer |
| Fee schedules live in `config/fee_schedules.toml` | One reviewed copy, loaded into each query session |
| Health, quality issues and experiments are in SQLite | They change all the time. The experiment tables refuse edits, deletions, and a second opening of the test block |
| Not created yet: predictions, simulated orders and fills, positions, risk events, metrics, wallets, book updates | DERIVED is reserved. Only `feature_snapshots` has its leakage rule fixed |

Not built yet: the nightly merge of small files, and the weekly rebuild test on real data.

## Original proposal

The SQL below was run once against an empty in-memory DuckDB 2.0.1 to confirm that it parses and that its keys resolve. VERIFIED for syntax, and for the leakage check in `feature_snapshots` rejecting a bad row.

**DuckDB with partitioned Parquet is sufficient for the first implementation, plus one small SQLite file for the collector's own state.** DuckDB allows one writing process at a time, so the always-on collector must not share a DuckDB file with a notebook or dashboard. The collector writes files and SQLite. Everything else reads.

A server database adds cost and upkeep with no benefit until several processes must write to the same tables. Snowflake stays optional.

## Layers

| Layer | Holds | Format | Can it be rebuilt? |
|---|---|---|---|
| Raw | Exact responses, with headers, address and receive time | NDJSON, zstd | **No. Never edited** |
| Clean | Typed, deduplicated rows | Parquet, zstd | Yes, from raw |
| Derived | Features, predictions, simulations | Parquet | Yes, from clean, the code commit and the configuration |
| State | Cursors, heartbeats, file list | SQLite in WAL mode | Partly |
| Research | Experiment registry, risk events | SQLite, exported to Git as text | **No** |

DuckDB is a query layer over the Parquet files. Keys are enforced by the loader and by tests, because Parquet itself enforces nothing.

## Conventions

- Prices, sizes, fees and money are `DECIMAL`, never floats and never whole cents. Prices keep six decimals.
- All times are UTC. `event_at` is the exchange's time. `received_at` is our clock when the message arrived. `received_at` decides what a model could have known.
- Every observed row carries `source_id`, `raw_file`, `raw_line` and `schema_version`. That is its provenance: any number can be traced back to the exact line received.
- `market_id` is ours: `exchange:native_id`. Native identifiers are kept unchanged.
- YES and NO books are stored as the exchange sends them. The implied ask is derived.
- Rules and fees have date ranges. A row is never overwritten. A new version is added.

## Schemas

```sql
-- Reference tables
CREATE TABLE exchanges (
  exchange_id TEXT PRIMARY KEY,            -- kalshi, polymarket_intl, polymarket_us
  name TEXT NOT NULL, regulator TEXT, research_only BOOLEAN NOT NULL,
  terms_url TEXT, terms_reviewed_at TIMESTAMPTZ, schema_version INT NOT NULL);

CREATE TABLE assets (
  asset_id TEXT PRIMARY KEY,               -- BTC, ETH, ...
  name TEXT NOT NULL, asset_class TEXT NOT NULL, schema_version INT NOT NULL);

CREATE TABLE contract_rules (
  rule_id TEXT PRIMARY KEY,                -- hash of the rule text and fields
  exchange_id TEXT NOT NULL REFERENCES exchanges,
  series_native_id TEXT NOT NULL, rule_version INT NOT NULL,
  reference_source TEXT NOT NULL,          -- cf_benchmarks, chainlink, binance
  reference_symbol TEXT NOT NULL, method TEXT NOT NULL, -- avg_60x1s, twap_60s, point, candle
  window_seconds INT, rounding_decimals INT, tie_outcome TEXT NOT NULL, rule_text TEXT NOT NULL, source_url TEXT NOT NULL,
  valid_from TIMESTAMPTZ NOT NULL, valid_to TIMESTAMPTZ,
  UNIQUE (exchange_id, series_native_id, rule_version));

CREATE TABLE fee_schedules (
  fee_id TEXT PRIMARY KEY,
  exchange_id TEXT NOT NULL REFERENCES exchanges, series_native_id TEXT,
  liquidity_role TEXT NOT NULL CHECK (liquidity_role IN ('maker','taker')),
  fee_type TEXT NOT NULL, rate DECIMAL(12,8) NOT NULL,
  rounding_rule TEXT NOT NULL, rounding_increment DECIMAL(12,8) NOT NULL,
  incentive_rule TEXT, source_url TEXT NOT NULL,
  valid_from TIMESTAMPTZ NOT NULL, valid_to TIMESTAMPTZ,
  UNIQUE (exchange_id, series_native_id, liquidity_role, valid_from));

CREATE TABLE markets (
  market_id TEXT PRIMARY KEY,
  exchange_id TEXT NOT NULL REFERENCES exchanges, native_id TEXT NOT NULL,
  asset_id TEXT REFERENCES assets, rule_id TEXT REFERENCES contract_rules,
  series_native_id TEXT NOT NULL, timeframe_seconds INT, strike DECIMAL(24,8),
  tick_size DECIMAL(12,8), min_size DECIMAL(18,6),
  status TEXT NOT NULL CHECK (status IN ('listed','open','paused','closed','determined','settled','voided')),
  status_at TIMESTAMPTZ NOT NULL,          -- each change is also a raw event, so history is kept
  open_at TIMESTAMPTZ, close_at TIMESTAMPTZ,
  expiry_group TEXT NOT NULL,              -- groups overlapping expiries for statistics
  first_seen_at TIMESTAMPTZ NOT NULL, last_seen_at TIMESTAMPTZ NOT NULL,
  schema_version INT NOT NULL, UNIQUE (exchange_id, native_id));

-- Observations
CREATE TABLE reference_prices (
  source_id TEXT NOT NULL, symbol TEXT NOT NULL, event_at TIMESTAMPTZ NOT NULL,
  received_at TIMESTAMPTZ NOT NULL, asset_id TEXT NOT NULL REFERENCES assets,
  price DECIMAL(24,10) NOT NULL, is_settlement_source BOOLEAN NOT NULL,
  raw_file TEXT NOT NULL, raw_line BIGINT NOT NULL, schema_version INT NOT NULL,
  PRIMARY KEY (source_id, symbol, event_at));

CREATE TABLE orderbook_snapshots (
  snapshot_id TEXT PRIMARY KEY,            -- hash of market, received_at and raw position
  market_id TEXT NOT NULL REFERENCES markets, event_at TIMESTAMPTZ, received_at TIMESTAMPTZ NOT NULL,
  epoch TEXT, seq BIGINT,
  yes_bids STRUCT(price DECIMAL(10,6), size DECIMAL(18,6))[],
  no_bids  STRUCT(price DECIMAL(10,6), size DECIMAL(18,6))[],
  depth_levels INT NOT NULL, book_state TEXT NOT NULL, -- two_sided, one_sided, empty, crossed
  source_id TEXT NOT NULL, raw_file TEXT NOT NULL, raw_line BIGINT NOT NULL, schema_version INT NOT NULL);

CREATE TABLE orderbook_updates (           -- stays empty until a WebSocket feed is approved
  market_id TEXT NOT NULL REFERENCES markets, session_id TEXT NOT NULL, epoch TEXT NOT NULL, seq BIGINT NOT NULL,
  update_index INT NOT NULL, event_at TIMESTAMPTZ, received_at TIMESTAMPTZ NOT NULL,
  side TEXT NOT NULL CHECK (side IN ('yes_bid','no_bid')), price DECIMAL(10,6) NOT NULL,
  size_change DECIMAL(18,6), size_after DECIMAL(18,6),
  source_id TEXT NOT NULL, raw_file TEXT NOT NULL, raw_line BIGINT NOT NULL, schema_version INT NOT NULL,
  PRIMARY KEY (market_id, session_id, epoch, seq, update_index));

CREATE TABLE market_trades (
  exchange_id TEXT NOT NULL REFERENCES exchanges, native_trade_id TEXT NOT NULL,
  market_id TEXT NOT NULL REFERENCES markets,
  event_at TIMESTAMPTZ NOT NULL, received_at TIMESTAMPTZ NOT NULL,
  yes_price DECIMAL(10,6) NOT NULL, size DECIMAL(18,6) NOT NULL,
  taker_side TEXT CHECK (taker_side IN ('yes','no')), is_block BOOLEAN,
  collection_mode TEXT NOT NULL,           -- live, backfill, dataset
  source_id TEXT NOT NULL, raw_file TEXT NOT NULL, raw_line BIGINT NOT NULL,
  schema_version INT NOT NULL, ingested_at TIMESTAMPTZ NOT NULL,
  PRIMARY KEY (exchange_id, native_trade_id));

CREATE TABLE settlements (
  market_id TEXT NOT NULL REFERENCES markets, revision INT NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN ('yes','no','void')), payout_yes DECIMAL(10,6) NOT NULL,
  open_reference DECIMAL(24,10), close_reference DECIMAL(24,10),
  settled_at TIMESTAMPTZ, received_at TIMESTAMPTZ NOT NULL,
  source_id TEXT NOT NULL, raw_file TEXT NOT NULL, raw_line BIGINT NOT NULL, schema_version INT NOT NULL,
  PRIMARY KEY (market_id, revision));

CREATE TABLE wallet_transactions (         -- Polymarket public chain data only, not in the MVP
  chain_id INT NOT NULL, tx_hash TEXT NOT NULL, log_index INT NOT NULL,
  contract_version TEXT NOT NULL, block_number BIGINT NOT NULL, event_at TIMESTAMPTZ NOT NULL,
  received_at TIMESTAMPTZ NOT NULL, wallet TEXT NOT NULL, market_id TEXT REFERENCES markets,
  kind TEXT NOT NULL,                      -- fill, split, merge, redeem, deposit, withdrawal, rebate
  liquidity_role TEXT, outcome TEXT, price DECIMAL(10,6), size DECIMAL(24,6),
  fee DECIMAL(24,6), cash_change DECIMAL(24,6),
  source_id TEXT NOT NULL, raw_file TEXT NOT NULL, raw_line BIGINT NOT NULL, schema_version INT NOT NULL,
  PRIMARY KEY (chain_id, tx_hash, log_index, wallet));

-- Research
CREATE TABLE experiment_registry (         -- new rows only
  experiment_id TEXT PRIMARY KEY, hypothesis_id TEXT NOT NULL, parent_id TEXT,
  registered_at TIMESTAMPTZ NOT NULL, primary_metric TEXT NOT NULL,
  config JSON NOT NULL, code_commit TEXT NOT NULL, dataset_version TEXT NOT NULL,
  dev_range TEXT NOT NULL, validation_range TEXT NOT NULL, test_range TEXT NOT NULL,
  test_opened_at TIMESTAMPTZ, seed BIGINT NOT NULL, status TEXT NOT NULL, conclusion TEXT);

CREATE TABLE feature_snapshots (
  feature_set TEXT NOT NULL, feature_version INT NOT NULL, market_id TEXT NOT NULL REFERENCES markets,
  as_of TIMESTAMPTZ NOT NULL, max_input_received_at TIMESTAMPTZ NOT NULL,
  q_market DECIMAL(10,6), yes_bid DECIMAL(10,6), yes_ask DECIMAL(10,6),
  features JSON NOT NULL, dataset_version TEXT NOT NULL, code_commit TEXT NOT NULL,
  PRIMARY KEY (feature_set, feature_version, market_id, as_of),
  CHECK (max_input_received_at <= as_of)); -- leakage guard

CREATE TABLE model_predictions (
  experiment_id TEXT NOT NULL REFERENCES experiment_registry, market_id TEXT NOT NULL REFERENCES markets,
  as_of TIMESTAMPTZ NOT NULL, split TEXT NOT NULL CHECK (split IN ('dev','validation','test','paper')),
  q_market DECIMAL(10,6) NOT NULL, p_model DOUBLE NOT NULL CHECK (p_model > 0 AND p_model < 1),
  PRIMARY KEY (experiment_id, market_id, as_of));

CREATE TABLE simulated_orders (            -- simulation only: no exchange order id exists here
  sim_order_id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL REFERENCES experiment_registry,
  market_id TEXT NOT NULL REFERENCES markets, decided_at TIMESTAMPTZ NOT NULL,
  arrives_at TIMESTAMPTZ NOT NULL, side TEXT NOT NULL CHECK (side IN ('yes','no')),
  liquidity_role TEXT NOT NULL, limit_price DECIMAL(10,6) NOT NULL, size DECIMAL(18,6) NOT NULL,
  status TEXT NOT NULL, reject_reason TEXT, CHECK (arrives_at > decided_at));

CREATE TABLE simulated_fills (
  sim_fill_id TEXT PRIMARY KEY, sim_order_id TEXT NOT NULL REFERENCES simulated_orders,
  filled_at TIMESTAMPTZ NOT NULL, price DECIMAL(10,6) NOT NULL, size DECIMAL(18,6) NOT NULL,
  fee DECIMAL(18,8) NOT NULL, incentive DECIMAL(18,8) NOT NULL DEFAULT 0,
  fee_id TEXT NOT NULL REFERENCES fee_schedules, snapshot_id TEXT REFERENCES orderbook_snapshots,
  queue_ahead DECIMAL(18,6), mark_after_5s DECIMAL(10,6));

CREATE TABLE positions (                   -- simulated
  experiment_id TEXT NOT NULL REFERENCES experiment_registry, market_id TEXT NOT NULL REFERENCES markets,
  side TEXT NOT NULL, as_of TIMESTAMPTZ NOT NULL, size DECIMAL(18,6) NOT NULL,
  avg_price DECIMAL(10,6) NOT NULL, gross_pnl DECIMAL(18,8), fees DECIMAL(18,8), incentives DECIMAL(18,8),
  PRIMARY KEY (experiment_id, market_id, side, as_of));

CREATE TABLE risk_events (
  risk_event_id TEXT PRIMARY KEY, experiment_id TEXT REFERENCES experiment_registry, market_id TEXT REFERENCES markets,
  event_at TIMESTAMPTZ NOT NULL, rule_name TEXT NOT NULL, rules_commit TEXT NOT NULL,
  observed TEXT NOT NULL, limit_value TEXT NOT NULL, action TEXT NOT NULL);

CREATE TABLE performance_metrics (
  experiment_id TEXT NOT NULL REFERENCES experiment_registry, split TEXT NOT NULL, segment TEXT NOT NULL,
  metric TEXT NOT NULL, value DOUBLE, ci_low DOUBLE, ci_high DOUBLE, ci_method TEXT,
  n_rows BIGINT NOT NULL, n_expiry_groups BIGINT NOT NULL, computed_at TIMESTAMPTZ NOT NULL,
  PRIMARY KEY (experiment_id, split, segment, metric));

-- Operations
CREATE TABLE ingestion_health (
  source_id TEXT NOT NULL, stream TEXT NOT NULL, minute_at TIMESTAMPTZ NOT NULL,
  expected INT, received INT NOT NULL, errors INT NOT NULL, max_gap_ms BIGINT,
  clock_offset_ms DOUBLE, cursor_value TEXT, collector_version TEXT NOT NULL,
  PRIMARY KEY (source_id, stream, minute_at));

CREATE TABLE data_quality_issues (
  issue_id TEXT PRIMARY KEY, detected_at TIMESTAMPTZ NOT NULL, check_name TEXT NOT NULL,
  severity TEXT NOT NULL, table_name TEXT NOT NULL, market_id TEXT REFERENCES markets,
  range_start TIMESTAMPTZ, range_end TIMESTAMPTZ, detail TEXT NOT NULL,
  resolution TEXT, resolved_at TIMESTAMPTZ);
```

`contract_rules` and `markets` are what stop two similar-looking contracts from being treated as one. `expiry_group` is what stops one market move from being counted nine times.

## Duplicates

| Data | Key | On conflict |
|---|---|---|
| Trades | Exchange and native trade id | Keep the first. If a field differs, log an issue |
| Snapshots | Market, receive time and raw position | Repeats of an unchanged book are kept, because they prove that the collector was alive |
| Book updates | Market, session, epoch, sequence, index | A missing number starts a new session and needs a new snapshot |
| Settlements | Market and revision | A changed result adds a revision |
| Chain events | Chain, transaction, log index, wallet | Wait 20 blocks before accepting |

## Recovery after an interruption

1. Write raw lines to a `.part` file, flush, and rename it when complete. Files rotate every 15 minutes.
2. Save the cursor in SQLite only **after** the raw file is safely on disk. A crash then causes repeats, which are removed, and never silent loss.
3. On restart, read the last cursor, request trades again with a 10-minute overlap, and reload every market not yet settled.
4. Order books cannot be recovered. Record the gap in `ingestion_health` and `data_quality_issues`.
5. Backfilled rows are marked `backfill`. Their `received_at` is late, so they can supply outcomes and history but not a claim about what was known live.

## Partitions and retention

`clean/<table>/exchange=<x>/asset=<a>/date=<YYYY-MM-DD>/part-*.parquet`, sorted by market and time. Merge small files each night into one of up to about 256 MB. Never partition by market: 864 new markets a day would create far too many small files.

| Layer | Internal disk | Archive |
|---|---|---|
| Raw | 30 days | Forever, once there is a verified copy |
| Clean | All, or the last 180 days when space is short | Forever |
| Derived | Delete freely | Not needed |
| Registry and state | Forever | Daily copy |

Archive means the external drive **and** a second copy elsewhere. Delete raw files only after comparing checksums, and only with approval.

## Disk use

ASSUMPTION throughout. The first 24 hours of collection must replace this table with measurements.

| Stream, nine Kalshi 15-minute series | Rows a day | Raw a day | Clean a day |
|---|---|---|---|
| Book snapshot every 5 s | 155,520 | 60 MB | 30 MB |
| Trades, mostly BTC | About 6.6M | 260 MB | 180 MB |
| Reference prices at 1 s | 777,600 | 10 MB | 8 MB |
| Markets, outcomes, health | Under 50,000 | 5 MB | 2 MB |
| **Total** | | **About 335 MB** | **About 220 MB** |

That is roughly 80 GB of clean data a year, plus about 10 GB of raw data held locally. It fits the 245 GB Mac mini for the first year with the retention rule above. The trade count is scaled from one vendor's day and could be wrong by a factor of two or more. A 17-second live sample implied about 5 million BTC trades a day, which is consistent.

Recording every BTC book change was about 93M rows in one vendor's day. That could use several GB daily, so it stays off by default.

## Versions and reproducibility

- A dataset version is a manifest: every file's path, SHA-256, row count, time range and schema version, plus a hash of the manifest itself. Manifests go in Git. Data does not.
- An experiment names one dataset version and one code commit. Files in a named version are never changed.
- Schema changes add a migration and raise `schema_version`. Old raw files stay readable by keeping their parser.
- A weekly test rebuilds one random day from raw and compares it with the stored clean files.

## When to move beyond DuckDB

Move only when one of these is measured: several machines must write, one day's rebuild takes over an hour, or a normal research query does not fit in 8 GB of memory after partition filtering.
