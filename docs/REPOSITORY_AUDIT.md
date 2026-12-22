# Repository audit

Inspected 2026-12-22, read-only, at the commits below. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md).

**Result: adopt nothing yet.** One official library is worth adopting after a controlled test. Two are worth taking a component or dataset from. The exchange calls that Green Candle needs are a handful of plain HTTP requests, so a small client of our own is safer than any of these projects.

## Verdicts

| Priority | Repository | Commit | Last commit | Licence | Verdict |
|---|---|---|---|---|---|
| P0 | [Jon-Becker/prediction-market-analysis](https://github.com/Jon-Becker/prediction-market-analysis) | `267e2b08a7cf` | 2026-12-10 | MIT | **EXTRACT** |
| P0 | [pmxt-dev/pmxt](https://github.com/pmxt-dev/pmxt) | `4a367d812541` | 2026-07-18 | MIT | **REFERENCE** |
| P0 | [Polymarket/py-sdk](https://github.com/Polymarket/py-sdk) | `8d7f6a755243` | 2026-12-15 | MIT | **ADOPT**, after a controlled test, public client only |
| P0 | [evan-kolberg/prediction-market-backtesting](https://github.com/evan-kolberg/prediction-market-backtesting) | `c76e77af00ef` | 2026-05-16 | MIT and LGPL-3.0-or-later | **REFERENCE** |
| P1 | [txbabaxyz/collectmarkets2](https://github.com/txbabaxyz/collectmarkets2) | not reachable | UNKNOWN | UNKNOWN | **UNVERIFIED** |
| P1 | [ent0n29/polybot](https://github.com/ent0n29/polybot) | `51e5362f026a` | 2026-02-21 | MIT | **REFERENCE** |
| P1 | [warproxxx/poly_data](https://github.com/warproxxx/poly_data) | `136e129735c7` | 2026-09-08 | GPL-3.0 | **REFERENCE** |
| P1 | [SII-WANGZJ/Polymarket_data](https://github.com/SII-WANGZJ/Polymarket_data) | `188eee28f09b` | 2026-01-01 | MIT | **EXTRACT** the dataset, not the code |
| P2 | [JLowo/gengar_polymarket_bot](https://github.com/JLowo/gengar_polymarket_bot) | `f1050bcf6263` | 2026-11-22 | None | **REJECT** |
| P2 | [djienne/Polymarket-bot](https://github.com/djienne/Polymarket-bot) | `06feb0a2831f` | 2026-08-24 | MIT | **REJECT** |
| P2 | [Jonmaa/btc-polymarket-bot](https://github.com/Jonmaa/btc-polymarket-bot) | `35184491122c` | 2026-01-07 | None | **REJECT** |
| P2 | [KaustubhPatange/polymarket-trade-engine](https://github.com/KaustubhPatange/polymarket-trade-engine) | `eda6759323b1` | 2026-06-08 | MIT | **REFERENCE** |
| P2 | [aulekator/Polymarket-BTC-15-Minute-Trading-Bot](https://github.com/aulekator/Polymarket-BTC-15-Minute-Trading-Bot) | not reachable | UNKNOWN | UNKNOWN | **UNVERIFIED**, do not run |

Full hashes are in [AUDIT_RECEIPT.md](AUDIT_RECEIPT.md). Commit counts, code and tests below are VERIFIED by reading the clones unless marked otherwise. Repositories without a licence cannot legally be reused, whatever their quality.

## Comparison

| Repository | Languages | Exchanges | Backtest or paper mode | Tests and CI | Complexity for us |
|---|---|---|---|---|---|
| Jon-Becker | Python | Kalshi, Polymarket V1 | Neither. Analysis only | 5 test files, pytest and ruff CI | Low |
| pmxt | TypeScript core, Python wrapper | Many, both of ours | No backtest engine relied on here | Tests and CI present | High: Python calls a local Node server |
| py-sdk | Python | Polymarket International | None | 150 unit and 38 integration tests, 7 workflows | Medium: signing dependencies |
| evan-kolberg | Python, Rust | Polymarket. Kalshi is "experimental" | L2 backtest on NautilusTrader | 52 test files, CI | High |
| polybot | Java 21, ClickHouse, Redpanda, Grafana | Polymarket | Paper mode by default | 10 test methods | Very high |
| poly_data | Python | Polymarket V2 on chain | None | 5 test files, no CI | Low |
| SII-WANGZJ | Python | Polymarket V1 on chain | None | None | Low |
| gengar | Python | Polymarket | Live bot | None | Not applicable |
| djienne | Python | Polymarket | Simulates only while no key is present | 4 test files | Not applicable |
| Jonmaa | Python | Polymarket | Dry-run flag, wrong default | None relied on | Not applicable |
| trade-engine | TypeScript on Bun | Polymarket | Simulation by default | 16 test files, CI | Medium |

Third-party tests were counted, not run. Open issue trackers were not reviewed, so known-bug lists are UNKNOWN beyond the defects found in the code.

## P0 findings

### Jon-Becker/prediction-market-analysis: EXTRACT

Owner is the author of the microstructure paper reviewed in [STRATEGY_REGISTRY.md](STRATEGY_REGISTRY.md). 38 commits. The last change under `src/` was 2026-06-06, and later commits mostly add citations.

Useful: the keyless Kalshi client with retry and backoff, and the analysis definitions behind the paper.

Do not use the indexer as it is:

| Defect | Evidence | Effect |
|---|---|---|
| Prices are cut, not rounded | `src/indexers/kalshi/models.py:28`, `:81` use `int(float(val) * 100)` | We ran this expression over 1¢ to 99¢. 29¢, 57¢ and 58¢ each come out one cent low. All sub-cent prices are lost |
| Fractional contracts are dropped | `models.py:34`, `:87` use `int(float(val))` | A 0.5-contract trade becomes 0. In our live check, 81.5% of 1,000 recent BTC trades had a fraction |
| No call to Kalshi's `/historical/*` | `src/indexers/kalshi/client.py` uses only `/markets` and `/markets/trades` | Anything past the live window is silently missing |
| Markets under 100 volume are skipped | `trades.py:60` | Selection bias in exactly the thin markets where edges get claimed |
| A ticker is skipped once any trade is stored | `src/indexers/kalshi/trades.py:59` | A market first seen half-way stays half collected |
| Exceptions are swallowed | Same indexers | Gaps are invisible |
| Uses the deprecated `taker_side` field | `models.py:19`, `:43` | Will break or go blank |

These defects are in the current indexer. Whether they affected the published paper's dataset is UNKNOWN: Kalshi moved to sub-cent and fractional fields after much of it was collected.

### pmxt-dev/pmxt: REFERENCE

1,687 commits, none in the last three months. The Python package starts and stops a local Node process on port 3847 and can route through a hosted service. It supports private keys and live orders. That is a lot of trust and moving parts for read-only data.

Useful: its unified market model and the bundled Kalshi OpenAPI snapshot, last synced 2026-07-10, which is a convenient way to spot API changes.

### Polymarket/py-sdk: ADOPT after a controlled test

Official organization, 895 commits, 211 in the last three months. It replaces the older `py-clob-client` that several bots here still use. `PublicClient` is separate from `SecureClient`, so read-only use is a clean boundary.

Conditions: pin the exact version, import only `PublicClient`, block `SecureClient` in CI, and record responses as raw JSON. It is pre-1.0 (v0.24.0) and installs `eth-account`, so plain HTTP through `httpx` remains an acceptable alternative. It covers Polymarket International only.

### evan-kolberg/prediction-market-backtesting: REFERENCE

The most honest project in the list. Its own documentation says its archived strategies are not a current trading edge, and that queue position is a heuristic.

Useful ideas: event-by-event book replay, a latency setting, a queue model, and resetting the book after a data gap.

Reasons not to depend on it:

- There is no working Kalshi backtest.
- Its Kalshi fee model (`adapters/kalshi/fee_model.py:52`, `:59`) rounds up to a whole cent and says makers and takers pay the same. Neither matches the current rules in [API_AUDIT.md](API_AUDIT.md).
- It predates Polymarket's current exchange contracts, matching engine and fees.
- Some files are LGPL. Copying them carries obligations.
- Its own wallet replay filled 72 of 153 trades and returned −$16.27 against a ledger result of +$50.45. That is a clear demonstration that public trades cannot reproduce a wallet.

## P1 findings

**collectmarkets2: UNVERIFIED.** Git asked for a login and the web page was rate-limited on three attempts. A search listing describes a wallet activity collector with CSV export. Nothing in our plan needs it.

**polybot: REFERENCE.** Java microservices with a streaming platform are far more than this project needs. Its research file is the valuable part: actual profit $2,031.44 against $16,089.40 when valued at the midpoint. Midpoint fills overstated the result about eightfold. Live-order risk is covered in [SECURITY_AUDIT.md](SECURITY_AUDIT.md).

**poly_data: REFERENCE.** Good resumable cursor and a 20-block safety buffer against chain reorganizations. It listens to one contract, `0xE111…996B` (`update_utils/update_chain.py:41`), so it misses the neg-risk and ExchangeV3 contracts listed in Polymarket's own SDK. It also drops fee columns. GPL-3.0 would oblige us to publish derived code under the same licence if we distribute it.

**SII-WANGZJ/Polymarket_data: EXTRACT the dataset.** The code knows only the V1 contracts and has no tests. The Hugging Face dataset is maintained separately and runs to 2026-12-12. Do not download it without approval: it is about 311 GB.

## P2 findings

**gengar: REJECT.** It routes traffic through Tor with chosen exit countries to get around Polymarket's geographic block (`proxy.py:73`), which this project is forbidden to do. It also kills whatever process holds its port (`proxy.py:116`). Its strategy claims rest on samples of 6 to 15 trades. Its own notes record a real loss of $15.30 that the bot tracked as $6.46, and a 60% win rate on trades it called 80% likely.

**djienne: REJECT.** The start script opens a web server to the whole network with no login found (`Lancer Bot.command:96`), including a route that starts trading (`web/server.py:320`). There is no dry-run flag. It simulates only while the key is missing, so adding a key turns on live trading. It advertises guaranteed profit.

**Jonmaa: REJECT.** The README says dry-run defaults to `true` (`README.md:98`). The code defaults to `"false"` (`src/config.py:32`). If a key is present and `DRY_RUN` is left out of the settings, it trades live. Its "guaranteed" pair arbitrage ignores fees.

**trade-engine: REFERENCE.** Simulation is the default, and live mode needs an explicit flag and a key. A sound example of a safe default, but there is no verified performance.

**aulekator: UNVERIFIED.** The repository could not be reached. Several re-uploads exist under other accounts and were not used as substitutes. A third-party automated scan rated it dangerous for touching wallet directories. That scan covered 41% of the code and is not proof.

## Evidence of performance

None of the 13 repositories contains reproducible evidence of a net profitable strategy at the inspected commits. VERIFIED for the 11 named repositories that could be read. Where real results are given, they are small, negative, or much worse than the simulated figure.
