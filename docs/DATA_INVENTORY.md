# Data inventory

## Phase 2 update, 2026-12-22

**Nothing has been imported, and none of these datasets covers Polymarket US.** The table below is unchanged from the first audit except where this section says so. Rights are judged in [DATA_PERMISSIONS.md](DATA_PERMISSIONS.md).

| New or changed | Finding | Label |
|---|---|---|
| Polymarket US Time and Sales | Every trade, daily CSV, free. No side, no trade id. 419 files from 2025-10-29, 52 GB, with recent days over 600 MB. The first dataset that covers our own exchange | VERIFIED for dates and size, PARTIALLY VERIFIED for columns |
| Polymarket US Daily Market Report | One row per contract per day, with settlement | PARTIALLY VERIFIED |
| Polymarket US index price API | Settlement-index candles down to one second. Depth of history unknown | PARTIALLY VERIFIED |
| Polymarket US order book history | None found | PARTIALLY VERIFIED |
| Binance Vision | Terms now allow personal trading with your own money, on top of CC BY-NC-SA | PARTIALLY VERIFIED |
| SII-WANGZJ | Confirmed again: 311 GB, to 2026-12-12, fills only | PARTIALLY VERIFIED |
| PolyOrderbooks | Its page does not say which Polymarket exchange it recorded | PARTIALLY VERIFIED |

Results on Polymarket International do not transfer to Polymarket US. The settlement source, fees, traders and matching all differ.

**The recommendation below is paused.** Importing the Marketlens samples now waits for your decision on whether a publisher's licence is enough.

# First audit

As of 2026-12-22. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md). Dataset facts come from each publisher's own page and are PARTIALLY VERIFIED unless marked.

**Recommendation: start with the Marketlens free samples and the PolyOrderbooks Zenodo file, about 0.2 GB together.** Both have order books, cover short crypto markets and carry a CC BY 4.0 licence. Add PMData (5.6 GB) if Christine approves. They are enough to build and test the pipeline. They are far too short to prove or reject an edge.

No free, clearly licensed Kalshi order book history was found. That history has to be recorded live, once Kalshi permits it.

## Comparison

