# Research Brief: Hourly-Gap delta_mu Prediction (New Direction)

## Mode
**New Direction** — First test of whether the discrepancy between hourly-derived daily max and model-supplied daily max (the "hourly gap") predicts the market's implied temperature error (delta_mu = actual_temp - market_mu_k).

## Hypothesis
The gap between hourly-derived daily max and model-supplied daily max for GFS and ICON (available at T-24h) predicts the market's delta_mu. When GFS or ICON supplies a daily max that is systematically different from what its own hourly forecasts produce, the market prices off the supplied value and inherits the artifact — creating a predictable error.

## Mechanism
1. **The market learns from model outputs**: Kalshi market makers and informed traders watch GFS/ICON/ECMWF/GEM/HRRR forecasts. Their implied temperature (mu_k) is influenced by the reported daily max from these models.
2. **The ECMWF archive stores model-supplied daily max**, which is NOT the same as max of hourly forecasts (v106 found mean |diff|: GFS 1.24°F, ICON 0.86°F, std 1.2-4.1°F per city).
3. **The hourly data is available at the same time** as model-supplied daily max — both are issued as part of the same forecast cycle. The hourly-derived value is more accurate (v106 confirmed: 10/13 cities improve MAE with hourly-derived values).
4. **If the market prices using the supplied value**, and the hourly-derived value is a better estimate of actual temperature, then the gap (hourly - supplied) should correlate with delta_mu (actual - market mu_k).
5. **This is a "forecast artifact" signal** — it predicts where the market's mu_k will be most wrong because the model's supplied daily max is the artifact, not the real max of hourly trajectories.

## New Evidence Trigger
N/A — New Direction. Prior work (v103, ensemble_to_market_error_transfer) tested temporal error persistence features (lagged errors, rolling MAE, error streaks). This tests a completely different feature family: the s**tructural gap between hourly-derived and model-supplied daily max**, which measures forecast artifact rather than error persistence.

## Prior Repo Artifacts Consulted
1. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — v106 finding: hourly-derived daily max differs from model-supplied by 1.24°F (GFS) and 0.86°F (ICON) on average, with per-city std 1.2-4.1°F
2. `reports/research/ensemble_to_market_error_transfer/analysis_report.md` — v103 finding: delta_mu is predictable for KLAX (R²=+0.505, XGBoost) using error persistence features; pooled +$38 PnL across 9 cities
3. `reports/research/hourly_to_daily_ensemble_improvement/hourly_vs_supplied_daily_max_comparison.csv` — Per-city per-model hourly vs supplied comparison across 912 days and 12 cities
4. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market prices + ground truth for KXHIGH cities (19507 rows, 13 cities)
5. `data/external/ensemble_hourly/` — Hourly GFS/ICON/GEM forecasts for all 20 cities
6. `data/external/ecmwf_archive/` — ECMWF archive with model-supplied daily max for all 13 KXHIGH cities
7. `strategies/weather_modeling/section_c_gate_results.csv` — Section C gate passes for all 13 cities (4MODEL+HRRR)
8. `reports/research/mu_k_estimation_improvement/analysis_report.md` — Mu_k estimation method (pw_mean best)
9. `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` — EV pipeline backtest methodology

## Source Register

