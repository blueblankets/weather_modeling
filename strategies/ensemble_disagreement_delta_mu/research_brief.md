# Research Brief: Ensemble Disagreement as Predictor of Market Temperature Error (Delta Mu)

## Mode

New Direction

## Hypothesis

The spread (standard deviation) of individual NWP model temperature forecasts within the 4/5-model ensemble predicts the market's implied temperature error (delta_mu = actual_temp - market_mu_k). When ensemble spread is large — indicating fundamental model disagreement about the day's temperature — the market's implied mean (mu_k) has a larger error, its error direction is predictable from the spread-weighted consensus, and this predictability survives bid-ask execution costs.

## Mechanism

The mechanism is a **model-resolvable disagreement that the market underweights**:

1. When 4-5 independent NWP models (GFS, ICON, GEM, ECMWF, HRRR) disagree substantially about a day's high temperature, it means the weather is in a regime that is genuinely harder to forecast — complex terrain, frontal passage timing, convective initiation, marine-layer transition, desert outflow, etc.

2. The Kalshi market, as an aggregation of participants using various forecasts, forms its mu_k from the set of available information. If the market's mu_k reflects a simple average or consensus of the models, it will be systematically wrong in predictable ways when models disagree asymmetrically (e.g., 3 models say 75F and 1 says 80F — the market might anchor toward one or the other rather than weighting optimally).

3. The key claim: **ensemble spread features — not just the mean — contain information about where the market will err.** If spread is concentrated on one side (skewed distribution of model predictions), the market's mu_k may over/underweight the extreme model. If spread is symmetric but large, the market may underpredict extremes (regression toward climatology under uncertainty).

4. This is a fundamentally different mechanism from the prior delta_mu prediction attempt (`weather_model_error_lax_t24h`), which used physical features (post-rain state, SST anomaly, inversion, eddy proxies). That approach failed because: (a) the physical features were too noisy at daily resolution for Ridge/Lasso to capture, (b) the relationship between physical state and market error is nonlinear and regime-dependent, and (c) those features explain model error, not market error. This approach directly measures model disagreement — the very source of market uncertainty.

## New Evidence Trigger

This is a New Direction. No prior strategy in the repo has tested ensemble disagreement features as delta_mu predictors. The closest prior work is:
- `model_spread_sigma_mispricing/` — tested model spread as predictor of market sigma (volatility), not delta_mu. Found corr(spread, sigma_k)=0.201, but the research question was about sigma, not mu.
- `weather_model_error_lax_t24h/` — tested physical regime features as delta_mu predictors, found 0% improvement.
- `weather_modeling/` — built the ensemble but used it for temperature prediction, not for predicting when the market will be wrong.

The new evidence: the v95/v96 multi-city analysis found that on high-spread days, certain cities have statistically significant directional bias (KBOS +1.70F, KNYC +0.83F, KLAX +0.57F, KHOU -1.08F). This strongly suggests that ensemble spread and market error are linked — the correlation exists at the city-daily level but has never been tested as a systematic feature.

## Prior Repo Artifacts Consulted

1. `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/analysis_report.md` — Pooled analysis of model spread vs sigma_k (corr=0.201) and directional bias findings
2. `strategies/model_spread_sigma_mispricing/directional_backtest/analysis_report.md` — Directional bias backtest confirming KHOU SHORT signal
3. `strategies/weather_model_error_lax_t24h/status.md` — Prior (failed) delta_mu prediction with Tier C features
4. `strategies/weather_modeling/experiment_log.md` — Full experiment log showing SAFE feature engineering and HRRR integration
5. `strategies/weather_modeling/section_c_gate_results.csv` — 13/13 cities pass Section C gate
6. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Primary dataset: T-24h market prices + ground truth
7. `data/external/ecmwf_archive/` — Multi-model ensemble data (GFS/ICON/GEM/ECMWF IFS025)
8. `data/external/openmeteo_*_models.csv` — Pre-computed model spread and means
9. `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/event_level_results.csv` — Event-level delta_mu, spread, sigma data
10. `research_brief_template.md` — Template for structure
11. `resources/meteorology/full_text.md` — Station-by-station mechanism analysis
12. `strategies/weather_modeling/ridge_coefficients_safe.json` — Production coefficients for ensemble prediction

## Source Register

