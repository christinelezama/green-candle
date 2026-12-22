# Project state

As of 2026-12-22. Read this first. It says where Green Candle stands and which document holds the detail.

**Verdict: HOLD.** The engineering path is clear, cheap and low risk. The right to collect and store Kalshi data for paper-only research is not. See [MVP_PLAN.md](MVP_PLAN.md) for the release conditions.

## Evidence labels used in every document

| Label | Meaning here |
|---|---|
| VERIFIED | I read the code, the official document or the data myself, or computed the number |
| PARTIALLY VERIFIED | An official page seen only as a stored copy, a consistent secondary source, or a vendor's own statement |
| ASSUMPTION | An engineering or statistical estimate that has not been measured |
| UNKNOWN | Looked for, not found |
| BLOCKED | Cannot be checked with the access or permission available |

"Verified by reading" does not mean "tested by running". No third-party project was installed or run.

## What exists

| Item | State | Label |
|---|---|---|
| Green Candle source code | None. The repository was empty when cloned on 2026-12-22 | VERIFIED |
| Apex Trade folder or repository | Christine confirmed none exists | VERIFIED |
| Uncommitted work to preserve | None in the repository. Local machines were not inspected | VERIFIED for the repository, UNKNOWN for local machines |
| Memecoin research | Three design and audit documents, no implementation. Untouched by this audit | VERIFIED |
| Tests, dependencies, CI | None | VERIFIED |

Earlier documents:

- [PumpCraft audit](https://claude.ai/artifact/3kcj4yMzk9wAy5QLKNrD2d)
- [quant-memcoins-researcher audit](https://claude.ai/artifact/Rq5sYTt4jGxxVznNWK2mcX)
- [The Vault data design](https://claude.ai/artifact/ApyQQ3k4Z9E3jfoihKYJkH)

## What carries over from the memecoin research

These are ideas, not code.

| Idea | Where it goes now |
|---|---|
| Raw, clean and derived storage layers | VAULT |
| SQLite for collector state, Parquet for history, DuckDB for queries | VAULT, [DATABASE_DESIGN.md](DATABASE_DESIGN.md) |
| Log every gap rather than hide it | `ingestion_health`, `data_quality_issues` |
| Pre-registered trial ledger | `experiment_registry` |
| Truncation test for look-ahead | AUDITOR |
| Development, validation and locked test blocks | [VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md) |
| Bonding curve and AMM cost formulas | Do not carry over. Binary contracts on an order book work differently |

## What changed in the direction

- Kalshi is the primary exchange. Polymarket International is a research data source only. Polymarket US is a third, separate exchange.
- The target is crypto up/down contracts at 5 minutes, 15 minutes and 1 hour.
- On 2026-12-11 Christine said Green Candle would eventually trade real money. The 2026-12-22 brief authorizes none, and it governs. Commercial-use limits are still flagged per dataset in [DATA_INVENTORY.md](DATA_INVENTORY.md) so that the later choice stays open.

## Open decisions for Christine

1. How to resolve Kalshi's data terms. The recommendation is to ask Kalshi in writing before collecting anything.
2. Whether a read-only Kalshi API key counts as a "trading credential". Without one there is no Kalshi WebSocket, only REST polling, and our keyless test calls were often refused.
3. Whether to approve the 5.6 GB PMData download.

## Document map

| Document | Holds |
|---|---|
| [REPOSITORY_AUDIT.md](REPOSITORY_AUDIT.md) | Verdict on each of the 13 named repositories |
| [SECURITY_AUDIT.md](SECURITY_AUDIT.md) | Threats found, and what was not checked |
| [API_AUDIT.md](API_AUDIT.md) | Exchange access, terms, fees, settlement, markets |
| [DATA_INVENTORY.md](DATA_INVENTORY.md) | Datasets, licences and our own sample checks |
| [STRATEGY_REGISTRY.md](STRATEGY_REGISTRY.md) | H01 to H12, wallets, papers |
| [DATABASE_DESIGN.md](DATABASE_DESIGN.md) | Schemas and storage |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Modules and interfaces |
| [VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md) | Rules that every experiment must pass |
| [MVP_PLAN.md](MVP_PLAN.md) | Verdict, first tasks, cost |
| [AUDIT_RECEIPT.md](AUDIT_RECEIPT.md) | What was and was not done |
