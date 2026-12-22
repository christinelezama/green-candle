# Kalshi and Polymarket audit

> **Phase 2 note, 2026-12-22.** Polymarket US is now the primary exchange, and [POLYMARKET_US_AUDIT.md](POLYMARKET_US_AUDIT.md) replaces the short section on it below. That section had the wrong public address, and gave the app's fee rate as if it applied to everyone. The Kalshi and Polymarket International findings stand.

As of 2026-12-22. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md). This is not legal advice.

**Result: the technical path is open, the permission path is not.** Kalshi's published agreements restrict what Green Candle most wants to do, which is to store Kalshi data and model it without trading. Get this answered in writing before building the Kalshi collector.

Official documentation was read as stored copies, several from late October 2026. Those facts are PARTIALLY VERIFIED unless noted. The [live probe](#live-probe) section records what was checked against the exchanges themselves.

## Three exchanges, not two

| | Kalshi | Polymarket International | Polymarket US |
|---|---|---|---|
| Role here | Primary | Research data only | Evaluate later |
| US trading | Yes, CFTC-regulated | US persons barred. Listed as close-only | Yes, CFTC-regulated |
| Florida | No Florida order or suit found | Not for trading | Reported available as of May 2026 |
| Crypto reference | CF Benchmarks | Chainlink | CF Benchmarks for BTC |
| Public data without a key | REST yes, WebSocket no | REST and WebSocket yes | REST yes |

Florida's position can change. Kalshi requires users to be 18 or older. Source for Florida: [CBS Sports, 2026-12-21](https://www.cbssports.com/prediction/news/kalshi-florida/). Source for Polymarket: its geographic restrictions page under [docs.polymarket.com](https://docs.polymarket.com/).

## Kalshi

### Data terms: the main blocker

Both documents were downloaded from Kalshi's own storage and read in full. VERIFIED as to their text. Another project recorded [the same v1.1 terms on 2026-10-17](https://github.com/HeikkiMatias/nhl-edge/issues/280). Whether anything newer exists is UNKNOWN.

| Document | What it says | Effect |
|---|---|---|
| [Developer Agreement v1.1](https://kalshi-public-docs.s3.amazonaws.com/Kalshi-Developer-Agreement.pdf), file dated 2023-11-09 | API use is "expressly limited to facilitating a members own trading on the Exchange". Section 3.1 bars "Collecting, caching, aggregating, or storing data" except to facilitate your own trading, and bars sharing it. Section 4.1.1 requires membership | A paper-only research store does not clearly qualify |
| [Data Terms of Use](https://kalshi-public-docs.s3.amazonaws.com/kalshi-data-terms-of-service.pdf), file dated 2024-09-11 | Website data is for personal, non-commercial use. Without written consent it bars building databases, scraping, and use with "any machine learning and/or artificial intelligence" | Conflicts with VAULT and QUANT as designed |

Paper trading in preparation for your own trading might be argued to "facilitate" it. That is an interpretation, not permission. Third-party copies of Kalshi data do not clean up the problem, because the terms also bar sharing.

**BLOCKED** until Kalshi answers. A draft question is in [MVP_PLAN.md](MVP_PLAN.md).

### Endpoints

Base address: `https://external-api.kalshi.com/trade-api/v2`. Documentation: [docs.kalshi.com](https://docs.kalshi.com/).

| Need | Endpoint | Key needed |
|---|---|---|
| Find markets | `/series`, `/events`, `/markets` | No |
| Trades | `/markets/trades` | No |
| Order book | `/markets/{ticker}/orderbook`, up to 100 levels | No |
| Older markets, trades, candles | `/historical/markets`, `/historical/trades`, `/historical/.../candlesticks` | No |
| Boundary between live and older data | `/historical/cutoff` | No |
| Scheduled fee changes | `/series/fee_changes` | No |
| Live order book, trades, index values | `wss://external-api-ws.kalshi.com` | **Yes, even for public channels** |
| Practice exchange | `https://external-api.demo.kalshi.co/trade-api/v2` | Separate demo account |

Points that shape the design:

- **There is no historical order book.** Books that are not recorded live are gone. This is the strongest reason to start collecting early, once permitted.
- **The order book lists bids only.** The YES ask is `1 − best NO bid`.
- **Limits.** The basic tier for key holders allows 200 read tokens a second at a default cost of 10, so about 20 requests a second. Our keyless calls were refused far below that.
- **Retention.** Trade history reaches back to 2021. The live window is being reduced from 60 to 35 days, after which data moves to the historical endpoints. On 2026-12-22 the boundary was 2026-11-02.
- **Precision.** Contracts trade in steps of 0.01, and prices move in 0.1¢ steps below 10¢ and above 90¢. Store both as decimals, never as whole cents.
- **Migrations in 2026.** `taker_side` is deprecated in favour of `taker_outcome_side` and `taker_book_side`. `liquidity_dollars` was removed on October 1.
- **Demo data is not market data.** Demo prices and liquidity must never enter a research dataset.

### Fees

| Item | Rule | Label |
|---|---|---|
| Taker fee | `0.07 × contracts × P × (1 − P)` | PARTIALLY VERIFIED |
| Maker fee | `0.0175 × contracts × P × (1 − P)`, only on series that have one | PARTIALLY VERIFIED |
| Crypto 15-minute series | Fee type is `quadratic` for all nine coins | VERIFIED live |
| Meaning of `quadratic` | Takers pay, makers do not. Kalshi has a separate `quadratic_with_maker_fees` type | PARTIALLY VERIFIED |
| Rounding | Fee rounds up to $0.000001. Balances then align to $0.0001 for direct members or $0.01 for others, with a per-order rebate | PARTIALLY VERIFIED |

Older code and articles that round every fee up to a cent are out of date for direct members. Which category applies to a normal retail account is UNKNOWN and matters for small orders.

Taker fee per contract, computed:

| Price | 5¢ or 95¢ | 10¢ or 90¢ | 25¢ or 75¢ | 50¢ |
|---|---|---|---|---|
| Fee | 0.33¢ | 0.63¢ | 1.31¢ | 1.75¢ |

Buying at the ask with a fair price of 50¢ and a 2¢ spread costs 1¢ plus the 1.75¢ fee. The break-even win rate is about 52.75%.

### Crypto markets

Settlement is YES if the average of 60 one-second CF Benchmarks index values before the close is at or above the same average before the open. Ties settle YES. The averages are rounded first, which makes ties more common in low-priced coins.

| Asset | 15-minute series | Contracts over about 24 hours | Hourly series |
|---|---|---|---|
| BTC | KXBTC15M | 483.3M | KXBTCD, KXBTC |
| ETH | KXETH15M | 18.2M | KXETHD, KXETH |
| XRP | KXXRP15M | 13.6M | KXXRPD |
| SOL | KXSOL15M | 11.0M | KXSOLD, KXSOLE |
| ZEC | KXZEC15M | 8.2M | KXZECD, KXZEC |
| DOGE | KXDOGE15M | 7.7M | KXDOGED |
| HYPE | KXHYPE15M | 6.5M | KXHYPED |
| NEAR | KXNEAR15M | 6.5M | KXNEARD, KXNEAR |
| BNB | KXBNB15M | 4.9M | KXBNBD |

The series are VERIFIED live. Volumes come from a third-party page dated 2026-12-22 and are PARTIALLY VERIFIED. **No Kalshi 5-minute crypto market was found.** An empty `KXBTC5M` series exists. SCOUT must discover series from the API every day rather than use this table.

BTC trades about 26 times as much as ETH. Results from BTC will not carry over to thin assets without their own test.

## Polymarket International

### Data terms

The terms effective 2026-08-11 bar getting around geographic blocks and bar scraping by "data mining tools, robots, crawlers". Professional entities and data distributors need an agreement. An individual reading the documented public API for research looks consistent with the documentation, but is not expressly granted. PARTIALLY VERIFIED and ambiguous. No trading, no VPN, no account.

### Endpoints

| Need | Address | Key needed |
|---|---|---|
| Find markets | `https://gamma-api.polymarket.com` | No |
| Order book, prices, fees | `https://clob.polymarket.com` | No |
| Trades, wallet positions | `https://data-api.polymarket.com` | No |
| Live order book | `wss://ws-subscriptions-clob.polymarket.com/ws/market` | No |
| Live Chainlink reference | `wss://ws-live-v2.polymarket.com/ws` | Yes |

There is no historical order book. One-minute price history is kept for at least 7 days, and five-minute for at least 60. Limits are per IP address: 300 market listings, 1,500 book requests and 300 trade requests per 10 seconds. The minimum order seen in examples is 5 shares.

### 2026 changed the exchange repeatedly

Any dataset that crosses these dates mixes different markets.

| Date | Change |
|---|---|
| 2026-04-28 | New exchange contracts (V2). Older on-chain collectors stop seeing trades |
| 2026-08-07 | 5-minute settlement moves from a single Chainlink price to a 30-second average |
| 2026-08-14 | That average becomes 60 seconds |
| 2026-08-17 and 2026-09-04 | Taker delay cut from 250 ms to 50 ms, then raised to 150 ms |
| 2026-11-18 | Hourly and daily markets move from a Binance candle to a Chainlink average |
| 2026-11-20 | Taker rate becomes 0.05 for BTC 5- and 15-minute markets and 0.01 for other crypto, down from 0.07. The maker rebate becomes volume tiers |
| 2026-12-14 to 18 | New matching engine. The order book `hash` is now empty, so gap checks must use `epoch` and `seq` |

The November 20 rates are on [Polymarket's own page](https://docs.polymarket.com/programs/fee-and-rebate-changes-november-2026). That page gives no date, so the date, the November 18 change and the December migration rest on secondary sources. All are PARTIALLY VERIFIED. Polymarket rounds fees to five decimals, and makers pay none.

### Crypto markets

BTC, ETH, SOL, XRP, DOGE, BNB and HYPE appear at 5 minutes, 15 minutes, 1 hour and 4 hours. ZEC appears at 5 minutes, 15 minutes and 4 hours. NEAR was not found. PARTIALLY VERIFIED from a third-party index, with several confirmed live.

## Polymarket US

A separate exchange with its own interface at `https://api.polymarket.us`. Public market, book, trade and candle data, 20 requests a second. BTC 5- and 15-minute markets settle on a CF Benchmarks index. The reported taker rate is 0.11 for small accounts, or 2.75¢ at a 50¢ price, which is higher than Kalshi. PARTIALLY VERIFIED. Not in the first milestone.

## Settlement: similar titles are different contracts

| | Kalshi 15m | Polymarket 5m, 15m and hourly now | Polymarket hourly before 2026-11-18 |
|---|---|---|---|
| Source | CF Benchmarks | Chainlink | Binance |
| Measure | Average of 60 one-second values | Average over 60 seconds | Candle |
| Tie | YES | Up | Up |

Two checks show that this matters:

- Kalshi and Polymarket settled the same 15-minute BTC windows in opposite directions 4 times out of 663. PARTIALLY VERIFIED, third-party count for September 21 to 27.
- On our samples, using the wrong rule with Binance prices mislabelled about 12% to 15% of 5-minute windows. The right rule mislabelled 1% to 2%. VERIFIED, see [DATA_INVENTORY.md](DATA_INVENTORY.md).

Consequences: never build a settlement label from Binance or Coinbase. Store the exchange's own result. Store the rule version with every market. Never treat a Kalshi and a Polymarket contract as the same instrument.

## Live probe

Run on 2026-12-22 from 16:20 to 16:27 UTC, from a cloud machine, with about 60 small `GET` requests and no key. Everything in this section is VERIFIED unless marked. Kalshi's responses were read for these facts and then deleted.

| Kalshi check | Result |
|---|---|
| Exchange | Active. Crypto runs on its own index, "Crypto & Commodities" |
| 15-minute series | All nine coins exist, are fee type `quadratic` with multiplier 1, and settle on CF Benchmarks |
| Maker fees in crypto | Only 2 of 347 crypto series have the maker-fee type, both long-dated BTC contracts. No scheduled fee changes were listed |
| Hourly series | Exist for all nine coins, including `KXNEARD` and `KXZECD`. `KXNEARD` had no open market at that moment |
| 5-minute series | **`KXBTC5M` exists but has no markets, open or past.** It may be planned, so SCOUT should watch it |
| Archive boundary | 2026-11-02, about 50 days back |
| Price steps | 1¢ between 10¢ and 90¢, and **0.1¢ outside that range** |
| Contract size | Fractional. 815 of the latest 1,000 BTC trades were not whole numbers |
| BTC trade rate | 1,000 trades in 17 seconds, or about 5 million a day at that pace |
| Order book | Bids only, for both sides, as documented |
| Settlement rounding | The average is rounded: 2 decimals for BTC, 4 for XRP, NEAR and ZEC |
| **Rate limiting** | **Most keyless calls were refused with HTTP 429, even several seconds apart** |

| Polymarket check | Result |
|---|---|
| Fees | BTC 5m and 15m: 0.05. ETH, HYPE and ZEC: 0.01. Takers only |
| Settlement | Chainlink 60-second average for BTC, ETH and HYPE at 5 minutes, and for BTC, ETH and ZEC at 15 minutes |
| NEAR | No 15-minute market found |
| Order book | Public. `hash` was filled in here, so the reported empty hash was not confirmed for REST. No `epoch` or `seq` field appeared. WebSocket was not tested |
| Trades | Version 1 of the data interface is **retired**. Use `/v2/trades`, filtered by `condition`. Older collectors will fail |
| Legacy fee fields | `/fee-rate` returns a `base_fee` of 1000, which is not the rate charged. Use `feeSchedule.rate` |

### What the probe changes

1. **The keyless Kalshi limit may be too low.** The published 20 requests a second applies to accounts with keys. The refusals may come from sharing a cloud address with other users, so test again from the home connection before relying on REST. If it is still tight, a read-only key becomes necessary.
2. **Rounding creates ties, and ties settle YES.** XRP traded near $0.7404 and is rounded to $0.0001. With an ASSUMED 70% annual volatility, about 1.4% of 15-minute windows would tie. A fair opening price is then slightly above 50¢. Every model needs this, or it will report the rounding rule as an edge.
3. **BTC trades need about one full page every 17 seconds**, and more in busy periods. Polling must follow the cursor, not a fixed timer.