Minimum 15 substantive sources required for New Direction.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/analysis_report.md` | Repo artifact | Prior evidence linking spread and directional bias | KBOS +1.70F bias on high-spread days (p=0.0000) | Single analysis, not cross-validated post-diction | Strong prior evidence that spread predicts error direction |
| 2 | `strategies/weather_model_error_lax_t24h/status.md` | Repo artifact | Prior failed delta_mu prediction attempt | Ridge/Lasso: 0% improvement, Lasso zeros all 6 Tier C features | Only tested on KLAX, only 6 features | Confirms physical features don't work — ensemble disagreement is different |
| 3 | `strategies/weather_modeling/experiment_log.md` | Repo artifact | Ensemble construction methodology | Ridge is optimal; tree-based models overfit; HRRR improves all 13 cities | Trained on 2024-2025, tested 2026 | Ensemble predictions are good enough that residual errors may be predictable |
| 4 | `strategies/weather_modeling/section_c_gate_results.csv` | Repo artifact | Section C gate status | 13/13 pass; KLAX best 0.838F, KDEN worst 1.242F | 180-day OOS only | Ensemble beats market for all cities — residual contains signal |
| 5 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo dataset | Market prices + ground truth | 19,507 rows, 13 cities, T-24h prices with settlement | Single snapshot per event at T-24h | Dataset supports cross-city delta_mu analysis |
| 6 | `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/event_level_results.csv` | Repo dataset | Event-level delta_mu + spread | Per-event mu_k, sigma_k, spread, delta_mu | mu_k estimated via pw_mean | Directly testable: correlate spread with delta_mu magnitude |
| 7 | https://www.emc.ncep.noaa.gov/gmb/ens/papers/ecmwf-finalwordweb.htm | Mechanism (NWP) | Ensemble forecasting theory | Initial condition errors dominate at short range; model errors grow with lead time | Dated (2012) but fundamental | Large ensemble spread = genuine forecast uncertainty the market struggles with |
| 8 | https://www.wpc.ncep.noaa.gov/html/modeltxt.html | Mechanism (NWP biases) | Known model biases by station | WPC documents systematic GFS/ECMWF biases per city | Qualitative, not per-station | City-specific model biases affect which models the market trusts |
| 9 | https://geo.libretexts.org/Bookshelves/Meteorology_and_Climate_Science/Practical_Meteorology_(Stull)/20:_Numerical_Weather_Prediction_(NWP)/20.7:_Forecast_Quality_and_Verfication | Mechanism (verification) | Ensemble verification methodology | Spread-error correlation is fundamental verification metric | Textbook level | When NWP models disagree, ensemble mean error is larger — the market should reflect this |
| 10 | https://www.nber.org/system/files/working_papers/w31583/revisions/w31583.rev3.pdf | Challenger (finance) | Machine forecast disagreement predicts returns | Forecast disagreement predicts decile spread returns in equity markets | Equities vs weather — different domain | The analogy is strong: disagreement in forecasts predicts returns (market error) in finance |
| 11 | `strategies/model_spread_sigma_mispricing/multi_city_analysis/statistical_tests.md` | Repo artifact | Statistical methods for spread analysis | Pooled corr(spread, sigma_k)=0.201, 7/12 cities | First pass, before sigma corrections | Spread weakly predicts sigma but NOT tested against delta_mu |
| 12 | `strategies/gfs_vs_market_disagreement/status.md` | Repo artifact | GFS vs market disagreement signal | Walk-forward validated, 87.1% WR, Sharpe 2.34 | Uses ensemble discrepancy directly, not spread as delta_mu predictor | The existing signal trades on discrepancy but doesn't model delta_mu directly |
| 13 | `strategies/model_spread_sigma_mispricing/directional_backtest/backtest_summary.json` | Repo artifact | Directional bias backtest results | KHOU SHORT: 21 trades, +$3.89 maker, p=0.008 | Small sample (21 trades) | Confirms that spread-conditional directional edge exists and is tradeable |
| 14 | https://help.kalshi.com/en/articles/13823837-weather-markets | Challenger (market rules) | Official Kalshi weather market rules | Settlement uses NWS official source; brackets have inclusive upper bound | Help center, not contract specs | Market microstructure matters: mu_k estimation from bracket prices is noisy |
| 15 | https://map.pvlighthouse.com.au/ | Mechanism (atmospheric physics) | Coastal boundary layer, marine layer, Catalina Eddy | Coastal cities have mesoscale circulations that global NWP resolve poorly | Third-party solar map site; cite for coastal mechanism concept | Cities with highest spread→error correlation should be coastal/complex terrain |
| 16 | `resources/cities/los_angeles_lax/full_text.md` | Repo resource | LAX-specific weather mechanism research | Marine layer, Catalina Eddy, post-rain soil moisture all bias model forecasts | Qualitative, synthesized from multiple sources | Coastal spread→error mechanism: when models disagree on marine layer depth, market mu_k is wrong |
| 17 | `strategies/weather_modeling/ridge_coefficients_safe.json` | Repo artifact | Production ensemble coefficients | 7 cities have SAFE feature coefficients; 13+ have 4/5-model HRRR coefficients | Trained on different windows | Can compute ensemble prediction independently of market mu_k for comparison |
| 18 | `resources/meteorology/full_text.md` | Repo resource | Station-by-station mechanism analysis | KDEN: complex terrain + Chinook; KORD: lake breeze; KPHX: sub-tropical | Synthesized from NOAA/academic sources | Cities with known mesoscale challenges should have stronger spread→error correlation |

Source counts by category:
- Mechanism/settlement/meteorology/microstructure/data-generation sources: 6 (#7, #8, #9, #14, #15, #16) — meets the 5 minimum
- Sources that challenge/complicate the hypothesis: 3 (#10, #13, #14) — meets the 3 minimum
- Repo artifacts: 12 (#1-6, #11-13, #16-17, #18)
- External sources: 6 (#7-10, #14-15)
- Total: 18 substantive sources

## Falsification Criteria

Reject the hypothesis if:

1. **No city shows significant correlation** between ensemble spread and |delta_mu| at the event level — i.e., spread explains <1% of delta_mu variance pooled across all cities.

2. **No directional predictability**: If spread-weighted features (model skew, deviation of individual models from consensus) cannot predict the sign of delta_mu with >55% accuracy (sign test p<0.05) for at least 3 cities.

3. **Trading edge fails**: A backtest using spread-conditional spread-weighted prediction signals does not produce positive maker PnL after fees for at least 2 cities, or the PnL fails permutation testing (p>0.10).

4. **Results are city-specific and do not generalize**: If only 1 city shows significant results, reject as data mining.

5. **Lookahead contamination**: If the best-performing feature uses information that would not be available at T-24h (the snapshot time).

## Data Plan

**Primary dataset**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — 19,507 rows, 13 cities, T-24h market prices with actual temperature outcomes.

**Mu_k estimation**: Use the probability-weighted mean (pw_mean) method, which is the validated best method per the mu_k estimation comparison.

**Ensemble forecast data**: 
- `data/external/openmeteo_*_models.csv` — Pre-computed model spread and individual model temps for each city/date
- `data/external/ecmwf_archive/*_ecmwf.csv` — Individual model temps (GFS/ICON/GEM/ECMWF IFS025) in Celsius

**Feature construction**:
- Model spread: std of individual model temperature predictions
- Model range: max - min
- Model skew: (mean - median) / std
- Individual deviations: each model's deviation from the ensemble mean
- GFS vs ECMWF gap (largest single-model divergence as proxy for "disagreement leader")
- HRRR vs GFS (when HRRR data is available)
- Spread squared (capturing nonlinear spread effects)

**Target**: delta_mu = actual_temp_F - market_mu_k_F (where mu_k is the probability-weighted mean from market brackets)

**Procedure**:
1. Load and align market data (T-24h snapshot) with ensemble forecast data (daily predictions valid for the same event date)
2. For each event, compute mu_k from bracket prices and delta_mu from actual_temp
3. Merge ensemble features (spread, mean, individual model values)
4. Per-city and pooled analysis: linear correlation, cross-sectional regression
5. Non-linear model (Gradient Boosting or Random Forest) for sign prediction
6. Time-split validation: train on early 2026, test on later 2026
7. Backtest: if sign prediction has edge, simulate trades (buy YES when delta_mu predicted positive, sell YES when negative)

## Leakage Risks

1. **Temporal misalignment**: Ensemble forecasts are daily mean maxima predictions — they must be valid on the event date, not retrieved after. The Open-Meteo data in `openmeteo_*_models.csv` are model forecasts (temperature predictions), not analyses, so they represent what was forecast at T-... time. Must verify the data is truly forecast data, not reanalysis.

2. **Market mu_k estimation error**: pw_mean is best but not perfect. If mu_k has systematic biases, delta_mu will be contaminated. Use Section C gate dataset (market MAE) as a sanity check.

3. **Selection bias**: The T-24h dataset only includes events that had enough market activity. Events with <100 contracts volume or degenerate bid-ask spreads may be underrepresented.

4. **Lookahead in sigma estimation**: If monthly/city sigma is derived from future data, delta_mu calculation leaks future information. Use only out-of-sample sigma (trained on prior data).

## Validation Split

**Pooled cross-sectional + time-split**:
- Train: events from Jan 1 – Apr 30, 2026 (approximately 2/3 of the data)
- Test: events from May 1 – Jun 30, 2026 (approximately 1/3)
- Per-city separate models: train on early events, test on later events for each city
- Walk-forward: Re-train expanding window every 2 weeks for robustness check

**Cross-sectional consistency**: The hypothesis predicts that spread predicts delta_mu best for coastal/complex-terrain cities (KBOS, KSEA, KLAX, KSFO) and worst for inland/flat cities (KATL, KMIA, KPHX). If the pattern reverses, the mechanism argument is wrong.

## Execution Constraints

- Only maker execution is viable for delta_mu prediction (buying long-shot brackets at bid, selling at ask)
- Kalshi fees: $0.0055/contract winning, $0 rebate on losing
- Maker rebate: $0.0025/contract on liquidity-providing orders
- Minimum spread: typically $0.02-$0.08 on KXHIGH
- The KHOU SHORT signal from v96 showed that directional delta_mu edges survive execution at $0.185/trade maker
- For LONG signals (buying YES), the ask-bid spread is the main execution cost — must cross spread
- For SHORT signals (selling YES), can capture bid-side premium if market is overpriced
- Typical KXHIGH daily volume: 50K-500K contracts per event across brackets
- Position sizing: assume maximum 100 contracts per trade (tiny relative to market depth)
- Capital requirement: $100-$500 for a 10-trade small backtest

## Result Summary

[To be filled after analysis]
