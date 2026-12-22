# Fee comparison and unit economics

As of 2026-12-22. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md). The tables are printed by `green-candle fees`, and a test fails if this page and the code disagree.

**Polymarket US through its API costs almost exactly what Kalshi costs: 1.74¢ against 1.75¢ per contract at 50¢.** The choice between them should rest on data rights, spread and depth, not on fees. The Polymarket US **app** is much dearer, at 2.75¢.

**A taker needs a true edge of about 1.8¢ over the ask at 50¢ just to break even**, before slippage. That is larger than any reliable effect found in the first audit.

## Rates used

| Venue | Standard taker | Standard maker | Temporary |
|---|---|---|---|
| Polymarket US, API | 0.0695 × P × (1 − P) | 0, and no rebate below $10M a month | 70% of taker fees back, **until 2026-12-31** |
| Polymarket US, app, under $10,000 a month | 0.11 × P × (1 − P) | Same | None used |
| Kalshi, crypto | 0.07 × P × (1 − P) | 0 on nearly all crypto series | None used |

The Polymarket US API rates are VERIFIED on the official [fee page](https://docs.polymarket.us/fees) and notice, read 2026-12-22. So is the app rate, though its start time comes from press. The Kalshi rates are PARTIALLY VERIFIED. Sources are in [POLYMARKET_US_AUDIT.md](POLYMARKET_US_AUDIT.md), [API_AUDIT.md](API_AUDIT.md) and `config/fee_schedules.toml`. Kalshi figures assume balances kept to the cent, which is the less favorable case. Kalshi's [fee page](https://kalshi.com/fee-schedule) still shows a maximum of $1.75 per 100 contracts (copy of 2026-12-22).

Polymarket US changed its fees at least five times between October 19 and November 25. A backtest must use the dated schedule, and a plan must survive the next change.

## Taker fees

### Taker fee per contract, 100 contracts

| Venue | 10¢ | 25¢ | 50¢ | 75¢ | 90¢ |
|---|---|---|---|---|---|
| Polymarket US, API | 0.63¢ | 1.30¢ | 1.74¢ | 1.30¢ | 0.63¢ |
| Polymarket US, app | 0.99¢ | 2.06¢ | 2.75¢ | 2.06¢ | 0.99¢ |
| Kalshi | 0.63¢ | 1.32¢ | 1.75¢ | 1.32¢ | 0.63¢ |
| Polymarket US, API, after temporary rebate | 0.19¢ | 0.39¢ | 0.53¢ | 0.39¢ | 0.19¢ |

The last row ends in nine days. It never counts toward passing a strategy, and the code keeps it apart from standard fees.

### Break-even win rate, buying at this ask

| Venue | 10¢ | 25¢ | 50¢ | 75¢ | 90¢ |
|---|---|---|---|---|---|
| Polymarket US, API | 10.63% | 26.30% | 51.74% | 76.30% | 90.63% |
| Polymarket US, app | 10.99% | 27.06% | 52.75% | 77.06% | 90.99% |
| Kalshi | 10.63% | 26.32% | 51.75% | 76.32% | 90.63% |

A 90% win rate on 90¢ contracts loses money on both exchanges.

## Spread

### Cost per contract around a 50¢ midpoint

| Venue | Hold, 1¢ spread | Hold, 2¢ spread | Hold, 4¢ spread | Round trip, 1¢ spread | Round trip, 2¢ spread | Round trip, 4¢ spread |
|---|---|---|---|---|---|---|
| Polymarket US, API | 2.24¢ | 2.74¢ | 3.73¢ | 4.48¢ | 5.48¢ | 7.46¢ |
| Polymarket US, app | 3.25¢ | 3.75¢ | 4.75¢ | 6.50¢ | 7.50¢ | 9.50¢ |
| Kalshi | 2.25¢ | 2.75¢ | 3.75¢ | 4.50¢ | 5.50¢ | 7.50¢ |

"Hold" means buying at the ask and waiting for settlement: half the spread plus one fee. A round trip pays the whole spread and two fees. **Holding to settlement costs about half as much as trading out**, which counts against any strategy that needs to exit early, including short-term mean reversion.

Actual spreads on Polymarket US are UNKNOWN.

## Order size and partial fills

### Fee per contract at 50¢, by order size

| Venue | 1 per order | 5 per order | 10 per order | 100 per order |
|---|---|---|---|---|
| Polymarket US, API | 2.00¢ | 1.80¢ | 1.70¢ | 1.74¢ |
| Polymarket US, app | 3.00¢ | 2.80¢ | 2.80¢ | 2.75¢ |
| Kalshi | 2.00¢ | 1.80¢ | 1.80¢ | 1.75¢ |

### Total fee for 100 contracts at 50¢

| Venue | One fill | One order, 100 fills of 1 | 100 orders of 1 |
|---|---|---|---|
| Polymarket US, API | $1.74 | $1.74 | $2.00 |
| Polymarket US, app | $2.75 | $2.75 | $3.00 |
| Kalshi | $1.75 | $1.75 | $2.00 |

- One order that fills in pieces costs no more than one that fills at once, on both exchanges.
- Many separate one-contract orders cost about 15% more, because each one rounds up.
- At very low prices a one-contract fee can round to zero on Polymarket US. That is a rounding effect on fractions of a cent, not an edge.
- A partial fill matters more for **selection** than for fees. The part that fills tends to be the part the market was happy to give up. That can only be measured with real books.

## Sensitivity to fees and slippage

### Net value per contract bought at a 50¢ ask

| Venue | Slippage | True edge 1¢ | True edge 2¢ | True edge 3¢ | True edge 4¢ |
|---|---|---|---|---|---|
| Polymarket US, API | 0¢ | -0.74¢ | 0.26¢ | 1.26¢ | 2.26¢ |
| Polymarket US, API | 1¢ | -1.74¢ | -0.74¢ | 0.26¢ | 1.26¢ |
| Polymarket US, app | 0¢ | -1.75¢ | -0.75¢ | 0.25¢ | 1.25¢ |
| Polymarket US, app | 1¢ | -2.75¢ | -1.75¢ | -0.75¢ | 0.25¢ |
| Kalshi | 0¢ | -0.75¢ | 0.25¢ | 1.25¢ | 2.25¢ |
| Kalshi | 1¢ | -1.75¢ | -0.75¢ | 0.25¢ | 1.25¢ |

"True edge" is the real win probability minus the ask. One cent of slippage removes as much profit as one cent of edge adds.

## Sensitivity to delay

### Typical move of a 50¢ fair price during a delay

| Delay | 240 s left | 120 s left | 60 s left | 30 s left |
|---|---|---|---|---|
| 0.25 s | 1.29¢ | 1.82¢ | 2.58¢ | 3.64¢ |
| 1.0 s | 2.58¢ | 3.64¢ | 5.15¢ | 7.28¢ |
| 5.0 s | 5.76¢ | 8.14¢ | 11.52¢ | 16.29¢ |

ASSUMPTION: the coin follows a random walk and settles on a single price. The figure is one standard deviation, and does not depend on the coin's volatility. Averaging the last 60 seconds makes the last two columns too high.

The move is as likely to help as to hurt, so delay alone is not a cost. It becomes one when faster traders cancel the good quotes and leave the bad ones. With two minutes left, a one-second delay already moves the fair price by about twice the fee. **A strategy that must react quickly is not realistic from a home connection.** One that holds a slow, stable view might be.

## Makers

Neither exchange charges a small maker a fee, so a maker's cost is adverse selection: orders fill when the price is about to move against them. The first audit found resting-order tests losing 5.8¢ a contract on thin Kalshi coins. Rewards for resting orders exist on Polymarket US, but whether crypto is included is UNKNOWN, and rewards do not count toward passing.

## How long a test would take

A 1¢ net edge near 50¢ needs about 19,600 independent windows ([VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md)). One 5-minute series gives 288 a day, so about **68 days**, against 204 days for one 15-minute series. This is the main practical advantage of Polymarket US over Kalshi, which has no 5-minute markets. The four coins move together, so four series are not four times faster.
