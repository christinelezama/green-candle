# Green Candle

Status: **proposed**, 2026-12-22. In force once Christine approves.

Follow the rules in @AGENTS.md. They apply to every task here.

- Start with `docs/PROJECT_STATE.md`, which gives the current verdict and open decisions. Update it when either changes.
- The current verdict is HOLD. Do not write collector or strategy code until Christine approves the phase in `docs/MVP_PLAN.md`.
- Do not collect Kalshi data until the permission question in `docs/API_AUDIT.md` is settled.
- SCOUT, VAULT, QUANT, LAB, SENTINEL, AUDITOR and TERMINAL are Python modules, not agents. Do not start subagents to play them.
- The collector host is a Mac mini with an M2, 8 GB of memory and 245 GB of disk. Prefer Polars or DuckDB to loading whole datasets.
- The extra budget is $0. Ask before anything that costs money or downloads more than 1 GB.
