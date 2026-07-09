# Research Brief: Full ECDF + Rolling Ridge EV Pipeline for 7 Non-Core KXHIGH Cities

## Mode

New Direction — First application of the full modern EV pipeline (rolling Ridge, city-specific model subsets, ECDF-based CDF, hourly-derived features) to the 7 non-core KXHIGH cities that previously had only the v110 equal-weight GFS+ICON pipeline.

## Hypothesis

Applying the full modern EV pipeline toolchain (120d rolling Ridge with hourly-derived daily max + spread + hourly gap features, ECDF-based empirical probability model, city-specific model subset selection) to the 7 non-core KXHIGH cities (Austin, Dallas, Las Vegas, Minneapolis, New Orleans, Oklahoma City, San Antonio) generates at least +15% greater maker PnL than the v110 equal-weight GFS+ICON-only baseline of $+309.30 across 1,598 trades.

**Primary test**: Does the rolling Ridge + ECDF pipeline beat the v110 equal-weight baseline on maker PnL?

**Secondary tests**: (A) Does ECDF-based CDF change bracket selection vs Gaussian CDF for >=5% of non-core events? (B) Does hourly-to-daily max aggregation improve Section C gate performance? (C) Which city-specific model subsets are optimal for the 7 non-core cities (only GFS/ICON/GEM available)?

## Mechanism

1. The v110 analysis (2026-07-08) proved that even a simple 2-model (GFS+ICON) equal-weight hourly-derived ensemble generates +$309.30 maker PnL across the 7 non-core cities — beating the pure-market buy_highest_vol baseline by +50.9%. Rolling Ridge improved Section C gate from 4/7 to 7/7.

2. Since v110, four orthogonal improvements have been validated on the 13 core cities but NEVER tested on the 7 non-core cities:
   - **ECDF-based CDF (v119, +$59.64 / +50.0%)**: Replacing Gaussian CDF with empirical CDF from historical residuals changes bracket selection for 49.4% of tradeable events and improves PnL by +50%.
   - **City-specific model subsets (v115/v117, +$16.18 / +14.6%)**: Dropping GEM (harmful for 11/13 cities) and ECMWF IFS025 (harmful for 9/13) improves per-city performance.
   - **3d EWMA error trend (v116, KSFO +9.8%, KMIA +5.2%)**: A free rolling error-trend feature orthogonal to the rolling Ridge mechanism.
   - **Hourly-derived daily max (v106, +$107 / +6.8% estimated)**: Replacing model-supplied daily max with max of hourly trajectory improves 10/13 core cities by +4.05% MAE.

3. The non-core cities have only GFS + ICON with sparse GEM from the hourly ensemble. ECMWF archive data and HRRR data do not exist for non-core cities. This is a harder problem than the core 13 — but the v110 results show the market is even less informed about these cities, so the per-city PnL may be higher.

4. **New in this cycle**: ECDF-based CDF has never been applied outside the 13 core KXHIGH cities. If non-core city residuals are also non-normal (which is likely given the even smaller model set), ECDF should produce the same +50% PnL improvement as at the core.

## Prior Repo Artifacts Consulted

1. `reports/research/7city_weather_ev_extension/analysis_report.md` — v110: equal-weight GFS+ICON baseline ($+309.30)
2. `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` — v119: ECDF CDF methodology (+50% PnL improvement)
3. `reports/research/per_model_subset_optimization/analysis_report.md` — v115: city-specific model subset results
4. `reports/research/city_subset_ev_implementation/analysis_report.md` — v117: PnL-validated city subsets (+14.6%)
5. `reports/research/augmented_feature_ensemble/analysis_report.md` — v116: 3d EWMA error trend for KSFO/KMIA
6. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — v106: hourly-derived daily max
7. `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md` — v107: hourly gap as delta_mu predictor
8. `reports/research/pure_market_bracket_selection_7cities/analysis_report.md` — v105: pure-market baseline ($+237.94)
9. `scripts/research/ecdf_cdf_ev_comparison.py` — ECDF pipeline implementation
10. `scripts/research/7city_weather_ev_extension.py` — v110 non-core city implementation
11. `data/external/ensemble_hourly/` — Hourly ensemble data for all 20 cities

## Falsification Criteria

1. **F1 — Pooled maker PnL ≤ $309.30**: If the full rolling Ridge + ECDF pipeline does not beat the v110 equal-weight baseline on pooled maker PnL across all 7 cities.
2. **F2 — ECDF changes bracket selection for <5% of events**: If ECDF-based P(hit) does not change the selected bracket vs Gaussian CDF for at least 5% of tradeable events (matching v119's core-city threshold).
3. **F3 — Rolling Ridge does not improve Section C gate**: If the rolling Ridge ensemble does not beat equal-weight GFS+ICON mean on MAE for at least 5/7 cities.
4. **F4 — Negative PnL on >1 city**: If more than 1 of the 7 non-core cities shows negative maker PnL with the full pipeline.

## Data Plan

**Data sources:**
- `data/external/ensemble_hourly/ensemble_{CITY}_hourly.csv` — Hourly GFS/ICON/GEM temps (912 days, 2024-2026)
- `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market data with bracket prices, mu_k, actual_temp
- `data/external/acis_*_daily.csv` — ACIS ground truth for 13 core cities (for cross-validation, not for non-core cities)

**Cities (7 non-core):**
- KAUS (Austin), KDFW (Dallas/Fort Worth), KLAS (Las Vegas), KMSP (Minneapolis), KMSY (New Orleans), KOKC (Oklahoma City), KSAT (San Antonio)

**Feature construction:**
For each city-date:
1. Daily max from GFS hourly trajectory: max(GFS hourly temps across 24h)
2. Daily max from ICON hourly trajectory: max(ICON hourly temps across 24h)
3. Daily max from GEM hourly trajectory: max(GEM hourly temps across 24h) — if available
4. Hourly gap (GFS): hourly-derived max minus model-supplied GFS daily max (approximated from 12Z value)
5. Hourly gap (ICON): same for ICON
6. Ensemble spread: range of model daily max values
7. Ensemble mean: equal-weight of available model daily maxes
8. Diurnal range: max hourly temp - min hourly temp (from ensemble mean trajectory)

**Training:** 120-day rolling Ridge with expanding window (matching core-city methodology).
**Testing:** Jan-Jun 2026 market events.
**Validation:** Walk-forward, one-step-ahead prediction for each event.

## Leakage Risks

1. **Same potential issue as v110**: Using market actual_temp (Kalshi-reported) rather than ACIS for non-core cities, since ACIS doesn't exist for these cities.
2. **GEM data sparsity**: GEM is null for ~38% of entries. Careful NaN handling required.
3. **Limited training window**: Only 6 months of market data (Jan-Jun 2026) — the rolling Ridge needs 120 days warm-up, reducing effective test window.

## Validation Split

Walk-forward 120-day rolling Ridge: train on prior 120 days, predict current day. First 120 days (Jan-Apr 2024 to Apr 2026) are warm-up; test on Apr-Jun 2026 (~90 days).

Comparison: ECDF vs Gaussian CDF on same rolling Ridge predictions. ECDF built from rolling 60-day residual history.

## Execution Constraints

- Maker midpoint fills assumed (same as v110 and core-city backtests)
- $0.005/share taker fee, $0.0025/share maker rebate
- 3-cent EV threshold (matching v110)
- Non-core cities have 40-60% lower volume than core 13 — fill rates may be worse but maker fills still work on low-volume markets
