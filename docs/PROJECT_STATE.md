# Project state

As of 2026-12-22. Read this first. It says where Green Candle stands and which document holds the detail.

| Verdict | | Why |
|---|---|---|
| Engineering | **GO** | The foundation is built and tested on synthetic data |
| Data collection | **BLOCKED** | Polymarket US terms prohibit bulk downloads and AI or ML training. A question is drafted, not sent |
| Strategy profitability | **UNPROVEN** | No strategy has been tested, and no real data has been collected |
| Live trading | **NOT AUTHORIZED** | No such code exists, and the build fails if it is added |

The first audit's single verdict was HOLD, for the same kind of reason at Kalshi. What was done in Phase 2 is in [PHASE_2_RECEIPT.md](PHASE_2_RECEIPT.md).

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
| Green Candle source code | Phase 2 foundation on `feature/polymarket-us-foundation`: SCOUT, VAULT, SENTINEL, fees. QUANT, LAB, AUDITOR and TERMINAL are empty | VERIFIED |
| Branches | There is no `main`. GitHub's default branch is `audit/prediction-markets` | VERIFIED |
| Visibility | **The repository is public** | VERIFIED |
| Apex Trade folder or repository | Christine confirmed none exists | VERIFIED |
| Uncommitted work to preserve | None in the repository. Local machines were not inspected | VERIFIED for the repository, UNKNOWN for local machines |
| Memecoin research | Three design and audit documents, no implementation. Untouched by this audit | VERIFIED |
| Tests, dependencies, CI | See [PHASE_2_RECEIPT.md](PHASE_2_RECEIPT.md) | VERIFIED |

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

- **Phase 2, 2026-12-22:** Polymarket US replaces Kalshi as the primary exchange. Kalshi may return once its data terms are clear. Polymarket International is a possible historical source only, and is a different exchange.
- The target is BTC, ETH, SOL and XRP up/down contracts at 5 and 15 minutes.
- On 2026-12-11 Christine said Green Candle would eventually trade real money. The 2026-12-22 brief authorizes none, and it governs. Commercial-use limits are still flagged per dataset in [DATA_INVENTORY.md](DATA_INVENTORY.md) so that the later choice stays open.

## Open decisions for Christine

1. **Send the question to Polymarket US?** The draft is in [DATA_PERMISSIONS.md](DATA_PERMISSIONS.md). Everything about real data waits for it.
2. Approve a small download of Binance Vision reference prices? Its terms allow personal use and personal trading.
3. Is a dataset publisher's own licence enough to import the Marketlens samples (184 MB)?
4. Should the repository stay public?
5. Create a `main` branch, and make it the default?

Waiting, not urgent: Kalshi's data terms, a read-only Kalshi key, and the 5.6 GB PMData download.

## Document map

| Document | Holds |
|---|---|
| [REPOSITORY_AUDIT.md](REPOSITORY_AUDIT.md) | Verdict on each of the 13 named repositories |
| [SECURITY_AUDIT.md](SECURITY_AUDIT.md) | Threats found, and what was not checked |
| [PHASE_2_RECEIPT.md](PHASE_2_RECEIPT.md) | What Phase 2 built, tested and left open |
| [POLYMARKET_US_AUDIT.md](POLYMARKET_US_AUDIT.md) | The primary exchange: access, markets, settlement, fees |
| [DATA_PERMISSIONS.md](DATA_PERMISSIONS.md) | What each source allows, and the draft question |
| [FEE_COMPARISON.md](FEE_COMPARISON.md) | Unit economics of Polymarket US and Kalshi |
| [API_AUDIT.md](API_AUDIT.md) | First audit of Kalshi and Polymarket International |
| [DATA_INVENTORY.md](DATA_INVENTORY.md) | Datasets, licences and our own sample checks |
| [STRATEGY_REGISTRY.md](STRATEGY_REGISTRY.md) | H01 to H12, wallets, papers |
| [DATABASE_DESIGN.md](DATABASE_DESIGN.md) | Schemas and storage |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Modules and interfaces |
| [VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md) | Rules that every experiment must pass |
| [MVP_PLAN.md](MVP_PLAN.md) | Verdict, first tasks, cost |
| [AUDIT_RECEIPT.md](AUDIT_RECEIPT.md) | What was and was not done |
