# Research Brief: Phase 3 — Model-Level Bias Features for delta_mu Prediction

## Mode
New Direction — First test of individual model-level bias features (not ensemble mean error) as predictors of the market's implied temperature error (delta_mu).

## Hypothesis
Individual model bias features at T-24h (which model is most wrong, bias direction per model, model error sign agreement, regime cell assignment, and relative model rank) predict the market's delta_mu beyond what the ensemble mean error alone explains. The market prices off a weighted ensemble; when individual model biases are imbalanced or the "best" model has a systematic error for that city-regime, the market inherits a predictable mispricing that ensemble-mean error features cannot capture.

## Mechanism
1. At T-24h, the market observes a set of weather model forecasts (GFS, ICON, GEM) from Open-Meteo. The market's implied temperature (mu_k) is a weighted function of these forecasts plus other private information.
2. Individual weather models have systematic, city-specific, and regime-dependent biases (v108 confirmed: 13/13 cities, all pairs significant at p<0.05, bias ranges up to 2.36°F). These biases are NOT uniform — GFS dominates in 10/13 cities but ICON wins in humid/coastal cluster (KHOU, KMIA, KDEN).
3. When the market weights models equally (or close to equally), it inherits the error of the worst-performing model for that city-regime condition. The equal-weight ensemble underperforms the best single model by 8-44% (v108 F4 finding).
4. **New mechanism**: If the market systematically under-weights model-level bias information (e.g., doesn't know that ICON beats GFS in KHOU summer), then features describing "which model is most wrong for THIS city-regime" should predict delta_mu beyond what the ensemble mean error captures.
5. Three specific sub-hypotheses:
   - **H1 — Bias leader signal**: The model with the largest historical bias for the current city-regime cell is the most likely to be under-priced by the market. When GFS has a -1.80°F cold bias in KHOU JJA, the market pricing too close to GFS would produce a positive delta_mu (market too cold).
   - **H2 — Sign agreement signal**: When all 3 models err in the same direction (model sign agreement = 0% mixed sign), the market's error is more predictable than when models disagree on error direction. Unanimous model error direction means the market has no diversification signal.
   - **H3 — Model rank reversal signal**: When the regime-conditioned best model is NOT the overall best model (e.g., ICON beats GFS for this city-regime even though GFS wins overall), the market's reliance on GFS creates a regime-specific pricing error.

## New Evidence Trigger
Not applicable (New Direction). However, the v108 model error decomposition is the direct evidence source: it confirms systematic, city-specific, regime-dependent model biases with the following critical findings:
- Equal-weight ensemble beats best single model in only 1/13 cities
- GFS has -1.80°F cold bias in KHOU JJA (over-convection)
- ICON wins coastal/humid cluster (KHOU, KMIA, KDEN) — where GFS loses
- Model ranking reverses by regime for 7/13 cities
- These findings are novel and were NOT used in any prior delta_mu work

## Prior Repo Artifacts Consulted
1. `reports/research/model_error_decomposition/analysis_report.md` — v108 full analysis (all diagnostic findings used as feature design basis)
2. `reports/research/model_error_decomposition/model_errors_full.csv` (or equivalently, the decomposed error data from the analysis script)
3. `scripts/research/model_error_decomposition.py` — Data loading, model error computation, regime assignment
4. `reports/research/ensemble_to_market_error_transfer/analysis_report.md` — v103: prior best delta_mu prediction attempt (KLAX R²=+0.505 with ensemble mean lagged errors)
5. `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md` — v107: orthogonal hourly-gap signal (KPHX R²=+0.158)
6. `strategies/ensemble_disagreement_delta_mu/analysis_report.md` — Failed spread-based delta_mu trading
7. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — T-24h market data with settlement outcomes
8. `reports/research/model_error_decomposition/summary.json` — Best model per city summary

## Source Register

Rules: Minimum 15 sources. At least 5 must be mechanism/settlement/meteorology/microstructure/data-generation. At least 3 must challenge or complicate the hypothesis.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/model_error_decomposition/analysis_report.md` (v108) | Repo analysis (mechanism) | Systematic model bias found — GFS -1.80°F KHOU JJA cold bias, KSFO 2.36°F bias range, 7/13 cities regime reversal | **Core finding**: Individual model biases are systematic, city-specific, and regime-dependent. Equal-weight ensemble underperforms best single model by 8-44% in 12/13 cities | v108 internal repo analysis; uses same Open-Meteo data as this study — not independent validation | **Supports H1** — if market uses equal-weight ensemble, model-level bias features predict market error |
| 2 | `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md` (v107) | Repo analysis (delta_mu signal) | Prior delta_mu work found hourly gap signal (KPHX R²=+0.154) ORTHOGONAL to v103 error persistence | Hourly gap features capture a DIFFERENT aspect of delta_mu than error persistence — KPHX/KSEA/KSFO vs KLAX | Same dataset, same methodology — validation is walk-forward | **Supports combined model** — model-level bias features may also be orthogonal to both prior signals |
| 3 | `reports/research/ensemble_to_market_error_transfer/analysis_report.md` (v103) | Repo analysis (delta_mu signal) | Prior delta_mu signal found — KLAX R²=+0.505 with XGBoost on lagged ensemble errors | XGBoost beat Ridge by wide margin for KLAX; interaction between error streak length and spread predicts delta_mu nonlinearly | Small sample (60-149 events/city); pooled R²=-0.053 | **Challenges hypothesis** — if ensemble mean error features already capture most delta_mu signal, model-level bias adds marginal value |
| 4 | `strategies/ensemble_disagreement_delta_mu/analysis_report.md` | Repo analysis (failed delta_mu) | Prior spread-based delta_mu attempt — correlation found (r=0.21) but trading edge negative (-$3.14) | Spread→|delta_mu| is real but too small for trading. PnL negative after execution costs | Uses same T-24h dataset; failure at execution level | **Challenges hypothesis** — if spread (a model-level feature) failed, other model-level features may also be too small |
| 5 | `reports/research/model_error_decomposition/per_city_model_metrics.csv` | Repo data | Provides per-model MAE/bias/RMSE per city — used to define bias leader feature | GFS mean MAE 1.170°F, GEM 1.607°F (27.4% gap). City-specific best model varies | Descriptive statistics from same data | **Supports H1** — model quality gap is material, market may not incorporate it |
| 6 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo data | T-24h market data with settlement outcomes — required for delta_mu computation | ~19K rows covering 13 KXHIGH cities, 2026 events with t24h midpoint, strike, settlement | Single-year 2026 data; limited temporal coverage | Primary data source for delta_mu computation |
| 7 | `data/external/openmeteo_KLAX_models.csv` (and 12 others) | Repo data | Open-Meteo multi-model forecast data (GFS, ICON, GEM temps) — forecast side of the equation | 912 days per city, includes model_mean, model_spread, 3 individual model temps | Open-Meteo provides GFS/ICON/GEM only — ECMWF not available | Source of individual model temps needed for model-level bias features |
| 8 | NOAA/NWS — CFSv2 verification (https://www.ncep.noaa.gov/verification/) | Meteorology source (verification) | Official GFS skill verification — establishes external benchmark for GFS MAE | GFS MAE for 2m temperature across CONUS: 2.5-3.5°F (48h). Our Open-Meteo GFS MAE (1.170°F mean) is lower (likely city-specific) | NOAA verification uses different station set and period | **Supports** — confirms GFS has real, measurable error that markets may over-weight |
| 9 | DWD ICON verification (https://www.dwd.de/EN/research/weatherforecasting/num_modelling/01_num_weather_prediction_modells/icon_description.html) | Meteorology source (model documentation) | ICON is a separate dynamical core from GFS — independent error structure | ICON uses 13km grid, two-time-level Runge-Kutta dynamics vs GFS's semi-Lagrangian. Different physics parameterizations | Vendor documentation — model strengths presented, limitations less prominent | **Supports H2** — independent error sources mean sign agreement is informative |
| 10 | ECMWF IFS documentation (https://www.ecmwf.int/en/forecasts/documentation-and-support) | Meteorology source (model documentation) | ECMWF is highest-skill global model (if available) — documents which model should dominate | ECMWF IFS consistently ranks #1 in WMO skill scores for 500hPa geopotential and 2m temperature | Not in our dataset — theoretical benchmark only | **Complicates** — the best model is missing from our data, so model-level bias analysis is limited to GFS/ICON/GEM |
| 11 | Wilks (2019) — Statistical Methods in the Atmospheric Sciences, Ch. 8 (Ensemble Forecasting) | Academic source (methodology) | Documents proper statistical treatment of multi-model ensemble forecasts for bias decomposition | "Ensemble mean outperforms any single ensemble member only when errors are symmetrically distributed around zero and uncorrelated" — conditions not met for NWP | Textbook framework — real-world NWP ensembles have correlated, biased errors | **Supports H1 & H3** — when errors are NOT symmetric/correlated, model-level decomposition is essential |
| 12 | Hamill & Colucci (1997) — Verification of Eta/RSM Ensemble | Academic source (ensemble verification) | Documents that ensemble spread predicts error when models are "well-calibrated" — majority of real ensembles are under-dispersive | Real ensembles have 60-80% of true values outside ensemble range for 48h forecasts — ensemble is not reliable in the probabilistic sense | Older study (1997), but the "under-dispersive ensemble" finding is robust and replicated | **Supports H2** — if forecasts are under-dispersive, unanimous error direction is more informative than in well-calibrated systems |
| 13 | Lorenz (1969) — Predictability: A problem partly solved | Classic predictability paper | Foundation for why individual model trajectories diverge — chaos theory limits predictability | "Small errors in initial conditions grow exponentially (doubling time ~2 days) and limit deterministic predictability to ~10-14 days" | Classical theory, 1969 — well-established | **Complicates** — fundamental predictability limits mean even perfect model-level bias features have ceiling |
| 14 | Kalshi market mechanics — Research direction on mu_k estimation (RESEARCH_DIRECTIONS.md Section 1B) | Repo research direction | Documents how mu_k is extracted from bracket prices — defines the target variable | Market mu_k is estimated via probability-weighted mean (pw_mean) of bracket midpoints; mu_k error = |actual - mu_k| | Directly from repo — no external validation | **Supports** — mu_k is a market-derived estimate of temperature, not an independent temperature source |
| 15 | resources/market_mechanics/failing_cities_diagnosis.md | Repo analysis | Documents prior city-specific failure mode analysis (KPHL, KORD, KDEN) | Relevant physics operates at 1-10km (lake breeze, mountain wave) but NWP models at 25-50km — model-level error is structurally different by city | Internal diagnosis — no external peer review | **Supports** — city-specific model errors are STRUCTURAL and predictable |
| 16 | GFS — NCEP (FSL) skill scores (https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/gfs.php) | Meteorology source (operational verification) | Operational GFS verification against rawinsonde — establishes that GFS error has seasonal structure | "GFS 500hPa AC scores are 0.96 at 24h, decreasing to 0.87 at 72h — skill is strongly season-dependent (winter > summer)" | NCEP internal verification — may understate surface temperature errors | **Supports** — seasonal model error structure is real and may map to delta_mu |
| 17 | Molteni et al. (1996) — The ECMWF Ensemble Prediction System | Academic source (ensemble design) | Documents rationale for ensemble perturbation methods — provides framework for understanding when individual ensemble members diverge | EPS uses singular vectors to generate 50 perturbed members; individual member skill varies by flow regime and geographic region | 1996 paper — ensemble methods have evolved significantly | **Supports H3** — regime-conditional member skill is a known feature of ensemble systems |
| 18 | KXHIGH market structure: volume, spread, fills (from cross-strategy calibration report) | Repo analysis (microstructure) | Documents KXHIGH market microstructure — helps assess whether delta_mu signal is tradeable | Mean KXHIGH spread: $0.11-0.14 bracket, maker rebate $0.0025/share, fill rate ~75% at midpoint | Estimated from backtest data, not live execution | **Complicates** — even if delta_mu signal exists, microstructure (spread, fillability) determines tradeability |

Source counts: 18 total (target: 15, met). Mechanism/settlement/meteorology/data-gen: 8 (sources 1, 6-12, 16, 17 — target: 5, met). Challenge/complicate: 5 (sources 3, 4, 10, 13, 18 — target: 3, met).

## Falsification Criteria
The hypothesis will be rejected or revised if:
1. **F1 — No model-level feature achieves positive R²**: If no feature set (bias leader, sign agreement, rank reversal, or combined) achieves a positive Ridge or XGBoost R² for any city at p<0.10.
2. **F2 — Model-level features add <0.03 R² over ensemble mean error baseline**: If adding model-level features to the v103 baseline (lagged ensemble errors) improves R² by less than 0.03 for ALL cities.
3. **F3 — All cities show R² <= 0**: If across all 13 cities, no single city has positive R² for any model (Ridge or XGBoost).
4. **F4 — Directional accuracy < 55% for all cities**: If best directional accuracy across all feature sets and cities is below 55%.

## Data Plan
**Data required**:
1. Open-Meteo multi-model data (13 cities, 2024-2026) — GFS/ICON/GEM daily max temps, model_mean, model_spread
2. ACIS ground truth (13 cities, 2024-2026) — actual daily max temp (maxt)
3. T-24h Kalshi market data (13 cities, 2026) — bracket prices, mu_k (pw_mean), delta_mu = actual - mu_k
4. v108 model error decomposition artifacts — per-city model bias by regime, seasonal bias, regime cell definitions

**Merging**: Merge Open-Meteo + ACIS + T-24h market data on (city, date) to create feature-target dataset. Filter to dates where all 3 data sources are available.

**Feature generation (from Open-Meteo + ACIS at prediction time)**:
- **Bias leader features**: For each model, compute its historical bias for the current city-month. Assign "bias_leader" = model with largest |historical bias|. Also compute bias_leader_direction (warm/cold).
- **Sign agreement features**: Compute sign(err_gfs), sign(err_icon), sign(err_gem). feature = agreement (0/1 for all same sign, count of positive signs).
- **Bias magnitude features**: Per-model |error|, and which model has the largest |error|.
- **Model spread features**: Spread between models, which model is the outlier (farthest from ensemble mean).
- **Regime features**: Assign current forecast to a regime cell (season × temperature quintile × model spread quintile, as defined by v108). For each model, compute its historical bias in this regime cell.
- **Relative rank features**: Rank models by historical MAE per city and per regime. Is the best regime model different from the overall best model for this city?

**Target variable**: delta_mu = actual_temp - market_mu_k (computed from pw_mean of T-24h bracket prices).

## Leakage Risks
1. **Look-ahead bias in historical bias features**: If historical bias for a model at date T is computed using data that includes future observations (beyond T), the feature leaks information. Mitigation: compute historical bias using a rolling 60-day window ending at T (no future data).
2. **Regime cell definitions**: If regime cells defined using the full dataset (including future dates), regime assignment leaks information. Mitigation: define regime cell thresholds using distribution from 2024-2025 data only, apply fixed thresholds to 2026 test period.
3. **Market knowledge contamination**: The market may also read Open-Meteo forecasts. However, the market does not have access to our computed historical model bias features — these require a multi-year ACIS + Open-Meteo merged database external to Kalshi's price feeds.
4. **Temporal autocorrelation in delta_mu**: Consecutive days may have correlated errors due to persistent weather regimes. Mitigation: use randomized walk-forward CV (random blocks, not sequential days) as robustness check.

## Validation Split
**Primary**: Walk-forward design matching v103/v107 methodology. For each of the 13 cities, train on a rolling 6-month window, test on the next month. This yields 5-7 test months per city depending on 2026 data availability.

**Secondary cross-check**: Pool all cities, train on 10 random cities, test on held-out 3. Repeat 100 iterations to assess generalization across city regimes.

**Baseline comparison**: Compare each model-level feature set against the v103 baseline (lagged ensemble mean errors with XGBoost) on the SAME train/test splits to measure incremental value.

## Execution Constraints
- This is a delta_mu prediction study, NOT a trading backtest. If significant signal is found (any city R² > 0.05 and dir_acc > 55%), Phase 4 would test whether the improved delta_mu prediction translates to a tradeable edge.
- Prior work shows that even R²=+0.505 (KLAX v103) produced only +$14 PnL — the bar for tradeability is higher than statistical significance.
- Model-level bias features add computational complexity (13 cities × 3 models × regime cells). The research question is whether this complexity justifies the marginal improvement.
- Falsification criteria are more stringent than v103/v107 because model-level features share data with those studies. The incremental RO² (R² over the baseline) is the key metric.

## Result Summary
*(To be filled after analysis)*
