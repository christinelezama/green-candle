# Audit receipt

Audit date 2026-12-22. Verdict: **HOLD**. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md).

## Repository versions inspected

| Repository | Commit |
|---|---|
| Jon-Becker/prediction-market-analysis | `267e2b08a7cf22f32750d282f83a110697860573` |
| pmxt-dev/pmxt | `4a367d812541154002eedda36b0916a3cf68e0f2` |
| Polymarket/py-sdk | `8d7f6a75524375a5fcbf08cea9d137c0d262021a` |
| evan-kolberg/prediction-market-backtesting | `c76e77af00ef53472a9da8f66dae7fdd2d3e5928` |
| ent0n29/polybot | `51e5362f026adf54162fc1256f453241d93680e6` |
| warproxxx/poly_data | `136e129735c73bce3a3d59f20354417b188e47fd` |
| SII-WANGZJ/Polymarket_data | `188eee28f09ba83d79c125bfb367f72ac93962c4` |
| JLowo/gengar_polymarket_bot | `f1050bcf6263d9cb90accf7f9108ad42494081f8` |
| djienne/Polymarket-bot | `06feb0a2831f87543729771dbafc6ea1c5d99af3` |
| Jonmaa/btc-polymarket-bot | `35184491122c9d7720067db8cf0fec0f7189e3ef` |
| KaustubhPatange/polymarket-trade-engine | `eda6759323b1b4cdb3559ca97876436c8fc231fd` |
| mileswangs/polymarket-historical-data | `fa2db0015dac25fa77693dfd17e6f580ac544343` |
| marketlenstrade/polymarket-historical-data | `930f7be8eeb99f3991ed387d1c37af67ea2ea24b` |
| txbabaxyz/collectmarkets2 | BLOCKED: Git asked for a login |
| aulekator/Polymarket-BTC-15-Minute-Trading-Bot | BLOCKED: Git asked for a login |
| christinelezama/green-candle | Empty, no commits |

## Files inspected

READMEs, licences, dependency files, CI files and commit history in all 13 clones. Source was read selectively, not line by line: exchange clients, order paths, configuration, fee models, storage and network code. Files behind specific findings are named with line numbers in [REPOSITORY_AUDIT.md](REPOSITORY_AUDIT.md) and [SECURITY_AUDIT.md](SECURITY_AUDIT.md). The threat searches covered every file.

## Sources consulted

- Kalshi's [Developer Agreement](https://kalshi-public-docs.s3.amazonaws.com/Kalshi-Developer-Agreement.pdf) and [Data Terms](https://kalshi-public-docs.s3.amazonaws.com/kalshi-data-terms-of-service.pdf), read in full
- [Kalshi documentation](https://docs.kalshi.com/) and [Polymarket documentation](https://docs.polymarket.com/), as stored copies
- Live public endpoints of both exchanges, 16:20 to 16:27 UTC
- Dataset pages listed in [DATA_INVENTORY.md](DATA_INVENTORY.md)
- The two requested papers and four further studies, listed in [STRATEGY_REGISTRY.md](STRATEGY_REGISTRY.md)
- Third-party wallet trackers, vendor studies and news pages, labelled PARTIALLY VERIFIED where used

## Checks performed

| Check | Result |
|---|---|
| Threat pattern search over 13 clones | No drainer, exfiltration or obfuscation found. Unsafe designs in 4 bots |
| README claims against code | One bot documents dry-run as on by default, but the code sets it off |
| Price truncation in the Jon-Becker expression, 1¢ to 99¢ | 3 of 99 prices wrong |
| Marketlens samples: duplicates, gaps, spreads, settlement, calibration | See [DATA_INVENTORY.md](DATA_INVENTORY.md). Re-run at the end with the same results |
| Fee, break-even and sample-size arithmetic | Computed |
| Live endpoint check, about 60 requests, no key | See [API_AUDIT.md](API_AUDIT.md) |
| All 21 proposed tables created in an empty DuckDB 2.0.1 | Passed. The leakage check rejected a bad row |
| Links between these documents | Passed |

## Tests

**Executed:** only our own checks above. Green Candle has no code, so it has no test suite.

**Not executed:**

| Not done | Why |
|---|---|
| Any third-party project, test suite or installer | Not permitted without approval |
| Dependency vulnerability scans of those projects | Would need their dependency trees resolved |
| WebSocket feeds | Kalshi's needs a key. Polymarket's was not tried |
| Kalshi demo exchange | Needs an account |
| Wallet reconstruction from the blockchain | Needs large downloads. Left as UNKNOWN |
| Sustained rate-limit test | Would have pressed a service that was already refusing calls |
| PolyOrderbooks and PMData contents | Not downloaded. Publisher facts only |
| Open issue trackers | Not reviewed |

## Main findings

1. Kalshi's agreements do not clearly allow a stored research database, and its data terms bar machine-learning use without consent.
2. No free, clearly licensed history of Kalshi order books was found, and Kalshi offers none.
3. No repository or study reviewed proves a current edge after fees.
4. Detecting a 1¢ edge near 50¢ takes about 204 days of one 15-minute series.
5. The wrong settlement rule mislabels 12% to 15% of 5-minute windows.
6. The most cited Kalshi collector loses sub-cent prices and fractional contracts, and most recent BTC trades are fractional.
7. Public wallet figures disagree by up to 100 times, and one famous account shows no profit in the last 30 days.
8. Kalshi refused most keyless calls from our cloud machine.

## Blockers

| Blocker | Status | Who can clear it |
|---|---|---|
| Permission to store and model Kalshi data | BLOCKED | Christine, by writing to Kalshi |
| Kalshi WebSocket and settlement index | BLOCKED without a key | Christine |
| Sustainable keyless request rate | UNKNOWN | A home-connection test, once permitted |
| Two unreachable repositories | UNVERIFIED | Not needed |

## Security warnings

- Do not run gengar, djienne, Jonmaa or aulekator.
- Do not give any of these projects a private key.
- Do not use re-uploads of the aulekator bot.
- Ignore articles and tools that sell access to a "99% win rate" wallet.

## Effort, cost and first milestone

ASSUMPTION: 4 to 9 working sessions for tasks 1 to 5, plus a 24-hour pilot and a 14-day run. New spending: $0. This audit bought nothing.

First milestone, after the HOLD is released: a secure, read-only, multi-asset market data collector and persistent historical database. Tasks are in [MVP_PLAN.md](MVP_PLAN.md).

## Changes made during the audit

- Added these documents, `docs/evidence/`, and the proposed `AGENTS.md` and `CLAUDE.md`. Nothing was overwritten.
- Five public exchange addresses were allowed for this cloud environment, with Christine's approval.
- Kalshi's sample responses were deleted after the facts were recorded.
- No account, key, wallet, order or paid service was created.
