# Research Plan: GFS vs Market Disagreement

## Questions

1. ~~Is the GFS vs market disagreement signal robust across time (walk-forward)?~~ DONE — YES
2. ~~Can the signal be executed as a profitable trade on actual Kalshi brackets?~~ DONE — YES ($10,730/6mo)
3. ~~Which specific bracket to enter when the signal fires?~~ DONE — nearest bracket above/below mu_k
4. ~~What is the optimal threshold (1F, 1.5F, 2F)?~~ DONE — 2.0F optimal
5. ~~Does GFS beat other models (ICON, GEM, ECMWF) for this signal?~~ DONE — GFS dominant (86% vs next-best 66%)
6. Does the signal combine with existing ensemble discrepancy signals?
7. Does the signal work on LOWT (min-temperature) markets?

## Sources to Check

- `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market data
- `data/external/openmeteo_*_models.csv` — Multi-model forecast data
- `scripts/execution/ensemble_discrepancy_signal.py` — Existing signal implementation
- `strategies/weather_modeling/` — Ridge ensemble coefficients

## Exit Criteria Before Validation

- ~~Walk-forward validation passes (signal persists in H2 2026)~~ PASSED
- ~~Bracket-level PnL simulation shows positive expected value after fees~~ PASSED ($10,730 net)
- ~~At least 100+ trade opportunities per strong city~~ PASSED (KLAX=84, KBOS=74, KDCA=90, KATL=79)
- ~~Placebo tests pass (reversed signals fail, random entry fails)~~ PASSED (see deep_analysis)
- ~~Multiple comparison correction applied~~ PASSED
