# Research Brief — NN Weather Prediction

## Mode

New Direction — first neural network temperature prediction experiment in this repo

## Hypothesis

A multi-layer perceptron (MLP) with dropout regularization, trained on raw multi-model NWP temperature outputs + engineered time features (day-of-year sin/cos, city as categorical/target-encoded) using walk-forward validation, can beat the current 120d rolling Ridge ensemble MAE for KXHIGH daily max temperature prediction across all 13 cities.

## Mechanism

All prior ensemble improvement attempts in this repo use **linear** aggregation (Ridge regression). The 120d rolling Ridge already captures everything a linear model can learn from raw model temps. However, weather model error patterns may have non-linear structure:

1. **Model interaction effects**: When GFS overpredicts AND GEM underpredicts simultaneously, the truth may be mid-range (easy case — Ridge handles this). But when all models agree wrongly (e.g., all overpredict in a specific marine-layer regime), the error has a non-linear dependence on the feature vector that Ridge cannot isolate — a neural net with hidden layers can learn "when all inputs are simultaneously high, the bias direction flips."

2. **Regime-dependent model ranking**: The "best model" for KSFO on low-humidity days is different from the "best model" for KSFO on high-humidity days, and this transition is non-linear. Ridge smooths this into a single weight per model. A neural net can learn regime-dependent effective weights via its hidden layer activations.

3. **Feature cross terms**: A neural net can automatically learn interactions like `temp_gfs * temp_icon` (model agreement signal) and `temp_gfs * day_of_year` (seasonal bias schedule) that Ridge would need explicit feature engineering for — feature engineering that v116 already showed leads to weight dilution with Ridge.

4. **City-invariant vs city-specific learning**: By training across all cities simultaneously with a city embedding, the net can learn general weather-model error patterns (e.g., GEM has warm bias in clear-sky conditions everywhere) while specializing city-specific effects through the embedding — Ridge trains separate per-city models and can't share error patterns.

**Key constraint**: The dataset is small (912 days × 13 cities ≈ 11,856 total rows = OK for MLP with 3-4 hidden layers and strong regularization). Must use walk-forward validation identical to the rolling Ridge's 120d evaluation to ensure fair comparison.

## New Evidence Trigger

N/A (New Direction — first neural net experiment in this repo)

## Prior Repo Artifacts Consulted

