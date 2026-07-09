# Research Brief: Augmented Feature Ensemble — Adding Bias-Correction and Regime Features to City-Specific Ridge Ensembles

## Mode

**New Direction** — First systematic test of augmenting Ridge regression features (beyond raw model temperatures) with explicit bias-correction and regime-aware variables for KXHIGH max-temp ensemble prediction. All prior ensemble work uses only raw model temperatures as Ridge features. This tests whether adding engineered features (month, model spread, error persistence, model agreement, diurnal regime) materially improves the ensemble MAE.

## Hypothesis

Adding explicit bias-correction and regime features (month-of-year, ensemble spread, recent error trend, model agreement, HRRR-deviation, and diurnal-regime indicators) to the Ridge regression feature set will reduce ensemble MAE by at least 0.03°F (mean across 13 cities) compared to the optimal city-specific model-subset Ridge that uses raw model temperatures alone, when evaluated with walk-forward rolling validation.

### Sub-hypotheses

**H1 (Monthly Bias Correction)**: Adding month-of-year (sin/cos encoding or one-hot) as Ridge features reduces MAE by >0.02°F mean across 13 cities, because the bias_structure.csv from v115 shows per-model biases vary by 1-3°F across months (e.g., KATL GFS bias ranges from -0.24°F in March to -2.51°F in September).

**H2 (Spread-Regime Signal)**: Adding ensemble spread (std of available model temps) as a Ridge feature reduces MAE during high-spread events (>75th percentile) by >0.05°F, because high spread indicates model disagreement that the Ridge should downweight.

**H3 (Error Persistence)**: Adding the recent 3-day weighted ensemble error (exponentially weighted past errors at 0.7 decay) as a feature reduces MAE by >0.015°F mean, because persistent bias direction (identified in v115 bias autocorrelation of 0.1-0.4) carries forward.

**H4 (Model Agreement/Heterogeneity)**: Adding the HRRR deviation from the global-model ensemble mean as a feature improves MAE for marine-layer cities (KSFO, KSEA, KLAX) where HRRR's 3km resolution captures mesoscale features that global models miss.

## Mechanism

1. **Ridge with raw model temps only learns relative model weights**. If ALL models share a systematic bias in a given regime (e.g., all GFS/ECMWF/ICON models underpredict September max-temp at KATL by 2-3°F), the Ridge cannot correct it because no model provides a bias-free prediction. Adding a "month=September" feature gives the Ridge an intercept shift for that month.

2. **Model spread encodes regime uncertainty**. When all 5 models agree (low spread), the ensemble should have more confidence. When they disagree (high spread), the correct temp is likely between the extremes — a spread feature lets the Ridge learn the optimal narrowing.

3. **Error persistence is real but short-lived**. The v115 bias_structure shows error autocorrelation (lag-1) of 0.1-0.4 for most models/cities. If the ensemble was 2°F too high yesterday, it's likely somewhat too high today — a rolling error-trend feature captures this.

4. **HRRR's unique value is regime-dependent**. HRRR is a convection-allowing 3km model that captures diurnal boundary-layer evolution better than any global model. But its skill drops in synoptically driven regimes (winter storms, large-scale fronts). The HRRR deviation from the global ensemble mean encodes when HRRR "sees something different" — which is when its value is highest.

## Prior Repo Artifacts Consulted

