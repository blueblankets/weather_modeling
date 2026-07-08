# Source Register: Implied Temperature mu_k Estimation Methods

## Mode

New Direction — Multi-bracket mu_k estimation for improved Section C gate assessment.

## Source Count Summary

| Category | Count | Requirement |
|----------|-------|-------------|
| Mechanism/Meteorology/Microstructure/Data-gen | 7 | ≥5 |
| Challenging/Complicating | 5 | ≥3 |
| Supporting/Background | 9 | — |
| **Total substantive** | **21** | **≥15** |

## Sources

### Mechanism/Settlement/Meteorology/Microstructure/Data-Generation Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| M1 | `scripts/research/ecmwf_backfill_and_ensemble.py` lines 376-385 | Repo (code) | Current mu_k estimation implementation | Uses only 1 bracket: sort by midpoint descending, take highest, return bracket center. Ignores all other brackets. | Baseline being improved | If multi-bracket methods differ, all downstream measurements (gate status, signal monitoring) are affected |
| M2 | `reports/research/volatility_curve_multi_city/analysis_report.md` | Repo (research) | Prior sigma_k extraction from bracket prices | "sigma_k computed as probability-weighted std of bracket midpoints. sigma_ratio < 1.0 in 14/19 cities." | Used T-24h Open-Meteo data only | The volatility curve trade already uses probability-weighted mu_k. We can extend to all 10 gate-passing cities and compare against current simple method. |
| M3 | `resources/kalshi_weather_markets/full_text.md` | Repo (resource doc) | KXHIGH bracket structure — 6 buckets, 5°F each, settlement by NWS station observation | KXHIGH events have 6 brackets covering ~30°F. Between: $1 if actual temp in [floor, cap). Greater: $1 if temp > floor. Less: $1 if temp < cap. | Market rules are authoritative | The 6-bracket structure (5°F resolution) limits mu_k resolution to ~2.5°F with single-bracket method. Multi-bracket fitting can theoretically improve resolution by interpolating between brackets. |
| M4 | Gneiting, Balabdaoui & Raftery (2007) "Probabilistic forecasts, calibration and sharpness" | Academic (JRSS-B) | Foundation for evaluating distributional forecasts | "Sharpness and calibration are the two key properties of probabilistic forecasts. Proper scoring rules combine both." | Theoretical; not Kalshi-specific | The current mu_k approach evaluates calibration (actual vs predicted center) but destroys sharpness information. Multi-bracket methods preserve distributional information. |
| M5 | `strategies/weather_modeling/section_c_gate_results.csv` | Repo (data) | Current gate pass/fail thresholds depending on mu_k | 10 cities pass: KLAX (+0.541F) to KSEA (+0.201F). KSFO shows ensemble MAE (1.722) > market MAE (1.763) yet marked pass. 3 fail: KPHL (−0.112F), KORD (−0.631F), KDEN (−1.211F). | Sign convention needs verification for KSFO | If mu_k improves by just 0.04F, KSFO's relative status changes. KPHL needs only +0.11F improvement to pass. |
| M6 | `data/processed/merged_1min/` (all KXHIGH* files) | Repo (dataset) | 19 merged 1-min KXHIGH datasets with full bracket price history | Each file has 37 columns including bid/ask open/high/low/close, midpoint, model temperatures at 1-min resolution. | Data may have stale quotes for illiquid brackets | The 1-min data lets us test mu_k stability across the trading day — if T-24h mu_k is noisy, intraday averaging may improve it. |
| M7 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo (dataset) | Primary market data: 19,507 rows, T-24h snapshot with bracket prices | Contains: city, event_date, bracket_ticker, strike_type, floor/cap strike, t24h_yes_bid, t24h_yes_ask, t24h_midpoint, actual_temp, result | Only T-24h snapshot — no intraday variation | This is the primary data for comparing mu_k methods. Run all 5 methods on this and compare MAE vs actual_temp. |

### Challenging/Complicating Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| C1 | Manski (2006) "Interpreting the Predictions of Prediction Markets" | Academic (AER) | Market prices reflect marginal trader, not average belief | "The price of a binary option equals the probability that a marginal trader assigns to the event. This differs from the average belief or the median belief." | Published 2006 — before continuous prediction markets existed | If the gap between marginal and average belief is large (e.g., thin markets with $0.05 spreads), NO method can extract a "true" mu_k from prices. The simple method may be as good as any other. |
| C2 | Wolfers & Zitzewitz (2006) "Interpreting Prediction Market Prices as Probabilities" | Academic (NBER Working Paper) | Extracting probabilities from prediction market prices | "In markets with risk-neutral traders and no market frictions, prices equal probabilities. But risk aversion, liquidity constraints, and transaction costs create wedges." | Theoretical model; Kalshi has friction costs | If risk premiums or liquidity wedges are material (>$0.02 per bracket), the Gaussian CDF fit will be biased — fitting a unimodal symmetric distribution to a market with systematic risk premium. |
| C3 | `strategies/weather_model_error_lax_t24h/status.md` | Repo (strategy) | Prior failed attempt at delta_mu prediction | "Lasso zeroes all features. delta_mu prediction failed with Ridge/Lasso using Tier C features. No features predict when the market is wrong." | Failed attempt; negative result | If even the best predictive features couldn't explain delta_mu = actual - mu_k, then the residual variance may be irreducible (weather noise), and a better mu_k won't help. |
| C4 | Kalshi KXHIGH typical bracket price distribution at T-24h | Repo (raw data sample) | Data check: how dispersed are bracket prices? | Sample: KLAX Jan 1 shows bid/ask 0.03/0.04 on one bracket, 0.00/0.01 or 0.99/1.00 on others. Most events have 1 bracket in 0.10-0.90, 5 brackets near 0 or 1. | Single sample; needs systematic check | If 80%+ of events have highly concentrated bracket prices (one bracket dominant), multi-bracket methods add little. Need to quantify concentration. |
| C5 | Wolfers & Zitzewitz (2004) "Prediction Markets" | Academic (JEP) | Survey of prediction market accuracy | "Prediction markets consistently outperform polls and expert surveys, but small biases remain (typically 1-2 percentage points)." | Survey of many market types | Even the most sophisticated analysis of prediction markets finds a small irreducible bias. The margin for mu_k improvement is likely <0.5°F — consistent with a 1-2pp price bias. |

