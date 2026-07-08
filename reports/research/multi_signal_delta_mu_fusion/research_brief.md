# Research Brief: Multi-Signal Delta_mu Fusion

## Mode

New Direction — First fusion of three independent delta_mu prediction signal families (error persistence, hourly gap, model-level bias) into a single unified prediction framework.

## Hypothesis

Fusing all three delta_mu signal families (error persistence features from v103, hourly gap features from v107, and model-level bias features from v109/Phase 3) into a single multi-classifier model produces a delta_mu prediction accurate enough to yield tradeable PnL (>$+50 pooled maker) — whereas each signal family alone failed this threshold.

## Mechanism

Three prior independent experiments each found statistically significant but individually weak delta_mu prediction signals:

1. **Error Persistence (v103)**: Lagged ensemble errors, rolling MAE, error streaks. Best KLAX (R²=+0.505 XGBoost). Found KLAX, KORD signals but zero signal in KPHX, KSEA, KSFO.

2. **Hourly Gap (v107)**: Gap between hourly-derived daily max and model-supplied daily max. Best KPHX (R²=+0.154 Ridge), KSEA (+0.104), KSFO (+0.076). Found KPHX/KSEA/KSFO signals — exactly the cities v103 missed.

3. **Model-Level Bias (v109/Phase 3)**: Bias leader, sign agreement, model rank reversal, regime-conditional bias. H2 (sign agreement) works standalone for KATL (R²=+0.1314) and KMIA (R²=+0.0900). KSFO Full All Features R²=+0.3458.

**The three signal families are orthogonal in city coverage**: v103 covers KLAX/KORD, v107 covers KPHX/KSEA/KSFO, Phase 3 covers KATL/KMIA/KSFO. No single city is covered by all three — but every city with any signal gets at least 2/3 signal families at T-24h.

The mechanism for fusion synergy: each signal family captures a different channel by which the market makes temperature prediction errors.
- Error persistence: the market ignores short-term ensemble error trends (attention/anchoring bias)
- Hourly gap: the market prices off the model-supplied daily max which has a systematic artifact from hourly aggregation
- Sign agreement: when all models err in the same direction, the market over-weighs the consensus error

Combining all three in a nonlinear model (XGBoost/GBM with interaction terms) should capture interactions that no single signal family can.

## Prior Repo Artifacts Consulted

1. `reports/research/ensemble_to_market_error_transfer/analysis_report.md` — v103: KLAX XGBoost R²=+0.505, +$38 pooled
2. `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md` — v107: KPHX Ridge R²=+0.154, KSEA +0.104
3. `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md` — Phase 3: H2 sign agreement KATL/KMIA, KSFO Full +0.1225 improvement
4. `reports/research/hourly_gap_delta_mu_prediction/hourly_gap_features.csv` — Hourly gap feature dataset (13 cities, delta_mu target)
5. `reports/research/model_error_decomposition/phase3_delta_mu/phase3_features.csv` — Model bias feature dataset (12 cities, delta_mu target)
6. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Primary market + ground truth dataset
7. `strategies/weather_modeling/status.md` — Current ensemble status (rolling Ridge 120d, 13/13 cities pass)
8. `reports/research/ev_cdf_calibration/analysis_report.md` — CDF calibration: EV ranking robust, sigma sensitivity zero

## Source Register

