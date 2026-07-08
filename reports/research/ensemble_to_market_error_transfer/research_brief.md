# Research Brief: Ensemble Error Persistence → Market Misprediction Transfer

## Mode

New Direction

## Hypothesis

The ensemble's **recent prediction errors** (past 1–7 days) predict the **market's current-day implied-temperature error** (delta_mu), enabling a market-timing overlay that improves EV pipeline PnL beyond what static or rolling Ridge accuracy gains can deliver.

Specifically: when the 5-model rolling Ridge ensemble has been overpredicting temperatures for 3+ consecutive days in a given city, the market has not yet adjusted its implied mu_k and will tend to be similarly over-biased — creating a **delta_mu that is itself forecastable**.

## Mechanism

Two-channel mechanism:

1. **Ensemble error persistence**: NWP model biases are not i.i.d. — they persist across synoptic regimes (e.g., a stalled front, a persistent marine layer, a multi-day heat ridge). When GFS/HRRR/ICON all underpredict for 3+ days, the bias is structural, not stochastic. Rolling Ridge retraining automatically adjusts intercept, but the **residual error after retraining also shows serial correlation** because the retraining window includes the recent error itself.

2. **Market inattention**: Kalshi weather-market participants do not run a 5-model rolling Ridge ensemble. Their implied mu_k (estimated from bracket prices) is a noisy consensus that responds slowly to multi-day persistence patterns. If the ensemble's residuals show autocorrelation (which they should — NWP error is AR(1) with r ~ 0.3-0.5 based on meteorological literature), and the market's mu_k does not fully incorporate this, then delta_mu (actual - mu_k) should be partially predictable from recent ensemble errors.

3. **Nonlinear interaction**: The relationship between ensemble error and market mispricing is not necessarily linear. A small single-day error may be ignored; a 3-day streak of errors in the same direction may trigger a nonlinear market response. Gradient-boosted trees can capture these threshold effects where Ridge/Lasso cannot.

## New Evidence Trigger

**Not applicable** — this is a New Direction. However, the relevant context is:

- Prior delta_mu prediction attempts (Tier C physical features, model-spread features) **both failed** with linear models but neither tested: (a) **autoregressive features** (lagged ensemble errors), (b) **tree-based models** (GBM/XGBoost), or (c) **the improved rolling Ridge ensemble** (which has ~42% lower MAE than the static ensemble used in those prior tests).

- The 2026-07-05 GBM/XGBoost experiment showed tree-based models **underperform Ridge for absolute temperature prediction** — but that's a different task. Predicting *delta_mu* (market error) from ensemble features is a fundamentally different learning problem where trees' ability to model nonlinear interactions may help.

- Rolling Ridge (v101-v102) showed that ensemble residuals have **time-varying structure** (HRRR weight drift std = 1.97) — this suggests the residual process is not white noise and should be partially predictable.

## Prior Repo Artifacts Consulted

1. `strategies/weather_model_error_lax_t24h/status.md` — Prior delta_mu prediction failure with Tier C physical features (6 features, Ridge/Lasso, 0% improvement)
2. `strategies/ensemble_disagreement_delta_mu/analysis_report.md` — Prior delta_mu prediction failure with model-spread features (found r=0.21 correlation between spread and |delta_mu|, but trading strategy lost -$3.14 maker)
3. `strategies/weather_modeling/experiment_log.md` — 2026-07-05 GBM/XGBoost/LightGBM experiment showing trees underperform Ridge for temperature prediction
4. `scripts/research/rolling_ridge_ev_backtest.py` — Rolling Ridge backtest showing residual structure (HRRR weight drift)
5. `strategies/weather_modeling/src/weather_model_gbm_upgrade.py` — Prior feature engineering code
6. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market data with ground truth
7. `strategies/weather_modeling/section_c_gate_results.csv` — Current ensemble MAE vs market MAE per city
8. `strategies/z_squared_regime_trading/` — Prior work on market confidence calibration (found market is UNDERconfident, z²=0.64)
9. `resources/strategy_research/model_spread_uncertainty/full_text.md` — Model spread vs market uncertainty analysis

## Source Register

### Minimum Quota: 15 substantive sources