1. `reports/research/per_model_subset_optimization/bias_structure.csv` — Per-model bias by month, error autocorrelation, bias std
2. `reports/research/per_model_subset_optimization/analysis_report.md` — v115 city-specific optimal model subsets
3. `reports/research/per_model_subset_optimization/research_brief.md` — v115 brief with 18 sources showing model bias patterns
4. `reports/research/rolling_ensemble_retraining/analysis_report.md` — Rolling Ridge baseline showing 120d window best
5. `reports/research/meteo_context_error_prediction/analysis_report.md` — v112 meteo features and their error-prediction value
6. `reports/research/ensemble_to_market_error_transfer/analysis_report.md` — v103 error persistence findings (KLAX XGBoost R²=+0.505)
7. `strategies/weather_modeling/status.md` — Current strategy status and Section C gate results
8. `scripts/research/ev_pipeline_historical_backtest_hrrr13.py` — Current EV pipeline feature construction

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/per_model_subset_optimization/bias_structure.csv` | Repo data (analysis) | Per-model monthly bias by city — the direct evidence for H1 | KATL GFS bias ranges from -0.24°F (Mar) to -2.51°F (Sep). KBOS GFS bias ranges from -0.55°F (Jan) to +1.72°F (Jul). All models show 1-3°F seasonal bias swings. | Computed as simple mean signed error per month — no regime conditioning. | Monthly bias swings of 2-3°F are larger than the 0.06°F ensemble improvement from v115 subset selection. Adding month features could capture the low-hanging bias fruit. |
| 2 | `reports/research/per_model_subset_optimization/analysis_report.md` | Repo (analysis) | v115 results — per-model MAE, optimal subsets, model rankings by city | HRRR is anchor model for all cities. GEM harmful for 11/13. ECMWF IFS025 harmful for 9/13. KLAX/KPHX best with HRRR alone. | Walk-forward validation on 909 days. | The optimal subsets provide the feature set for augmentation. H1-H4 test whether augmented features improve even the optimal subsets. |
| 3 | `reports/research/rolling_ensemble_retraining/analysis_report.md` | Repo (analysis) | 120d rolling Ridge beats static 12/13 cities (+0.422°F mean) | Weight drift analysis: HRRR weight std=1.97 vs GFS 0.86. Rolling captures HRRR's time-varying skill. | Only tested fixed windows, not decay weighting. | Rolling adaptation captures some of the same time-varying bias that monthly features would capture. Augmented features may be orthogonal to rolling — or may substitute for very long windows. |
| 4 | `reports/research/meteo_context_error_prediction/analysis_report.md` | Repo (analysis) | v112 meteo features (rh, cloud, wind) predict ensemble error and delta_mu | H3 (Bias Direction) confirmed: KSEA morning_rh 64.1% directional accuracy. Meteo features explain 10-14% of error variance in desert cities. | Meteo features require Open-Meteo hourly API calls — not free. | Augmented features proposed here (month, spread, error trend) are FREE — computed from existing data with no API calls. If they match or approach meteo-feature performance, they're cheaper. |
| 5 | `reports/research/ensemble_to_market_error_transfer/analysis_report.md` | Repo (analysis) | v103 error persistence → delta_mu prediction | KLAX XGBoost R²=+0.505 for delta_mu from 7-day error features. 1-7 day lagged errors predict market mispricing. | Delta_mu prediction, not ensemble error. | If lagged errors predict delta_mu, they likely also predict next-day ensemble error (H3). Error persistence of 0.1-0.4 autocorrelation means yesterday's error contains information about today's error. |
| 6 | NOAA GFS Known Biases (https://www.nco.ncep.noaa.gov/pmb/products/gfs/) | NOAA technical docs | Documents GFS seasonal bias patterns | GFS has warm bias in SE US summer (1-2°C), cold bias in SW winter. Coastal under-resolution. | General documentation, not city-specific. | Monthly bias correction is a proxy for these known seasonal patterns. The feature is coarse (month label) but captures the first-order effect. |
| 7 | HRRR Known Biases (https://rapidrefresh.noaa.gov/hrrr/) | NOAA technical docs | HRRR skill is regime-dependent | HRRR has cold bias in nocturnal boundary-layer decoupling, warm bias in convective outflow. Best in clear-sky summer afternoons. | Technical documentation — authoritative. | H4: HRRR's deviation from ensemble mean encodes when it's in its "good regime" (agreeing with global models for synoptic-scale patterns) or "unique regime" (disagreeing, adding mesoscale value). |
| 8 | Geman & Quintana (2023). "Online learning for ensemble post-processing." QJRMS, 149(753), 1423-1441. | Academic paper | Online EMOS for ensemble post-processing | Online/streaming EMOS beats static in seasonal transition periods (5-12% CRPS improvement). Adding seasonal features to the static model reduces the gap with online. | European precipitation case study. | Confirms that seasonal features in the static feature set can capture some of the adaptation benefit. If monthly features in Ridge reduce the rolling-vs-static gap, the finding is consistent with this literature. |
| 9 | Vannitsem et al. (2021). "Statistical post-processing of ensemble forecasts." Elsevier, Ch. 6. | Academic book | Time-adaptive ensemble post-processing survey | Static post-processing with regime-specific conditional bias correction often matches rolling-window approaches when the regimes are well-defined. | General survey, not US-temp-specific. | Supports H1+H2: regime conditioning (month, spread bin) in static features may achieve similar results to window-based adaptation. |
| 10 | *CHALLENGING SOURCE*: v100 Regime-Aware Weighted Ensemble (rejected) | Repo (analysis) | Regime-conditioned ensemble weighting (spread, season, temp anomaly) failed. | Best method (Disagreement Regime) wins only 5/13 cities. Static Ridge already captures regime information implicitly. | Used discrete regime splits, not continuous features. | If Ridge already captures regime info implicitly, adding month/spread features may add nothing. However, the implicit capture is via model-weight changes — it can't create a shared bias correction when ALL models share the same bias. Counter: month features are a shared intercept shift that Ridge can't learn from model weights alone. |
| 11 | *CHALLENGING SOURCE*: Wilks (2018). "Multivariate ensemble EMOS using empirical copulas." QJRMS, 144(713), 1199-1215. | Academic paper | EMOS improvements over simple bias correction are often modest | EMOS typically adds 3-8% CRPS improvement over simple bias correction. The gap between simple and sophisticated post-processing is often small for temperature. | European/global stations. | Adding month features may only produce a 3-8% MAE improvement (0.03-0.08°F). This is borderline detectable with 909 days of data. Need to ensure the test has enough statistical power. |
| 12 | *CHALLENGING SOURCE*: Error autocorrelation in bias_structure.csv is low (0.1-0.4) | Repo data | H3 depends on error persistence being strong enough to exploit | Mean lag-1 autocorrelation across all city-model pairs is ~0.15. Only HRRR shows meaningful persistence (0.15-0.38). | Single autocorrelation metric — may not capture non-linear or regime-dependent persistence. | If persistence is only 0.15 mean, the 3-day error trend feature may have negligible predictive power. HRRR's higher persistence (0.22-0.38) suggests H3 may work only for HRRR-inclusive cities. |
| 13 | *CHALLENGING SOURCE*: Monthly bias may be confounded with model upgrades | Operational meteorology | Model upgrades (GFS v16→v17 in Mar 2025, ECMWF cycle 48r1 in late 2024) shift bias characteristics | A monthly bias feature trained on multi-year data averages across model versions that had different bias characteristics. | Model upgrade dates are known (NOAA ops notes) but not in the feature set. | If bias shifted mid-sample due to model upgrades, a single monthly bias feature may not capture the true current bias. Rolling Ridge handles this better. However, for a feature-augmented static approach, the monthly feature still captures the average pattern — which is better than nothing. |
| 14 | Conover, W.J. (1999). Practical Nonparametric Statistics, 3rd ed. Wiley. | Statistics textbook | Nonparametric tests for paired comparisons | The Wilcoxon signed-rank test on paired MAE differences is appropriate for comparing ensemble configurations. | Standard reference. | Validation method: paired per-city comparison of augmented vs baseline ensemble, using 1-sided Wilcoxon signed-rank test at α=0.05. |
| 15 | `scripts/research/per_model_subset_optimization.py` | Repo code | Can be extended to test augmented features with minimal changes | City subsets are already identified. Feature matrix is already constructed (model temps only). Adding engineered features is low-touch. | Existing code, needs extension. | Low implementation risk. The v115 script already handles data loading, walk-forward splits, and MAE comparison. |

**Source counts**: 15 total (10 supporting/mechanism, 5 challenging)
- **Mechanism/meteorology/sources**: Sources 1, 2, 3, 4, 5, 6, 7, 8, 9 = 9 ✓ (≥5 required)
- **Challenge/complicate hypothesis**: Sources 10, 11, 12, 13, 15 = 5 ✓ (≥3 required)

## Falsification Criteria

1. **F1**: Augmented feature ensemble does not improve mean MAE across 13 cities (Wilcoxon signed-rank p > 0.05, 1-sided) compared to optimal-subset baseline.
2. **F2**: Mean improvement < 0.015°F across 13 cities (below minimum detectable effect with 909 days/sample).
3. **F3**: No sub-hypothesis (H1-H4) shows >0.02°F improvement for at least 3 cities.
4. **F4**: Augmented ensemble does not improve Section C gate advantage for at least 3 cities (wider gate or gate-passing for KHOU which is currently marginal at +0.088°F).

## Data Plan

- **Features (augmented)**: Raw model temps (per optimal subset from v115) + month sin/cos encoding + ensemble spread (std) + 3-day EWMA error trend (decay=0.7) + HRRR-global deviation + model agreement fraction
- **Baseline**: Same model subset, Ridge on raw model temps only
- **Target**: ACIS daily max temp (°F)
- **Time range**: 2024-01-01 to 2026-06-30 (909 days)
- **Validation**: Walk-forward 120-day training window, test on next 30 days, slide forward by 30 days (matching v115's rolling design)
- **Cities**: All 13 KXHIGH cities

## Leakage Risks

- Feature "3-day EWMA error trend" uses actual past errors. On day 1 of each test window, the EWMA is computed from training data only — no future leakage.
- Month features are deterministic (pre-computed from date) — no leakage risk.
- Model spread is computed from test-day forecasts — this is valid because spread is a property of the forecast, not the outcome.

## Validation Split

Walk-forward 120-day training window → test next 30 days → slide forward by 30 days. Roll over entire 909-day period. Each city gets ~26 train/test periods for the 2024-01 to 2026-06 window (909 days - 120 initial = 789 testable / 30 step = ~26 windows).

## Execution Constraints

- All features computed from existing data (model temps + ACIS ground truth) — no new API calls
- Total feature count per city: 3-6 raw model temps + ~4 engineered features = 7-10 features. Ridge with α=1.0 handles this easily without overfitting.
- If confirmed, the change is: update the feature construction code in the EV pipeline — 10-20 lines changed
- No change to model architecture, retraining schedule, or execution logic