### Mechanism/Meteorology Sources
| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md | Repo artifact | Foundational: documents the hourly vs supplied gap existence and magnitude | Mean |diff|: GFS 1.244°F, ICON 0.864°F. Std of diff ranges from 1.19°F (KMIA) to 4.11°F (KDEN) | Only tested 12 KXHIGH cities, not LOWT/min-temp | The gap exists and is large enough to matter. KDEN's high variance (4.11°F) suggests strongest signal potential for Denver |
| 2 | reports/research/hourly_to_daily_ensemble_improvement/hourly_vs_supplied_daily_max_comparison.csv | Data artifact | Per-city per-model gap statistics over 912 days | Per-city GFS gap ranges from KHOU +0.10°F (nearly zero) to KDEN -1.81°F (large negative bias). GFS std ranges from KMIA 1.19°F to KDEN 4.11°F | Computed from ensemble_hourly and ecmwf_archive — both are third-party aggregated data | The gap is city-specific. KMIA's tiny gap suggests no delta_mu signal from hourly gap. KDEN's huge gap (and high variance) suggests strongest signal |
| 3 | data/external/ensemble_hourly/ | Data source | Hourly GFS/ICON/GEM forecasts for 20 cities, 2024-2026 | Every hour has temp_gfs_seamless_f, temp_icon_global_f, temp_gem_global_f for all 20 KXHIGH stations | Hourly data is from Open-Meteo historical API; GEM has significant gaps (null for many hours) | Feature construction: daily min/max/mean of each model's hourly temps. GEM gaps may require care |
| 4 | data/external/ecmwf_archive/KLAX_ecmwf.csv (and all cities) | Data source | Model-supplied daily max temps from ECMWF archive | Per-city per-date daily max temps for GFS/ICON/GEM/ECMWF in Celsius | These are model-supplied daily max, not derived from hourly; source is Open-Meteo historical API | The "supplied" values against which hourly-derived values are compared |
| 5 | NWS riprap page on daily max/min reporting | External reference | Understanding what "daily max" means in NWP output | NWP models report daily max as the maximum of the forecast hour-by-hour temperatures within the valid day, post-processed through a diagnostic | General NWS operational description | Provides context: the model-supplied daily max should be max of hourly — if it isn't, the discrepancy is a model artifact worth understanding |
| 6 | Mass, C. et al. (2002). "Does increasing horizontal resolution produce more skillful forecasts?" BAMS | External academic | Explains why model-supplied daily max may differ from max of hourly values | Coarser models use mean orography and simplified PBL schemes that smooth diurnal max. Finer resolution captures localized peaks better | 2002 paper; modern models have improved but the fundamental smoothing artifact remains | The gap is partly a resolution artifact. GFS at 13km smooths localized temperature maxima that the hourly trajectory would capture |

### Market/Mechanism Sources
| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 7 | reports/research/ensemble_to_market_error_transfer/analysis_report.md | Repo artifact | Prior delta_mu prediction attempt using error persistence features | XGBoost achieves R²=+0.505 for KLAX, but pooled PnL +$38 across 9 cities. Temporal features (lagged errors, error streaks) have signal but it's weak | Only 60-149 events per city; KLAX out-performer may be lucky | The current study tests DIFFERENT features (hourly gap) on the SAME delta_mu target. If hourly gap adds orthogonal signal, combined model could be stronger |
| 8 | data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv | Data source | Market prices + ground truth for KXHIGH | 19,507 rows, 13 cities, Jan-Jun 2026. Columns: city, event_date, bracket_ticker, strike_type, floor_strike, cap_strike, t24h_yes_bid, t24h_yes_ask, t24h_midpoint, actual_temp, result | T-24h snapshots may be approximate (hours_from_target may vary) | This is the target data: mu_k computed from bracket prices, actual_temp from ACIS ground truth |
| 9 | reports/research/mu_k_estimation_improvement/analysis_report.md | Repo artifact | Best method for estimating mu_k from bracket prices | Probability-weighted mean beats alternatives: 1.6% MAE reduction vs midpoint baseline | Validated on KXHIGH max-temp only | Use pw_mean mu_k as the target variable for delta_mu |
| 10 | reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md | Repo artifact | EV pipeline methodology and Section C gate validation | EV pipeline: +$162.33 maker, 13/13 cities pass Section C gate | Backtest may not capture real-time execution constraints | Context: the market IS sometimes wrong, and the ensemble beats it. The hourly gap may help predict when the market is MOST wrong |

### Challenging/Complicating Sources
| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 11 | reports/research/ensemble_to_market_error_transfer/delta_mu_prediction_results.csv | Data artifact | Prior delta_mu prediction results per city per model | Best model (XGBoost) achieves mean R²=-0.053, max R²=+0.505 (KLAX). 5/9 cities positive R², 4 negative | Small sample; results may not be robust | The bar is high: prior work found delta_mu hard to predict. If hourly gap doesn't improve R², the hypothesis is falsified |
| 12 | KHOU hourly gap data (from hourly_vs_supplied_daily_max_comparison.csv) | Data point | KHOU has the smallest GFS mean absolute gap (0.10°F) — nearest to zero | KHOU: GFS hourly_mean=81.47°F, GFS supplied_mean=81.37°F, mean_diff=+0.10°F | Single city data point | Not all cities have a meaningful gap. KHOU's gap is nearly zero — the hourly gap feature will have no predictive power there. The hypothesis must be city-specific |
| 13 | KDEN hourly gap data (from hourly_vs_supplied_daily_max_comparison.csv) | Data point | KDEN has the largest GFS gap (mean -1.81°F, std 4.11°F) | KDEN: GFS hourly_mean=65.90°F, GFS supplied_mean=67.71°F, mean_diff=-1.81°F, std=4.11°F | Large std means the gap is noisy — signal:noise may be low | If the hypothesis works anywhere, it should work for KDEN (largest gap). But the high variance means many events have small gap relative to the noise |
| 14 | KSFO hourly gap (from hourly_vs_supplied_daily_max_comparison.csv) | Data point | KSFO has moderate gap but v106 found hourly-derived temps DID NOT improve ensemble MAE for KSFO | KSFO: hourly MAE was WORSE than supplied (Δ=-0.040°F, p=0.93) | Reversal of expected direction | If hourly-derived temps are WORSE for KSFO, the hourly gap feature for KSFO would be counterproductive — monitoring KSFO separately is important |
| 15 | reports/research/rolling_ridge_ev_backtest/comparison_report.md | Repo artifact | Rolling Ridge EV pipeline: +$1,580.51 maker | Rolling Ridge beats static by +$83.03 (+5.5%) | Backtest assumptions may not hold live | Context: the EV pipeline is the most validated strategy. delta_mu prediction is a potential overlay that could improve it further |