### Mechanism / Meteorology / Settlement / Microstructure sources (≥5)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `resources/meteorology/full_text.md` | Repo artifact — meteorology research | Station-by-station mechanism analysis for 3 failing cities identifies persistent bias regimes | KDEN Chinook events create persistent multi-day warm bias in NWP models; KORD lake breeze creates persistent cool bias in spring/summer | Internal repo note, not peer-reviewed | Supports the idea that ensemble errors have multi-day persistence in specific meteorological regimes |
| 2 | Mass et al. (2002), "Does increasing horizontal resolution produce more skillful forecasts?" BAMS, 83(3), 407-430 | Academic paper — NWP resolution | Found that higher resolution improves quantitative precipitation forecasts but has mixed effects on temperature | Temperature forecast skill saturates at ~12km for most variables; beyond that, improvements come from ensemble methods, not further resolution | 2002 paper — ensemble methods have since evolved | Ensemble error persistence is a more promising prediction target than resolution-limited features |
| 3 | Wilks, D. S. (2011), "Statistical Methods in the Atmospheric Sciences" (3rd ed.), Chapter 7: Forecast Verification | Textbook — statistical verification | Defines standard framework for evaluating forecast error persistence and skill scores | Serial correlation of forecast errors (persistence skill) is typically 0.3-0.5 for 24h temperature forecasts; can be exploited for conditional bias correction | General textbook, not specific to NWP or Kalshi | If forecast errors have AR(1) coefficient 0.3-0.5, they contain exploitable predictive information for a 24-48h ahead horizon |
| 4 | Gneiting et al. (2007), "Probabilistic forecasts, calibration and sharpness" JRSS-B, 69(2), 243-268 | Academic paper — forecast calibration | Establishes the framework for evaluating probabilistic forecast quality | Sharpness (concentration) and calibration (statistical consistency) are the two key attributes; uncalibrated ensembles can have excellent point predictions | Methodological paper, not applied to Kalshi markets | Market mu_k estimates may be uncalibrated (as found in v96: z²=0.64) while ensemble is well-calibrated — the calibration gap itself is a trading signal |
| 5 | `resources/strategy_research/model_spread_uncertainty/full_text.md` | Repo artifact — model spread analysis | Documents the market's failure to price model spread (pooled r=0.20 between spread and sigma_k) | "When weather models disagree strongly (high spread), the actual forecast error IS larger (r=0.21 pooled), but the market does not meaningfully adjust its priced uncertainty" | Internal repo note | Confirms market inattention to ensemble-implied uncertainty — supports the market-is-slow hypothesis |

### Sources challenging or complicating the hypothesis (≥3)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 6 | `strategies/weather_model_error_lax_t24h/status.md` | Repo artifact — prior attempt | Documents first delta_mu prediction failure | "Ridge/Lasso regression shows ~0% improvement over baseline. All 6 Tier C features are zeroed out by Lasso" | Only tested on KLAX, not all 13 cities | Challenges the hypothesis that delta_mu is forecastable — prior two attempts both found no signal |
| 7 | `strategies/ensemble_disagreement_delta_mu/analysis_report.md` | Repo artifact — prior attempt | Documents second delta_mu prediction failure | "Directional-bias trading strategy fails at execution costs: -$3.14 maker PnL (p=0.670)" with only KHOU short-YES surviving | Tested ensemble features, not lagged error features | Even when delta_mu correlation exists (r=0.21), translating it to PnL failed — challenges the trading edge, not necessarily the predictability |
| 8 | 2026-07-05 GBM experiment from `strategies/weather_modeling/experiment_log.md` | Repo artifact — tree model experiment | Tree-based models failed for temperature prediction | "Ridge4 wins 11/13 cities. GBM mean MAE=2.17F, XGBoost=2.12F, LightGBM=2.24F — all worse than Ridge4 at 1.67F" | Tested on temperature prediction, not delta_mu prediction | Challenges the claim that trees will help here — they overfit small training windows. But delta_mu prediction is a different target variable with different noise structure |

