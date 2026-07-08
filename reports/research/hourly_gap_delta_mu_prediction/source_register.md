# Source Register: Hourly-Gap delta_mu Prediction

## Source Count
- **Mechanism/meteorology sources**: 6
- **Market/settlement sources**: 4
- **Challenging/complicating sources**: 5
- **Total**: 15 (meets New Direction minimum of 15)
- **Challenging sources**: 5 (exceeds minimum 3)

## Mechanism/Meteorology Sources (6)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` | Repo artifact | Foundational: documents the hourly vs supplied gap existence and magnitude | Mean \|diff\|: GFS 1.244°F, ICON 0.864°F. Std of diff ranges from 1.19°F (KMIA) to 4.11°F (KDEN) | Only tested 12 KXHIGH cities, not LOWT/min-temp | The gap exists and is large enough to matter. KDEN's high variance (4.11°F) suggests strongest signal potential for Denver |
| 2 | `reports/research/hourly_to_daily_ensemble_improvement/hourly_vs_supplied_daily_max_comparison.csv` | Data artifact | Per-city per-model gap statistics over 912 days | Per-city GFS gap ranges from KHOU +0.10°F (nearly zero) to KDEN -1.81°F (large negative bias). GFS std ranges from KMIA 1.19°F to KDEN 4.11°F | Computed from ensemble_hourly and ecmwf_archive — both are third-party aggregated data | The gap is city-specific. KMIA's tiny gap suggests no delta_mu signal from hourly gap. KDEN's huge gap suggests strongest signal |
| 3 | `data/external/ensemble_hourly/` | Data source | Hourly GFS/ICON/GEM forecasts for 20 cities, 2024-2026 | Every hour has temp_gfs_seamless_f, temp_icon_global_f, temp_gem_global_f for all 20 KXHIGH stations | Hourly data is from Open-Meteo historical API; GEM has significant gaps (null for many hours) | Feature construction: daily min/max/mean of each model's hourly temps. GEM gaps may require care |
| 4 | `data/external/ecmwf_archive/` | Data source | Model-supplied daily max temps from ECMWF archive | Per-city per-date daily max temps for GFS/ICON/GEM/ECMWF in Celsius | These are model-supplied daily max, not derived from hourly; source is Open-Meteo historical API | The "supplied" values against which hourly-derived values are compared |
| 5 | NWS riprap page on daily max/min reporting | External reference | Understanding what "daily max" means in NWP output | NWP models report daily max as the maximum of the forecast hour-by-hour temperatures within the valid day, post-processed through a diagnostic | General NWS operational description | Provides context: the model-supplied daily max should be max of hourly — if it isn't, the discrepancy is a model artifact worth understanding |
| 6 | Mass, C. et al. (2002). "Does increasing horizontal resolution produce more skillful forecasts?" BAMS | External academic | Explains why model-supplied daily max may differ from max of hourly values | Coarser models use mean orography and simplified PBL schemes that smooth diurnal max. Finer resolution captures localized peaks better | 2002 paper; modern models have improved but the fundamental smoothing artifact remains | The gap is partly a resolution artifact. GFS at 13km smooths localized temperature maxima |

## Market/Mechanism Sources (4)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 7 | `reports/research/ensemble_to_market_error_transfer/analysis_report.md` | Repo artifact | Prior delta_mu prediction attempt using error persistence features | XGBoost achieves R²=+0.505 for KLAX, but pooled PnL +$38 across 9 cities. Temporal features (lagged errors, error streaks) have signal but it's weak | Only 60-149 events per city; KLAX out-performer may be lucky | Tests DIFFERENT features (hourly gap) on the SAME delta_mu target. If hourly gap adds orthogonal signal, combined model could be stronger |
| 8 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Data source | Market prices + ground truth for KXHIGH | 19,507 rows, 13 cities, Jan-Jun 2026. Columns: city, event_date, bracket_ticker, strike_type, floor_strike, cap_strike, t24h_yes_bid, t24h_yes_ask, t24h_midpoint, actual_temp, result | T-24h snapshots may be approximate (hours_from_target may vary) | This is the target data: mu_k computed from bracket prices, actual_temp from ACIS ground truth |
| 9 | `reports/research/mu_k_estimation_improvement/analysis_report.md` | Repo artifact | Best method for estimating mu_k from bracket prices | Probability-weighted mean beats alternatives: 1.6% MAE reduction vs midpoint baseline | Validated on KXHIGH max-temp only | Use pw_mean mu_k as the target variable for delta_mu |
| 10 | `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` | Repo artifact | EV pipeline methodology and Section C gate validation | EV pipeline: +$162.33 maker, 13/13 cities pass Section C gate | Backtest may not capture real-time execution constraints | Context: the market IS sometimes wrong, and the ensemble beats it. The hourly gap may help predict when the market is MOST wrong |

## Challenging/Complicating Sources (5)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 11 | `reports/research/ensemble_to_market_error_transfer/delta_mu_prediction_results.csv` | Data artifact | Prior delta_mu prediction results per city per model | Best model (XGBoost) achieves mean R²=-0.053, max R²=+0.505 (KLAX). 5/9 cities positive R², 4 negative | Small sample; results may not be robust | The bar is high: prior work found delta_mu hard to predict. If hourly gap doesn't improve R², the hypothesis is falsified |
| 12 | KHOU hourly gap data (from hourly_vs_supplied_daily_max_comparison.csv) | Data point | KHOU has the smallest GFS mean absolute gap (0.10°F) — nearly zero | KHOU: GFS hourly_mean=81.47°F, GFS supplied_mean=81.37°F, mean_diff=+0.10°F, std=2.35°F | Single city data point | Not all cities have a meaningful gap. KHOU's gap is nearly zero — the hourly gap feature will have no predictive power there |
| 13 | KDEN hourly gap data (from hourly_vs_supplied_daily_max_comparison.csv) | Data point | KDEN has the largest GFS gap (mean -1.81°F, std 4.11°F) | KDEN: GFS hourly_mean=65.90°F, GFS supplied_mean=67.71°F, mean_diff=-1.81°F, std=4.11°F | Large std means the gap is noisy — signal:noise may be low | If the hypothesis works anywhere, it should work for KDEN (largest gap) |
| 14 | KSFO hourly gap (from hourly_vs_supplied_daily_max_comparison.csv) | Data point | KSFO has moderate gap but v106 found hourly-derived temps DID NOT improve ensemble MAE | KSFO: hourly MAE was WORSE than supplied (Δ=-0.040°F, p=0.93) | Reversal of expected direction | If hourly-derived temps are WORSE for KSFO, the hourly gap feature for KSFO may be counterproductive |
| 15 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Repo artifact | Rolling Ridge EV pipeline: +$1,580.51 maker | Rolling Ridge beats static by +$83.03 (+5.5%) | Backtest assumptions may not hold live | Context: the EV pipeline is the most validated strategy. delta_mu prediction is a potential overlay that could improve it further |
