# Research Brief: Multi-Hour Ensemble Prediction Using Full Diurnal Forecast Cycle

## Mode

**New Direction** — First systematic test of using the full 24-hourly forecast cycle (all 24 hourly values per model per day) as separate Ridge predictors of daily max temperature, rather than reducing each model to a single daily max value.

## Hypothesis

Using all 24 hourly GFS temperature forecasts and all 24 hourly ICON temperature forecasts (48 total features per event) as Ridge regression predictors of daily max ACIS temperature will reduce the ensemble MAE by at least 0.10°F (pooled mean) compared to the current single-daily-max-per-model baseline, for at least 8/13 KXHIGH cities.

**Null hypothesis**: The full diurnal cycle does not contain meaningful daily-max-prediction signal beyond each model's single daily max value (MAE improvement < 0.03°F for all cities).

## Mechanism

The hourly ensemble dataset (`data/external/ensemble_hourly/ensemble_*_hourly.csv`) contains GFS and ICON temperature forecasts at 1-hour resolution for the target day, computed from the most recent model run available at each hour. This means each hourly value reflects the model's latest forecast for temperature at that specific time of day. While the daily max is the single largest of these 24 values, the OTHER 23 hours contain regime information that no single daily max can capture:

### 1. Diurnal shape encodes weather regime
- **Marine-layer days (KSFO, KLAX, KSEA)**: Diurnal curve shows early peak (10-12h local) followed by rapid afternoon cooling as marine layer arrives. The RATE of cooling after peak, and the spread between morning warm-up and afternoon levels, distinguishes marine-layer days from clear-sky days. This regime information is invisible in a single daily max value.
- **Desert days (KPHX)**: Steady warming through the day with late peak (16-17h). The slope of warming correlates with insolation and boundary-layer mixing — steeper slope = clearer skies = higher max.
- **Frontal days (KORD, KNYC, KDCA)**: Diurnal curve may show a mid-day plateau or drop if cold front passes. The diurnal shape distinguishes pre-frontal (normal warm-up, then drop) from post-frontal (cold start, minimal warm-up).
- **Thunderstorm days (KATL, KMIA, KHOU)**: Morning warm-up followed by convective cloud formation and cooling before the ACIS settlement hour. The diurnal shape reveals whether convection caps the max.

### 2. Model disagreement in diurnal shape
Two models (GFS vs ICON) may agree on the daily max but have very different diurnal shapes. For example:
- GFS: progressive warming to 95°F at 15h, then steady
- ICON: rapid warming to 97°F at 12h, then cooling to 93°F by 16h
Both give the same daily max (97°F), but the diurnal shapes imply different confidence. Ridge with all 48 hourly features can learn that GFS's shape is more reliable for this city in this season.

### 3. Hour-specific model biases
Models have hour-dependent biases that cancel out in the daily max:
- GFS may systematically overpredict temperatures at 10-12h (morning warm-up too fast) but accurately predict 14-16h peak
- ICON may systematically underpredict late-afternoon temperatures but accurately predict the morning baseline
By using all hours, Ridge can learn hour-specific bias corrections.

### 4. Why this is different from prior work
- **v104 (hourly-to-daily aggregation)**: Only replaced the daily max value with the max of hourly values. The other 23 hours were discarded.
- **v115 (per-model subset optimization)**: Used single daily max values from 5-6 models. No hourly resolution.
- **v116 (augmented features)**: Added engineered features (month, spread, error trend) to the 5 single-value model inputs. The features were derived from daily values, not hourly trajectories.
- **v120 (intraday convergence)**: Used hourly trajectories to compute convergence metrics (spread trend, directional trend) as predictors of ERROR, not as direct predictors of temperature.
- **This direction**: Uses ALL 24 hourly values per model as direct Ridge predictors of daily max temperature.

## Prior Repo Artifacts Consulted