| Dataset | Exchange and assets | Dates | Order book | Size | Licence | Commercial use later |
|---|---|---|---|---|---|---|
| [Marketlens samples](https://github.com/marketlenstrade/polymarket-historical-data) | Polymarket. BTC 5m, 15m, hourly, plus Binance trades | 2026-06-15 and 2026-12-12 | Yes, event level | 184 MB for the two folders | CC BY 4.0 | Yes, with credit |
| [PolyOrderbooks](https://polyorderbooks.com/datasets) on [Zenodo](https://doi.org/10.5281/zenodo.22084114) | Polymarket. 8 coins at 5m, 15m, 4h | 805 markets | Yes, 1-second snapshots | 43 MB | CC BY 4.0 | Yes, with credit |
| [PMData, mileswangs](https://github.com/mileswangs/polymarket-historical-data) | Polymarket. BTC 5m | 2026-08-08 to 08-21 | Yes, 457M level-2 rows | 5.6 GB | CC BY 4.0 | Yes, with credit |
| [SII-WANGZJ](https://huggingface.co/datasets/SII-WANGZJ/Polymarket_data) | Polymarket, all markets | 2022-11-21 to 2026-12-12 | No | About 311 GB | MIT | Yes |
| [Jon-Becker](https://github.com/Jon-Becker/prediction-market-analysis) | Kalshi and Polymarket V1, all markets | Kalshi from 2021-06 to 2025-11-25 | No | 36 GiB compressed | Code MIT. Data licence not stated | Unclear. Kalshi terms |
| [PMXT archive](https://archive.pmxt.dev/) | Polymarket, Kalshi, Opinion | From about 2026-02-21 | Yes, hourly Parquet | Not stated | Not stated | Unclear |
| Kalshi official API | All | Trades from 2021 | Live only | By request | Restricted, see [API_AUDIT.md](API_AUDIT.md) | Needs permission |
| Polymarket official API | All | Trades. 1-minute prices for at least 7 days | Live only | By request | Personal licence | Needs review |

Also found, not recommended now:

| Dataset | Note |
|---|---|
| OpenMarket, [arXiv 2607.26245](https://arxiv.org/abs/2607.26245) | Polymarket BTC 15m with Binance, 2026-02-12 to 05-15, 8.69 GiB. Best candidate after PMData |
| KalshiEye sample | Kalshi, one day, CC BY-**NC** 4.0, 859 MB. Non-commercial, and Kalshi's terms bar sharing |
| outcometick sample | KXBTC15M for 2026-12-09, 93.4M book rows, 14 gaps, no licence |
| CryptoStruct | Paid, €1 per instrument per day, Kalshi level 2 since February 2026 |

Buying Kalshi data from a reseller does not settle whether the reseller may sell it.

## Detail by dataset

| | Marketlens | PolyOrderbooks | PMData | SII-WANGZJ | Jon-Becker | PMXT |
|---|---|---|---|---|---|---|
| Method | Live recording | Live snapshots | Live recording plus chain | Polygon logs | Exchange APIs, chain logs | Live recording |
| Format | Parquet, CSV | See Zenodo record | Parquet on Hugging Face | Parquet | Parquet | Parquet |
| Trades | Yes | UNKNOWN | 6.7M, plus 21.3M chain fills | 1.42B rows | 72.1M on Kalshi | Yes in Polymarket files |
| Time resolution | Milliseconds | 1 second | Microseconds | Block time | API time | UNKNOWN |
| Outcomes | Yes | UNKNOWN | Yes, 42 missing | Partial | Yes | UNKNOWN |
| Reference price | Binance only | UNKNOWN | Chainlink and its 60s average | No | No | No |
| Fees | No historical field relied on | No | UNKNOWN | UNKNOWN | No | No |
| Known problems | Missing windows and gaps, below | 76% of final-minute 5m snapshots are one-sided, about 3% crossed | Settlement rule changed mid-sample. 32 markets lack chain fills | 0.26% orphan events | Defects in [REPOSITORY_AUDIT.md](REPOSITORY_AUDIT.md) | Hourly gaps |
| Duplicates | None found | Not checked | Not checked | Not checked | Not checked | Not checked |

**None has a complete historical fee field.** Fees must be rebuilt from the dated schedule in [API_AUDIT.md](API_AUDIT.md).

## Checks we ran on the Marketlens samples

The files came with the repository clone. The checks are our own scripts, kept in [evidence](evidence/README.md), and are VERIFIED. The samples cover two days, so nothing here is evidence of an edge.

| Check | 2026-12-12, BTC 5m | 2026-06-15, BTC 5m, 15m, hourly |
|---|---|---|
| Markets | 285 of 288 expected | 408 |
| Duplicate trade ids | 0 of 339,884 | 0 of 821,001 |
| Missing outcomes | 0 | 0 |
| Crossed books in stored snapshots | 0 | 0 |
| One-sided stored snapshots | 491 of 2,172 | 1,515 of 3,889, 5m markets |
| Median spread | 1¢ | 1¢ |
| Quiet spells over 60 seconds in a file | 223, longest 297 s | 642, longest 170 s |
| Data ends over 5 s before the close | 122 markets | 0 |
| Data starts over 5 s after the open | 0 | 57 markets |

Quiet spells may be real inactivity or lost data. The files alone cannot say which, so our own collector must write a heartbeat.

### The settlement rule changes the answer

We rebuilt each outcome from Binance trades in two ways and compared it with the official result.

| Sample | Rule in force | Binance single price | Binance 60-second average |
|---|---|---|---|
| December, 5m | 60-second Chainlink average | 242 of 283, 85.5% | **280 of 283, 98.9%** |
| June, 5m | Single Chainlink price | **279 of 286, 97.6%** | 252 of 286, 88.1% |
| June, 15m | Single Chainlink price | **93 of 94** | 88 of 94 |
| June, hourly | Binance candle | **22 of 22** | 21 of 22 |

Even the right rule fails 1% to 2% of the time with the wrong price source. Always use the exchange's own result as the label.

### First look at market calibration

At three points in each window we compared the market midpoint with the outcome. We then simulated buying the favorite at the ask and paying the fee. Intervals are 95% and treat windows as independent, which is optimistic.

| Sample | Point in window | Windows | Market Brier score | Net result per contract |
|---|---|---|---|---|
| December 5m | 20% | 285 | 0.210 | −5.75¢ (−11.06 to −0.44) |
| December 5m | 50% | 278 | 0.156 | −2.79¢ (−7.43 to +1.86) |
| December 5m | 80% | 163 | 0.102 | +2.73¢ (−2.13 to +7.59) |
| June 5m | 20% | 274 | 0.208 | +0.72¢ (−4.68 to +6.12) |
| June 5m | 50% | 283 | 0.154 | +3.38¢ (−1.15 to +7.92) |
| June 5m | 80% | 246 | 0.112 | +2.14¢ (−2.02 to +6.30) |

The June 15-minute and hourly samples gave intervals that all include zero. In total this was 12 comparisons. One of the 12 excludes zero, and it is a loss. **There is no sign of an edge here, and two days could not show one.** The 80% rows also drop windows with a one-sided book, which is not random.

## Can the free data answer the question?

No. This is the number of independent windows needed to detect a true edge per contract, with 80% power at the 5% level. Computed.

| True net edge | Price near 50¢ | Price near 90¢ |
|---|---|---|
| 0.5¢ | 78,490 | 28,257 |
| 1¢ | 19,623 | 7,065 |
| 2¢ | 4,906 | 1,767 |
| 3¢ | 2,181 | 785 |

One 15-minute series produces 96 windows a day, so detecting a 1¢ edge near 50¢ takes about **204 days**. Nine coins do not make it nine times faster, because they move together. This is the case for starting collection early, and against trusting any short backtest.

## Smallest useful set, in order

1. Marketlens BTC folders for 2026-12-12 and 2026-06-15. 184 MB, already inspected.
2. PolyOrderbooks Zenodo file. 43 MB. Adds other coins.
3. PMData. 5.6 GB. **Needs Christine's approval.** Adds the Chainlink reference and 4,032 markets.
4. Kalshi trades, outcomes and live book snapshots, **only after Kalshi answers**.

Do not download the 36 GiB, 311 GB or PMXT archives. They lack order books or a clear licence, or are larger than the question needs.
