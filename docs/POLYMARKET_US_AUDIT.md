# Polymarket US audit

As of 2026-12-22. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md). This is not legal advice.

**Result: the exchange fits the plan technically, and its terms do not.** The four coins trade at 5 and 15 minutes, public data needs no key, and API fees are about the same as Kalshi's. But the terms prohibit bulk downloads and prohibit using any of the data to train AI or machine-learning models. Collection stays off until Polymarket US answers in writing.

## How this was checked

- This machine's network does not allow the Polymarket US sites. Official pages were read through a web reader that returns stored copies and summaries. **They are PARTIALLY VERIFIED at best**, and the copy date is given because several are from late October.
- The official Python library was cloned and read, not run: commit `6fde8f2b6ea88198a199b38f7b6d8951d015a06a`, 2026-10-08. Those findings are VERIFIED.
- **No live API call was made.** No account, key or message to Polymarket was created.

## Access

| Finding | Label | Source, copy date |
|---|---|---|
| Public base address is `https://gateway.polymarket.us`, with no key | VERIFIED in the library, PARTIALLY VERIFIED in the docs | [Library](https://github.com/Polymarket/polymarket-us-python), [introduction](https://docs.polymarket.us/api-reference/introduction), 10-26 |
| Trading is on a different host, `api.polymarket.us`. Our code cannot reach it | VERIFIED | Library, and `src/green_candle/scout/http.py` |
| Public data: series, events, markets, book, best prices, settlement, price history, index prices | PARTIALLY VERIFIED | [Page list](https://docs.polymarket.us/llms.txt), 12-21 |
| **No public trade feed over REST** | PARTIALLY VERIFIED | Same list. Trades come by WebSocket or in the daily report |
| WebSocket needs a key, even for public market data. 100 markets per subscription, no sequence number documented | VERIFIED for the key, PARTIALLY VERIFIED for the rest | Library, [WebSocket page](https://docs.polymarket.us/api-reference/websocket/markets.md) |
| A key needs the app, an account and identity checks | PARTIALLY VERIFIED | [Authentication](https://docs.polymarket.us/api-reference/authentication.md) |
| Public limit is 20 requests a second per IP address. The retail page says 25. We plan for 4 | PARTIALLY VERIFIED | [Trader guide](https://docs.polymarket.us/trader-guide/rate-limits.md), [retail](https://docs.polymarket.us/api-reference/rate-limits.md), 10-28 |
| After a 429: stop, wait at least a second, back off. Polling for unchanged data counts as abuse | PARTIALLY VERIFIED | Same pages |
| Maintenance on Thursdays, 6 to 8 AM ET. All requests get a 503 | PARTIALLY VERIFIED | [General FAQ](https://docs.polymarket.us/faqs/general-faqs.md), 10-28 |

## Markets

| Finding | Label | Source, copy date |
|---|---|---|
| BTC, ETH, SOL and XRP have 5-minute markets since 2026-10-27 | PARTIALLY VERIFIED, press | [FinanceFeeds](https://financefeeds.com/polymarket-launches-five-minute-btc-eth-sol-and-xrp-prediction-markets-on-us-app/) |
| 5-minute, 15-minute, hourly and 4-hour windows exist, "depending on the asset" | PARTIALLY VERIFIED, press | [Cointelegraph, 11-18](https://cointelegraph.com/news/polymarket-us-takes-rapid-fire-crypto-trading-format-oil-natural-gas) |
| 15-minute windows for ETH, SOL and XRP specifically | **UNKNOWN** | The official crypto FAQ copy still describes Bitcoin only |
| Series name `btc-updown-15m` | PARTIALLY VERIFIED | [Events and markets](https://docs.polymarket.us/concepts/events-and-markets.md) |
| The other seven names follow the same pattern | ASSUMPTION | Discovery reports a missing series. It never invents one |
| Trading opens about 90 seconds before the window. 15-minute windows are listed about 12 hours ahead | PARTIALLY VERIFIED | [Crypto FAQ](https://docs.polymarket.us/faqs/crypto-faqs.md), 10-28 |
| Crypto up/down volume: $1B in the first six weeks, and $931M in November to the 18th | PARTIALLY VERIFIED, press | Cointelegraph. One [reprint's headline](https://www.kucoin.com/news/flash/polymarket-us-expands-short-term-contracts-to-oil-and-gas-crypto-volume-surpasses-10-billion) says $10B, but its text says $1B |
| Spread, depth and volume by coin | **UNKNOWN** | Needs a live look |
| Tick size and minimum order | **UNKNOWN** values. The fields exist: `orderPriceMinTickSize`, `minimumTradeQty` | [Market fields](https://docs.polymarket.us/api-reference/markets/get-markets.md), 10-28 |

The order book is a single book of bids and offers on the YES side. Buying NO at 40¢ is the same as selling YES at 60¢. Kalshi publishes two lists of bids instead. VAULT keeps each as sent.

## Settlement

| Finding | Label | Source, copy date |
|---|---|---|
| Bitcoin settles on the CF Benchmarks real-time index, BRTI | PARTIALLY VERIFIED | Crypto FAQ |
| The value is a simple average of 60 one-second prints before the close, rounded to 2 decimals | PARTIALLY VERIFIED | Crypto FAQ |
| The opening value is the same kind of average, published a few seconds after the window starts | PARTIALLY VERIFIED. Which 60 seconds is implied, not stated | Crypto FAQ |
| A tie settles **Up** | PARTIALLY VERIFIED | Crypto FAQ. Press says the same for the other coins |
| Missing index data delays settlement. No market settles on partial data | PARTIALLY VERIFIED | Crypto FAQ |
| All four coins use 60 index prints from the last 60 seconds | PARTIALLY VERIFIED, press | [CoinDesk, 10-29](https://www.coindesk.com/markets/2026/10/29/polymarket-brings-ultra-short-crypto-prediction-markets-to-u-s-platform) |
| SOL uses 4 decimals. ETH and XRP rounding | PARTIALLY VERIFIED for SOL, UNKNOWN for the others | [Market fields](https://docs.polymarket.us/api-reference/markets/get-market-by-slug.md), 10-27 |

This rule looks the same as Kalshi's, and is not Polymarket International's, which uses Chainlink. Results still must not be pooled across exchanges without a check.

The adapter marks the rule for ETH, SOL and XRP as `unverified`, with an `unknown` tie result, until their own contract terms are read.

## Historical data

| Source | What it holds | Limits | Label |
|---|---|---|---|
| Price history API | YES and NO **display** prices, about one a minute | Not trades and not a book. Windows of up to 24 hours | PARTIALLY VERIFIED, [page](https://docs.polymarket.us/api-reference/price-history/get-price-history.md) |
| Index price API | Candles of the settlement index, from 1 second to 1 day | 3,600 candles a call. How far back is UNKNOWN. Only BTC is shown | PARTIALLY VERIFIED, [page](https://docs.polymarket.us/api-reference/asset-prices/overview.md) |
| [Time and Sales](https://www.polymarketexchange.com/time-and-sales.html), daily CSV | Time, symbol, price, quantity of every trade | No trade id, no side. Date range UNKNOWN: the list did not load | PARTIALLY VERIFIED, [description](https://docs.polymarket.us/faqs/execution-tape.md) |
| [Daily Market Report](https://www.polymarketexchange.com/daily-market-report.html), CSV | 21 columns: open interest, volume, price ranges, settlement | One row per contract per day | PARTIALLY VERIFIED, [description](https://docs.polymarket.us/faqs/eod-reporting.md) |
| Past order books | **None found** | Books not recorded live are gone | PARTIALLY VERIFIED |

Time and Sales is the most valuable of these. It may allow calibration work (H01 and H12) without any live collection. It cannot support H04 or H10, because it has no side and no book.

## Fees

Details and tables are in [FEE_COMPARISON.md](FEE_COMPARISON.md).

| Finding | Label | Source, copy date |
|---|---|---|
| API taker fee: `0.0695 × contracts × P × (1 − P)`, at any volume, since 2026-11-21 | PARTIALLY VERIFIED | [Exchange notice, 2026-11-21](https://polymarketexchange.com/files/notices/Exchange%20Notice%20-%20Fee%20Change%20for%20API%20Takers%20(2026.11.21).pdf), 12-21 |
| **Temporary:** 70% of API taker fees returned until 2026-12-31 | PARTIALLY VERIFIED | Same notice |
| App and web takers under $10,000 of monthly volume pay 0.11 | PARTIALLY VERIFIED, press | [Market Math](https://marketmath.io/news/polymarket-us-api-rebate-app-fee-increase-november-2026), 12-22 |
| No maker rebate below $10M of monthly maker volume. No maker fee on single contracts is listed | PARTIALLY VERIFIED | [Fee page](https://docs.polymarket.us/fees), 10-28 |
| Fees round to the cent, half to even, and an order's total cannot exceed its own rounded fee | PARTIALLY VERIFIED | Fee page |
| Liquidity rewards for resting orders exist. Whether crypto is included is UNKNOWN | PARTIALLY VERIFIED | [Liquidity program](https://docs.polymarket.us/incentives/liquidity.md) |
| Card and PayPal deposits cost 2% after the first | PARTIALLY VERIFIED | [Exchange notice, 2026-11-16](https://polymarketexchange.com/files/notices/Exchange%20Notice%20-%20Fee%20Schedule%20Modification%20(2026.11.16).pdf) |

## Permissions

Quotations and the draft question are in [DATA_PERMISSIONS.md](DATA_PERMISSIONS.md).

| Question | Answer | Label |
|---|---|---|
| Is automated access allowed? | Yes, through the authorized APIs | PARTIALLY VERIFIED |
| Is automated trading allowed? | It is supported and orders carry an "automatic" marker. Not relevant now: this project has no such code | PARTIALLY VERIFIED |
| May we make bulk downloads? | No, without a licence | PARTIALLY VERIFIED |
| May we store data? | No clause allows it. Data is for use "in connection with" your trading | UNKNOWN, treated as no |
| May we train models? | No, for AI and machine learning | PARTIALLY VERIFIED |
| Is a simple regression "machine learning"? | The terms do not say | UNKNOWN, treated as yes |

## The official library

Not adopted. It is MIT-licensed and tidy, but it brings a signing library and a WebSocket library, and most of it places orders. We need about seven `GET` requests. Our own client is 200 lines and can do nothing else.

## What changed from the first audit

| Earlier finding in [API_AUDIT.md](API_AUDIT.md) | Now |
|---|---|
| Public interface is `https://api.polymarket.us` | It is `https://gateway.polymarket.us`. The earlier address is the trading host |
| Trades are public without a key | They are not, except in the daily report |
| Taker rate is 0.11, higher than Kalshi | True only in the app. API orders pay 0.0695, just under Kalshi |
| Data terms not examined | They restrict bulk use and AI or ML |
| BTC settles on CF Benchmarks | Unchanged |

## Still to check when the sites can be reached

1. Read the current terms in full. The copy read was stored on 2026-10-21, a day before it took effect, so a later version may exist.
2. Read chapter 5 of the [rulebook](https://polymarketexchange.com/files/legal/latest/rulebook), including any rule on public data. The copy stopped before it.
3. List the Time and Sales files and their first date.
4. If permitted, make fewer than 20 requests to confirm series names, tick size, minimum size, book depth and rounding.