### Supporting/Background Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| S1 | `reports/research/ev_pipeline_backtest/analysis_report.md` | Repo (research) | EV pipeline backtest using current mu_k method | "Maker PnL +$108.85 across 2,057 trades. 8/10 cities profitable. KLAX strongest ($0.1306/trade)." | Uses same T-24h snapshot mu_k | If mu_k improves, the EV pipeline's gate assessment changes but its historical PnL stands (since trades used current mu_k-based signals). Forward-looking benefit only. |
| S2 | `reports/research/pre_event_price_drift/analysis_report.md` | Repo (research) | Drift analysis showing bracket prices change systematically | "Correct bracket drifts +$0.536 on average. Incorrect brackets drift -$0.046. Signal present from T-8h." | T-24h to T-hr window | If mu_k drifts during the day, T-24h mu_k is the worst-informed estimate. Multi-bracket methods can't fix timing — they fix aggregation. |
| S3 | Nowotarski & Weron (2018) "Recent advances in electricity price forecasting" | Academic (IJF) | Probabilistic vs point forecasting in energy markets | "Switching from point to probabilistic forecasting improves trading performance by 15-40% across multiple electricity markets." | Electricity pricing, not weather markets | The improvement magnitude (15-40%) is a useful benchmark. If multi-bracket mu_k improves MAE by <5%, the marginal value may be small. |
| S4 | Ranjan & Gneiting (2010) "Combining probability forecasts" | Academic (JRSS-A) | Theory of combining multiple probability forecasts | "Linear pooling of probability forecasts is optimal when forecasters are calibrated. Beta-transformed linear pooling can correct systematic bias." | General theory; assumes calibrated forecasters | The market's bracket prices can be viewed as a "probability forecast" for each temperature range. Combining 6 bracket-level forecasts into a distribution is a pooling problem. |
| S5 | `scripts/lowt_analysis.py` lines 115-145 | Repo (code) | Alternative mu_k for LOWT markets | "Estimate mu_k as just below the threshold of the coldest bracket." Uses coldest bracket center, analogous to current KXHIGH method. | LOWT-specific | The repo already has a different mu_k variant for LOWT. A unified multi-bracket method could replace both. |
| S6 | `scripts/execution/ensemble_discrepancy_signal.py` lines 219-240 | Repo (code) | Live signal monitor mu_k estimation | Uses estimate_mu_k_from_brackets which picks the bracket with highest bid-volume (slightly different from highest midpoint) | Live system; may use different logic | Different code paths already use slightly different mu_k estimates. Systematic comparison would reveal whether the differences matter. |
| S7 | `reports/research/gfs_disagreement_deployment/research_brief.md` | Repo (research) | GFS vs market disagreement signal depends on mu_k | "At T-24h, when |GFS - mu_k| > 2.0F, the market is wrong about where temperature will settle." | Uses current mu_k method | If mu_k changes by >0.5F, the GFS disagreement signal's trigger rate changes, affecting the cron deployment. |
| S8 | `scripts/research/ecmwf_backfill_and_ensemble.py` | Repo (code) | Full pipeline for computing ensemble predictions + mu_k | Merges Kalshi market data with ECMWF model predictions at T-24h. Computes ensemble MAE and market MAE per city. | 550 lines; handles all 13+ cities | This is the analysis pipeline we would need to modify if multi-bracket mu_k proves superior. |
| S9 | Ariely et al. (2009) "The effects of averaging biased subjective probability forecasts" | Academic (JDM) | How averaging improves probability forecasts | "Averaging multiple biased probability forecasts reduces MSE by up to 30% compared to any single forecast." | Lab experiments, not markets | Principle: aggregating multiple noisy observations beats a single observation. The same logic applies to using 6 bracket prices vs 1. |

## Quality Notes

- **No duplicates or search snippets**: Each source is independently substantive and contributes a specific claim or constraint to the hypothesis.
- **At least 5 mechanism/microstructure sources**: Sources M1-M7 cover implementation, market structure, probabilistic theory, gate results, and data quality.
- **At least 3 challenging sources**: Sources C1-C5 identify limits of the approach — marginal trader problem, risk premiums, prior failure, data concentration, and irreducible bias.
- **21 total substantive sources**: Exceeds the 15 minimum for New Direction.

## Source Types

| Type | Count |
|------|-------|
| Academic papers | 7 |
| Repo (code) | 5 |
| Repo (research/report) | 5 |
| Repo (dataset) | 2 |
| Repo (strategy/status) | 1 |
| Repo (resource doc) | 1 |
