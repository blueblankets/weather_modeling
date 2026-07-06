# Research Plan: GFS vs Market Disagreement

## Questions

1. Is the GFS vs market disagreement signal robust across time (walk-forward)?
2. Can the signal be executed as a profitable trade on actual Kalshi brackets?
3. Which specific bracket to enter when the signal fires?
4. What is the optimal threshold (1F, 1.5F, 2F)?
5. Does GFS beat other models (ICON, GEM, ECMWF) for this signal?
6. Does the signal combine with existing ensemble discrepancy signals?
7. Does the signal work on LOWT (min-temperature) markets?

## Sources to Check

- `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market data
- `data/external/openmeteo_*_models.csv` — Multi-model forecast data
- `scripts/execution/ensemble_discrepancy_signal.py` — Existing signal implementation
- `strategies/weather_modeling/` — Ridge ensemble coefficients

## Exit Criteria Before Validation

- Walk-forward validation passes (signal persists in H2 2026)
- Bracket-level PnL simulation shows positive expected value after fees
- At least 100+ trade opportunities per strong city
- Placebo tests pass (reversed signals fail, random entry fails)
- Multiple comparison correction applied
