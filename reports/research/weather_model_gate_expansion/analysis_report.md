# Analysis Report: Section C Gate Expansion — KPHL, KORD, KDEN

**Date**: 2026-07-07
**Mode**: New Direction — Weather Model Improvement

## Hypothesis

By applying Open-Meteo hourly features (humidity, wind, cloud cover, pressure, radiation) and wind-direction quadrant bias corrections, the Section C gate can be passed for at least 2 of the 3 remaining failing cities (KPHL, KORD, KDEN).

## Result Summary

**Hypothesis FALSIFIED — 0/3 cities pass the Section C gate with any feature set tested.**

The enhancements provide meaningful but insufficient improvement:

| City | SAFE MAE | SAFE+H MAE | Δ | Wind H Features | Market MAE | Gate |
|------|----------|------------|---|-----------------|------------|------|
| KPHL | 2.027F | 1.822F | **+0.205F (10.1%)** | Minimal add | 1.617F | FAIL (-0.205F) |
| KORD | 2.176F | 2.184F | -0.008F (flat) | Strong coefs, no OOS gain | 1.650F | FAIL (-0.534F) |
| KDEN | 3.708F | 3.303F | **+0.405F (10.9%)** | Strong wind signals | 1.928F | FAIL (-1.375F) |

While the improvements are directionally correct for KPHL and KDEN, none is sufficient to cross the gate threshold. KORD shows no improvement — the Great Lakes thermal mass problem is structurally hard with available data.

## Key Findings

### 1. KPHL: Closest to the Gate, Most Promising

KPHL was already the closest to passing (published SAFE+ECMWF MAE=1.729F, need ≤1.617F). The Open-Meteo hourly features reduce MAE by 0.205F (10.1%), cutting the gap from -0.410F to -0.205F.

**Critical bottleneck**: KPHL has only 545 training rows (starting 2025) vs 911 for KORD. The limited training window reduces the model's ability to learn seasonal patterns. With another year of data (bringing it to ~900 rows), the hourly features may close the remaining 0.205F gap.

Top features for KPHL SAFE+H:
- `model_std` (raw coeff -0.88) — when models disagree widely, the ensemble should pull harder toward the spread
- `temp_icon_global_f` (+0.33) — ICON is the strongest single-model predictor
- `wind_speed_mean_mph` (-0.31) — higher wind → lower actual temp → ensemble overpredicts on windy days

### 2. KORD: Structurally Hard (Great Lakes)

Despite robust wind-direction signals:
- `wind_dir_E` raw coeff: +1.05 (east wind = lake-influenced, strong warm bias)
- `wind_dir_SW` raw coeff: +0.93
- `wind_dir_S` raw coeff: +0.62

**These don't translate to OOS improvement.** The Ridge regularizes the one-hot encoded quadrant features because the small-sample quadrants (e.g., E winds = ~30-40 days/year) produce unreliable gradient signals. A separate "Lake Michigan regime" model (spring/fall lake-effect vs summer/winter) would be more effective but requires more data.

### 3. KDEN: Terrain Complexity Dominates

KDEN shows the largest absolute improvement (+0.405F, 10.9%) driven by:
- `wind_dir_SW` raw coeff: +1.75 (upslope warm bias — strong Chinook mechanism)
- `wind_dir_N` raw coeff: +1.26 (downslope cold bias)
- `model_std` raw coeff: -1.76 (model disagreement signals regime where ensemble is systematically wrong)

**However**, the remaining gap of -1.375F is enormous. The raw MAE of 3.303F vs market MAE of 1.928F means Denver's ensemble error is 71% worse than the market's. This is a structural limitation: Denver's complex terrain (Front Range, mountain-valley circulations, Chinook winds) produces temperature variance that no linear model with the current feature set can capture.

## Methodological Notes

### Data Quality
- KPHL and KDEN have only 545 training rows (2025-01-01 to 2026-06-29), vs 911 for KORD (2024-01-01 to 2026-06-29)
- ECMWF IFS025 data is entirely missing for all 3 cities (all NaN in training CSV)
- The existing published gate results for these cities (section_c_gate_results.csv) use a different test split methodology, making direct comparison approximate

### Feature Importance
The wind-direction quadrant bias correction (`wind_quadrant_bias_F`) was highly correlated with the one-hot encoded quadrant dummies, creating collinearity issues. A cleaner approach would be: apply the bias correction directly as a post-processing adjustment to the ensemble prediction, rather than as a model feature.

### What Didn't Work
- **KORD hourly features**: Hourly features (humidity, cloud cover, radiation) provided zero net improvement. The Great Lakes moderation effect requires lake surface temperature data, not atmospheric variables.
- **Wind-direction dummies**: The one-hot encoding of wind quadrants was too sparse for Ridge to learn effectively. The features were heavily regularized toward zero.
- **SAFE+H+W vs SAFE+H**: Adding wind-direction features on top of hourly features produced essentially identical results — the hourly features already capture the variance the dummies would add.

## Recommendations

### Immediate (No-Code)
1. **Re-run this analysis in 6-12 months** when KPHL and KDEN have 2+ years of data (~900+ rows). The improvement trajectory suggests KPHL could pass with more data.
2. **Accept KORD as structurally un-forecastable** with current data sources. The Great Lakes effect requires lake surface temperature data (NOAA GLCFS).

### Medium-Term (Requires New Data)
3. **KORD lake surface temperature**: NOAA's Great Lakes Coastal Forecasting System (GLCFS) provides daily water surface temperature at ~2km resolution. This is the single feature most likely to help KORD.
4. **KDEN high-resolution terrain data**: The gap is too large for linear models. A non-linear approach (gradient boosting with terrain features) or external data source (HRRR model output at the exact station location) would be needed.

### Portfolio Implications
5. **The EV pipeline remains at 10/13 cities.** KPHL, KORD, KDEN are likely to remain non-gate-passing for the foreseeable future. This affects approximately 23% of KXHIGH markets by city count, but the combined daily volume of these 3 cities is lower than their count suggests (KDEN and KPHL are medium-volume; KORD is higher).
6. **KPHL is the best candidate for re-testing** as it needs only ~0.2F improvement. A targeted approach (post-processing bias correction per wind regime, similar to the KDEN wind-direction correction but for KPHL's I-95 coastal influence) could close the gap without new data.

## Deliverables

- Research brief: `reports/research/weather_model_gate_expansion/research_brief.md`
- Source register: `reports/research/weather_model_gate_expansion/source_register.md`
- Analysis results: `reports/research/weather_model_gate_expansion/section_c_gate_expansion_v2_results.csv`
- Ridge coefficients: `reports/research/weather_model_gate_expansion/ridge_coefficients_gate_expansion.json`
- Analysis scripts:
  - `scripts/research/fetch_openmeteo_hourly_features_failing.py`
  - `scripts/research/section_c_gate_expansion_v2.py`
  - `scripts/research/section_c_gate_expansion_analysis.py` (v1 — superseded by v2)
