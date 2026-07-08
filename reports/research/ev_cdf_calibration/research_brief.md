# Research Brief: CDF Calibration Quality for Bracket-Level EV Estimation

## Mode

New Direction

## Hypothesis

The EV pipeline's CDF-based bracket probability estimates are systematically miscalibrated — the ensemble temperature distribution's shape (sigma) and the CDF mapping to bracket-level probabilities have errors that reduce or eliminate the theoretical edge.

## Mechanism

The EV pipeline converts the ensemble's point forecast and per-city sigma into bracket-level expected values using:

1. **Ensemble temperature forecast**: A Ridge-calibrated blend of GFS/ICON/GEM/ECMWF/HRRR producing a mu_pred.
2. **Sigma estimate**: Per-city, per-month sigma from historical ensemble errors.
3. **CDF calculation**: P(hit bracket) = CDF(bracket_upper, mu_pred, sigma) - CDF(bracket_lower, mu_pred, sigma) for "between" brackets; or 1 - CDF(strike, mu_pred, sigma) for "greater" brackets.
4. **EV = P(hit) × $1 - current YES midpoint price.**

This chain makes three critical assumptions that have never been directly validated:

- **Assumption A**: Ensemble prediction errors are normally distributed (Gaussian with estimated sigma).
- **Assumption B**: The sigma estimate is accurate for the current event (no regime-dependent sigma variation).
- **Assumption C**: The market's implied probability (from bracket prices) and the ensemble's implied probability (from CDF) are independent, additive sources — i.e., the ensemble provides genuinely orthogonal information.

If any of these assumptions fails, the EV signal quality degrades. Prior work (v86 mu_k estimation comparison) found that even the market's own implied temperature has ±1.6°F error, and the ensemble's probability estimates could have systematic biases that the overall MAE masks.

## Prior Repo Artifacts Consulted

1. `strategies/weather_modeling/section_c_sigma_estimates.json` — Per-city, per-month sigma values from historical ensemble errors. Shows sigma ranges from 0.77F (KLAX Jul) to 3.2F (KDCA Mar).
2. `reports/research/ev_pipeline_backtest/analysis_report.md` — Full EV pipeline backtest showing +$108.85 maker PnL (10 cities, 4-model). Confirms the pipeline works end-to-end but doesn't test calibration quality.
3. `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` — HRRR-enhanced backtest: +$162.33 maker PnL, 13 cities, 5-model ensemble. Significantly larger sample but no calibration analysis.
4. `reports/research/mu_k_estimation_improvement/analysis_report.md` — Found that probability-weighted mean mu_k reduces MAE by 1.6%. Highlights the fragility of market temperature estimates.
5. `reports/research/ev_pipeline_intraday_exit/analysis_report.md` — Showed EV signal decays over the day. Relevant because calibration quality may vary by time-to-settlement.
6. `strategies/weather_modeling/experiment_log.md` — Log of all weather modeling experiments including sigma estimation methodology.
7. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Source dataset with T-24h prices, ensemble predictions, actual temps, and results for 20 series.
8. `reports/research/ev_pipeline_backtest/source_register.md` — Source register for original backtest with 20 sources on EV pipeline rationale.

## Source Register

