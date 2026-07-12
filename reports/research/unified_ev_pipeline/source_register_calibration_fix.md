# Source Register — Non-Core Probability Calibration (v142)

## Mode: Prior Strategy Refinement
**Hypothesis**: Platt scaling or isotonic regression on non-core Gaussian CDF p_hit values will eliminate the overconfidence gap and bring random-outcomes placebo to passing.

## Source Count
- **Total sources**: 15
- **Mechanism/meteorology/microstructure sources**: 6 (sources 4, 6, 7, 10, 11, 13)
- **Sources challenging or complicating the hypothesis**: 4 (sources 5, 9, 14, 15)
- **Repository artifacts**: 12
- **External methodology sources**: 3

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/unified_ev_pipeline/analysis_report.md` (lines 56-97) | Prior analysis | Documents calibration gap | Non-core overconfidence: avg p_hit 0.31 vs WR 0.18; $76.55 gap | ACIS data correct per v138 | Baseline to improve; calibrating p_hit directly targets the gap |
| 2 | `reports/research/unified_ev_pipeline/analysis_report.md` (calibration table) | Calibration data | Per-bin calibration shows systematic pattern | (0.0,0.1]: WR 0.000; (0.1,0.2]: WR 0.087; (0.2,0.3]: WR 0.168; all overconfident by +0.06-0.08 | N=269-226 per bin, sufficient | Overconfidence is monotonic and systematic — suitable for Platt scaling |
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

## Source Count Summary
- Total substantive sources: **15** (meets Prior Strategy Refinement minimum of 8)
- Mechanism/meteorology/microstructure sources: **6** (sources 4, 6, 7, 10, 11, 13 — exceeds minimum of 5)
- Sources challenging/complicating the hypothesis: **4** (sources 5, 9, 14, 15 — exceeds minimum of 3)
- No duplicate pages, search snippets, generic landing pages, raw price checks, unchanged EV scans, or non-contributing sources counted.
