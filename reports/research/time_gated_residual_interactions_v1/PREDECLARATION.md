# Time-gated residual interactions — Researcher 4

Board task **#40**, isolated branch `codex/time-gated-residual-interactions-v1`.

This is a preregistered, retrospective **development** test of four nonlinear
interactions of local civil time with the *existing* GFS/HRRR
observation-minus-model residual and innovation signals. The parent is frozen
C1+B; no forecasts, data, features or labels will be fetched online.

The four appended terms are `h * hrrr_obs_residual_f`,
`h * hrrr_obs_residual_innovation_f`, `h * gfs_obs_residual_f`, and
`h * gfs_obs_residual_innovation_f`, with
`h = clip((local_hour-5)/14, 0, 1)` and local hour reconstructed from the
existing model's sine and cosine clock features. This is a fixed input
transformation; missing source values remain missing. The base architecture,
lag assumptions, target, max-temperature floor, correction clip and all
historical folds are unchanged. The candidate's alpha is selected by the
training fold's separate calibration dates; B's existing per-fold scale is
fixed for both arms. Same exact frozen parent keys, 8 stations, 28 folds and
42,657 out-of-fold decisions.

**Primary metric:** equal-station mean of station-date average candidate-minus-B
threshold-integrated CRPS (in degrees Fahrenheit); station/date-blocked 95%
bootstrap interval. Gates are fully specified in
`experiments/registry/time_gated_residual_interactions_v1.json`, including
station improvement, station safety, tail-safety, and practical magnitude.
All source identities are checked and parent B location and CRPS must
reproduce within 1e-8 before any candidate score is accepted.

**Pre-score identity amendment:** the first invocation stopped at parent
prediction hash verification without loading labels, fitting or scoring.
The registry initially omitted the final `c` of the expected parent prediction
SHA-256. The original release manifest and checkout-local manifest also have
different byte hashes (`651e0e...` vs `b651294...`) because of serialization;
their parsed JSON objects are exactly equal and both specify the same frozen
prediction hash, row count and source identity. The registry pins both the
original release identity and the actual local file hash; no metric, feature,
fold, gate or hyperparameter has changed.

The accepted parent C1 fold and B sidecar metadata have the same issue in
newer branches. Therefore, the scorer resolves those hash-checked research
inputs read-only from the existing local
`.worktrees/full-history-causal-training-panel-v1` release, while writing only
new results under this experiment's isolated worktree. No frozen source or
upstream checkout is edited, and all baseline hashes must still verify.

The accepted Stage-1 historical availability uses assumed publication delays.
ACIS labels are proxy observations; these are previously exposed development
dates. Passing a gate would **only** warrant a separate prospective audit.
There is no source-certified settlement, market-profit or real-time edge claim.

Prior literature motivates nonlinear forecast postprocessing as an experiment,
not as evidence this particular candidate succeeds: Taillardat et al., 2016,
*Calibrated Ensemble Forecasts Using Quantile Regression Forests and Ensemble
Model Output Statistics* (DOI:10.1175/MWR-D-15-0260.1), and Jobst, 2026,
*Gradient-Boosted Mixture Regression Models for Postprocessing Ensemble Weather
Forecasts* (DOI:10.1002/env.70145). Neither paper establishes this feature's
incremental value on Kalshi's target.
