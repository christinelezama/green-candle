# Validation protocol

Proposed 2026-12-22. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md). Numerical thresholds here are ASSUMPTIONS chosen before seeing results. Changing one requires Christine's approval and a dated entry.

**The market's own price is the opponent. A model that cannot beat it, after costs, in untouched data has failed.** A positive backtest or a high win rate advances nothing by itself.

## 1. Register before running

Each run writes to `experiment_registry` before results exist: hypothesis, primary metric, features, parameters, dataset version, code commit, date ranges and seed. Every variant counts, including failures and abandoned runs. The registry only accepts new rows.

A result with no earlier registration is exploratory and cannot support a decision.

## 2. Split by time

| Block | Share | Use |
|---|---|---|
| Development | First 60% | Explore and fit, with walk-forward folds inside |
| Validation | Next 20% | Choose among registered variants |
| Test | Last 20% | Opened **once** per hypothesis. The opening is logged |

- Split on calendar time across all assets together. Never split at random, or by asset.
- Remove windows that straddle a boundary, plus one full window length on each side.
- Never mix different settlement rules, fee schedules or exchange versions without marking them. The dates are in [API_AUDIT.md](API_AUDIT.md).
- If the test fails, collect new data. Do not reuse the test block.

## 3. Prevent leakage

| Check | Rule |
|---|---|
| Time of knowledge | A feature may use a record only if `received_at` is at or before the decision time |
| Truncation test | Deleting all data after time T must leave every feature at T unchanged |
| Label | The exchange's official outcome, never a rebuilt one |
| Fitted steps | Scaling, feature choice and calibration are fitted on development data only |
| Shuffle test | With shuffled outcomes, the model must show no skill |
| Missing data | One-sided and stale books are counted and reported, never dropped quietly |

## 4. Count independent evidence

Many rows from one market share one outcome. Nine coins at one expiry share one crypto market move.

- The unit is the **expiry time**, not the row, trade or market.
- Report intervals from a block bootstrap by day, and errors grouped by expiry. Use the wider one.
- Overlapping contracts, such as an hourly and its four 15-minute windows, belong to one group.
- Report the number of days and expiries next to every result.

## 5. Allow for many attempts

- One primary metric per hypothesis.
- Holm correction across the hypothesis tests in a round.
- A deflated Sharpe ratio or a reality-check bootstrap across all recorded variants.
- Report how many variants were tried beside the best result.

## 6. Simulate honestly

| Element | Rule |
|---|---|
| Taker price | Walk the displayed book from the ask. Never the midpoint or last trade |
| Delay | Report 250 ms, 1 s and 5 s. The decision uses measured delay plus a margin |
| Size | At most 10% of displayed depth, then stress at 25% |
| Partial fills | The unfilled part is cancelled or left, as registered in advance |
| Rejections | 1% at random as a base, 5% in stress, and all orders during data gaps |
| Maker fills | Back of the queue. Filled only when trading passes our price or consumes the queue ahead |
| Adverse selection | Report the price move after each fill, and compare filled with unfilled orders |
| Fees | The schedule in force that day, with exact rounding |
| Settlement | Official rule version, including ties |
| Capital | Locked until settlement |

Report gross result, fees, slippage and incentives as **separate** columns. Incentives never count toward passing.

## 7. Metrics

| Group | Metrics |
|---|---|
| Forecast | Brier score, log loss, calibration slope and intercept, reliability plot. Each as a difference from `q_market` |
| Money | Expected value per contract, net profit, profit factor, average win and loss, break-even win rate against actual |
| Risk | Maximum drawdown, longest losing run, worst day |
| Stability | By asset, timeframe, price band, regime, month and hour |
| Certainty | 95% interval that allows for dependence, for every headline number |

Break-even win rate is `price paid + fee`. Buying at 90¢ on Kalshi needs 90.63%, so a 90% win rate there loses money.

## 8. Gates

| Gate | Needed to pass |
|---|---|
| G0 Data | 14 days at 99% coverage or better, gaps logged, outcomes reconciled |
| G1 Forecast | Log loss beats `q_market` in validation, interval excludes zero after correction |
| G2 Economics | Net value above zero at 1 s delay. Lower bound above zero. Still positive with costs up 50% |
| G3 Test | Same sign and similar size in the test block, opened once |
| G4 Robustness | No single day, asset or regime supplies more than half of the profit |
| G5 Review | AUDITOR reproduces the result from the registry alone. Christine approves |

Passing all of them permits **forward paper trading**, nothing else. Paper trading then needs its own registered length, with at least the sample size below.

## 9. Sample size

Independent windows for 80% power at a two-sided 5% level, near a 50¢ price: 78,490 for a 0.5¢ edge, 19,623 for 1¢, 4,906 for 2¢ and 2,181 for 3¢. One 15-minute series supplies 96 a day. Computed, and optimistic, because real windows are not fully independent.

If the data available cannot detect a plausible edge, the result is "not enough evidence". It is not "no edge" and not "promising".

## 10. When to stop

Close a hypothesis when validation shows no gain in log loss after ten registered variants, or when its best case is smaller than the fee. Record why. Closing one is a useful result.