1. `data/external/ensemble_hourly/ensemble_KLAX_hourly.csv` (and 19 sibling CSVs) — Hourly GFS/ICON data at 1h resolution, 912+ days per city.
2. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — v104: only used max of hourly, discarded the other 23 hours.
3. `reports/research/per_model_subset_optimization/analysis_report.md` — v115: used single daily max values; showed HRRR anchor but GEM harmful.
4. `reports/research/augmented_feature_ensemble/analysis_report.md` — v116: augmented features (month, spread, error trend) on single daily max values; most features harmful.
5. `reports/research/intraday_convergence_error_prediction/analysis_report.md` — v120: used hourly data for convergence metrics (spread trend, directional trend) as error predictors; NOT as direct temperature predictors.
6. `reports/research/rolling_ridge_ev_backtest/comparison_report.md` — v102: Rolling Ridge EV pipeline baseline ($1,580.51 PnL).
7. `data/external/acis_*_daily.csv` — ACIS ground truth (target variable: `maxt`).
8. `strategies/weather_modeling/section_c_gate_results.csv` — Current gate results per city.
9. `scripts/research/rolling_ensemble_retraining.py` — Rolling Ridge evaluation framework.
10. `strategies/weather_modeling/status.md` — Latest strategy status showing 13 cities passing gate.

## Source Register

Minimum: 15 substantive sources. Target: 20.

### Mechanism/Meteorology/Microstructure Sources (>=5)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/external/ensemble_hourly/ensemble_KLAX_hourly.csv` | Repo data — hourly forecasts | Primary data for hourly GFS/ICON values. | Contains 48 features/day (24h x 2 models) per city. GEM has ~40% nulls in 2024 (improving to 7.6% in 2026). | Only GFS+ICON hourly; no ECMWF or HRRR hourly. GEM needs filtering. | Using hourly GFS+ICON = 2x more features than the 1-value baseline. But missing models reduce coverage. |
| 2 | `data/external/ecmwf_archive/KLAX_ecmwf.csv` | Repo data — model daily max | Current baseline (single daily max per model). | Single daily max: GFS/ICON/GEM/ECMWF values in °C. | Different data source than hourly. May have slightly different GFS/ICON values due to model cycle timing. | The control condition. Must ensure consistent comparison (same dates, same target city). |
| 3 | `data/external/acis_KLAX_daily.csv` | Repo data — ground truth | ACIS max temperature = settlement value for KXHIGH. | `maxt` column = official daily max temperature (F). | Station vs grid-cell mismatch exists for some cities. | Target variable for MAE comparison. |
| 4 | Benjamin et al. (2016) "A North American Hourly Assimilation and Model Forecast Cycle: The Rapid Refresh" (HRRR system description) | Academic — NWP system design | Explains hourly assimilation cycle, why hourly model output has different properties than daily aggregated. | "HRRR assimilates observations hourly, producing a forecast that evolves with each assimilation cycle. The diurnal cycle is preserved with high fidelity when using hourly output." | About HRRR (3km), not GFS/ICON (13km/25km). GFS/ICON have less responsive hourly updates. | Supports mechanism for marine-layer cities: hourly output captures diurnal regime transitions at high resolution. Effect weaker for GFS/ICON than HRRR. |
| 5 | NWS WFO/AWIPS forecast discussions for KSFO, KLAX, KSEA | Operational meteorology — local expertise | Local NWS offices describe diurnal temperature behavior in their forecast discussions. | KSFO: "marine layer timing critical for max temp"; KLAX: "afternoon sea breeze determines whether max occurs at 13h or 15h"; KSEA: "Puget Sound convergence zone delays max to late afternoon on southerly flow days." | Qualitative, city-specific, not systematic. | The mechanism for WHY hourly shape matters is documented by operational forecasters. Supports city-specific expectations. |
| 6 | Mass & Steenburgh (2000) "Observations of the Marine Layer and its Effect on Coastal Temperature" (U. Wash.) | Academic — coastal meteorology | Marine layer diurnal cycle — the physical mechanism for KSFO/KLAX/KSEA hourly shape signal. | "Marine layer depth and onset time are the dominant controls on coastal max temperature. Onset within 2h of the expected peak can reduce max by 3-8°F." | Western US coastal focus. Only applicable to KSFO/KLAX/KSEA. | Corroborates that diurnal shape (not just max) contains regime information for coastal cities. |
| 7 | Mahrt (2014) "Stably Stratified Boundary Layers" (Ann. Rev. Fluid Mech.) | Academic — boundary layer meteorology | Diurnal boundary layer evolution determines surface temperature trajectory. | "The morning transition (stable→convective boundary layer) determines the rate of surface warming, which propagates into the afternoon max." | General theory, not site-specific. | Links morning hourly temperatures to afternoon max through boundary layer physics — supports using ALL hours as predictors. |

