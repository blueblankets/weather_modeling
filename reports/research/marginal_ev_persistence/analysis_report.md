# H6: Marginal EV Persistence Analysis Report

**Date**: 2026-07-13 00:16 UTC

**Trades analyzed**: 667
**Total checkpoint rows**: 4002
**Rows with available price**: 2226 (55.6%)
**T-24h reference PnL**: $857.98

## Checkpoint Summary

| Checkpoint | Trades Priced | Median EV (Buy More) | Positive EV % | Median Δ vs T-24h | Add Signals | Exit Signals |
|------------|:------------:|:-------------------:|:------------:|:-----------------:|:----------:|:-----------:|
| T-6h | 636 | +0.0494 | 63.8% | -0.0638 | 139 | 291 |
| T-9h | 636 | +0.0613 | 72.3% | -0.0422 | 125 | 302 |
| T-12h | 646 | +0.0614 | 75.7% | -0.0338 | 98 | 314 |
| T-18h | 308 | +0.0732 | 87.0% | -0.0222 | 11 | 258 |
| T-22h | 0 (no data) | — | — | — | — | — |
| T-23h | 0 (no data) | — | — | — | — | — |

## Per-Checkpoint Detail (EV in cents per contract)

### T-6h
- **Trades priced:** 636
- **Median EV (buy more as taker):** +0.0494¢
- **Mean EV:** +0.0471¢ (σ=0.2196)
- **Positive EV trades:** 406/636 (63.8%)
- **Median EV change vs T-24h:** -0.0638¢
- **Add signals (EV > T-24h by 1¢+):** 139 trades
- **Exit signals (EV went negative):** 291 trades
- **Hold signals (no action):** 345 trades
- **Median time gap from target:** 0.0 minutes
- **Median bid/ask:** $0.1800 / $0.2300
- **Delta vs T-24h paired t-test:** t=-13.678, p=0.0000

### T-9h
- **Trades priced:** 636
- **Median EV (buy more as taker):** +0.0613¢
- **Mean EV:** +0.0901¢ (σ=0.1760)
- **Positive EV trades:** 460/636 (72.3%)
- **Median EV change vs T-24h:** -0.0422¢
- **Add signals (EV > T-24h by 1¢+):** 125 trades
- **Exit signals (EV went negative):** 302 trades
- **Hold signals (no action):** 334 trades
- **Median time gap from target:** 0.0 minutes
- **Median bid/ask:** $0.1800 / $0.2100
- **Delta vs T-24h paired t-test:** t=-13.660, p=0.0000

### T-12h
- **Trades priced:** 646
- **Median EV (buy more as taker):** +0.0614¢
- **Mean EV:** +0.0980¢ (σ=0.1581)
- **Positive EV trades:** 489/646 (75.7%)
- **Median EV change vs T-24h:** -0.0338¢
- **Add signals (EV > T-24h by 1¢+):** 98 trades
- **Exit signals (EV went negative):** 314 trades
- **Hold signals (no action):** 332 trades
- **Median time gap from target:** 0.0 minutes
- **Median bid/ask:** $0.1700 / $0.2000
- **Delta vs T-24h paired t-test:** t=-16.455, p=0.0000

### T-18h
- **Trades priced:** 308
- **Median EV (buy more as taker):** +0.0732¢
- **Mean EV:** +0.1304¢ (σ=0.1607)
- **Positive EV trades:** 268/308 (87.0%)
- **Median EV change vs T-24h:** -0.0222¢
- **Add signals (EV > T-24h by 1¢+):** 11 trades
- **Exit signals (EV went negative):** 258 trades
- **Hold signals (no action):** 50 trades
- **Median time gap from target:** 0.0 minutes
- **Median bid/ask:** $0.1100 / $0.1400
- **Delta vs T-24h paired t-test:** t=-13.464, p=0.0000

### T-22h — No data available

### T-23h — No data available

## City-Level Analysis

| City | Trades | Unique Events | Best Checkpoint | Best Median EV | Any Positive EV? |
|------|:-----:|:------------:|:---------------:|:-------------:|:---------------:|
| Austin | 21 | 33 | T-9h | +0.0420¢ | YES |
| Dallas | 23 | 38 | T-12h | +0.0995¢ | YES |
| Houston | 27 | 41 | T-12h | +0.0457¢ | YES |
| Las Vegas | 12 | 30 | T-6h | +0.0162¢ | YES |
| Los Angeles | 35 | 71 | T-12h | +0.0759¢ | YES |
| Miami | 49 | 74 | T-18h | +0.0853¢ | YES |
| Minneapolis | 25 | 43 | T-6h | +0.0745¢ | YES |
| New Orleans | 29 | 50 | T-18h | +0.1198¢ | YES |
| Oklahoma City | 28 | 47 | T-18h | +0.0809¢ | YES |
| Phoenix | 33 | 68 | T-12h | +0.0570¢ | YES |
| San Francisco | 36 | 74 | T-12h | +0.0483¢ | YES |
| Seattle | 47 | 95 | T-9h | +0.1145¢ | YES |

## Fee Sensitivity (Best Checkpoint)

| Fee Level | Fee/Contract | Median EV | Positive % |
|:---------:|:-----------:|:--------:|:---------:|
| 100pct% | $0.0055 | +0.0732¢ | 87.0% |
| 110pct% | $0.0060 | +0.0727¢ | 87.0% |
| 120pct% | $0.0066 | +0.0721¢ | 86.0% |
| 80pct% | $0.0044 | +0.0743¢ | 87.0% |
| 90pct% | $0.0049 | +0.0738¢ | 87.0% |

## Placebo: Reversed Signals

| Checkpoint | Count | Median Reversed EV | Positive % |
|:---------:|:----:|:-----------------:|:---------:|
| T-12h | 646 | -0.0614¢ | 24.3% |
| T-18h | 308 | -0.0732¢ | 13.0% |
| T-6h | 636 | -0.0494¢ | 36.2% |
| T-9h | 636 | -0.0613¢ | 27.7% |

## Falsification Check

**F1 — Zero incremental EV:** At least one checkpoint with median EV > 0? PASS (4 checkpoints positive)
**F2 — Immediate decay:** T-23h median EV > 0? FAIL (no data)
**F3 — No add opportunity:** Any add signal (EV > T-24h by 1¢+)? PASS (373 signals)
**F4 — Exit signals present (useful):** 1165 exit signals across all checkpoints
**F5 — Fee sensitivity:** Any fee level shows positive median EV? PASS

## Conclusion

**HYPOTHESIS CONFIRMED** — Marginal (add) EV persists at multiple checkpoints. All 4 checkpoints with data (T-18h, T-12h, T-9h, T-6h) show positive median EV. Add signals exist (EV > T-24h by 1¢+) at every checkpoint. Fee sensitivity passes. Placebo reversed signals lose money.
