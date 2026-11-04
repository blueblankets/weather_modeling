# Causal lagged residual memory — predeclaration

Status: **FROZEN BEFORE CANDIDATE SCORING**. The candidate has not been fitted or scored. The registered task is board #49, owned by Researcher 2, on branch `codex/intraday-residual-memory-v1` from base `392209f`.

## Purpose and scope

Test one fixed, causal memory summary of the existing HRRR and GFS observation-minus-forecast residuals. This is distinct from current-residual/hour interactions, nonlinear correction on current B features, and width-only calibration. It uses the frozen C1+B feature family and its already-scored out-of-fold panel. All 42,657 OOF decisions and their dates have already been exposed; this is development evidence only.

Only data already on disk may be used. This task has no network access, downloads, or collector use. It reads no Kalshi prices, payouts, or market outcomes.

## Frozen inputs

Exact byte counts and SHA-256 digests are recorded in `config.json`. The local checkout copies of the five frozen C1 baseline outputs differ from their pinned identities; the exact hash-matching copies in the existing full-history-causal-training-panel-v1 worktree are used read-only and verified against the frozen hashes. The Stage-1 manifest is pinned to SHA-256 `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325`. The B residual sidecar is pinned to `4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375`; its manifest is pinned to `d091a7ce37c7f80214270b67c69d4da1f5f313aab84ab769919ed2a5bdcb18e8`. Frozen B OOF predictions are pinned to `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`. The B scored manifest pins the authoritative fold artifact at `e3ba376ecdf1ea6fc2fda33615511d61c257c917e942af6ef15deaeabed968ee`; a checkout copy with a different digest is not used.

## Feature definition

For each decision `(station, event_local_date, decision_time_utc)`, require exactly one prior B row at each of 15, 30, 45, and 60 minutes earlier. Match station and local event date; do not cross dates or interpolate. For each source, take the finite residual values from those four rows and compute a normalized exponentially weighted mean with weights `w(L) = 2^(-L/30)` for lag `L` in minutes. Add four fixed features: the HRRR and GFS weighted means and each weighted mean minus its current residual.

Eligibility requires finite current HRRR and GFS residuals and all four exact lag residuals for each model. The memory features are not imputed. Both eligible-sample models use identical eligible training, calibration, and test rows. Rows outside this set use the exact frozen B prediction in the full-OOF fallback composite.

The historical residual values inherit Stage-1 availability assumptions. Publication or receipt times are not independently certified, so this retrospective feature is not a prospective source-receipt proof.

## Model and scoring

Fit a 29-feature C1+B control and a 33-feature C1+B-plus-memory candidate. For each existing chronological station/fold partition, fit each model on the same eligible full-training rows. Use training-only date-weighted preprocessing and the existing ridge alpha grid `[0.1, 1, 10, 100, 1000]`. Select alpha on the same eligible calibration dates by event-date-mean CRPS using the frozen B fold scale, which is held fixed for both models. Use the existing 40–110°F inclusive one-degree survival grid and ±8°F residual-correction clip. No feature, lag, threshold, or scale search is allowed.

The primary comparison is candidate minus B-only eligible-refit control CRPS on the same eligible OOF test rows, averaged within station-date and then equally across stations. The secondary comparison substitutes the candidate on eligible test rows and preserves the exact frozen B prediction on ineligible test rows, then compares the all-row composite with frozen B. Report paired station-date bootstrap intervals, station estimates, coverage by station/date/local time, MAE, tail error and CRPS behavior, and parent/fold/key reproduction.

The minimum sample gate is 2,000 eligible OOF test decisions and 25 eligible station-dates for every station. For every fold with eligible test rows, also require at least 100 eligible training rows across 10 training dates and 10 eligible calibration rows across 3 calibration dates; otherwise stop before model fitting. This fold-level minimum was added before any candidate score. The frozen development advance screen requires primary ΔCRPS ≤ −0.010°F, a 95% interval upper endpoint below zero, at least six of eight station estimates below zero, and no station interval entirely adverse. The all-row fallback must also improve by at least 0.005°F with its 95% interval upper endpoint below zero, no station degradation above 0.02°F, and no p95 absolute-error or p99 CRPS degradation above 0.25°F. Otherwise record `NO_ADVANCE` (or stop if a frozen integrity/sample gate fails).

Even if every screen passes, exposed proxy labels permit only fresh confirmation after the outstanding #21/#11 input and outcome gates. They do not establish promotion readiness, settlement-exact accuracy, executable edge, or trading profitability.
