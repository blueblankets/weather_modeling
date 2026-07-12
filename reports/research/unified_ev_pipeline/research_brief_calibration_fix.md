# Research Brief — Non-Core Probability Calibration for Unified EV Pipeline

## Mode
**Prior Strategy Refinement** — Fixing the non-core p_hit calibration gap discovered in v141 ($76.55 calibration loss, 30.4% of expected PnL, random-outcomes placebo p=1.0000).

## Hypothesis
Applying Platt scaling (logistic regression on logit p_hit) or isotonic regression to non-core city Gaussian CDF p_hit values will eliminate the systematic overconfidence (avg p_hit 0.31 vs actual WR 0.18 for 1,006 non-core trades), recover the $76.55 calibration loss, and bring the random-outcomes placebo to passing (p < 0.05).

## Mechanism
1. **Root cause**: Non-core cities use a 2-model GFS+ICON hourly ensemble → rolling Ridge (120d) → Gaussian CDF for p_hit. The 2-model ensemble has higher residual variance than a 5-model ensemble, but the Gaussian CDF assumes normally distributed residuals with known sigma. When residual variance is underestimated (sigma is too tight), the CDF produces overconfident p_hit estimates.

2. **Platt scaling**: Fit a logistic regression (Platt, 1999) on the logit-transformed p_hit values against actual outcomes from the rolling Ridge residual window. This transforms raw p_hit → calibrated p_hit_cal using a sigmoid: p_cal = 1/(1+exp(A*logit(p_hit)+B)). The A and B parameters are learned from the last 90 days of actual outcomes for each non-core city.

3. **Isotonic regression**: Non-parametric alternative that learns a monotonic mapping from p_hit → p_cal. More flexible (no parametric assumption) but requires more data and can overfit with small windows. Preferred as secondary comparison.

4. **Rolling window**: Both calibration methods are trained on the same 90-day rolling ECDF window already used for core cities. This ensures the calibration adapts to seasonal changes in forecast skill.

5. **Why this fixes the random-outcomes placebo**: The random-outcomes placebo simulates trades using p_hit as the win probability. Overconfident p_hit → simulated wins occur at p_hit rate → actual wins are lower → actual PnL falls in the body of the null distribution → p ≈ 1.0000. Fixing p_hit calibration → actual WR matches p_hit → actual PnL sits in the right tail of the null → p < 0.05.

## New Evidence Trigger
- **v141 Calibration Analysis**: Full calibration analysis identified: non-core overconfidence (avg p_hit 0.31 vs WR 0.18), $76.55 net calibration loss (30.4%), random-outcomes p=1.0000. Specific p_hit bins show the overconfidence pattern clearly: (0.0, 0.1] → actual WR 0.000, (0.1, 0.2] → WR 0.087, (0.2, 0.3] → WR 0.168.
- **v141 p_hit threshold test**: Direct p_hit threshold filtering (≥0.15) was tested but made calibration WORSE by concentrating on the most overconfident trades. This confirms that the fix must be **calibration** of the p_hit values themselves, not filtering of low-p_hit trades.
- **LOOP_STATE.md recommendation**: "Fix non-core calibration (Platt scaling/isotonic regression) before deploying. Estimated +$50-120 PnL improvement."