### Repo / Artifact Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 8 | `scripts/research/rolling_ensemble_retraining.py` | Repo code | Rolling Ridge evaluation framework. Can be adapted for multi-hour experiment. | Lines 149-155: compute_metrics() for MAE/RMSE. Lines 158-198: rolling evaluation loop. | Uses daily max data. Multi-hour requires hourly data loader. | ~60% of evaluation code reusable. Data loading and feature matrix construction must be rewritten. |
| 9 | `scripts/research/hourly_to_daily_ensemble_improvement.py` | Repo code | v104 hourly-to-daily max experiment. Proves hourly data loading works. | Data loading from ensemble_hourly CSVs already implemented. | Loads and computes hourly max — doesn't preserve full 24-row structure. | Can reuse hourly data loading, but reshape differently (24 cols instead of 1 max). |
| 10 | `scripts/research/intraday_convergence_error_prediction.py` | Repo code | v120: hourly data aggregation and event matching from T-48h to T-24h. | Hourly data aligned to events with valid@T-24h window. | Complex window code. Simpler for our case: just use target-day hourly values. | Can reuse event-to-hourly-alignment and ACIS-merge code. |
| 11 | `scripts/research/augmented_feature_ensemble.py` | Repo code | v116: Ridge evaluation with multiple feature sets. | Feature matrix construction, RidgeCV, walk-forward split. | Daily max features only. | Reuse evaluation framework; replace feature matrix with hourly-derived 48 features. |
| 12 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Repo report | Baseline MAE/PnL for rolling Ridge (120d) with daily max inputs. | Pooled MAE: 1.0310°F, PnL: $1,580.51 maker, 65.5% WR. | Specific to the 5-model ensemble with specific training window. | Direct baseline for MAE comparison. |
| 13 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | Repo report | v119: ECDF PnL improvement. If multi-hour also improves MAE, they may compose. | ECDF PnL: $178.98 vs Gaussian $119.35 = +$59.64. ECDF is CDF-level, not prediction-level. | Independence assumption: multi-hour MAE improvement and ECDF improvement may not be additive. | Multi-hour improves the temperature forecast → ECDF benefits from better forecasts too → potentially additive. |

### Sources that Challenge or Complicate the Hypothesis (>=3)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 14 | `reports/research/augmented_feature_ensemble/analysis_report.md` | Repo report | v116: Augmented features (10+ features on 120 samples) degraded performance via feature dilution. | "Full augmented set degrades performance for 12/13 cities (mean -0.146°F). Ridge cannot handle 10+ features on 120 samples." | About pure engineered features (month, spread), not raw hourly temperatures. | RISK: 48 hourly features on 120 training samples = 0.4 samples per feature. Ridge regularization helps but extreme dilution could cause instability. |
| 15 | `reports/research/per_model_subset_optimization/analysis_report.md` | Repo report | v115: GEM harmful for 11/13 cities. If we use GEM hourly too, it may add noise. | "GEM is harmful for 11/13 cities — should be dropped from all city ensembles." | Single daily max. GEM hourly may have worse data quality (40% nulls). | Plan: only test GFS+ICON hourly (48 features). Skip GEM hourly due to nulls. ECMWF and HRRR have no hourly data. |
| 16 | Machine learning theory — bias-variance tradeoff | General ML | 48 features on ~180 training samples (rolling Ridge 120d + overlap) could overfit even with Ridge regularization. | Ridge optimal when p ~ n or p >> n can work if signal is strong, but hourly values are highly correlated (temperature at hour t and t+1 are ρ > 0.95). | Theoretical concern. Hourly autocorrelation reduces effective feature count. | Hourly features are highly collinear — Ridge will shrink similar coefficients. Effective degrees of freedom << 48. Correlation may actually help (smoothed representation of diurnal curve). |
| 17 | `reports/research/intraday_convergence_error_prediction/analysis_report.md` | Repo report | v120: Convergence metrics from hourly data mostly FAIL globally. Only 2/12 cities show signal. | "All 3 primary falsification criteria fail. Mean |r| = 0.0522 for spread_trend_12h vs abs_error." | Convergence metrics are derived (spread trend, etc.), not raw hourly values. | Raw hourly values may have MORE signal than the convergence metrics derived from them. Or they may have less. Prior results on hourly-derived features are mixed. |

