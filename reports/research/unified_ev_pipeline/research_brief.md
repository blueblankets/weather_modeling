# Research Brief — Unified EV Pipeline Integration Arc

## Mode
**New Direction** — Engineering integration of all validated T-24h improvements into a single end-to-end deployable pipeline. Not a hypothesis test; an integration task.

## Hypothesis
Stacking all six independently-validated improvements (rolling Ridge 120d, city-specific model subsets, rolling ECDF 90d, Gaussian CDF fallback for 2-model cities, inside-spread maker execution, non-core sell-side bias overlay) produces combined PnL greater than the sum of individual improvements, measured against the v119 baseline (~$140 static ECDF on uniform ensemble).

## Mechanism
All six improvements target orthogonal sources of edge:
1. **Rolling Ridge (v126 confirmed +$83)**: Captures temporal regime shifts in model skill through continuous retraining.
2. **City-specific subsets (v117 confirmed +$16)**: Eliminates model noise specific to each city's meteorological regime.
3. **Rolling ECDF 90d (v126 confirmed +$45.50)**: Non-parametrically tracks seasonal changes in residual distribution, fixing the mismatch between rolling Ridge and static ECDF.
4. **Gaussian CDF fallback (v125)**: For non-core cities where 2-model GFS+ICON residuals are near-Gaussian, ECDF underperforms.
5. **Inside-spread maker execution (v117 style, +$0.04/trade modeled)**: Better capture of bid-ask spread than midpoint-only models.
6. **Non-core sell-side bias (v125 confirmed structural)**: GFS+ICON warm bias in non-core cities makes short-YES structurally profitable.

These sources are orthogonal: subsets change which features enter the Ridge, rolling mechanism changes how it trains, ECDF changes the probability model, execution changes fill price, and sell-side bias changes trade direction. Combined, they should not interfere.

## Prior Repo Artifacts Consulted
1. `reports/research/rolling_ecdf_ev_pipeline/` — Rolling ECDF methodology and results
2. `reports/research/city_subset_ev_implementation/` — City-specific subsets PnL validation
3. `reports/research/noncore_ecdf_ev_pipeline/` — Non-core 7-city pipeline
4. `reports/research/ecdf_cdf_ev_comparison/` — v119 ECDF vs Gaussian comparison
5. `strategies/weather_modeling/status.md` — Current strategy status and deployment notes
6. `scripts/research/rolling_ecdf_ev_pipeline.py` — Existing rolling ECDF implementation
7. `scripts/research/ev_pipeline_city_subset.py` — Existing city subset implementation
8. `scripts/research/noncore_ecdf_ev_pipeline.py` — Non-core city pipeline implementation
9. `resources/integration_arc_prompt.md` — Integration arc specification
10. `strategies/weather_modeling/section_c_sigma_estimates.json` — Per-city sigma estimates

## Source Register
See `source_register.md` for 25+ sources tracing each design decision to its prior research cycle.

## Falsification Criteria
1. Full stack PnL > baseline PnL (paired permutation p < 0.05)
2. At least 60% of cities individually profitable (12/20)
3. No city exceeds 30% of total PnL (concentration check)
4. All placebo tests pass (shifted dates, reversed signals, random baseline)
5. Fee sensitivity passes (±20% maker/taker fee variation)

## Data Plan
- **Core 13 cities**: ECMWF archive (5 models + HRRR), ACIS ground truth, T-24h market prices from `kalshi_allcities_t24h_2026_with_ground_truth.csv`
- **Non-core 7 cities**: Hourly ensemble data from `data/external/ensemble_hourly/`, same market data file
- **Period**: Jan-Jun 2026 (T-24h market data window)
- **Execution**: Walk-forward 120d rolling Ridge retraining, one-step-ahead prediction

## Leakage Risks
- Current HRRR data uses daily max values that were not as-of filtered — residual contamination unlikely since ground truth is ACIS (independent source)
- Rolling Ridge (120d) naturally prevents future leakage through strict temporal ordering
- No leakage from market prices since all features are weather-model-based (NWP) at T-24h

## Validation Split
- Walk-forward: train on expanding 120d window, test on the next day
- Pre-2026 data used for initial Ridge warmup
- Jan-Jun 2026 is the pure OOS test period
- Per-city permutation tests (5000 shuffles each)

## Execution Constraints
- Maker execution: inside-spread limit order at 1/3 spread inside + maker rebate
- Taker execution (sensitivity): bid/ask entry + taker fee
- $0.005 maker rebate and $0.0055 taker fee standard Kalshi rates
- Single contract per trade (scale analysis deferred)
- No capital constraints modeled (single-contract sizing)
