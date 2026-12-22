# Strategy registry

As of 2026-12-22. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md). No strategy has been tested. Nothing here is approved for paper trading.

**Result: no source reviewed shows a reproducible, currently executable edge in short crypto contracts after fees.** The strongest recent evidence points the other way: market prices are close to calibrated, and a retail-speed taker loses roughly the fee. Start with H01, using the market's own price as the opponent.

## Order of work

> **Phase 2 order, 2026-12-22:** H01, H12, H05, H06, H02, H10. Reasons are in [MVP_PLAN.md](MVP_PLAN.md). All twelve hypotheses are kept, and none has been tested. The table below is the first audit's order.

| Priority | Hypotheses | Why |
|---|---|---|
| 1 | H12, H01 | Need only prices, outcomes and fees. They answer the main question first |
| 2 | H10, H06 | H10 decides whether any maker approach is realistic. H06 supplies context for the others |
| 3 | H02, H03, H05 | Tested as extra features inside H01, not as separate strategies |
| 4 | H04 | Needs clean event-level books |
| Hold | H09 | Buying both sides usually costs more than $1 by construction |
| Hold | H07, H08, H11 | Need queue position, low latency or live execution that this project does not have |

## The core model

`p_model = sigmoid(logit(q_market) + f(X))`

- `q_market` is the midpoint of a fresh, two-sided book, with both the bid and ask stored. If the book is one-sided or older than the limit, there is no prediction. That row is counted, not dropped quietly.
- `f(X) = 0` is the baseline. If a model cannot beat `f(X) = 0` on log loss in untouched data, the hypothesis fails.
- Simplest first: an intercept, then a slope on `logit(q_market)`, then a few features with a penalty. Gradient boosting, GARCH, Kalman filters and Markov regimes come later, and only if the simple version leaves a pattern in its errors.
- A better forecast is not a profit. A trade needs `p_model − ask − fee − slippage > 0`, using the ask and never the midpoint.

