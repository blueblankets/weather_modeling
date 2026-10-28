# Station Residual Partial Pooling v1 — Weather Score

- **Status:** weather score locked; final paired market comparison is in `REPORT.md`
- **Experiment:** `station_residual_partial_pooling_v1`
- **Branch:** `codex/station-residual-partial-pooling-v1`
- **Forecast lock:** commit `1b38f2c`
- **Weather scorer:** commit `e81e8ec`
- **Research identity:** Researcher 2

## Result

The candidate improves the preregistered equal-station/date weather CRPS point
estimate by **0.011488°F** versus the synchronized refit C1 comparator. The
paired event-date stratified 95% bootstrap interval is **[-0.021545,
-0.001592]°F**, so the primary weather gate passes. C1 CRPS is 0.907837°F and
candidate CRPS is 0.896349°F.

The station safety gate fails. KATL, KDEN, and KPHX exceed their frozen maximum
degradation of +0.02°F. Consequently, the candidate does not pass the complete
weather screen and is not a promotion candidate. The predeclared Kalshi bracket
and market comparison remains to be evaluated after this weather checkpoint is
committed.

## Scope and method

This is one retrospective, walk-forward development comparison over the frozen
January 31–June 29, 2026 five-block schedule. It contains 55,219 shared
out-of-fold decisions across 1,057 station-dates and all eight registered
stations. The target is the existing ACIS daily-maximum proxy, not settlement-
exact Kalshi truth.

The candidate is the frozen shared residual response with penalized station
intercept and slope deviations. It uses the same 25 feature columns, C1
absorbing floor, and fold-specific logistic scale as the synchronized local C1
refit. Hyperparameters were selected on each fold's causal calibration window.
No test labels or market prices entered forecast generation. This scoring run
joined labels only after the forecast file and manifest were committed.

For each row, CRPS is the sum of squared errors over the 71 integer survival
thresholds from 40°F through 110°F. Scores are averaged within station-date,
then across dates within station, then equally across the eight stations. The
95% interval uses 10,000 paired bootstrap draws, resampling 30 dates within
each test block and sharing each draw across stations and forecast arms.

## Station and fold results

| Station | C1 CRPS (°F) | Candidate CRPS (°F) | Candidate − C1 (°F) | Equal-date MAE C1 → candidate (°F) | Frozen station gate |
|---|---:|---:|---:|---:|---|
| KATL | 1.039646 | 1.070331 | +0.030685 | 1.354767 → 1.406435 | Fail |
| KAUS | 0.992901 | 0.949436 | −0.043465 | 1.314678 → 1.220053 | Pass |
| KBOS | 1.006546 | 0.964942 | −0.041604 | 1.432991 → 1.392930 | Pass |
| KDEN | 0.932387 | 0.968923 | +0.036536 | 1.365072 → 1.431134 | Fail |
| KLAX | 0.907596 | 0.842271 | −0.065325 | 1.195504 → 1.154802 | Pass |
| KMSY | 0.828276 | 0.747354 | −0.080921 | 1.342616 → 1.214101 | Pass |
| KPHX | 0.676917 | 0.738338 | +0.061420 | 0.994322 → 1.038728 | Fail |
| KSEA | 0.878427 | 0.889199 | +0.010772 | 1.145654 → 1.217696 | Pass |

Fold equal-station/date CRPS deltas (°F), folds 1–5: **−0.022273, −0.007525,
−0.043730, −0.002712, −0.004844**. The equal-station mean of station-level
equal-date MAE is 1.268201°F for C1 and 1.259485°F for the candidate; MAE is
descriptive and was not a pass gate.

Overall mean survival bias across all decisions and thresholds is −0.003906
for C1 and −0.003806 for the candidate. These aggregate calibration summaries
do not substitute for bracket-level tail checks.

## Interpretation and limitations

The aggregate CRPS improvement is larger than the preregistered practical
threshold and its interval excludes zero, but the gain is uneven: five stations
improve and three violate the explicit station guardrail. This is evidence that
the selected shrinkage fit helps some locations while harming others; it does
not justify a global default.

The panel is exposed retrospective development evidence. The ACIS target and
accepted +30-minute LAV history are not settlement-exact or receipt-time
certified. No claim about Kalshi bracket performance, market outperformance,
execution, fees, liquidity, fills, or realized returns is available from this
weather-only result. Market prices were not read in this scoring run.

## Reproducibility

- Locked forecast file SHA-256: `581432e0db394e67e7c4c16d6a2371b1bc244feb25efd687b96ce6a80229e294`
- Weather scorer SHA-256: `0cf758fa6ff33ed75837e360c197dd5bbd32051a7ccc13143457a4c2ab210042`
- Scored rows SHA-256: `1ea9f01a1da5ca32fe3faa6fd1e672847bfb8c5a65650e5c4560e6e317d84ba2`
- Weather summary JSON SHA-256: `c0f5ba29425bcc775473e07dcdc0d803185c42eaeecb75d91a96937021634474`
- Exact summary and station/fold metrics: `weather_scored/weather_scores.json`
- Row-level scored evidence: `weather_scored/scored_rows.csv.gz`
- Forecast keys: 55,219 unique keys; candidate and C1 key sets exactly match.
- An independent reconstruction from the scored-row artifact reproduced the
  primary delta, all eight station deltas, and the paired bootstrap interval
  within 2e-13°F.
- `market_data_read=false`; `market_score_emitted=false`.