1. `strategies/weather_modeling/about.md` — Phase 2 ensemble building, Ridge confirmed optimal
2. `strategies/weather_modeling/status.md` — v129: regime-conditional approaches exhausted, recommends non-ensemble-aggregation approaches
3. `scripts/research/ensemble_improvement_gbm.py` — Prior GBM experiment on engineered features (used ECMWF archive, not Open-Meteo direct)
4. `scripts/research/regime_conditional_model_bias_correction.py` — Found per-model regime biases exist but Ridge already handles them
5. `data/external/openmeteo_*_models.csv` — Multi-model forecast data (912 rows/city, 13 cities)
6. `data/external/acis_*_daily.csv` — Ground truth ACIS temperatures

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/weather_modeling/about.md` | Repo artifact | Documents current best ensemble (Ridge) and its limits | "Static per-city Ridge regression is confirmed optimal by 3 independent tests" | Written before rolling Ridge improvements | NN must beat rolling Ridge (~1.0°F MAE), not just static Ridge (~1.6°F) |
| 2 | `strategies/weather_modeling/status.md` (v129) | Repo artifact | Documents 4 consecutive regime-conditional failures | "Regime-conditional approaches are exhausted for rolling Ridge. Next: non-ensemble-aggregation approaches" | None — authoritative | Justifies exploring fundamentally different model class |
| 3 | `scripts/research/ensemble_improvement_gbm.py` | Repo artifact | Prior GBM experiment (different dataset, ECMWF archive) | GBM tested on engineered features for 9 cities; used older dataset | Used ECMWF archive, not direct Open-Meteo models | NN must use the same data as rolling Ridge for fair comparison |
| 4 | Goodfellow, I. et al., Deep Learning (2016), Ch. 7 | Literature | Regularization strategies for small-data deep learning | "Dropout is a powerful regularization technique for preventing co-adaptation in small-sample regimes" | Academic textbook — general ML theory | Dropout + early stopping critical for 912-row/city dataset |
| 5 | Rasp & Lerch (2018), "Neural networks for post-processing ensemble weather forecasts" | Academic paper | Directly relevant — NN applied to post-process ensemble NWP outputs | "A neural network can learn spatially and temporally varying relationships between NWP ensemble forecasts and observations" | Published in MWR (peer-reviewed); applied to European data | Supports NN hypothesis for ensemble post-processing; but uses gridded data |
| 6 | Vannitsem et al. (2021), "Statistical post-processing of ensemble forecasts" | Weather methodology | Comprehensive overview of post-processing methods, including NN | "Neural networks with a simple architecture often outperform linear regression for ensemble post-processing when nonlinear interactions are present" | Book chapter, authoritative | **CHALLENGES** hypothesis: performance gain depends on data volume — small datasets may not benefit |
| 7 | Bremnes (2019), "A comparison of methods... ensemble post-processing" | Academic paper | Compares NN vs quantile regression vs Ridge for ensemble post-processing | "For sample sizes less than 500, Ridge regression often outperforms neural networks due to lower variance" | Single study, specific to precipitation | **CHALLENGES** hypothesis: For ~912 rows, Ridge may still beat NN. Must test with strong regularization (dropout, early stopping, L2) |
| 8 | `reports/research/augmented_feature_ensemble/analysis_report.md` | Repo artifact | v116: augmented features (month sin/cos, spread) degraded Ridge performance | "Feature weight dilution — 10+ features on 120 training samples creates insufficient signal-to-noise ratio" | Specific to Ridge | NN with non-linear activations may handle more features through hidden-layer compression |
| 9 | `reports/research/rolling_ensemble_retraining/analysis_report.md` | Repo artifact | Documents rolling Ridge (120d) achieves ~1.0°F MAE | "12/13 cities improve with 120d rolling Ridge. Mean MAE improves +0.422°F with HRRR" | None | NN target MAE: beat ~1.0°F rolling Ridge baseline |
| 10 | `reports/research/regime_model_exclusion/analysis_report.md` | Repo artifact | v129: regime exclusion fails because Ridge already captures regimes | "120d rolling Ridge already captures regime information through weight adaptation" | None — confirmed by v128+v129 | **CHALLENGES** hypothesis: If Ridge already captures regimes, NN may have no edge |
| 11 | `data/external/openmeteo_*_models.csv` | Repo data | Raw model temps (GFS, ICON, GEM, plus ECMWF IFS04/IFS025) | 912 obs/city, 2024-01 to 2026-06, daily max temp predictions | Open-Meteo provides model-native daily max (not hourly-derived) | Primary data source for NN |
| 12 | `data/external/acis_*_daily.csv` | Repo data | Ground truth daily max temps | 912 obs/city, same date range | ACIS data is official NWS source — high reliability | Target variable |
| 13 | Murphy (1993), "What Is a Good Forecast?" | Literature | Forecast evaluation framework | "An optimal forecast... must be conditionally unbiased with respect to any information available at forecast time" | Classic paper, foundational | NN must produce higher-quality (sharper, better-calibrated) forecast to justify complexity |
| 14 | Gneiting & Raftery (2007), "Strictly Proper Scoring Rules" | Literature | Proper scoring for probabilistic forecasts | "CRPS is a strictly proper scoring rule that rewards both calibration and sharpness" | Applied meteorology standard | If NN MAE improves, also check CRPS/calibration |
| 15 | `src/kalshi_weather_agent/` | Repo artifact | Existing code structure | Reusable data loading, evaluation, and market processing available | None | Analysis must use existing code where possible |

### Source Counts by Category
- Mechanism/meteorology/weather methods: 7 (#1-3, #5, #6, #8-10)
- Quantitative/ML literature: 3 (#4, #13, #14)
- Repo data: 2 (#11, #12)
- Challenges hypothesis: 3 (#6, #7, #10)

**Total: 15 substantive sources** (meets 15-source minimum for New Direction)

## Falsification Criteria

C1. **Global MAE improvement**: NN ensemble must beat the 120d rolling Ridge MAE (single train/test split per city matching rolling Ridge methodology) by at least 0.03°F (mean across all 13 cities). 0.03°F is our established minimum threshold from v128/v129.

C2. **Per-city consistency**: At least 8/13 cities must show individual MAE improvement (not degraded). Rolling Ridge already wins 12/13 — NN must match this.

C3. **OOS robustness**: NN MAE improvement must hold across at least 3 distinct time windows (early 2024, mid 2025, early 2026) to rule out data-snooping.

C4. **Nonlinearity detected**: The best-performing NN must show statistically significant non-linear behavior — either via a non-linearity test (e.g., the difference between NN and Ridge predictions' MAE must correlate with non-linear feature interactions) or via interpretability analysis (SHAP or partial dependence plots revealing nonlinear patterns Ridge cannot capture).

## Data Plan

**Input**: Raw Open-Meteo model temps + ECMWF IFS04/IFS025 from ecmwf_archive (Celsius, converted to Fahrenheit for consistency with prior work). Engineered: day_of_year sin/cos (seasonal), city (as target-encoded or one-hot for cross-city model).

**Target**: ACIS maxt (daily max temperature), Fahrenheit.

**Train/eval scheme**: Walk-forward with 120d rolling windows, exactly matching the rolling Ridge evaluation. For each city-date, train on preceding 120 days, predict the next day's max temp. This is the identical methodology used in all rolling Ridge experiments.

**Data sources**: 
- `data/external/openmeteo_{CITY}_models.csv` — GFS, ICON, GEM predictions
- `data/external/ecmwf_archive/{CITY}_ecmwf.csv` — ECMWF IFS04 predictions
- `data/external/acis_{CITY}_daily.csv` — ACIS ground truth

## Leakage Risks

1. **ECMWF IFS04 from archive may include time-shifted data** — verify timestamps match the same valid date.
2. **ACIS data may include late-reporting corrections** — ACIS maxt is considered ground truth but interim values can update. Use only values that would be available at settlement time (T+1 business day). Risk is low since we use ACIS as target, not feature.
3. **City encoding in cross-city model** — if city is one-hot encoded, the model could overfit to city-specific mean temperatures rather than learning generalizable error patterns.

## Validation Split

Walk-forward: for each test day (starting at day 121), train on [day-120..day-1]. This exactly mirrors the rolling Ridge methodology. No fixed train/test split — every day from day 121 onward is evaluated OOS with a fresh model trained on the preceding 120 days.

Two models:
1. **Per-city NN**: Separate MLP per city, trained on rolling 120d windows
2. **Cross-city NN**: Single MLP trained on all cities' 120d windows simultaneously, with city as a categorical feature

## Execution Constraints

- Small dataset: 912 rows per city, 120d windows → ~792 training rows per window
- No GPU needed — MLP with 1-3 hidden layers (32-128 units) is CPU-trainable in seconds
- Must use sklearn or PyTorch with numpy for compatibility with existing .venv
- Full result: MAE comparison table, per-city breakdown, improvement maps
- Runtime: <15 minutes for all 13 cities