An independent warning: a BTC 15-minute logistic model with Binance features scored **worse** than the market midpoint, Brier 0.165 against 0.163, and lost after costs ([arXiv 2607.26245](https://arxiv.org/abs/2607.26245)). PARTIALLY VERIFIED.

## Rules common to every hypothesis

These apply to each card below unless the card says otherwise.

| Item | Rule |
|---|---|
| Execution | Taker buys at the displayed ask, after a delay of 250 ms, 1 s and 5 s, limited to displayed size. No midpoint fills |
| Fees | The dated schedule for that series and day, with exact rounding. At 50¢ on Kalshi the fee is 1.75¢, plus half the spread |
| Validation | [VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md): time-ordered splits, results grouped by expiry time, every variant logged |
| Sample | About 19,600 independent windows to detect 1¢ near a 50¢ price |

## Hypotheses

### H01. Market probability correction

| | |
|---|---|
| Justification | Retail flow, stale quotes or poor treatment of the settlement average could leave a small systematic error in price |
| Observations | Bid, ask, depth, time left, settlement reference so far, recent volatility |
| Null hypothesis | `f(X) = 0`: adding features does not lower out-of-sample log loss |
| Baseline | `q_market`, then a normal model of distance to the opening average divided by remaining volatility, including rounding and the rule that ties settle YES |
| Prediction | A stable, same-sign improvement in validation and test, and in both BTC and ETH |
| Failure modes | Reference mismatch, stale book, fitting to one volatility regime |
| Complexity | Low |
| Priority | **1** |

### H02. Mean reversion

| | |
|---|---|
| Justification | Thin books can overshoot after a large order |
| Observations | Change in logit price over 10 to 60 s, trade size, reference move over the same time |
| Null hypothesis | After controlling for the reference move, past price changes do not predict later ones |
| Baseline | `q_market` unchanged |
| Prediction | Reversal exists only where the reference did not move |
| Failure modes | Bid-ask bounce looks exactly like reversion when midpoints or last trades are used |
| Complexity | Low |
| Priority | 3, as an H01 feature |

### H03. Momentum and acceleration

| | |
|---|---|
| Justification | Contract prices might lag the underlying |
| Observations | Reference return and its change over 5 to 60 s, contract price change |
| Null hypothesis | Reference momentum adds nothing once the current price is known |
| Baseline | Distance-to-open and time-left model |
| Prediction | The effect shrinks as assumed delay grows from 250 ms to 5 s |
| Failure modes | Becomes H11 in disguise. Quotes were reported to respond about 347 ms after Binance moves |
| Complexity | Low to model, high to execute |
| Priority | 3, as an H01 feature |

### H04. Order book imbalance

| | |
|---|---|
| Justification | Resting size may reveal short-term demand |
| Observations | Size on each side at several levels, updates and cancellations |
| Null hypothesis | Imbalance does not predict the outcome or next price move beyond `q_market` |
| Baseline | `q_market` and spread |
| Prediction | Any signal decays within seconds |
| Failure modes | Cancelled or fake size, snapshots too slow, gaps |
| Execution note | Needs every book update, not 5-second snapshots |
| Complexity | Medium to high |
| Priority | 4 |

### H05. Cross-asset predictive relationships

| | |
|---|---|
| Justification | BTC may lead smaller coins, whose contracts trade far less |
| Observations | BTC reference and contract price, target coin reference and contract price, same clock |
| Null hypothesis | BTC adds nothing once the target coin's own price and reference are known |
| Baseline | H01 for the target coin alone |
| Prediction | Stronger for thin coins such as NEAR and BNB than for ETH |
| Failure modes | Clock differences create false leads. Nine coins at one expiry are about one observation, not nine |
| Complexity | Medium |
| Priority | 3 |

### H06. Volatility and market regime classification

| | |
|---|---|
| Justification | Fair price depends on remaining volatility |
| Observations | Reference returns, EWMA volatility, time of day, spread, volume |
| Null hypothesis | Regime labels do not improve log loss or change calibration |
| Baseline | One constant volatility, then EWMA |
| Prediction | Market calibration errors differ by regime and do so again in the next month |
| Failure modes | Labels built with future data. Too many regimes for the sample |
| Complexity | Low with EWMA, high with hidden Markov models |
| Priority | 2 |

### H07. Two-sided inventory accumulation

| | |
|---|---|
| Justification | Filling both sides below a combined $1 locks in a gain |
| Observations | Own resting orders, queue position, fills on each leg |
| Null hypothesis | After unmatched legs, mean profit is zero or less |
| Baseline | Post one side only |
| Prediction | Profit comes from matched pairs, not from the unmatched remainder |
| Failure modes | The side that fills is the side that is losing. The Bonereaper case below shows profit in the unmatched part |
| Execution note | Public data cannot show our queue position |
| Complexity | Very high |
| Priority | Hold |

### H08. Dynamic hedging

| | |
|---|---|
| Justification | A hedge in the underlying could lower risk |
| Observations | Contract sensitivity, underlying quotes, funding and fees |
| Null hypothesis | Hedging does not improve net return per unit of risk |
| Baseline | Hold to settlement |
| Prediction | Variance falls by more than cost rises |
| Failure modes | Sensitivity explodes near expiry at the opening price. Needs a second venue. It reduces risk but does not create an edge |
| Complexity | Very high |
| Priority | Hold until some unhedged edge exists |

### H09. Complete-set pricing discrepancies

| | |
|---|---|
| Justification | YES plus NO pays exactly $1 |
| Observations | Both asks at the same moment, size, both fees |
| Null hypothesis | `YES ask + NO ask + fees < 1` never lasts longer than our delay |
| Baseline | Count of violations in the raw book |
| Prediction | On a mirrored book the sum equals $1 plus the spread, so violations are data errors |
| Failure modes | Legs do not fill together. Stale snapshots look like arbitrage |
| Execution note | Pairs across Kalshi and Polymarket are **not** a complete set, because they settle on different references |
| Complexity | Low to measure, high to execute |
| Priority | Hold. Keep it as a data-quality check |

### H10. Maker versus taker profitability

| | |
|---|---|
| Justification | Makers earn the spread, and crypto 15-minute series reportedly charge them no fee |
| Observations | Trades with aggressor side, book before and after each trade, outcome |
| Null hypothesis | Maker return after adverse selection is zero or less |
| Baseline | Return on all resting volume at the same price and time |
| Prediction | Filled orders do worse than orders that would have stayed unfilled |
| Failure modes | Counting only filled orders. Assuming front-of-queue |
| Execution note | Simulate back-of-queue as the main case. A fill needs trading through our price, or enough volume at it |
| Complexity | Medium to measure, high to execute |
| Priority | 2, measurement only |

### H11. Latency-driven mispricing

| | |
|---|---|
| Justification | Contract quotes update after the underlying moves |
| Observations | Synchronized reference and book events at millisecond precision |
| Null hypothesis | No profit remains at our measured delay |
| Baseline | Same signal with 1 s and 5 s delay |
| Prediction | Profit falls to zero well before home Wi-Fi speeds |
| Failure modes | Clock error, and exchange changes such as Polymarket's taker delay |
| Complexity | Very high |
| Priority | Hold. Not competitive from a home connection |

### H12. Favorite-longshot pricing bias

| | |
|---|---|
| Justification | Bettors have historically overpaid for longshots |
| Observations | Price, outcome, time left, volume, aggressor side |
| Null hypothesis | Outcome frequency equals price in every price band |
| Baseline | A calibration line with slope 1 and intercept 0 |
| Prediction | Contracts under 10¢ win less often than priced, in each month |
| Failure modes | Few independent events. The result can change sign with weighting, as shown below |
| Execution note | Fees are lowest at extreme prices, but one loss at 95¢ erases about 20 wins after the fee |
| Complexity | Low |
| Priority | **1**, tested together with H01 |

## Papers

### Unravelling the Probabilistic Forest, [arXiv 2508.03474](https://arxiv.org/abs/2508.03474)

| | |
|---|---|
| Data | Polymarket on-chain trades, April 2024 to April 2025, 17,218 conditions |
| Supported by data | About $39.6M of estimated arbitrage profit. Single markets gave about $10.6M, multi-outcome markets about $29M, and links between separate markets only about $95,000 |
| Assumptions | Heuristic filters decide which trades form an arbitrage. A language model finds related markets. Legs were not simultaneous |
| Generalizes to short crypto? | **Weakly.** The sample is mostly politics, from before these markets were significant |
| Changed since | There were no fees then. Contracts and the matching engine have been replaced |
| We can reproduce | The single-market check, as H09 |
| Needs | Simultaneous books for both outcomes |

### The Microstructure of Wealth Transfer in Prediction Markets, [Jonathan Becker](https://www.jbecker.dev/research/prediction-market-microstructure)

| | |
|---|---|
| Data | Kalshi, June 2021 to 2025-11-25, 72.1M trades, $18.26B |
| Supported by data | Takers lost 1.12% on average and makers gained 1.12%. In crypto the figures were −1.34% and +1.34%. Contracts priced at 5¢ won 4.18% of the time |
| Assumptions | Figures exclude fees. Tests treat trades as more independent than they are |
| Generalizes to short crypto? | **Partly.** It includes 6.7M crypto trades, but not today's nine-coin 15-minute markets |
| Changed since | Takers were ahead in 2021 to 2023, so the sign itself changed once. More professional makers, new fees |
| We can reproduce | Win rate by price, and maker against taker returns, with grouped errors |
| Needs | Trades with aggressor side, and outcomes |

The maker gain is a return on orders that filled. It is not a return that a new maker could have earned.

### Other studies that matter more for our markets

All PARTIALLY VERIFIED from abstracts or stored copies.

| Study | Finding | Meaning for us |
|---|---|---|
| Gruener, SSRN 6863546 | Polymarket 5m over 16 days: calibration slope 1.01. An apparent longshot bias disappears once dependence is handled | Grouped errors are essential |
| [arXiv 2606.31675](https://arxiv.org/abs/2606.31675) | About 821 accounts likely moved Binance in the last seconds for $8.2M. The effect vanished once settlement became an average | A past edge can be manipulation, and a rule change can end it |
| [arXiv 2609.12878](https://arxiv.org/abs/2609.12878) | Longshots lost 6.30% on average, but weighting by event gave +4.09% | The weighting choice can decide the answer |
| CEPR DP21615 | The top 1% of profitable users take 76.5% of profits | Winning accounts are not typical |

## Wallets and bots

Figures come from Polymarket profile pages and third-party trackers. **None was reconstructed from transactions.** Trackers disagree by up to a factor of 100, which is itself a finding. No wallet here is a recommendation to copy.

| Account | Reported profit | Volume or activity | What stands out |
|---|---|---|---|
| viniangusso `0x03b4…d29c` | $11,700 to $13,200 | 2,186 markets | 51.3% win rate. One tracker calls it toxic to copy |
| x-MoneyForWhiskas | $669,800 | $46.8M, 52,107 markets | Biggest win only $1,173, so many small trades |
| Bonereaper | $1.5M | $302.3M, 202,285 markets | Bought both sides in 96.7% of markets. Profit came from the **unbalanced** ones |
| mo-money `0x32ed…3ec3` | $636,700 to $692,000 | $43.0M | $87,000 in the last 30 days |
| almach `0x3725…ad88` | $572,000 | 121,886 trades | $81,000 in the last 30 days |
| nj23adsknml3 | $36,900 or $293,300 | $96.1M or $19M | Two sources disagree eightfold |
| sharpe-shooter | Not found | Not found | UNVERIFIED |
| gabagool22 `0x6031…f96d` | $788,500 to $868,000 | Not reliable | **$0 in the last 30 days.** Sold as a "99.5% win rate". Another tracker says 50% |
| `0xb55f…64d4` | $8,800 or $1.4M | About $175M to $182M | Sources disagree by more than 100 times |

Item by item, for all nine:

| Asked for | Status |
|---|---|
| Gross profit, volume, market count | PARTIALLY VERIFIED, conflicting |
| Fees, net profit, rebates | UNKNOWN. Trackers rarely say which one they show |
| Deposits, capital, drawdown | UNKNOWN |
| Realized against unrealized profit | UNKNOWN |
| Orders against partial fills | UNKNOWN. Chain data shows fills, not orders |
| Maker against taker | PARTIALLY VERIFIED for a few accounts |
| Profit by asset and timeframe | UNKNOWN |
| Recent deterioration | PARTIALLY VERIFIED for gabagool22 |

### Losing and failed cases

| Case | Result |
|---|---|
| `uninformedfloww` `0xa0e7…7461` | More than 15,000 markets, mostly resting orders, almost no fees. Lost more than the best account in the same study won |
| [kalshi15 bot](https://github.com/Kalshibot98/kalshi15) | Backtest gained about 1 point. Live from October 19 to 28 lost $240 on $11,937 over 993 trades |
| Kalshi resting orders in thin coins, vendor test | −5.87¢ per contract on paper and −5.79¢ over 207 live contracts |
| Kalshi BTC 15m, buying the favorite, vendor test | 6,298 windows: +0.67¢ before fees, −0.42¢ to −0.88¢ after |
| polybot's own research | $2,031 actual, $16,089 at midpoint prices |
| gengar | Real loss of $15.30 recorded as $6.46 |

### What the behaviour supports

Supported enough to test: some large accounts trade both sides, their profit per dollar is thin (about 0.8% to 1.5%), and matched pairs are not obviously where the profit comes from.

Speculation: any exact algorithm, signal, latency or model attributed to these accounts. Most articles making such claims sell a bot or tracker.
