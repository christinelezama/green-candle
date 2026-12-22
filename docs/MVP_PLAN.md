# MVP plan

2026-12-22, revised for Phase 2. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md).

**The foundation is built. The next step is a letter, not code.** Real data waits for a written answer from Polymarket US. The [first plan](#first-plan-kalshi-first), which put Kalshi first, is kept below.

## Stages

| # | Stage | Done when | State |
|---|---|---|---|
| 1 | Skeleton, guard, permission gate, CI | The build fails when an order function is added | **Done** |
| 2 | VAULT: raw, clean, manifests, recovery, backup | 100 forced kills lose no committed record | **Done** |
| 3 | SCOUT and SENTINEL on a synthetic exchange | The demo runs end to end | **Done** |
| 4 | Permission | A written answer, recorded in `config/permissions.toml` | **Waiting for Christine to send the question** |
| 5 | First contact: fewer than 20 requests | Series names, tick, minimum size and rounding confirmed. Parser fixed where the documents were wrong | Needs 4 |
| 6 | 24-hour pilot on the Mac mini | 99% of minutes covered, disk use measured, all outcomes reconciled | Needs 5 |
| 7 | 14-day run, with daily backup and a restore test | Gate G0 in [VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md) | Needs 6 |
| 8 | Calibration research, H12 and H01 | Registered first, then judged by the protocol | Needs 7 and separate approval |

If only the daily reports are permitted, skip to a Time and Sales study: calibration by price and time left. It needs no collector.

If the answer is no, the choices are Kalshi's answer, a licence, or stopping the exchange-data part. The code does not depend on one exchange.

## Useful work that needs no exchange permission

1. Reference prices from Binance Vision, after approval of a specific download. This allows volatility and regime features (H06) and a fair-price model that has never seen an exchange price.
2. Time and Sales study design, registered before any data is opened.
3. Merging small Parquet files each night, and a start-up service for the Mac mini. Both are needed before stage 6.

## Research order

Set by realistic profit, not by interest. Cards are in [STRATEGY_REGISTRY.md](STRATEGY_REGISTRY.md).

| Order | Topic | Card | Why here |
|---|---|---|---|
| 1 | Calibration and leftover errors | H01 | Answers the main question. Slow signals survive a home connection |
| 2 | Favorite-longshot pricing | H12 | Needs only prices and outcomes. Fees are lowest at the extremes |
| 3 | Cross-asset relationships | H05 | Can use outside prices. Effective only if slower than the market's own reaction |
| 4 | Volatility and regimes | H06 | Can use outside prices. Supports 1 to 3 rather than trading alone |
| 5 | Short-term mean reversion | H02 | An early exit costs about 5.5¢ with a 2¢ spread, so the bar is high |
| 6 | Maker against taker | H10 | Fees favor makers, but it needs books and trade sides |

## Cost

$0 so far, and $0 planned.

---

# First plan, Kalshi first

Kept as written on 2026-12-22, before the change of exchange. Its verdict was:

## HOLD

Important questions remain unresolved. The main one is permission, not engineering.

Kalshi's Developer Agreement limits API use to facilitating a member's own trading, and its Data Terms bar databases and machine-learning use without written consent. The target milestone is a persistent Kalshi database for quantitative research. Building it first and asking later risks the core dataset and the account.

This is HOLD rather than BLOCKED because the fix is a letter, the rest is ordinary engineering, and part of the work does not touch Kalshi data.

## What releases the HOLD

| # | Condition | Who |
|---|---|---|
| 1 | Kalshi confirms in writing that an individual may store API data for personal research and paper trading, and may fit statistical models to it. Or Christine takes qualified advice and accepts the risk in writing | Christine |
| 2 | A decision on a read-only Kalshi key. The recommended answer is **no key for now**: once permitted, test keyless polling from the home connection first | Christine |
| 3 | **Done on 2026-12-22.** A small live check confirmed the nine coins, fees and settlement source. It also found keyless calls often refused. See [API_AUDIT.md](API_AUDIT.md) | Claude |
| 4 | Approval of these documents and of tasks 1 to 3 below | Christine |

If Kalshi refuses, use Polymarket International as research data, after its own terms are checked, and look again at Polymarket US. The design does not depend on one exchange.

### Draft question for Kalshi

> I am an individual graduate student in the United States. I would like to use your public market data API, without placing orders, to store market, trade, order book and settlement data for my own research, statistical modelling and simulated trading. I would not share or sell the data. Your Developer Agreement (section 3.1) and Data Terms of Use appear to restrict this. Do you permit this use, does it require an account or written consent, and may I use machine-learning methods and AI coding tools with the data?

## The seven answers

### 1. Minimal stack

Python 3.12, `httpx`, Polars, DuckDB, Parquet, SQLite for collector state, scikit-learn, statsmodels, SciPy, pytest, Git and Streamlit. One process on the Mac mini. No server database, no cloud.

### 2. Repositories

| Verdict | Repositories |
|---|---|
| ADOPT, after a controlled test | Polymarket/py-sdk, public client only |
| EXTRACT | Jon-Becker (client pattern and analysis definitions), SII-WANGZJ (dataset only) |
| REFERENCE | pmxt, evan-kolberg, polybot, poly_data, trade-engine |
| REJECT | gengar, djienne, Jonmaa |
| UNVERIFIED | collectmarkets2, aulekator |

The MVP needs none of them installed.

### 3. Best initial data

Marketlens free samples and the PolyOrderbooks Zenodo file, then PMData with approval. Kalshi's own API once permitted. Details are in [DATA_INVENTORY.md](DATA_INVENTORY.md).

### 4. Biggest unresolved risks

1. **Permission** to store and model Kalshi data.
2. **No past Kalshi order books.** Every day not recorded is lost.
3. **Sample size.** A 1¢ edge near 50¢ needs about 204 days of one 15-minute series.
4. **Rules keep changing.** Polymarket changed settlement, fees and its matching engine within five months.
5. **Settlement source.** Kalshi's CF Benchmarks feed needs a key. Binance prices are not a substitute.
6. **Fees.** 1.75¢ at 50¢ is likely larger than any simple edge.
7. **Keyless access.** Kalshi refused most of our unauthenticated calls with HTTP 429. BTC alone needs about one page of trades every 17 seconds.

### 5. Initial assets and timeframes

Kalshi 15-minute BTC, ETH and SOL first. Record all nine coins once volume is measured, because history cannot be recovered. Analyze three. Add hourly BTC and ETH next. Use Polymarket BTC 5- and 15-minute data for pipeline tests. Kalshi has no 5-minute crypto markets today.

### 6. First five tasks, in order

| # | Task | Done when | Kalshi permission needed? |
|---|---|---|---|
| 1 | Project skeleton: lock file, CI, no-trading denylist test, `GET` allowlist | CI fails when an order function is added | No |
| 2 | VAULT core: raw writer, schemas, deduplication, manifests, crash recovery | Killing the process mid-write loses no committed line in 100 repeats | No |
| 3 | `FileSource` and data checks on the 0.2 GB of CC BY samples | It reproduces the counts in [DATA_INVENTORY.md](DATA_INVENTORY.md) | No |
| 4 | Kalshi adapter: discovery, rules, fees, trades, books, outcomes | Passes on recorded responses, then a 24-hour pilot at 99% coverage with disk use measured | **Yes** |
| 5 | Always-on run on the Mac mini, health page, daily archive and restore test | 14 days at 99% or better, every gap logged, outcomes reconciled | **Yes** |

Modelling starts only after task 5. H12 and H01 come first.

### 7. Evidence needed before building the research MVP

- [ ] Written answer on Kalshi data, or accepted alternative
- [x] Series list and fee type read from the live API for all nine coins
- [ ] Keyless request rate that Kalshi sustains from the home connection
- [ ] Rounding category for a normal account
- [x] Live field names and precision for trades and books
- [ ] Measured request and disk volume over 24 hours
- [x] Polymarket's current fees
- [ ] Polymarket's `epoch` and `seq` fields on the WebSocket, if it is used live

## Effort and cost

ASSUMPTION. Effort is for Claude writing the code and Christine reviewing, not for calendar time that passes while data accumulates.

| Item | Estimate |
|---|---|
| Tasks 1 to 3 | 2 to 4 working sessions |
| Task 4 | 1 to 3 sessions, plus the 24-hour pilot |
| Task 5 | 1 to 2 sessions, plus 14 days |
| Money, first milestone | **$0** in new services. Uses the Mac mini and free tools |
| Optional later | An off-site backup or a drive if the 5 TB one is not found |

## What stops the project

Stop or redirect if Kalshi refuses and Polymarket data proves unsuitable, or if after about 200 days H01 and H12 show no forecast improvement on the market price. That would be a sound research result, reached cheaply.

GO would only mean permission to propose the next engineering phase. It would never mean live trading.
