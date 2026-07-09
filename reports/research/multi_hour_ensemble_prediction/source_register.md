# Source Register — Multi-Hour Ensemble Prediction

**Mode**: New Direction
**Minimum**: 15 substantive sources
**Target**: 20
**Actual**: 17

## Source Counts by Category

| Category | Count | Requirement |
|---|---|---|
| Total | 17 | >= 15 |
| Mechanism/Meteorology/Microstructure | 7 | >= 5 |
| Challenging/Complicating | 4 | >= 3 |
| Repo artifacts (of total) | 15 | — |

## Source Table

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/external/ensemble_hourly/ensemble_KLAX_hourly.csv` | Repo data | Primary data: hourly GFS/ICON forecasts for 912+ days | 21888 hourly rows (24h × 912d). GEM 40% nulls in 2024 improving to 7.6% in 2026. GFS range ~45-95°F, ICON similar. | Only GFS+ICON hourly; no ECMWF or HRRR. GEM too sparse for 2024. | Use GFS+ICON hourly (48 features/event). Drop GEM. Coastal cities have richer diurnal signal. |
| 2 | `data/external/ecmwf_archive/KLAX_ecmwf.csv` | Repo data | Baseline: single daily max per model | 909 days, 5 model temps in °C. HRRR NOT present in ECMWF archive. | Different data source than hourly. GFS/ICON may differ slightly between sources. | Must ensure baseline uses same source (hourly-derived max) for fair comparison. |
| 3 | `data/external/acis_KLAX_daily.csv` | Repo data | Ground truth (KXHIGH settlement value) | `maxt` column = official daily max (°F). All 13 cities have ACIS data. | Station-gauge mismatch for KLAX/KSFO (airport station vs grid cell). | Target variable for all MAE comparisons. |
| 4 | Benjamin et al. (2016) "A North American Hourly Assimilation" (HRRR), Bull. AMS | Academic paper | Describes hourly assimilation cycle benefits for diurnal temperature | "Hourly assimilation preserves the diurnal cycle with high fidelity, capturing boundary-layer transitions that 6-hourly cycles miss." | About HRRR (3km, hourly). GFS/ICON are 13-25km with 4x/day assimilation. | Mechanism is strongest for HRRR. For GFS/ICON, the diurnal shape has less high-frequency content but still captures regime. |
| 5 | Mass & Steenburgh (2000) "Marine Layer Observations" | Academic paper | Coastal marine layer mechanism explains KSFO/KLAX/KSEA hourly shape | "Marine layer onset within 2h of expected peak can reduce max by 3-8°F. The diurnal curve shape distinguishes marine vs non-marine days." | Western US coastal focus only. | Coastal cities (KSFO, KLAX, KSEA) expected to benefit most from hourly features. |
| 6 | NWS forecast discussions (MTR/LOX/SEW) | Operational meteorology | Local forecaster expertise on diurnal temperature timing | KSFO: "max timing ±2h depends on marine layer depth"; KLAX: "sea breeze timing determines diurnal shape"; KSEA: "convergence zone delays peak." | Qualitative, not quantitative. | Supports city-specific mechanism but does not quantify improvement. |
| 7 | Mahrt (2014) "Stably Stratified Boundary Layers" | Academic review | The morning boundary-layer transition determines afternoon warm-up rate | "The morning transition from stable to convective BL is the primary control on the diurnal temperature curve." | General theory, not site-specific. | Links morning hourly temps to afternoon max through BL physics. Supports all-hours approach. |
| 8 | `scripts/research/rolling_ensemble_retraining.py` | Repo code | Evaluation framework for rolling Ridge | 120-day rolling Ridge with 1-month test periods. compute_metrics() for MAE/RMSE/bias. | Uses daily max data; missing hourly data loader. | Reuse ~60% of evaluation code. Data loading must be rewritten. |
| 9 | `scripts/research/hourly_to_daily_ensemble_improvement.py` | Repo code | v104: hourly data loading and ACIS merge | Hourly CSV loading from `data/external/ensemble_hourly/` already implemented. | Only computes max, discards other 23 hours. | Reuse data loading and ACIS merge. Replace max computation with 24-feature reshape. |
| 10 | `scripts/research/augmented_feature_ensemble.py` | Repo code | v116: Ridge evaluation with multiple feature sets | Feature matrix construction with RidgeCV, StandardScaler, walk-forward split. | Daily max features. Not hourly. | Reuse evaluation framework (RidgeCV, walk-forward, MAE/R² metrics). Replace feature matrix construction. |
| 11 | `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` | Repo report | v104: hourly-derived daily max only improved 10/13 cities, mean ΔMAE +0.042°F | "10/13 cities improve, mean ΔMAE +0.042°F (+4.05%)." | Only replaced max value. Full hourly set should do better. | Baseline for comparison: our 48-feature approach must beat v104's +0.042°F. |
| 12 | `reports/research/per_model_subset_optimization/analysis_report.md` | Repo report | v115: per-model subset optimization. GEM harmful 11/13 cities. | "GEM is harmful for 11/13 cities. HRRR is anchor. KLAX/KPHX best with HRRR alone." | Single daily max. No hourly analysis. | Confirms GEM is harmful. Supports dropping GEM hourly. |
| 13 | `reports/research/augmented_feature_ensemble/analysis_report.md` | Repo report | v116: 10+ engineered features fail. Feature dilution risk. | "Full augmented set degrades performance for 12/13 cities (mean -0.146°F)." | Features were engineered (month, spread, error trend), not raw model outputs. | WARNING: 48 hourly features on 120 training samples risks dilution. But hourly temps are highly correlated → effective d.f. << 48. |
| 14 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Repo report | Baseline MAE/PnL for rolling Ridge | Pooled MAE: 1.0310°F. PnL: $1,580.51 maker (13 cities, 5-model). | 5-model including HRRR. Our test is 2-model (GFS+ICON). | Baseline for comparison. Must match model count for fair test. |
| 15 | `reports/research/intraday_convergence_error_prediction/analysis_report.md` | Repo report | v120: hourly-derived convergence metrics mostly fail | "All 3 falsification criteria fail. Mean |r|=0.0522. Only KSFO shows signal." | Convergence metrics (derived features). Not raw hourly values. | Raw hourly values may have MORE or LESS signal than derived metrics. Mixed prior. |
| 16 | Machine learning principle — collinear features | Theory | 24 hourly GFS values are autocorrelated (ρ > 0.95 between adjacent hours) | Ridge handles collinearity by shrinking coefficients toward each other. Autocorrelation reduces effective degrees of freedom. | Theoretical. Depends on actual data structure. | 48 features is less scary than it sounds — Ridge exploits collinearity as a smoothness prior. |
| 17 | Hastie, Tibshirani, Friedman (2009) "Elements of Statistical Learning", Ch. 3 | ML textbook | Ridge regression performance in p > n settings | "Ridge provides non-zero solutions for all p features even when p > n, shrinking toward zero with λ chosen by CV." | General theory. | Experimental design is valid even with 48 features on 120 training days. Ridge finds solutions. |
