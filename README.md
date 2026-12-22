# Green Candle

A research and paper-trading foundation for short crypto prediction markets. It asks whether a real edge exists after all costs. "No" is an acceptable answer.

**It cannot trade.** No order, signing, wallet or login code exists, and the build fails if any is added. No strategy has been tested, and nothing here is evidence of profit.

| | Status, 2026-12-22 |
|---|---|
| Engineering | GO |
| Data collection | BLOCKED until Polymarket US answers in writing |
| Strategy profitability | UNPROVEN |
| Live trading | NOT AUTHORIZED |

Start with [docs/PROJECT_STATE.md](docs/PROJECT_STATE.md).

## Set up on a Mac

Needs [Homebrew](https://brew.sh) and about 1 GB of disk. `uv` installs Python 3.12 if it is missing.

```bash
brew install uv git
git clone --branch feature/polymarket-us-foundation https://github.com/christinelezama/green-candle.git
cd green-candle
uv sync --locked
uv run green-candle doctor
uv run green-candle demo
uv run pytest
```

`demo` runs the whole pipeline on invented data, offline, in a few seconds.

## Commands

| Command | Does |
|---|---|
| `green-candle doctor` | Checks the installation, disk and permissions |
| `green-candle permissions` | Shows what each source may be used for |
| `green-candle fees` | Prints the fee comparison |
| `green-candle demo` | Runs the pipeline on synthetic data |
| `green-candle collect --cycles N` | Collects from Polymarket US. **Refuses today** |
| `green-candle import KIND FILE` | Imports a permitted file. **Refuses today** |
| `green-candle status` | Row counts, quality issues and health |
| `green-candle verify` | Checks stored files against their checksums |
| `green-candle manifest NAME` | Records an exact dataset version |
| `green-candle backup FOLDER` | Verified copy to another folder or drive |
| `green-candle restore SNAPSHOT FOLDER` | Rebuilds a data folder from a backup |

Put `uv run` in front of each. Data goes to `data/`, which never enters Git.

## Development

```bash
uv run python tools/guard.py    # no trading code, secrets or data
uv run ruff check . && uv run ruff format --check .
uv run pytest
```

Rules for people and AI agents are in [AGENTS.md](AGENTS.md).
