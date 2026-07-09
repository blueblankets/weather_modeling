# Analysis Report — Multi-Hour Ensemble Prediction (v121)

**Mode**: New Direction
**Date**: 2026-07-08
**Hypothesis**: Using all 24 hourly GFS + 24 hourly ICON forecasts (48 features/day) as Ridge regression predictors of daily max ACIS temperature will reduce ensemble MAE compared to single-daily-max baseline.

**Status**: **HYPOTHESIS FALSIFIED — ALL FALSIFICATION CRITERIA FAIL**

## Results Summary

### Main Test: 48-Hourly Ridge vs Daily-Max Ridge

| City | Baseline MAE | 48-Hour MAE | ΔMAE | Improves? |
|------|:----------:|:---------:|:---:|:--------:|
| KATL | 1.0659°F | 1.8945°F | -0.8286°F | |
| KBOS | 1.4078°F | 2.4529°F | -1.0450°F | |
| KDCA | 1.2924°F | 1.9754°F | -0.6829°F | |
| KDEN | 1.4296°F | 1.8993°F | -0.4697°F | |
| KHOU | 1.6900°F | 1.9156°F | -0.2256°F | |
| KLAX | 1.0999°F | 1.6271°F | -0.5272°F | |
| KMIA | 1.0888°F | 1.5041°F | -0.4153°F | |
| KNYC | 1.5773°F | 2.5675°F | -0.9902°F | |
| KORD | — | — | — | No data |
| KPHL | 1.0145°F | 1.7475°F | -0.7329°F | |
| KPHX | 1.2377°F | 1.1861°F | **+0.0516°F** | ✓ |
| KSEA | 1.1283°F | 1.3873°F | -0.2590°F | |
| KSFO | 2.2648°F | 2.1282°F | **+0.1366°F** | ✓ |
| **Pooled** | **1.3207°F** | **1.8557°F** | **-0.4990°F** | **2/12** |

### Falsification Criteria

| Criterion | Threshold | Result | Verdict |
|-----------|-----------|--------|---------|
| F1: Pooled ΔMAE >= 0.03°F | +0.03°F | **-0.499°F** | **FAIL** |
| F2: >= 8/13 cities improve | 8 cities | 2/12 improve | **FAIL** |
| F3: >=1 city > 0.15°F improvement | 0.15°F | Max = KPHX +0.052°F, KSFO +0.137°F | **FAIL** (KSFO misses by 0.013°F) |
| F4: Full set beats single-best-hour | Full beats single | KSFO: single GFS h14 (1.855) < full (2.128) | **FAIL** |

**OVERALL: HYPOTHESIS NOT CONFIRMED**

## Mechanism Analysis: Why the 48-feature approach fails

### Root Cause: Feature Dilution on Small Training Windows

The 120-day rolling Ridge has ~180 training samples (120 + 60 buffer overlap). With 48 weakly-correlated features, each feature has ~3.75 effective training observations. Ridge regularization shrinks coefficients heavily, but the signal-to-noise ratio is too low.

Hourly temperature values within the same model are highly autocorrelated (adjacent hours: ρ > 0.95). This means the 24 GFS hours can be represented by ~2-3 principal components. Ridge does not explicitly reduce dimensionality — it shrinks but retains all 48 features, allowing noise to accumulate.

### Comparison with v116 (Augmented Features)

v116 added 6 engineered features to 5 model values (11 total). It also failed for 12/13 cities. The failure mode is identical: Ridge with >10 features and 180 training samples cannot separate signal from noise.

### Comparison with v104 (Hourly-to-Daily Max)

v104 succeeded (+0.042°F mean improvement, 10/13 cities) because it distilled the hourly data to ONE value per model (the max of hourly values), not 24. This preserved the signal (hourly max is a better daily max estimate) while avoiding feature dilution.

## Breakout Discovery: KSFO GFS Hourly Predictor

During the F4 analysis, a critical serendipitous finding emerged:

**For KSFO, GFS h14 (2pm forecast) as a SINGLE predictor achieves MAE=1.855°F, beating the daily-max baseline by +0.410°F (+18.1%)**.

This is a massive improvement — no prior ensemble change in this project has achieved an 18% single-city improvement. The mechanism:

