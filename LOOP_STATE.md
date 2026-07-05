# Loop State

Date: 2026-07-05 (Run 5)

## Completed This Cycle (Run 5)

### Ensemble Weather Data Collection (All 20 Cities)
- Collected GFS Seamless, ICON Global, GEM Global hourly forecasts for all 20 Kalshi weather market cities
- Date range: 2024-01-01 to 2026-06-30
- Files saved to `data/external/ensemble_hourly/ensemble_{STATION}_hourly.csv` (20 files, ~2.2 MB each, 21,888 hourly records per city)
- Validation against ACIS ground truth:
  - GFS best overall: MAE 1.24-2.24F range, systematic warm bias in most cities
  - ICON: MAE 1.66-2.73F, also warm biased
  - GEM: highest error MAE 2.66-3.88F, fewer overlapping records (gem has shorter history)

### Merged 1-Minute Market + Ensemble Dataset
- `merge_kalshi_ensemble.py`: merged Kalshi 1-minute data (19 cities) with ensemble hourly data on hour_floor
- Output: 19 merged CSV files, ~4 GB total, in `data/processed/merged_1min/`
- Merge quality: only ~0.6-1.2% null ensemble (expected for final days before collection)
- 142-183 events per city with actual_temp coverage
- 37 columns per file: all Kalshi 1min fields + temp_gfs_seamless_f, temp_icon_global_f, temp_gem_global_f, ensemble_mean_f, ensemble_spread_f, ensemble_min_f, ensemble_max_f, n_models

## Research State Assessment

### Cross-City Tail Selling (strategies/cross_city_validation/)
- Status: **validated** — Sharpe ~5 OOS across 20 cities
- Passed temporal holdout OOS, survives low-volume subset filter
- Key finding: low-volume bracket mispricing is structural, liquidity-based

### Weather Modeling Trading Signal (strategies/weather_modeling/)
- Status: **backtesting — Phase 1-3 complete**
- Ridge ensemble beats market in KLAX (1.01F vs 1.53F market, p=0.0007)
- Trading signal: when market implied temp != ensemble, sell overpriced tails → Sharpe up to 13.52
- OOS validated: Sharpe 5.98 overall, 10.72 on low-discrepancy subset
- Known gap: only 13 cities with model data (7 Kalshi cities lack NWP model data)

### Ensemble Hourly Data Collection
- Status: **complete** — all 20 cities have GFS+ICON+GEM hourly forecasts 2024-2026

### 1-Minute Market + Ensemble Merge
- Status: **complete** — 19 cities merged, ready for analysis

## Current Blocker
None. The merged 1-minute dataset is ready for high-frequency analysis.

## Next Actions
Priority: **Analyze the merged 1-minute dataset** to discover:
1. Intraday price dynamics: how does ensemble_spread relate to bid-ask spread and order book dynamics?
2. Forecast update effects: do price jumps occur around GFS/ICON/GEM update times?
3. Market making simulation: can we model spread capture using the 1-minute data?
4. Intraday tail mispricing: does the tail overpricing signal strengthen/weaken intraday?
5. Volume-weighted analysis: can we find specific hours/minutes with the best trade opportunities?

Specific script to write: `scripts/research/intraday_ensemble_dynamics.py`
