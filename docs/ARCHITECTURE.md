# Architecture

Proposed 2026-12-22, and partly built in Phase 2. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md).

## As built in Phase 2

The design below was kept. This section records what exists and where it differs.

| Part | File in `src/green_candle/` | State |
|---|---|---|
| Permission gate | `permissions.py`, `config/permissions.toml` | Built. No permit, no connection and no import |
| Network client | `scout/http.py` | Built. `GET` only, listed paths only, no credentials, at most three tries |
| Polymarket US adapter | `scout/polymarket_us.py` | Built from documents. **Never run against the live API** |
| File import | `scout/files.py` | Built for Binance Vision candles and Time and Sales reports. Switched off |
| Collector | `scout/collector.py` | Built. Runs only on the synthetic exchange today |
| VAULT | `vault/` | Built: raw, clean, state, manifest, backup, as-of reads |
| SENTINEL | `sentinel/` | Built: freshness, errors, disk, gaps, data quality. No exposure limits yet |
| Fees and unit economics | `fees.py`, `economics.py`, `report.py` | Built |
| Build guard | `tools/guard.py` | Built. Fails on trading code, network use elsewhere, secrets and data |
| QUANT, LAB, AUDITOR, TERMINAL | Empty folders | Not started |

What differs from the proposal:

- The primary exchange is Polymarket US. Its public API has no trade feed, so `fetch_trades` reports that instead of returning nothing.
- An interface method returns the raw response, and a separate normalizer turns it into rows. One bad field therefore never costs the original.
- The collector keeps two kinds of limit apart: 429 stops the whole cycle, while another error skips one market.
- `pyarrow` and `zstandard` were added. Both are needed to write Parquet and compressed raw files with exact decimals.
- The dashboard is still to come. `green-candle status` covers health for now.

To add an exchange: list its host and paths in `scout/http.py`, write a source and a normalizer, add its fees, and add it to the permission register. VAULT and SENTINEL do not change.

# Original design

**One Python package, one always-on collector process, and files on disk.** The seven module names are folders in that package, not services and not AI agents. The first milestone builds only SCOUT and VAULT, plus a thin slice of SENTINEL for data freshness.

```
Exchanges ──GET only──> SCOUT ──raw files──> VAULT ──clean Parquet──> QUANT ──predictions──> LAB
                          │                    │                                              │
                          └── heartbeat ──> SENTINEL <────────── simulated orders ────────────┘
                                                                                              │
                         AUDITOR reads VAULT, QUANT and LAB, and changes nothing              │
                         TERMINAL reads everything, and changes nothing <─────────────────────┘
```

## Modules

| Module | Does | Must never do | First built |
|---|---|---|---|
| SCOUT | Finds markets, requests public data, stamps receive time, reconnects | Send anything but allowlisted `GET` requests | MVP |
| VAULT | Raw files, typed Parquet, gap and duplicate checks, dataset manifests | Edit raw files | MVP |
| SENTINEL | Freshness and gap alarms. Later, exposure limits in simulation. If unsure, it says no | Change its own limits | Partly in the MVP |
| QUANT | Features, probability models, calibration | Read data received after the decision time | After G0 |
| LAB | Backtests, simulated fills, metrics | Assume midpoint fills | After G0 |
| AUDITOR | Leakage tests, reproduction, statistics review | Share code with LAB for the numbers it checks | With LAB |
| TERMINAL | Local Streamlit page | Offer any control that trades. Listen beyond `127.0.0.1` | Health page in the MVP |

## Exchange-independent interfaces

Research code sees only these types. Kalshi and Polymarket details stay inside adapters.