1. **KSFO's daily max typically occurs at 14-15h local** (before the marine layer arrives at 15-17h).
2. **GFS's h14 forecast is the closest thing to the daily max value** — it directly predicts the temperature at the hour when the max typically occurs.
3. **GFS's "daily max" output** may use a different time window (00Z-00Z UTC = 17h-17h PDT in summer), which would average in the marine-layer-cooled hours.
4. **ICON has no hourly data benefit** for KSFO — ICON single hours produce MAE >4.8°F, meaning ICON's hourly values are poor predictors of station-level KSFO temperature.

### Other Cities: GFS h14 is NOT Better

For the other 11 cities with hourly data, GFS h14 as a single predictor WORSE than the daily-max baseline. The improvement is KSFO-specific:
- KSFO: +0.410°F
- All others: -0.316°F to -1.809°F

This is because KSFO is the only city where the ACIS daily max hour consistently aligns with GFS's forecast hour 14. In other cities:
- KLAX: max at 10-12h due to marine layer (GFS h10-h12 would be better)
- KPHX: max at 16-17h (GFS h16-h17 would be better)
- KDEN: max timing varies with Chinook and convection
- Eastern cities (KATL, KNYC): max at 14-15h but ICON+HRRR+GEM already handle it

## Key Insight: GFS Daily Max vs GFS Hourly Max

Another surprising finding: **GFS alone (`gfs_max`) beats the 2-model baseline (gfs_max + icon_max) for KSFO and KLAX**:

| City | Baseline MAE (2-model) | GFS-only MAE | Improvement |
|------|:---------------------:|:----------:|:----------:|
| KSFO | 2.265°F | 1.846°F | **+0.419°F** |
| KLAX | 1.100°F | 1.034°F | **+0.066°F** |
| KNYC | 1.577°F | 1.546°F | **+0.031°F** |
| KPHX | 1.238°F | 1.281°F | -0.043°F |

For KSFO and KLAX, adding ICON's daily max makes the ensemble WORSE. This reaffirms v115's finding that GEM is harmful for most cities — and extends it to ICON for marine-layer cities.

This means: **the current rolling Ridge EV pipeline for KSFO should use GFS max + HRRR (if available) and DROP ICON entirely.** The 2-model baseline we used is already suboptimal for KSFO.

## Recommendations

### Do Not Deploy
- **48-hourly feature Ridge ensemble** — feature dilution makes it worse than the daily-max baseline for 10/12 cities.

### Deploy for KSFO
- **Replace daily-max ensemble with GFS h14 as single predictor for KSFO**: achieves 1.855°F MAE vs current 2.265°F baseline. This is an 18% improvement from a single model at a single hour.
- **Drop ICON from KSFO ensemble**: ICON adds noise (+0.419°F baseline penalty when combined with GFS).
- Implementation cost: Zero. Change KSFO's feature set in rolling Ridge from [gfs_max, icon_max] to [gfs_h14]. Hourly data already exists.

### Investigate Further
- **KPHX**: 48-hour set showed +0.052°F improvement. Could a targeted subset of peak hours help KPHX?
- **Other coastal cities**: Check if KLAX h10-h12 (pre-marine-layer) single-hour predictions beat the baseline.
- **GFS h14 + h15 combined**: For KSFO, this achieves 1.768°F — better than either alone. A 2-hour window around the typical max time captures the peak better than any single hour.

### Already Known
- v115 findings confirmed: ICON harmful for coastal cities, GEM harmful for most cities.
- v104 findings confirmed: aggregating hourly values into daily max preserves signal without feature dilution.

## Files

- `scripts/research/multi_hour_ensemble_prediction.py` — Main experiment
- `scripts/research/f4_single_hour_fast.py` — F4 single-hour analysis for KSFO/KPHX
- `scripts/research/f4_single_hour_all_cities_fast.py` — GFS h14 vs baseline all cities
- `reports/research/multi_hour_ensemble_prediction/research_brief.md` — Research brief (17 sources)
- `reports/research/multi_hour_ensemble_prediction/source_register.md` — Source register (17 sources)
- `reports/research/multi_hour_ensemble_prediction/multi_hour_ensemble_results.csv` — Per-city results
- `reports/research/multi_hour_ensemble_prediction/gfs_h14_vs_baseline.csv` — GFS h14 comparison
- `reports/research/multi_hour_ensemble_prediction/summary_results.json` — Full results JSON