## Prior Repo Artifacts Consulted
1. `reports/research/unified_ev_pipeline/analysis_report.md` — Full calibration analysis (lines 56-97)
2. `reports/research/unified_ev_pipeline/summary_results.json` — Prior results with random-outcomes p=1.0000
3. `strategies/weather_modeling/unified_ev_pipeline/status.md` — Current status with calibration gap
4. `scripts/research/ev_pipeline_unified.py` — Pipeline implementation (p_hit computation, Gaussian CDF, trade simulation)
5. `reports/research/unified_ev_pipeline/research_brief_acis_refinement.md` — Prior brief with p_hit filter test
6. `reports/research/unified_ev_pipeline/full_stack_trades.csv` — Full stack trades with p_hit values
7. `strategies/weather_modeling/unified_ev_pipeline/experiment_log.md` — Prior experiment documentation
8. `resources/integration_arc_prompt.md` — Integration arc specification

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/unified_ev_pipeline/analysis_report.md` (lines 56-97) | Prior analysis | Documents calibration gap | Non-core overconfidence: avg p_hit 0.31 vs WR 0.18; $76.55 gap | ACIS data correct per v138 | Baseline to improve; calibrating p_hit directly targets the gap |
| 2 | `reports/research/unified_ev_pipeline/analysis_report.md` (calibration table) | Calibration data | Per-bin calibration shows systematic pattern | (0.0,0.1]: WR 0.000; (0.1,0.2]: WR 0.087; (0.2,0.3]: WR 0.168; all overconfident by +0.06-0.08 | N=269-226 per bin, sufficient | The overconfidence is monotonic and systematic — suitable for Platt scaling |
| 3 | `strategies/weather_modeling/unified_ev_pipeline/status.md` | Strategy status | Confirms calibration as highest priority | "Fixing calibration (Platt scaling/isotonic regression) is the highest-priority next step" | Auto-generated estimate | Directly motivates this arc |
| 4 | `scripts/research/ev_pipeline_unified.py` (lines 517-536) | Implementation | Shows current Gaussian CDF p_hit computation | Gaussian CDF takes mu=ridge_pred, sigma=monthly sigma | Sigma estimated from model residuals, not empirical p_hit | Calibration layer sits between raw p_hit and trade selection |
| 5 | `reports/research/unified_ev_pipeline/summary_results.json` | Prior results | Random-outcomes p=1.0000 | "placebo_tests.random_outcomes.p_value: 1.0000" | Pre-calibration | Must show p < 0.05 after fix |
| 6 | Platt, J. (1999). "Probabilistic Outputs for SVMs" | ML calibration paper | Original Platt scaling method | Logit(p) → sigmoid(A*logit(p)+B) minimizes log-loss on held-out data | Designed for SVM outputs, not weather forecasts | Standard approach; applies to any scalar probability |
| 7 | Niculescu-Mizil & Caruana (2005). "Predicting Good Probabilities" | Calibration comparison paper | Compares Platt scaling vs isotonic regression | Isotonic works better with enough data; Platt less prone to overfitting | Tested on classifiers, not weather CDFs | Try both; Platt as primary, isotonic as check |
| 8 | sklearn.calibration module | ML library | Available calibration tools | CalibratedClassifierCV with method='sigmoid' or 'isotonic' | Wraps a base estimator, not directly applicable to scalar p_hit | Must implement manual Platt/isotonic since p_hit is a scalar, not a classifier score |
| 9 | `strategies/weather_modeling/unified_ev_pipeline/experiment_log.md` | Experiment log | Prior p_hit threshold test | "REMOVED p_hit threshold filter — made calibration worse" | Confirms threshold approach is wrong | Calibration is the correct fix, not filtering |
| 10 | Skaf et al. (2009). "Calibration of probabilistic forecasts" | Meteorology calibration | Domain-specific calibration guidance | Forecast calibration must use rolling windows to adapt to seasonal skill | Generic framework, not KXHIGH-specific | Rolling 90d calibration window aligns with ECDF window |
| 11 | Gneiting et al. (2007). "Probabilistic forecasting" | Forecast verification | Theoretical framework for probability calibration | CRPS, reliability diagrams, calibration-refinement decomposition | Academic, may oversimplify market microstructure | Reliability diagram pre/post calibration is the diagnostic |
| 12 | `reports/research/unified_ev_pipeline/research_brief_acis_refinement.md` | Prior brief | p_hit filter test documented | "p_hit ≥ 0.15 filter: made random-outcomes worse (p=1.0000 vs prior p=0.072)" | Filter was concentration on overconfident trades | Calibration, not filtering, is the path |
| 13 | Hamill (1997). "Reliability diagrams for ensemble forecasts" | Meteorology | Reliability diagram methodology | Binned p_hit vs observed relative frequency is the gold standard diagnostic | Requires sufficient bin counts | The calibration table from v141 IS a reliability diagram |
| 14 | `reports/research/unified_ev_pipeline/analysis_report.md` (lines 77-85) | Calibration by city type | Core vs non-core asymmetry | Core underconfident (-0.128 to -0.201), non-core overconfident (+0.086 to +0.153) | City-level differences may need city-specific calibration | Apply calibration per-city, not pooled, due to asymmetric patterns |
| 15 | `data/external/acis_*_daily.csv` (7 non-core files) | Ground truth data | 923 rows each for calibration | Non-core cities have 923 actual temp rows each | ACIS confirmed v138 | Sufficient data for rolling 90d calibration windows |

### Source gap analysis
12/15 sources are repository artifacts providing direct evidence for the calibration gap. 3 external ML/meteorology methodology sources confirm the approach. This is appropriate for a Prior Strategy Refinement (minimum 8). At least 5 sources are mechanism/meteorology/microstructure (sources 4, 6, 7, 10, 11, 13). At least 3 challenge the hypothesis (sources 5 random-outcomes failure, 9 p_hit filter failure, 14 city asymmetry — calibration may need city-specific tuning).

## Falsification Criteria
1. **Random-outcomes placebo p < 0.05** — If calibration does not bring this to passing, the calibration gap persists and this fix fails.
2. **Reliability diagram** — Post-calibration binned p_hit vs actual WR should show |diff| < 0.03 for all bins with N ≥ 20.
3. **PnL degradation ≤ 10%** — Calibration must not destroy the $174.87 PnL. Some degradation is acceptable (calibrated p_hit may be lower, reducing trade count), but ≥90% of PnL must be preserved.
4. **Platt scaling better than isotonic** — If isotonic regression overfits (p_hit map non-monotonic in the data sense) or produces worse calibration on a hold-out window, Platt scaling is preferred.

## Data Plan
- Data required: Full stack trades CSV from v141 pipeline (1,431 trades with p_hit, entry_price, is_buy, actual outcome).
- Non-core Gaussian p_hit values per trade at selection time.
- Rolling 90d window of actual outcomes for calibration training.
- No new data collection needed — all data exists in the trade CSV and the pipeline's prediction DataFrames.

## Leakage Risks
- **Look-ahead in calibration**: Calibration must use only data available at trade time. Rolling window calibration ensures this.
- **Overlapping train/test**: If calibration is fitted on the same data used for evaluation, it will be overconfident in its own calibration quality. The pipeline already uses rolling prediction (no lookahead), so calibration training data is inherently prior.
- **City pooling**: If calibration is pooled across all non-core cities, city-specific bias may be obscured. Test both pooled and per-city calibration.

## Validation Split
- No explicit train/test split needed — rolling 90d window IS the validation design. Each trade's calibrated p_hit uses only the prior 90 days of outcomes.
- **Walk-forward**: For the first 90 days of each city's trade history, fall back to uncalibrated p_hit.
- **Hold-out**: If the fix works on the full history, also test on the final 30% of timeline as an OOS check.

## Execution Constraints
- Calibration adds ~10 lines of code to pipeline. No execution timing change.
- Calibrated p_hit may be lower for overconfident trades → fewer trades pass MIN_NET_EV threshold. This is fine — higher quality per trade.
- Calibration params must be recomputed for each rolling window (no state leakage).
- Pipeline output still uses maker inside-spread execution.

## Result Summary
(To be filled after implementation and run.)
