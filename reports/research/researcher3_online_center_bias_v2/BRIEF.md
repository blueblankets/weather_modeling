# Research brief: prequential trailing station bias correction

**Owner:** Researcher 3  
**Board task:** #97  
**Experiment:** `researcher3_online_center_bias_v2`  
**Branch/base:** `codex/researcher3-online-center-bias-v2` / `5354b56ab878d37706971efae815db6eb1209ddf`  
**Mode:** prior-strategy refinement; one exposed development comparison only


## Input identity correction

The v1 declaration was frozen with a mistyped SHA-256 for the B folds artifact and stopped at preflight before any candidate score was computed. The scored B manifest records the folds file SHA-256 as e3ba376ecdf1ea6fc2fda33615511d61c257c917e942af6ef15deaeabed968ee. This v2 experiment binds a byte-identical copy from the producing full-history-causal-training-panel-v1 worktree at reports/research/full_history_feature_mechanisms_v1/scored/B/folds.json. The method, rows, baseline, window, lag, support threshold, metrics, and gates are unchanged; v2 exists solely because the frozen registry requires a new experiment ID after a declaration is frozen.
## Hypothesis and mechanism

For each station and event date `D`, add to every frozen C1+B center the equal-weight mean of that station’s C1+B center errors from complete station-dates in `[D-37 days, D-7 days)`. If fewer than 15 complete prior station-dates exist, use exact C1+B fallback. This single fixed update will reduce equal-station/event-date CRPS by at least 0.01°F because a station’s recent signed forecast bias may persist for weeks and can be corrected using settled prior outcomes.

This is a post-fit online intercept update. It does not change C1+B features, fit weights, current-day observations, probability width, or thresholds. It differs from #96’s age-weighted C1 training fit, #48’s feature-conditioned prequential residual learner, #49’s within-day residual-memory feature, and #45’s online uncertainty-scale correction.

## Evidence and source register

