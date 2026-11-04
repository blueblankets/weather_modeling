# Huber center correction — predeclaration

Status: **FROZEN BEFORE CANDIDATE SCORING**. Board task #57 is claimed by Researcher 2 on `codex/huber-residual-center-v1`, based on `392209f`.

## Purpose and scope

Test one fixed robust training loss on the existing C1+B center correction. The hypothesis is that extreme training residuals can exert too much leverage on ridge coefficients; Huber loss may reduce that leverage while preserving the same weather inputs and forecast construction.

Only already stored data may be used. No network, downloads, collectors, Kalshi prices, payouts, or market outcomes are used. The evaluation reuses all 42,657 frozen B OOF decisions across eight stations and 28 station-folds. These ACIS proxy dates are exposed development data.

## Frozen inputs

Exact paths, byte counts, and SHA-256 digests appear in `config.json`. The Stage-1 manifest is pinned to `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325`; the B sidecar to `4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375`; B OOF predictions to `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`; and the B scored manifest to `b651294a6e1419d5ab540318df4844b778a8b08d30d9e3d0c32178ddcf9fd292`. The manifest pins the authoritative fold artifact at `e3ba376ecdf1ea6fc2fda33615511d61c257c917e942af6ef15deaeabed968ee`.

The frozen C1 parent artifact paths in the feature-family config are resolved against the existing full-history worktree. Each parent file must pass the original recorded byte and hash checks. No artifact content is copied or changed.

## Candidate and control

Both arms use the same 29 C1+B features, exact fold rows, training-only date-weighted preprocessing, alpha grid `[0.1, 1, 10, 100, 1000]`, 40–110°F one-degree survival grid, frozen B fold scale, and ±8°F output correction clip. Missing B values are imputed from the full-training median exactly as in V5; no rows are dropped.

For target residual `r = label - operator_base`, the control uses the frozen V5 ridge fit. The candidate minimizes date-weighted Huber loss with fixed delta **2.0°F** plus the same ridge penalty. Event-date row weights are `1/count(rows on date)`. The intercept is unpenalized. Training-only medians, means and scales are reused from the existing V5 preprocessing. Deterministic IRLS starts from the matching ridge fit, uses weights `date_weight * min(1, delta/abs(residual))`, and stops at max parameter change ≤`1e-8` or 100 iterations. No delta, feature, time, station, threshold or source search is allowed.

For each station/fold, alpha is chosen only on the chronological calibration dates by equal-date mean CRPS at the fixed frozen B scale; ties choose the larger alpha. Before Huber scoring, the standard ridge control must reproduce the frozen B selected alpha and every frozen B test center within `1e-8°F`; otherwise stop with no candidate result.

## Evaluation and decision

Primary score is candidate-minus-ridge-control CRPS, first averaged within station-date then equally across stations. Use a 10,000-resample event-date-within-station bootstrap with seed `20260919`. Report station and local-time scores, MAE, tail behavior, and exact parent/key reproduction.

Advance only to fresh confirmation if the primary delta is at most −0.010°F with a 95% interval upper endpoint below zero, at least six of eight station estimates improve, no station interval is entirely adverse, no station degradation exceeds 0.02°F, and p95 absolute error and p99 CRPS do not degrade by more than 0.25°F. All results on the exposed proxy rows remain development-only; they cannot establish exact settlement skill, market edge, profitability, or production readiness.