```python
class MarketDataSource(Protocol):  # read-only by design: it has no order method
    exchange_id: str

    def discover_markets(self, asset: str | None = None) -> Iterable[RawRecord]: ...
    def fetch_orderbook(self, native_id: str) -> RawRecord: ...
    def fetch_trades(self, cursor: str | None) -> tuple[list[RawRecord], str | None]: ...
    def fetch_settlement(self, native_id: str) -> RawRecord | None: ...
    def fetch_fee_schedule(self) -> Iterable[RawRecord]: ...


class Normalizer(Protocol):  # raw to clean, pure and repeatable
    def to_rows(self, record: RawRecord) -> Iterable[CleanRow]: ...


class ProbabilityModel(Protocol):
    def fit(self, features: Frame, outcomes: Frame) -> None: ...
    def predict_proba(self, features: Frame) -> Series: ...


class FillModel(Protocol):  # LAB only
    def simulate(self, order: SimOrder, book: BookReplay, fees: FeeSchedule) -> list[SimFill]: ...
```

What must not be hidden behind the interface: settlement rule, fee schedule, tick size, minimum size and data source. They travel with every market, because they are where exchanges really differ.

A `FileSource` implements the same interface over downloaded datasets. It lets almost everything be built and tested before Kalshi answers.

## Collector design for the MVP

- One `asyncio` process using `httpx`. Discovery runs every minute, books every 5 seconds, trades by following the cursor until caught up, and unsettled markets until they settle.
- Estimated need is about 2 to 3 requests a second. Kalshi's published limit for key holders is about 20, but our keyless test calls were refused far below 2. **Whether keyless polling is enough is UNKNOWN** and is the first thing to test from the home connection. If it is not, poll fewer coins less often, or ask Christine about a read-only key.
- A 429 or 5xx response triggers a delay with random jitter. Three failures raise a health alarm. Collection of other streams continues.
- An unknown field is kept in the raw file and logged. A missing required field stops that parser, not the raw recording.
- The clock is checked against network time each hour, and the offset is stored.
- `launchd` keeps it running on the Mac mini. Wi-Fi drops will happen, and are recorded rather than hidden. Ethernet is better.

REST polling gives book snapshots, not every change. That is enough for H01, H06 and H12, and partly for H10. It is not enough for H04 or H11.

The CF Benchmarks reference that settles Kalshi markets needs a key and permission. Without it, the MVP stores Kalshi's official outcomes and any reference values that appear in market data, plus one public spot price clearly marked as **not** the settlement source.

## Technology

| Choice | Why | Not chosen |
|---|---|---|
| Python 3.12 | Your main language | Rust and TypeScript: no measured need |
| `httpx`, `pydantic` | Small client we control | pmxt, `ccxt`-style wrappers |
| Polars | Handles larger files in 8 GB of memory | pandas is fine in notebooks |
| DuckDB, Parquet | See [DATABASE_DESIGN.md](DATABASE_DESIGN.md) | ClickHouse, Postgres, Snowflake |
| SQLite | Safe small state file | Redis |
| scikit-learn, statsmodels, SciPy, NumPy | Enough for every priority 1 and 2 hypothesis | Deep learning |
| pytest, `ruff`, `pip-audit`, `uv` lock file | Tests and pinned dependencies | |
| Own replay simulator in LAB | Taker fills are simple, and fees must be exact | NautilusTrader now. Revisit it if maker tests become central |

`httpx`, `pydantic`, `ruff`, `pip-audit` and `uv` are additions to the tools in the brief. All are free.

## Layout

```
green-candle/
  AGENTS.md  CLAUDE.md  pyproject.toml  uv.lock
  config/            versioned settings: sources, limits, risk rules
  docs/
  src/green_candle/  scout/ vault/ quant/ lab/ sentinel/ auditor/ terminal/
  tests/             unit, recorded-response and no-trading tests
  manifests/         dataset versions
data/                outside Git, on the Mac mini
```

## AI's role

AI may help to write code, tests, documents and reviews. It does not choose trades, change risk rules, open the test block or run inside the collector. Whether Kalshi data may be shown to an AI tool at all depends on its terms, as [API_AUDIT.md](API_AUDIT.md) explains.
