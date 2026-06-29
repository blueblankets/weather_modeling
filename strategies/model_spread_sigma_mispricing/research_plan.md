# Research Plan

## Questions

1. **Is the constant-sigma finding robust?** What's the distribution of sigma_k values? Is it really constant or just coarsely binned?
2. **What drives model_spread_24h?** Is it mostly driven by marine layer uncertainty? Santa Ana wind uncertainty? General synoptic uncertainty?
3. **Statistical significance test**: Is the Q4 mean delta_mu of -0.93F statistically different from 0? From the other quartiles?
4. **Optimal spread threshold**: Q4 only? Or Q3+Q4? Where's the optimal cut?
5. **Directional exploitation**: How to construct a trade that profits from shifting the distribution 1F cooler on high-spread days?
6. **Sigma exploitation**: How to profit from the overpriced sigma on low-spread days? (This is harder — need to sell options-like positions)
7. **Combination with rank-based edge**: Are these signals independent? Can they be combined?
8. **Which fill level works?** Does the directional shift survive bid/ask?

## Sources to Check

- Existing data: `strategies/weather_model_error_lax_t24h/data/processed/ml_dataset.csv`
- strategy_research/model_spread_uncertainty/
- strategy_research/market_calibration_mispricing/

## Exit Criteria Before Full Backtest

1. Confirm the constant-sigma finding is not an artifact
2. Confirm the Q4 bias is statistically significant
3. Define tradable rules for both regimes
4. Estimate expected PnL per contract per trade