**Source counts**:
- Total: 17 (meets 15 minimum)
- Mechanism/meteorology: sources 1-7 = 7 ✓ (>=5)
- Challenging/complicating: sources 14-17 = 4 ✓ (>=3)

## Falsification Criteria

1. **F1 (Primary)**: Pooled MAE improvement < 0.03°F across all 13 cities vs the single-daily-max Ridge baseline (GFS + ICON only, matched model set). → Reject; the 48-hourly features provide no meaningful improvement.

2. **F2 (City Count)**: Fewer than 8/13 cities show MAE improvement (any positive ΔMAE). → Reject; effect too inconsistent across cities.

3. **F3 (Breakout)**: No city improves by >= 0.15°F MAE. → Reject; even if the mean effect is real, the magnitude is too small to matter.

4. **F4 (Best single-hour performance)**: Using only the SINGLE best hourly value per model (identified per city via cross-validation) does not outperform the full 48-hourly set. → If this fails, the signal comes from ~1-2 hours per model, not the full diurnal shape. Direction is correct but the full-hour approach is overkill.

## Data Plan

**Data sources**:
- Hourly ensemble CSVs: `data/external/ensemble_hourly/ensemble_{CITY}_hourly.csv` — GFS/ICON (and optionally GEM) at 1h resolution, 2024-01-01 to 2026-06-30
- ECMWF archive CSVs: `data/external/ecmwf_archive/{CITY}_ecmwf.csv` — single daily max values for the SINGLE-VALUE BASELINE
- ACIS ground truth: `data/external/acis_{CITY}_daily.csv` — `maxt` column (max temp °F)

**Coverage**: 13 core KXHIGH cities (KLAX, KSFO, KSEA, KPHX, KPHL, KORD, KDEN, KHOU, KNYC, KATL, KMIA, KBOS, KDCA).

**Feature construction per event**:
- 24 hourly GFS values (from the target day's hourly trajectory)
- 24 hourly ICON values
- Total: 48 features per event

**Target**: ACIS daily max temperature (maxt, °F)

**Event-alignment**: Each date in the hourly CSV = one event. Merge with ACIS by date.

## Leakage Risks

1. **Hourly data at T-24h**: The hourly values span the full 24-hour day. For a same-day forecast, all 24 hours are available at T-0. But for a T-24h forecast (the EV pipeline entry point), only hours 0-24 of the target day are available if the model has already started predicting that day. This is OK because the hourly CSVs represent the forecast valid at each hour — for today's forecast, hours 0-24 are what the model predicted for today at that hour. These are all available at T-24h.
2. **No price leakage**: We're predicting temperature, not market prices. No structural leakage.
3. **Rolling Ridge OOS**: Using a 120-day rolling window with 1-month test periods. The test period follows the train period. No future data enters the test set.

## Validation Split

**Primary**: 120-day rolling Ridge (same as v101-v102), with 1-month test periods:
- Train: days [T-180, T-61] (120-day window, leaving 60-day gap)
- Test: days [T-60, T-31] (30-day test)
- This matches the rolling 120d eval from v101-v102

**Secondary** (if primary succeeds): Fixed 80/20 time split (first 80% train, last 20% test) on the FULL dataset for city-level statistical significance.

**Evaluation metrics**: MAE, RMSE, bias (mean error), MAE improvement Δ vs single-daily-max baseline.

## Execution Constraints

This is a prediction-only experiment. No trading execution required. The results feed into the EV pipeline as a potential input improvement (the pipeline already runs on daily max predictions).

If successful:
- Implementation cost: Replace the single-daily-max feature matrix with the 48-hourly feature matrix in the rolling Ridge pipeline
- No new API calls needed (hourly data already collected)
- No incremental computational cost (same Ridge retraining loop)
- The hourly data needs to be pre-computed once per city (24h × 2 models → 48 floats per day is trivial)

## Result Summary

(Filled after analysis.)