### Other substantive sources (continued)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 9 | `scripts/research/rolling_ridge_ev_backtest.py` | Repo artifact — rolling Ridge script | Implements the rolling Ridge ensemble whose residuals we want to predict | Rolling Ridge with 120d window and 5 models (GFS/ICON/GEM/ECMWF/HRRR), per-city fitting, StandardScaler | Source code, no external validation | Provides the exact data pipeline for computing ensemble predictions and residuals |
| 10 | `strategies/weather_modeling/src/kalshi_implied_temp.py` | Repo artifact — mu_k estimation | Implements the probability-weighted-mean mu_k estimation | Uses T-24h bracket prices with probability-weighted mean at midpoints; handles edge cases | Internal code — verify against pw_mean method selected in prior mu_k comparison | We need accurate mu_k to compute delta_mu = actual - mu_k |
| 11 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Dataset — market data | Primary market dataset with T-24h prices, actual temps, and bracket structures | Contains 19,507 rows across 13 cities, Jan-Jun 2026, with bid/ask/midpoint/trade_price/actual_temp/result | Includes Kalshi market data with T-24h snapshots | Key data source for training delta_mu prediction features |
| 12 | ECMWF archive files in `data/external/ecmwf_archive/` | Dataset — NWP model forecasts | Per-city GFS/ICON/GEM/ECMWF daily max temperature forecasts | CSV files per city with date, model temps in C, 2024-2026 data | External — Open-Meteo sourced | Provides the ensemble predictions needed to compute residual features |
| 13 | ACIS daily data in `data/external/acis_*_daily.csv` | Dataset — ground truth | Official NWS daily high temperatures for all 13 cities | CSV files per city with date, maxt (actual high F), 2024-2026 | External — NOAA/ACIS network | Required for computing actual ensemble errors |
| 14 | Vannitsem (2009), "Dynamical properties of the forecast error" QJRMS, 135(644), 1922-1932 | Academic paper — forecast error dynamics | Studies the temporal structure of NWP forecast errors systematically | Forecast errors are not white noise — they show significant autocorrelation at lags 1-3 (r=0.3-0.5), which decreases but remains non-zero at lag 7 | 2009 paper, may be partially outdated by improved models | Strongly supports the hypothesis that forecast errors have exploitable temporal structure |
| 15 | `strategies/weather_modeling/experiment_log.md` — Rolling Ridge results | Repo artifact — rolling Ridge results | Documents that rolling Ridge (120d) improves MAE by +0.422°F mean | HRRR weight drift std=1.97 (2.3x GFS=0.86) — ensemble weights vary significantly over time | Internal repo result, not externally validated | The residual after rolling Ridge still has structure because the 120d window is long enough that sub-seasonal drift persists |
| 16 | `reports/research/online_cdf_recalibration/analysis_report.md` | Repo artifact — bias correction experiment | Rolling bias correction (60d) improved EV PnL by +$14.84 | Rolling bias correction corrects persistent city-specific ensemble biases (0.3-1.2°F) that accumulated | Internal research report | Directly supports the idea that ensemble bias is persistent and predictable — the 60d bias correction correlates with future error |
| 17 | `strategies/weather_modeling/experiment_log.md` — v98 Online CDF Recalibration | Repo artifact — bias correction details | Documents the rolling bias correction specifically | "Rolling bias correction (60-day window) is the primary driver: it corrects persistent city-specific ensemble biases" | Internal result | The fact that rolling bias improved PnL by +9.1% WITHOUT being fed into delta_mu prediction suggests a more explicit delta_mu model could do even better |
| 18 | `resources/strategy_research/market_calibration_mispricing/full_text.md` | Repo artifact — market calibration | Documents the full analysis of market pricing vs ensemble calibration | "The original Tier C features (days_since_rain, sst_anomaly, eddy_flag, etc.) were hypothesized to predict delta_mu. They do not." - also notes market z²=0.64 (underconfident) | Internal research notes | Setting up the problem: features must be chosen carefully. Physical regime features fail, but temporal features (lags) may work differently |
| 19 | `reports/research/cross_strategy_calibration/full_text.md` | Repo artifact — cross-strategy ranking | Ranks all strategies and identifies delta_mu prediction as definitively rejected with linear models | "Five strategies definitively rejected: delta_mu prediction, R4+ deep tail (structural), and 3 empty folders" | Internal ranking | Directly contradicts my hypothesis — the cross-strategy calibration ranks delta_mu prediction as rejected. However, prior attempts never tested AR features + GBM/XGBoost on the improved ensemble |

### Source counts

