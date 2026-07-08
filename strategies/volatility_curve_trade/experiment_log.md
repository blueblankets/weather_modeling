# Experiment Log

## v75 — Multi-City Volatility Curve Trade Expansion
**Date**: 2026-07-07
**Mode**: New Direction — NEXT_ACTIONS.md #3
**Status**: PARTIALLY SUPPORTED

### Hypothesis
The market-implied sigma_k is systematically wider than realized sigma across multiple KXHIGH cities, and a short-vol trade (Buy R1, Sell R3+) generates positive EV in ≥2 additional cities beyond KLAX.

### Approach
- Analyzed all 19 merged 1-minute datasets for KXHIGH cities
- Extracted first-candle prices (approximating T-24h) for each settled event
- Computed mu_k and sigma_k per event from bracket midpoint prices
- Ran volatility curve trade: Buy R1 (ask), Sell R3+ (bid), with maker ($0.0044/leg) and taker ($0.0175/leg) fees
- Per-city distribution-level analysis (sigma ratio, bootstrap test) and trade PnL statistics

### Results
- **Sigma overpricing confirmed in 14/19 cities** (bootstrap p<0.001 for most)
- **One city significant at trade PnL level**: HOU (maker p=0.046, Sharpe +3.26)
- **Coastal/desert cluster**: 5 cities average +0.92 maker Sharpe
- **Clear climate regime pattern**: stable/warm climates overpriced, continental cities not

### Deliverables
- Research brief (17 sources) + source register (17 sources)
- City-level results CSV + full JSON
- Analysis report
- Updated strategy status and experiment log
- Analysis script: `scripts/research/multi_city_volatility_curve.py`