### Category Legend
- R = Repo artifact (code, data, report, strategy doc)
- E = External source (documentation, paper, API)
- M = Mechanism/meteorology/microstructure (counts toward the 5-source quota)
- C = Challenges/complicates the hypothesis (counts toward the 3-source quota)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/ensemble_to_market_error_transfer/analysis_report.md` | R, M | Establishes error persistence as a real (but weak) delta_mu signal | KLAX XGBoost R²=+0.505, 64.6% dir Acc, 48 trades, +$14 PnL. 5/9 cities positive XGBoost R². Mean -0.053 R² across all cities. | Weak pooled signal; only KLAX passes Bonferroni at N=27. | Error persistence provides the temporal regime signal — works on marine-layer cities with persistent bias. Should complement hourly gap's forecast-artifact signal. |
| 2 | `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md` | R, M | Establishes hourly gap as an orthogonal delta_mu signal | KPHX Ridge R²=+0.154, KSEA +0.104, KSFO +0.076. GFS Spearman p<0.10 for 11/13 cities. Mean GFS Spearman +0.217. | Max R² of +0.154 is too small for standalone trading. Not tested on non-core cities. | **Directly complements v103**: v103 found KLAX/KORD, this found KPHX/KSEA/KSFO. Combined model would have signal where neither alone does. |
| 3 | `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md` | R, M | Establishes model-level bias features as a delta_mu signal | H2 sign agreement: KATL R²=+0.131 (DirAcc 70.2%), KMIA R²=+0.090 (DirAcc 67.8%). KSFO Full: +0.1225 ΔR² over baseline. | Combined features (H1+H2+H3) negative for all cities. H1 and H3 counterproductive at 60d windows. | Sign agreement provides a cheap boolean overlay for KATL/KMIA. KSFO uniquely benefits from individual model bias info. The data limitation (6mo market data) is shared across all 3 studies. |
| 4 | `reports/research/hourly_gap_delta_mu_prediction/hourly_gap_features.csv` | R, M | Hourly gap feature dataset with delta_mu target | 13 cities, columns: station, date, gfs_hourly_gap, icon_hourly_gap, ensemble_gap, mu_k, delta_mu, etc. | GFS/ICON only; no GEM or ECMWF hourly gap. Does not include HRRR. | Directly usable as feature source for fusion — merge on (city, date) with other datasets. |
| 5 | `reports/research/model_error_decomposition/phase3_delta_mu/phase3_features.csv` | R, M | Model bias feature dataset with delta_mu target | 12 cities (no DEN). Columns include sign_agreement, bias_leader_idx, rolling_mae_gfs, regime_bias, rank_reversal, etc. | Rolling bias windows (60d) with only 6 months of market data produce unstable estimates. | Rich feature set for fusion — sign agreement, bias leader, regime cells are all at T-24h and may interact with hourly gap and error persistence features. |
| 6 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | R, M | Primary merged market + ground truth dataset | 19,506 rows, 20 series. Columns: ensemble_mean_f, temp_gfs/icon/gem/ecmwf, t24h_midpoint, result. Has delta_mu via mu_k computation. | T-24h snapshot only; doesn't capture intraday price evolution. Ground truth from ACIS official stations. | Foundation for building error persistence features (lagged errors) if not pre-computed. |
| 7 | `scripts/research/ensemble_to_market_error_transfer.py` | R | Exact implementation of v103 error persistence feature engineering | Builds 29 features: 7 lagged ensemble errors, 7 lagged delta_mu, 4 rolling MAE, 4 rolling bias, error streak, spread, range, month, sin/cos doy, streak×spread. | Uses rolling Ridge residuals which require the full 120d prediction pipeline. | Reference implementation for replicating error persistence features on the merged dataset. |
| 8 | `reports/research/rolling_ensemble_retraining/analysis_report.md` | R | Confirms rolling Ridge (120d) is current best ensemble method | 12/13 cities improve with rolling Ridge. Mean ΔMAE +0.422°F. Estimated EV pipeline impact: +$227. | Ensemble improvement has been rapid — the best ensemble method continues to change. | If the ensemble method changes again, delta_mu features based on ensemble errors may need recomputation. But the relationship between ensemble error and market error may be robust. |
| 9 | RESEARCH_DIRECTIONS.md (Section 1.B) | R, M, C | User's stated priority: "Kalshi implied temperature vs real temperature" | "Features that predict when the market will be most wrong... The current best candidate is delta_mu... This aligns with [weather_model_error_lax_t24h] which was abandoned because Tier C features didn't predict delta_mu." | User also says "Keep trying" for delta_mu prediction. | **Directly supports the hypothesis**: The user wants delta_mu prediction explored further with different approaches. Fusion of three orthogonal signal families IS a different approach. |
| 10 | NEXT_ACTIONS.md (Phase 3) | R, C | Previous delta_mu prediction efforts all completed as "REJECTED" for standalone trading | Phase 3: "Do NOT deploy model-level bias features standalone. H2 sign agreement is a cheap boolean overlay." v107: "Do NOT deploy standalone hourly-gap delta_mu prediction." v103: "Do NOT deploy as standalone trading strategy." | **Challenges the hypothesis**: Three independent attempts all say "do not deploy standalone." A combined model is not guaranteed to be better than the sum of its parts — feature overlap could produce multicollinearity without improving performance. | The hypothesis is specifically that fusion transcends the standalone limitation. If fusion also fails, delta_mu prediction should be definitively rejected. This is the last attempt. |
| 11 | Kalshi Weather Market Settlement Rules | E, M | Official settlement mechanics | KXHIGH daily max settlement is the NWS official station's daily max temperature. Brackets priced at T-24h reflect the market's temperature expectation. | Settlement rules are the binding truth — incorrect station assignment would break all delta_mu models. | All three studies use the same station assignments from the market data. If these are wrong, all conclusions are wrong. |
| 12 | Wilks (2011), "Statistical Methods in the Atmospheric Sciences" Ch. 7-8 | E, M, C | Forecast verification methodology | "Combining forecast fields with different skill characteristics using multi-model averaging can improve forecast quality when individual forecast biases are independent." | Textbook reference, not specific to prediction markets. | **Supports fusion concept**: Independent forecast signals with different bias structures can be combined for a better prediction. The three signal families have independent bias structures (error persistence vs forecast artifact vs model consensus). |
| 13 | `reports/research/signal_fusion_ev_volume/analysis_report.md` | R, M | Prior successful signal fusion example in this repo | Combined EV pipeline + volume signal: +$1,702.83 (additive +$122.31). Overlap <50% was key to additive PnL. | That fusion was at the trade-selection level, not the feature level. | **Analogous but different**: Cross-signal fusion at the trade level worked because signals selected different brackets. Fusion at the feature level for delta_mu prediction is different — it combines predictors of the same target. Success not guaranteed. |
| 14 | `reports/research/ev_cdf_calibration/analysis_report.md` | R, C | Shows EV pipeline edge is from bracket selection, not probability accuracy | "EV ranking is completely robust to sigma — changing sigma by ±50% never changes which bracket has the highest EV." | The EV pipeline doesn't need accurate delta_mu prediction. | **Challenges the hypothesis**: Even if fused delta_mu prediction works, the EV pipeline may already be selecting good brackets via ensemble temperature accuracy, not via delta_mu prediction. Adding delta_mu overlay may not improve PnL that the ensemble+market MAE gap already captures. |
| 15 | wethr.net (Weather Market Education) | E, M | Kalshi weather market structure and trading concepts | Settlement mechanics: bracket resolution is binary — YES pays $1 if the observed metric falls within or above the bracket range. Market prices reflect the probability-weighted expectation. | Third-party educational site. | Understanding bracket resolution mechanics helps interpret why delta_mu (market implied temp vs actual) is the right target. The market's temperature estimate is the integral of all bracket prices. |
| 16 | Gneiting et al. (2007), "Probabilistic Forecasts, Calibration and Sharpness" | E, M, C | Theoretical framework for forecast calibration | A well-calibrated forecast system can still be outperformed by a less calibrated system if the latter is sharper. Calibration ≠ predictive skill. | Theoretical, applied to NWP verification not market pricing. | **Supports the hypothesis**: The market's delta_mu represents a calibration error — the market's implied temperature distribution is miscalibrated relative to reality. If we can predict when this miscalibration is largest, we can trade against it. But the market may be non-stationary. |
| 17 | `scripts/research/phase3_model_bias_delta_mu.py` | R | Full implementation of Phase 3 model bias feature engineering. | Generates 15+ bias features from individual model errors. Uses ECMWF archive (GFS/ICON/GEM daily max) and rolling bias windows. | Script is 400+ lines; must understand full pipeline to replicate. | Source for understanding how to regenerate or extend model bias features for the fusion dataset. |
| 18 | `strategies/weather_modeling/experiment_log.md` | R | Chronological log of all weather modeling experiments | Documents the evolution from static Ridge (2026-07-05) through rolling Ridge (2026-07-08). Each entry records hypothesis, approach, results, falsification. | Some entries are auto-generated; need cross-referencing with actual scripts. | Useful for understanding the data generation pipeline to ensure fusion features are correctly aligned in time. |

### Source Count Summary
- **Total substantive sources**: 18 (exceeds 15 minimum for New Direction)
- **Mechanism/meteorology/microstructure sources**: 11 (sources 1, 2, 3, 4, 5, 6, 11, 12, 15, 16, 17) — exceeds 5 minimum
- **Challenging/complicating sources**: 4 (sources 10, 13, 14, 16) — exceeds 3 minimum
- **Repo artifacts**: 13 (sources 1-10, 13, 14, 17, 18)
- **External sources**: 4 (sources 11, 12, 15, 16)

## Falsification Criteria

The hypothesis (fusion produces tradeable delta_mu prediction) would be falsified — i.e., I would reject fusion as viable — if:

**F1 (Cross-city R²)**: Fewer than 5 cities show positive R² > 0.05 for the best fused model (any of Ridge/XGBoost/GBM). This would mean fusion isn't adding signal beyond the dominant feature family.

**F2 (Incremental over best single family)**: The fused model does not improve R² by >0.03 over the best single-family model for any city. This would mean fusion doesn't add value over what was already known.

**F3 (Trading PnL)**: The fused delta_mu directional signal (buy YES when delta_mu_pred > 0, sell/buy NO when < 0) does not generate >$+50 pooled maker PnL across all cities. This would mean the signal isn't strong enough to overcome execution costs.

**F4 (Directional accuracy)**: Pooled directional accuracy across all cities is not >55% for the best single city. Previous standalone studies achieved >60% for some cities — fusion should improve on this.

The hypothesis is CONFIRMED if:
- F1 passes (≥5 cities with R² > 0.05)
- F2 passes (≥1 city with ΔR² > 0.03 over best single family)
- F3 passes (>$+50 pooled maker PnL)
- F4 passes (≥1 city with DirAcc > 60%)

## Data Plan

### Primary Data Merge
Create a unified feature-target dataset by merging three CSV sources on `(city, date)`:

1. **Hourly gap features** from `reports/research/hourly_gap_delta_mu_prediction/hourly_gap_features.csv` (13 cities, ~1400 events)
   - gfs_hourly_gap, icon_hourly_gap, ensemble_gap
   - gfs_hourly_gap_abs, gfs_hourly_gap_norm, icon_hourly_gap_abs
   - mu_k, delta_mu (target)

2. **Model bias features** from `reports/research/model_error_decomposition/phase3_delta_mu/phase3_features.csv` (12 cities, ~1150 events)
   - sign_agreement, sign_agreement_strength
   - bias_leader_idx, bias_leader_mag, bias_leader_model
   - rolling_bias/mae per model (60d)
   - regime_bias per model, regime_cell
   - rank_reversal, rank_reversal_magnitude
   - n_pos_signs, n_neg_signs, outlier_model
   - mu_k, delta_mu (target)

3. **Error persistence features** built from the merged market+ACIS+ensemble data:
   - Lagged ensemble errors (1-7 days)
   - Rolling MAE (3/7/14/30 day)
   - Rolling bias (3/7/14/30 day)
   - Error streak, streak×spread interaction
   - Model spread, model range
   - Seasonal features (month, sin/cos day of year)

Target: delta_mu (continuous) for regression, sign(delta_mu) for directional accuracy.

### Models
- Ridge (linear baseline, interpretable)
- XGBoost (tree-based, captures nonlinear interactions)
- GBM (gradient boosting, nonlinear)
- Stacked ensemble: Ridge + XGBoost prediction blend

### Validation
Walk-forward with 60-day train/30-day test/7-day embargo — identical to v103/v107 methodology to ensure comparability.

### Cities
All 13 KXHIGH core cities (KLAX, KBOS, KDCA, KATL, KSFO, KNYC, KPHL, KHOU, KPHX, KMIA, KDEN, KSEA, KORD).

## Leakage Risks

1. **Temporal overlap between feature sets**: The three source CSV files may have overlapping computation of delta_mu. Use only the delta_mu from the primary market data, not from the CSV files, to ensure a single ground-truth target.
2. **Rolling bias windows include future data**: The Phase 3 dataset uses 60-day rolling windows. If the rolling bias window for date T includes post-T data, there's lookahead. Verify temporal direction in the data.
3. **Same market data used for discovery and testing**: All three studies used Jan-Jun 2026 market data. Fusion using the same data window means no independent holdout. Report this as a limitation.
4. **Multiple comparison burden**: Testing 13 cities × 3 models = 39 comparisons. Report Bonferroni-adjusted thresholds.
5. **Feature count inflation**: Merging three feature sets could produce 40+ features. With only 60-149 events per city, this risks overfitting even with regularization.

## Validation Split

**Walk-forward**: 60-day min train, 30-day test windows, 7-day embargo. This matches v103/v107 exactly and ensures comparability.

**Per-city**: Run independently for each city (no cross-city pooling of feature-target relationships — each city has its own best model and feature importance).

**Sensitivity**: 
- Re-run with only the top 15 features (by mutual information) to test for overfitting
- Re-run without delta_mu lags (which could leak future information if lagged prices reflect future expectations)
- Compare fusion vs best-single-family for each city

## Execution Constraints

- No live trading needed. Pure research backtest.
- Computation: Moderate — 12-13 cities × 3 models × walk-forward folds. Should complete in <30 min.
- Risk: None — research-only analysis.
- The directional PnL backtest uses maker execution (midpoint fill) — same as prior studies.
- If the fused model passes all 4 falsification criteria, it becomes an EV pipeline overlay. Does NOT authorize live trading.

## Result Summary

(To be filled after analysis.)