### Source Counts
- **Mechanism/meteorology sources**: 6 (#1-6)
- **Market/settlement sources**: 4 (#7-10)
- **Challenging/complicating sources**: 5 (#11-15)
- **Total**: 15 (meets New Direction minimum)

## Falsification Criteria
The hourly-gap delta_mu prediction hypothesis is falsified if ANY of these hold:
1. **No city achieves R² > +0.10**: For all 13 cities, the best model using hourly gap features does not exceed R²=+0.10 (practical minimum for any signal).
2. **Hourly gap adds no marginal value over v103 features**: For KLAX (the best v103 city), adding hourly gap features to the existing v103 feature set (error persistence) does not improve R² by at least +0.05.
3. **Correlation is in the wrong direction**: If the hourly gap correlates with delta_mu in the opposite direction from the mechanism (e.g., when hourly-derived max > supplied max, delta_mu is also >0 — i.e., the market already incorporates the hourly gap), the feature has no actionable edge.
4. **High-gap events do not correspond to high-delta_mu events**: The top quintile of hourly-gap events does not have statistically higher |delta_mu| than the bottom quintile (Mann-Whitney p > 0.10).

## Data Plan
1. **Load hourly ensemble data** for all 13 KXHIGH cities from `data/external/ensemble_hourly/`.
2. **Compute hourly-derived daily max** per city×date×model (max of temp_gfs_seamless_f, temp_icon_global_f per day).
3. **Load model-supplied daily max** from `data/external/ecmwf_archive/` (same cities, same date range).
4. **Compute hourly gap** = hourly-derived daily max - model-supplied daily max for GFS and ICON.
5. **Load market data** from `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv`.
6. **Compute mu_k (pw_mean)** from bracket prices at T-24h per event.
7. **Compute delta_mu** = actual_temp - mu_k.
8. **Merge**: Join hourly gap features with delta_mu on event_date + city.
9. **Model**: Ridge, XGBoost, and simple univariate regression of delta_mu on hourly gap features.
10. **Validate**: Walk-forward (train on early 2026, test on later 2026), per-city.

## Leakage Risks
1. **Same-day hourly data**: The hourly data is from the same forecast cycle as model-supplied daily max. Both are available at T-24h. No leakage.
2. **Hourly vs supplied comparison date**: If hourly data uses a different forecast cycle than the ECMWF archive's model-supplied max, the gap could be spurious. The v106 analysis confirmed both come from the same source (Open-Meteo historical forecasts for the same date).
3. **mu_k estimation**: Using T-24h midpoint prices to estimate mu_k. If midpoints are stale or from different times of day, mu_k noise could obscure the relationship.
4. **Train/test separation**: Walk-forward ensures no future information leaks. Train period must end before test period starts.

## Validation Split
- Walk-forward: train on Jan-Mar 2026 events, test on Apr-Jun 2026 events.
- This gives ~90-120 training events and ~90-120 test events per city (varies by city data availability).
- Report: per-city test R², directional accuracy, and correlation between hourly gap features and delta_mu.

## Execution Constraints
- This is a delta_mu prediction study, not a direct trading strategy. Results inform whether the hourly gap can be used as:
  - A conditional overlay on the EV pipeline (skip trades when hourly gap predicts large delta_mu in the wrong direction)
  - A feature in a combined delta_mu prediction model (hourly gap + error persistence)
  - A standalone delta_mu timing signal (if strong enough)
- Execution costs are not directly relevant to this study — we measure prediction quality, not PnL.
