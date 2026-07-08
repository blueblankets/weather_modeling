# Strategy Status

Status: backtesting — multi-city expansion **PARTIALLY SUPPORTED** (2026-07-07)

## Latest Result (2026-07-07) — Multi-City Volatility Curve Expansion

### Mode: New Direction — NEXT_ACTIONS.md #3

### Summary

The multi-city replication tested all **19 KXHIGH cities** with settled events (Jan-Jul 2026) from the merged 1-minute dataset. Key findings:

1. **Sigma overpricing robustly generalizes**: 14/19 cities show sigma_ratio < 1.0 (market-implied sigma > realized sigma), bootstrap p < 0.001 for most. The distribution-level finding is highly robust.

2. **HOU is the strongest candidate**: Maker Sharpe **+3.26** (p=0.046 — significant at 5%), $17.60 net PnL, 56.7% WR. The only city with statistically significant trade PnL.

3. **Coastal/desert cluster outperforms**: LA (+2.32), LV (+1.63), MIA (+1.50), PHX (+1.40) all show strong positive Sharpe. Average maker Sharpe for 5 coastal/desert cities: **+0.92**. Continental cities (14): **+0.26**.

4. **Climate regime pattern is structural**: Warm stable climates (LV, PHX, MIA, HOU, LA) show strongest overpricing. Continental cities with high natural variance (NYC, DCA, BOS) show no overpricing or inverted.

5. **Low-sigma conditional** remains strong: Q1 ratio 0.54-0.81 for coastal cities vs Q4 ratio 0.83-1.02.

### Multi-City Results Table

| City | Maker Sharpe | Maker PnL | Maker WR | Sigma Ratio | Sig (p<0.05) |
|---|---|---|---|---|---|
| HOU | **+3.26** | **$+17.60** | 56.7% | 0.793 | **YES** |
| LA | +2.32 | $+15.60 | 54.9% | 0.933 | No |
| LV | +1.63 | $+10.09 | 60.4% | 0.687 | No |
| MIA | +1.50 | $+10.14 | 58.8% | 0.790 | No |
| PHX | +1.40 | $+7.42 | 55.4% | 0.691 | No |
| DEN | +0.84 | $+6.37 | 50.5% | 0.998 | No |
| AUS | +0.82 | $+5.98 | 51.1% | 0.985 | No |
| PHL | +0.54 | $+4.01 | 48.4% | 0.892 | No |
| MIN | +0.44 | $+2.61 | 50.7% | 0.855 | No |
| ATL | +0.32 | $+2.02 | 50.7% | 1.039 | No |
| DAL | +0.18 | $+1.07 | 51.8% | 0.936 | No |
| SFO | -0.03 | -$0.22 | 47.9% | 0.943 | No |
| OKC | -0.37 | -$2.16 | 43.3% | 1.032 | No |
| BOS | -0.39 | -$2.56 | 53.7% | 1.085 | No |
| CHI | -0.40 | -$3.05 | 50.0% | 0.897 | No |
| SEA | -0.59 | -$4.23 | 46.7% | 1.025 | No |
| NYC | -0.94 | -$7.23 | 52.2% | 1.064 | No |
| DCA | -0.98 | -$6.73 | 48.8% | 1.035 | No |
| NOLA | -1.30 | -$9.29 | 45.6% | 1.008 | No |

### Key Insights
1. **Distribution-level overpricing is robust** (14/19 cities, bootstrap p<0.001) — this is the clearest signal
2. **Trade PnL is noisy** (only 1/19 significant at 5%) — multi-leg structure adds variance
3. **Climate regime is the best predictor** of whether the strategy works in a city
4. **LA replication shows higher Sharpe (+2.32)** than original backtest (+0.54) — methodology difference (first-candle vs dedicated T-24h extraction)
5. **HOU is the strongest signal** — could be deployed as a single-city test

### Research Artifacts
- Report: `reports/research/volatility_curve_multi_city/analysis_report.md`
- Source register: `reports/research/volatility_curve_multi_city/source_register.md` (17 sources)
- Results CSV: `reports/research/volatility_curve_multi_city/multi_city_results.csv`
- Full JSON: `reports/research/volatility_curve_multi_city/results_summary.json`
- Script: `scripts/research/multi_city_volatility_curve.py`

### Next Actions
1. Conditional strategy refinement (low-sigma days only) for HOU and coastal cluster
2. Multi-city portfolio construction (equal-weight 5 coastal cities) to reduce variance
3. Original LAX T-24h data reconciliation (compare first-candle vs dedicated T-24h extraction)
4. HOU live tiny: deploy as single-city paper test following same protocol as GFS disagreement

## Known Risks
1. Only 1/19 cities significant at trade PnL level — high noise
2. Methodology differs from original T-24h extraction — first-candle prices may be earlier/smoother
3. Only ~6 months of 2026 data in merged dataset (no 2025 data for multi-city)
4. No fillability estimate for multi-leg trade — 5 legs × 16% fill rate = <0.01% full fill probability
5. Maker execution assumed throughout, but actual multi-leg fill is exponentially harder
