# Evidence scripts

These are the audit's own throwaway checks, kept so that the numbers in [DATA_INVENTORY.md](../DATA_INVENTORY.md) and [API_AUDIT.md](../API_AUDIT.md) can be repeated. They are not Green Candle source code.

Data: a clone of `marketlenstrade/polymarket-historical-data` at `930f7be8eeb99f3991ed387d1c37af67ea2ea24b`, CC BY 4.0, by Marketlens. It is not copied here.

| Script | Shows |
|---|---|
| `sample_quality.py` | Rows, duplicates, spreads, one-sided books |
| `gap_check.py` | Missing windows and quiet spells |
| `calibration_check.py` | Settlement rebuild, calibration, simulated taker result, sample sizes |
| `fee_table.py` | Fee per contract by price |

Run `python3 -I docs/evidence/<script> <path to the clone>`. Requires duckdb, pandas and numpy. `fee_table.py` needs no path.