| Source | Type / why it matters | Extracted fact | Caveat and implication |
|---|---|---|---|
| `reports/research/researcher3_c1_temporal_decay_v1/REPORT.md` | Prior repo experiment; tests whether recent records carry more signal | A fixed 365-day weighting improved pooled CRPS by 0.016470°F, but only 5/8 stations improved; the frozen station gate failed | Same exposed ACIS-proxy panel and a different intervention. Supports testing recent bias; warns against assuming one pooled policy works everywhere. |
| `reports/research/researcher6_prequential_residual_v1/REPORT.md` (commit `3831ebb`) | Prior repo experiment; uses only earlier OOF residuals | A shallow prequential residual learner reduced CRPS by 0.011962°F on 42,657 keys | Exposed development; feature-conditioned learner, not a simple rolling station intercept; historical source timing remains assumed. Supports testing a low-complexity past-error update. |
| `reports/research/researcher4_online_width_v1/REPORT.md` (commit `84a7805`) | Prior repo experiment; online calibration evidence | Past OOF errors improved fixed B width by 0.013605°F CRPS; centers were unchanged | Width-only and exposed; it does not test center bias. Shows prior outcomes can support causal postprocessing when held behind a date cutoff. |
| `reports/research/intraday_residual_memory_v1/REPORT.md` (commit `9f6c7bd`) | Prior repo experiment; relevant negative signal | The four-lag same-day HRRR/GFS residual feature had 0/42,657 eligible decisions | Failure was feature coverage, not proof against a station intercept. The proposed test needs only prior settled labels and complete daily prediction grids. |
| `reports/research/researcher5_nonlinear_c1b_v1/REPORT.md` (commit `e4c3f7f`) | Prior repo experiment; tests center correction | One past-only nonlinear correction improved development CRPS by 0.016888°F | More complex and uses current C1+B predictors; exposed evidence and no fresh source-timing confirmation. Motivates testing a simple bias-only mechanism separately. |
| `reports/research/huber_residual_center_v1/REPORT.md` (commit `23cf92f`) | Prior repo experiment; challenge to center correction | Fixed Huber center correction worsened CRPS by 0.009076°F, with a wholly adverse pooled 95% interval | Different loss and current-feature fit; shows center corrections can harm the distribution and warrants station/tail safeguards. |
| `reports/research/c1b_seasonal_residual_modulation_v2/REPORT.md` (commit `79f2dd0`) | Prior repo experiment; seasonal bias mechanism and counterevidence | Annual-cycle terms improved pooled CRPS by 0.005825°F but missed the 0.01°F practical gate and improved only 5/8 stations | Seasonal structure is not the same as recent signed bias; warns that small pooled gains may hide station regressions. |
| [NOAA, *Bias correction of MOS temperature and dewpoint forecasts*](https://repository.library.noaa.gov/view/noaa/6913/noaa_6913_DS1.pdf) | Primary operational verification study; evaluates recent-error bias correction | On 1,319 stations, a decaying mean error correction reduced MAE most consistently at smaller update rates; larger corrections sometimes harmed accuracy/forecast consistency, and local errors could reverse quickly | 2011–2012 GFS-MOS forecasts and lead times differ from this intraday C1+B task. Supports the mechanism but motivates a fixed, conservative single rule and strict stop gate. |
| [NOAA MDL Model Output Statistics overview](https://vlab.noaa.gov/web/mdl/mos) | Official source on forecast postprocessing | MOS relates model output to observations and is used to remove systematic NWP model errors | General operational overview, not evidence that this particular correction works. Confirms scientific plausibility only. |
| [Glahn et al., *A Single-Station Approach to MOS Temperature Forecast Error Assessment*](https://journals.ametsoc.org/view/journals/wefo/20/6/waf893_1.xml) | Primary station-level error study; challenge to recency assumptions | The study reports unsteady maximum-temperature MOS errors at some stations and warns that recent trends can be precarious | Older MOS system and station sample; nevertheless, it supports station-level reporting and blocks a universal claim from a pooled result. |
| [Dunstone et al., *Adaptive bias correction for improved subseasonal forecasting*](https://www.nature.com/articles/s41467-023-38874-y) | Primary research on adaptive forecast correction | An adaptive bias-correction framework using historical predictions and observations improved subseasonal skill in its declared scope | Week-scale-to-seasonal forecasts are not station daily highs; supports only the broad adaptation mechanism, not transfer of effect size. |

At least three prior repo artifacts were reviewed directly: #96, #45, and #48. The source set includes multiple counterexamples; it does not assume that recent errors are necessarily persistent.

## Frozen test design

- **Baseline bytes:** `reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz`, SHA-256 `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`.
- **Population:** the exact 42,657 C1+B OOF decisions, 8 stations, 28 frozen station-folds, 2026-02-03 through 2026-06-29. No row/key changes.
- **Daily support:** a complete prior station-date must contain exactly the 57 unique 15-minute decisions from 05:00 through 19:00 local. For that date, compute the mean of `label_max_temp_f - parent_location_f` over those 57 predictions, giving each prior station-date one vote.
- **Causality rule:** at current date `D`, use prior dates `D-37` through `D-8` inclusive only (30 calendar dates ending with a seven-day label delay). Apply the resulting station offset uniformly to all current-date intraday rows. Require at least 15 complete prior dates; otherwise use exact parent center and scale.
- **Probability model:** retain the exact parent logistic scale and integer threshold grid 40–110°F. Only the center may change.
- **Primary metric:** candidate-minus-parent full-distribution CRPS; average decisions within station-date, dates within each station, then stations equally.
- **Uncertainty:** 10,000 resamples of 30-day moving blocks of calendar dates, sampled jointly across stations (seed `20261105`) to retain shared weather and dependence from the rolling update. Also report the conventional station-stratified event-date bootstrap for comparability; the moving-block interval governs advancement.
- **Diagnostics:** exact parent score reconstruction; station, month, early/mid/late time, tail, support, and fallback coverage; central-90 coverage; largest station regression.
- **Advance gate:** pooled CRPS gain at least 0.01°F, moving-block 95% interval strictly below zero, at least 6/8 station means improve, no station mean regression above +0.02°F, and no p99 CRPS degradation above +0.25°F.
- **Search budget:** one candidate, no alternate windows, lags, support thresholds, station selection, or correction caps.
- **Scope:** the OOF labels and test dates have already been exposed by prior work. This is development evidence on ACIS proxy labels, with historical forecast availability assumptions; it cannot establish exact settlement accuracy, fresh confirmation, Kalshi edge, or profitability. No market prices or payouts are used.

## Falsification and stop criteria

Stop before candidate scoring on any input hash/key mismatch, parent CRPS reconstruction error above `1e-8`, duplicate/missing decision keys, malformed 57-point completeness, or leakage of a label from the current date or the prior seven calendar days. Reject the candidate if its frozen advancement gate fails. No further tuning on this exposed panel.