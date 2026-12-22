# Green Candle

Updated 2026-12-22 for Phase 2. Christine reviews this file with the Phase 2 pull request.

Follow the rules in @AGENTS.md. They apply to every task here.

- Start with `docs/PROJECT_STATE.md`, which gives the current verdict and open decisions. Update it when either changes.
- Verdicts: engineering GO, data collection BLOCKED, profitability UNPROVEN, live trading NOT AUTHORIZED.
- Polymarket US is the primary exchange. It is not Polymarket International: different API, settlement and fees. Kalshi is a possible later integration.
- Christine approved the Phase 2 foundation on 2026-12-22. Strategy, model and backtest code still needs its own approval.
- No real market data until the permission in `docs/DATA_PERMISSIONS.md` is settled. `config/permissions.toml` enforces this. Never change a status to `granted` without Christine's written approval and the evidence.
- Before finishing: `uv run python tools/guard.py`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`.
- Only `src/green_candle/scout/http.py` may use the network.
- SCOUT, VAULT, QUANT, LAB, SENTINEL, AUDITOR and TERMINAL are Python modules, not agents. Do not start subagents to play them.
- The collector host is a Mac mini with an M2, 8 GB of memory and 245 GB of disk. Prefer Polars or DuckDB to loading whole datasets.
- The extra budget is $0. Ask before anything that costs money or downloads more than 1 GB.