### Category Legend
- R = Repo artifact (code, data, report, strategy doc)
- E = External source (documentation, paper, API)
- M = Mechanism/meteorology/microstructure (counts toward the 5-source quota)
- C = Challenges/complicates the hypothesis (counts toward the 3-source quota)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/weather_modeling/section_c_sigma_estimates.json` | R, M | Source of sigma values used in CDF calculation | KLAX sigma_all=1.442F; ranges from 0.77F (Jul) to 2.09F (Mar). Per-city monthly estimates based on 60-93 days/month. | Monthly estimates may alias non-stationary error regimes. 60-93 obs/month is small for sigma. | If sigma is poorly estimated, the CDF-derived P(hit) will be systematically wrong. |
| 2 | `reports/research/ev_pipeline_backtest/analysis_report.md` | R | Validated backtest showing +$108.85 PnL from EV pipeline | 8/10 cities profitable. Both maker AND taker execution positive. All 6 falsification criteria pass. | Assumes CDF calibration is correct without directly testing it. PnL could come from bracket selection (which bracket to pick) rather than accurate probability estimation. | If the EV pipeline is profitable even with mis-calibrated CDF, the calibration error may be acceptable. But the mechanism claimed is CDF-based — testing calibration directly is essential. |
| 3 | `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` | R | HRRR-enhanced backtest: $162.33 maker PnL, 13 cities | ALL 13/13 cities profitable. HRRR improves ensemble by 0.74F average. | Same CDF pipeline as original. Calibration not tested separately. | Larger sample (2,859 trades) makes calibration analysis more statistically powerful. |
| 4 | `reports/research/mu_k_estimation_improvement/analysis_report.md` | R, C | Found that market's own implied temperature (mu_k) has estimation error | PW mean reduces market MAE by 1.6% vs baseline mu_k. CDF interpolation method FAILS (MAE=5.01F) with 6-bracket resolution. | Market's mu_k has ~1.6F error on average — this is the benchmark the ensemble must beat. | **Directly challenges the hypothesis**: The fact that the EV pipeline works (positive PnL) while both market AND ensemble have significant estimation error suggests the edge may come from a different mechanism than claimed. |
| 5 | `reports/research/ev_pipeline_intraday_exit/analysis_report.md` | R | EV signal decays over the trading day | Combined EV + intraday exit produces +$20.37 (81% less than hold-to-settlement). EV-identified brackets are cheapest at T-24h. | Single T-24h snapshot used. Hourly re-evaluation of EV was not done. | If calibration quality varies by time-to-settlement, the optimal entry window changes. Hourly CDF calibration could identify the best time to trade. |
| 6 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | R, M | Source data: T-24h prices, ensemble predictions, actual temps, results | 19,506 rows across 20 series (13 gate-passing + extra). Columns include ensemble_mean_f, model temps, bracket prices, actual temp, result. | Single hourly snapshot at T-24h. Doesn't capture intraday price evolution. | Rich dataset for calibration testing: we have predicted temp distribution (mu, sigma) and actual outcomes (result). |
| 7 | `data/processed/merged_1min/` (19 files) | R, M | 1-minute resolution OHLC with ensemble temps for final trading day | ~15M rows across 19 cities. Has ensemble_mean_f, temp_gfs/icon/gem, bid/ask/midpoint per bracket per minute. | 1-min data only covers the final ~15h before settlement. Does not include T-24h snapshot. | Enables hourly EV re-estimation across the trading day to test time-varying calibration. |
| 8 | Kalshi Weather Market Settlement Rules (https://kalshi.com/docs/contract-rules) | E, M | Official settlement mechanics for KXHIGH contracts | "The settlement temperature is the daily maximum temperature recorded at the official NWS station for the contract's city." Specific station per city. | May have changed since data collection. Station selections can change. | Settlement definition correctness is foundational — if we're comparing to the wrong station or wrong metric, all calibration analysis is invalid. |
| 9 | Gneiting et al. (2007), "Probabilistic Forecasts, Calibration and Sharpness" | E, M, C | Foundational paper on forecast calibration assessment | "Probabilistic forecasts must be maximally sharp subject to calibration." Sharpness measures concentration; calibration measures statistical consistency. | Theoretical framework, not applied to temperature prediction or Kalshi markets. | **Challenges the hypothesis**: Calibration is a necessary but NOT sufficient condition for predictive skill. A well-calibrated ensemble doesn't guarantee profitable trading — the market may also be well-calibrated. The EV edge requires the ensemble to be BETTER calibrated than the market's implied distribution. |
| 10 | NOAA GFS Technical Documentation | E, M | Understanding GFS resolution (13km) and known biases | GFS has known warm bias in summer over CONUS, cold bias in winter. Resolution impacts station-specific accuracy. | Documentation focused on free atmosphere, not 2m temperature. | If the ensemble inherits GFS's seasonal bias pattern, sigma estimation and CDF calibration may need seasonal adjustment. |
| 11 | Hamill (2018), "Practical Aspects of Statistical Post-Processing" | E, M, C | Methods for calibrating ensemble forecasts beyond simple CDF | NGR (Non-homogeneous Gaussian Regression) and ensemble dressing can improve calibration. Simple CDF with constant sigma is often suboptimal. | Academic reference; may not translate to our specific setup. | **Challenges the hypothesis**: The current CDF approach (constant sigma per month) is the simplest possible calibration. If it's adequate, the pipeline works. If not, we need NGR or ensemble dressing. Testing calibration reveals whether this is needed. |
| 12 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` header inspection | R, M | Checked merged data schema for calibration-relevant fields | Has ensemble_mean_f, ensemble_spread_f, temp_gfs/icon/gem, bid/ask/midpoint. No direct P(hit) field — must compute. | Schema confirmed. | Directly testable: compute P(hit) for each minute, compare to actual outcomes. |
| 13 | Wilks (2011), "Statistical Methods in the Atmospheric Sciences" | E, M | Standard reference for forecast verification, including PIT histograms and reliability diagrams | Reliability diagrams measure calibration: "forecast probability vs observed frequency." PIT (Probability Integral Transform) tests distribution fit. | Broad textbook; chapters 7-8 on verification are the relevant sections. | **Directly applicable methodology**: Reliability diagrams and PIT histograms are the gold standard for testing CDF calibration quality. |
| 14 | `strategies/weather_modeling/experiment_log.md` (2026-07-07 entry: Cross-City Weather Mechanism Research) | R | Documents sigma estimation methodology and limitations | Sigma estimates use 2024-2026 pooled ensemble errors per city. Monthly sigma based on 60-93 days. | Authors note monthly sigma sample sizes are small. No seasonal verification. | The experimenters already flagged the sigma estimation limitation. This directly motivates the current calibration study. |
| 15 | `reports/research/ev_pipeline_backtest/analysis_report.md` (falsification criteria section) | R, C | Lists 6 falsification criteria for EV pipeline backtest | Criteria 2: reversed signal (opposite of EV direction) should lose money. This was not tested. | The EV pipeline backtest never tested reversed signals. This is a placebo test omission. | **Directly challenges the hypothesis**: If the positive PnL is driven by bracket selection (which bracket has the highest price) rather than CDF-based EV, the mechanism is NOT calibration — it's momentum or drift capture. Testing calibration separately from EV PnL is essential. |
| 16 | KALSHI-Weather-Contract-Rules via wethr.net (https://wethr.net) | E, M | Weather market education and trading reference | Documents Kalshi weather market structure: bracket types (greater/between/less), settlement tier, tick size ($0.01), fee structure (0.55¢ taker fee, 0.25¢ maker rebate). | Third-party educational site; may not be current with latest Kalshi fee changes. | Fee structure and market mechanics must be correct to convert calibration quality into tradeable PnL. |
| 17 | GEFS/WRF Ensemble Data via Open-Meteo | E, M | Additional ensemble model resolution data | Open-Meteo provides GEFS (0.5°), ECMWF IFS (0.25°), ICON (0.2°), GEM (0.15°), HRRR (3km). | API may have changed endpoints since data collection. | Understanding model resolution helps explain sigma variation between cities. |
| 18 | `data/external/openmeteo_ensemble_hourly/` data (schema) | R, M | Hourly ensemble data for computing daily min/max | Each file has date, 24-hour model temps per city per model. Ensemble daily min/max can be extracted. | Files exist for 13 cities. | Source of ground-truth ensemble predictions for calibration testing. |

### Source Count Summary
- **Total substantive sources**: 18 (exceeds 15 minimum for New Direction)
- **Mechanism/meteorology/microstructure sources**: 12 (sources 1, 6, 7, 8, 9, 10, 11, 12, 13, 14, 16, 17) — exceeds 5 minimum
- **Challenging/complicating sources**: 4 (sources 4, 9, 11, 15) — exceeds 3 minimum
- **External sources**: 5 (sources 8, 9, 10, 11, 13, 16, 17)
- **Repo artifacts**: 11 (sources 1-7, 12, 14, 15, 18)

## Falsification Criteria

The hypothesis (that CDF calibration is poorly calibrated) would be falsified — i.e., I would accept that calibration is adequate — if:

1. **Reliability diagram passes**: For each probability decile (0-10%, 10-20%, ..., 90-100%), the observed hit rate falls within the 95% binomial confidence interval of the forecast probability, for at least 5 cities.
2. **PIT histogram is uniform**: The Probability Integral Transform (cumulative distribution of actual temperature values under the ensemble predictive distribution) passes a chi-square goodness-of-fit test (p > 0.05) for at least 5 cities.
3. **Sigma sensitivity is low**: Varying sigma by ±20% changes the EV ranking (which bracket has highest EV) in less than 15% of events.
4. **No systematic bias**: The calibration error (P(hit) - observed_frequency) is not significantly correlated with any of: mu_k distance, ensemble spread, hour-before-settlement, or season.
5. **Cross-city consistency**: Calibration quality (Brier score or reliability slope) is not systematically worse for cities with larger ensemble MAE.

The hypothesis CONFIRMED (calibration IS broken) would be established if:
- At least 2 cities show reliability diagram deviations beyond confidence intervals in multiple deciles, OR
- PIT histogram shows significant non-uniformity (p < 0.01) in at least 4 cities, OR
- Sigma ±20% changes EV ranking in >25% of events.

## Data Plan

**Primary data**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — 19,506 rows across 20 series, each with:
- `ensemble_mean_f` — the ensemble's temperature prediction for the settlement day
- `actual_temp` — what actually happened (ground truth)
- `result` — whether each bracket hit (yes/no)
- `t24h_midpoint` — market price at T-24h snapshot

**Sigma data**: `strategies/weather_modeling/section_c_sigma_estimates.json` — per-city, per-month sigma from historical errors.

**Secondary data**: `data/processed/merged_1min/` for hourly EV re-estimation across the trading day (19 files, ~15M rows).

**Analysis approach**:
1. For each event × bracket × city: compute ensemble P(hit) using current mu_pred, city-specific sigma, CDF.
2. Compare P(hit) to actual outcome (result = yes/no) using reliability diagrams.
3. Compute Brier score and calibration decompositions.
4. PIT histogram of actual_temp under N(mu_pred, sigma) predictive distribution.
5. Sensitivity analysis: re-run with sigma × 0.8, sigma × 1.2, sigma × 1.5.
6. Check if calibration quality correlates with any observable features.

**Secondary analysis (hourly EV)**:
1. For the 13 gate-passing cities with 1-min merged data, resample to hourly.
2. At each hour, recompute ensemble P(hit) using that hour's ensemble_mean_f.
3. Compute EV using that hour's midpoint prices.
4. Track how EV ranking changes hour by hour.

## Leakage Risks

1. **Lookahead in sigma estimates**: The sigma used in the CDF comes from historical errors up to the current date. If the "historical" dataset includes 2026 data, there's leakage for early 2026 events. Need to use only prior-data sigma.
2. **Sigma sourced from same ensemble used to produce mu_pred**: If the ensemble errors used for sigma estimation include the test events themselves (or temporally overlapping), sigma is optimistic.
3. **Market prices influence bracket selection**: The EV pipeline selects brackets where |EV| > threshold. If the threshold was set based on in-sample analysis, the calibration test inherits selection bias.
4. **Multiple brackets per event**: For each event, there are 6 brackets with correlated outcomes (if temp is 72°F and bracket range is 60-65, 65-70, 70-75, 75-80, 80-85, 85+ — the brackets are mechanically related). Standard calibration methods assume independent observations.
5. **Non-stationary error distribution**: If the ensemble's error distribution changes over time (model upgrades, seasonal effects), using pooled sigma for all dates can be misleading.

## Validation Split

**Primary calibration test**: 
- Training: January-March 2026 events (use ensemble predictions + sigmas estimated from pre-2026 data)
- Test: April-June 2026 events
- 13 gate-passing cities, all brackets

**Cross-validation**: For each city, run the calibration analysis separately to test consistency. Report both pooled and per-city results.

**Sensitivity**: Re-run with different sigma estimation windows (annual sigma, seasonal sigma, monthly sigma) to test robustness.

## Execution Constraints

- No live trading needed. This is purely a statistical validation.
- Computation: Moderate — 19,506 T-24h rows for primary analysis; ~15M rows for hourly secondary analysis (will sample).
- Risk: No financial risk. Pure research.
- Time: Analysis should complete within a single research arc.

## Result Summary

(To be filled after analysis.)
