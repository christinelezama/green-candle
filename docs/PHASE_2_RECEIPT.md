# Phase 2 receipt

As of 2026-12-22. What was done, what was run, and what was not. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md).

| Verdict | |
|---|---|
| Engineering | **GO** |
| Data collection | **BLOCKED** by Polymarket US terms, until it answers in writing |
| Strategy profitability | **UNPROVEN** |
| Live trading | **NOT AUTHORIZED** |

## 1. What was verified

| Finding | Label |
|---|---|
| Public data comes from `gateway.polymarket.us` without a key. Trading uses a different host | VERIFIED in the official library's code |
| The WebSocket needs a key, even for public data | VERIFIED in the same code |
| Terms prohibit bulk downloads, and training AI or ML on any of the data | PARTIALLY VERIFIED, stored copy |
| API taker fee is 1.74¢ at a 50¢ price, against 1.75¢ at Kalshi | VERIFIED for Polymarket US, PARTIALLY VERIFIED for Kalshi |
| Bitcoin contracts: 1¢ tick, 0.01 contract minimum, settled on a 60-second index average, ties pay Up | VERIFIED |
| Daily trade files go back to 2025-10-29 and total 52 GB | VERIFIED |
| BTC, ETH, SOL and XRP trade at 5 minutes | PARTIALLY VERIFIED, press. Official documents still describe Bitcoin only |
| ETH, SOL and XRP at 15 minutes. Spread and depth | UNKNOWN |

The main official pages were read directly after Christine allowed the sites. The terms are still a stored copy, because the live page embeds a document this machine cannot open. Details: [POLYMARKET_US_AUDIT.md](POLYMARKET_US_AUDIT.md), [FEE_COMPARISON.md](FEE_COMPARISON.md).

## 2. What was implemented

| Part | Does |
|---|---|
| Permissions | A source that is not `granted` cannot be collected, stored or imported |
| SCOUT | GET-only client with a fixed host and path list, Polymarket US adapter, collector, file importer, synthetic exchange |
| VAULT | Raw files that survive a killed process, typed Parquet, SQLite state, manifests, backup and restore, as-of reads, experiment registry |
| SENTINEL | Freshness, gaps, error rate, disk and data-quality checks |
| Fees | Exact decimal fees with dated schedules. Promotions are kept apart |
| Safety | `tools/guard.py` and tests reject trading code, new network use, secrets and data files |

QUANT, LAB, AUDITOR and TERMINAL are empty on purpose. No strategy, model or backtest exists.

The Polymarket US adapter is built from documentation and library code. **It has never met a live response**, so field names may need correction.

## 3. Files

- **New:** `README.md`, `pyproject.toml`, `uv.lock`, `.python-version`, `.gitignore`, `.github/workflows/ci.yml`, `config/` (3 files), `src/green_candle/`, `tests/`, `tools/guard.py`, `manifests/.gitkeep`, and in `docs/`: `POLYMARKET_US_AUDIT.md`, `DATA_PERMISSIONS.md`, `FEE_COMPARISON.md` and this file.
- **Changed:** `AGENTS.md`, `CLAUDE.md`, and in `docs/`: `PROJECT_STATE.md`, `MVP_PLAN.md`, `ARCHITECTURE.md`, `DATA_INVENTORY.md`, `DATABASE_DESIGN.md`, `API_AUDIT.md`, `STRATEGY_REGISTRY.md`.
- **Unchanged:** the validation protocol, the repository and security audits, the first receipt and the evidence folder.

`AGENTS.md` and `CLAUDE.md` changed for three reasons: Polymarket US is now the primary exchange, Phase 2 implementation is approved, and the data-permission rules needed stating. No safety rule was removed.

## 4. Tests that ran

| Check | Result |
|---|---|
| `uv run pytest`, Linux cloud machine | 206 passed, 0 failed, run in two halves |
| The same in GitHub Actions, Ubuntu, with 100 forced process kills | 206 passed, 0 failed |
| `ruff check`, `ruff format --check`, `tools/guard.py` | No problems |
| `pip-audit` | No known vulnerabilities |
| `green-candle demo`, synthetic data | 1,516 responses, 0 errors, 1,346 clean rows, backup restored and matched |
| `green-candle collect` | Refused, exit code 3, as intended |

Tests by file: schema and clean data 45, SCOUT 47, SENTINEL and safety 48, storage 26, fees 25, time and leakage 15.

The first full run had 6 failures: test mistakes, and one real fault in as-of reads. All were fixed. A later check found the collector retrying a failed market discovery on every cycle. It now waits a minute, with a test.

**Not run:**

- GitHub Actions on macOS had not started when this was written. The pull request shows its result.
- Anything on Christine's Mac mini.
- Any live call to Polymarket US or Kalshi, and any WebSocket.
- Any import of a real dataset. None was downloaded.
- A power-loss test. The crash test kills the process, not the machine.
- Any third-party project. The official library was read, not run.

## 5. Data permissions

Nothing real may be collected, stored or modelled today. The reasons, and a draft question to Polymarket US that **has not been sent**, are in [DATA_PERMISSIONS.md](DATA_PERMISSIONS.md). Binance Vision's terms look compatible with personal use, and a download still needs approval.

## 6. Blockers

1. Written permission from Polymarket US. This blocks collection, calibration on real prices, and modelling.
2. The live terms could not be opened from here. Someone should check their effective date in a browser.
3. No past order books were found for Polymarket US. Books that are not recorded live are lost.

## 7 and 8. What runs on the Mac mini now, and how

Everything except `collect` and real `import`s. The set-up has not been tried on that machine.

```bash
brew install uv git
git clone --branch feature/polymarket-us-foundation https://github.com/christinelezama/green-candle.git
cd green-candle
uv sync --locked
uv run green-candle doctor
uv run green-candle permissions
uv run green-candle fees
uv run green-candle demo
uv run pytest
```

There is no background service to start, because there is nothing it may collect yet.

## 9. Storage

| Case | Per day | Per year |
|---|---|---|
| Eight series, one book every 5 seconds | About 32 MB | About 12 GB |
| Allowing five times more | About 160 MB | About 60 GB |
| Every Time and Sales file, uncompressed, if permitted | Over 600 MB on 2026-12-21, and growing | 52 GB so far |

ASSUMPTION. Measured on invented 20-level books, at 106 bytes raw plus 128 bytes in Parquet per snapshot. Either book case fits the 245 GB disk for a year. The Time and Sales files should be filtered to crypto one day at a time, not kept whole.

## 10. Next milestone

**A permitted, seven-day recording of one market series, with every gap logged.** It starts when Polymarket US agrees. First come fewer than 20 calls to confirm field names, and the markets for ETH, SOL and XRP.

Until then, one step needs no exchange data: importing a small Binance Vision sample, if Christine approves it.
