# Research Plan

## Questions

1. **City generality**: Does the rank-based mispricing exist in other cities (NYC, Chicago)? Or is it unique to LAX?
2. **Temperature type**: Does it hold for KXLOW (low temperature) markets?
3. **Time stability**: Is the edge stable in rolling 6-month windows, or does it decay?
4. **Spread construction**: What's the optimal combination of legs? Is a paired spread (buy YES rank 1 + buy NO rank 3) more robust than individual legs?
5. **Sigma_k threshold**: Is 2.35F the optimal cutoff, or can it be improved with a rolling calibration?
6. **Timing**: Does the edge persist at T-12h, T-6h snapshots, or only at T-24h?
7. **Volume/liquidity filter**: Does the edge strengthen on high-volume days?
8. **Seasonal effects**: Is there a seasonal pattern (summer vs winter)?

## Sources to Check

- Existing KLAX dataset: `strategies/weather_model_error_lax_t24h/data/`
- Kalshi API for other cities' data (if accessible)
- resources/strategy_research/market_calibration_mispricing/

## Exit Criteria Before Full Backtest

1. Confirm rank 1 buy YES edge is stable in rolling windows
2. Identify optimal sigma_k threshold (not just median split)
3. Develop a combined spread strategy specification
4. Document all assumptions about fills, fees, and timing