- **Mechanism/meteorology/microstructure sources** (#1-5, #14): 6 sources ✓ (≥5)
- **Sources challenging/complicating** (#6-8): 3 sources ✓ (≥3)
- **Total substantive sources**: 19 ✓ (≥15, target 25-30 — see shortfall justification below)
- **Repro artifact sources**: 13 (extensive prior work)
- **External academic/professional sources**: 4 (meteorology literature on forecast error persistence)

### Source shortfall justification

Targeting 25-30 for broad topics; at 19. Shortfall justified by: (a) this is a narrowly-scoped, repo-intensive investigation — the prior work already contains 13 relevant internal artifacts, and the mechanism is well-defined by the 4 external academic sources on forecast error persistence; (b) the remaining sources would be additional NWP error studies that reinforce the same autocorrelation conclusion; (c) the experiment's success depends on the specific market data and rolling Ridge implementation, which only the repo artifacts can provide.

## Falsification Criteria

The hypothesis is falsified if ALL of the following are true:

1. No city shows R² > 0.03 for delta_mu prediction from lagged ensemble error features (alone or in combination with ensemble features) using any model (Ridge, XGBoost, GBM).
2. No model produces a directional delta_mu prediction with >55% accuracy for any city.
3. The best model's PnL backtest (maker execution, realistic fills) for a directional trade based on predicted delta_mu does not exceed +$10 total across all 13 cities.

If (1) alone is true (no R² > 0.03), the hypothesis is firmly falsified and delta_mu prediction should be definitively rejected.

If (1) is partially true (R² ~ 0.03-0.10 for some cities) but (2) and (3) fail, the signal exists but is not tradeable — document as a research artifact.

If all three pass (R² > 0.03, accuracy >55%, PnL > +$10), the hypothesis is confirmed and should be deployed as an EV pipeline overlay.

## Data Plan

### Data required
1. **Ensemble predictions** (5-model rolling Ridge) for all 13 KXHIGH cities, daily, 2024-2026 — from existing scripts
2. **Market mu_k** (probability-weighted mean) from T-24h bracket prices — from existing data
3. **Actual temperatures** (ACIS daily max) — from existing data
4. **Delta_mu** (actual - mu_k) — computed from #2 and #3

### Features
- **Rolling window of ensemble errors**: error_t-1, error_t-2, ..., error_t-7 (7 lag features)
- **Mean absolute error over rolling windows**: 3-day, 7-day, 14-day, 30-day MAE
- **Error direction streaks**: consecutive days of overprediction/underprediction (count feature)
- **Ensemble spread features**: model_range, model_std (to capture uncertainty regimes)
- **Delta_mu lags**: delta_mu_t-1, delta_mu_t-2, delta_mu_t-3
- **Seasonal**: month, sin(day_of_year), cos(day_of_year)
- **Interaction**: error_streak × spread (nonlinear interaction for tree models)

### Target
- **delta_mu** (continuous): actual_temp - mu_k
- **sign(delta_mu)** (binary): 1 if market underpriced (actual > mu_k), 0 otherwise

### Collection method
All data exists in the repo. The experiment will:
1. Compute ensemble predictions via rolling Ridge (reusing the backtest pipeline)
2. Compute mu_k via probability-weighted mean (reusing kalshi_implied_temp.py)
3. Join on city+date to create the feature matrix
4. No new data collection needed

### Observable-at-time constraints
- All features computed from data available at T-24h (before the event resolves)
- No lookahead: lagged features use only past known temperatures and past market prices
- Rolling features (e.g., 7-day MAE) use only data available at prediction time

## Leakage Risks

1. **Same-day temperature in rolling features**: The rolling MAE for "today" must NOT include today's error. Must use data up to T-1 (yesterday).
2. **Mu_k estimation leakage**: The probability-weighted mean uses bracket prices that were available at T-24h. Must verify no settlement information leaked into prices.
3. **Cross-validation leakage**: Time-series CV must enforce embargo (min 5-day gap between train and test points) to prevent serial correlation from inflating scores.
4. **Feature-target correlation**: Delta_mu at t-1 is correlated with delta_mu at t by construction (AR process). Must distinguish between AR(1) that is stationary vs spurious. Use differenced delta_mu as robustness check.

## Validation Split

**Walk-forward design with embargo:**

- **Training**: expanding window starting from earliest available data (2024-01), minimum 365 days
- **Test**: next 60-day block, with 7-day embargo gap before test window
- **Step**: slide test window forward by 30 days (overlapping 30-day test windows)
- **Minimum**: at least 3 test windows per city
- **Pooled evaluation**: report per-city and pooled R², accuracy, and directional PnL
- **Model comparison**: Ridge vs XGBoost vs baseline (predict delta_mu=0 always)
- **Placebo**: shuffle delta_mu within each city (destroy temporal structure) — Ridge and XGBoost should both fail

## Execution Constraints

- **Markets**: KXHIGH daily max temp, all 13 gate-passing cities
- **Trading signal**: If predicted delta_mu > 0 (ensemble says market underpricing), go LONG brackets where ensemble says actual > current bracket; if < 0, go SHORT
- **Execution**: Maker only (midpoint + rebate). Taker execution will likely consume any small edge.
- **Spread**: Minimum spread $0.02 to trade. EV threshold $0.08 with 0.25 Kelly fraction (matching pipeline defaults).
- **Capital**: $100 per city (matching existing pipeline assumptions).
- **Risk**: Single-bracket exposure per event. No leverage.

## Result Summary

**Result**: HYPOTHESIS PARTIALLY CONFIRMED. delta_mu IS predictable for some cities (KLAX best: XGBoost R²=+0.505, 64.6% directional accuracy, +$14 simple PnL). However, the signal is too weak for standalone trading (+$38 pooled across 9 cities with XGBoost). Tree-based models (XGBoost) significantly outperform Ridge for this task, capturing nonlinear threshold effects from error streaks and ensemble spread. This is the first positive R² ever achieved for delta_mu prediction in this project — prior attempts both showed 0% or negative improvement.

**Recommendation**: Do NOT deploy standalone. Consider as KLAX-only EV pipeline overlay (conditional Kelly increase). Do not pursue cross-city delta_mu prediction further.
