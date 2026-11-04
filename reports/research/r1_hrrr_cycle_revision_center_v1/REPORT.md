# HRRR run-to-run remaining-maximum revision correction

**Verdict: NO ADVANCE.** The frozen correction did not improve the family B
weather forecast on the exact held-out key set, and it did not qualify for a
market screen.

## Result

The comparison used 42,657 identical test decisions across eight stations and
28 chronological folds. Family B equal-station/date CRPS was `0.9137202436°F`;
the cycle-revision correction scored `0.9137568663°F`, a `+0.0000366226°F`
change (worse). The station-stratified, event-date bootstrap 95% interval was
`[-0.0001529164, +0.0002235764]°F`.

Four of eight station point estimates improved. The frozen advance gate required
at least `0.010°F` improvement, a pooled interval wholly below zero, and at
least six improving stations. It failed the effect-size, interval, and station
count requirements. No Kalshi RPS or edge claim was produced.

The sidecar supplied eligible feature values for 53,526 of 62,472 physical
keys; 8,946 values fell back because the two runs lacked identical remaining
valid-hour support or an archived cycle. Within the held-out test keys, 26,044
rows used the frozen correction formula and 16,613 used exact family B
fallback. Eight first folds had no earlier out-of-sample predictions for
calibration and therefore remained unchanged.

## Method

The feature is the selected HRRR cycle's remaining fixed-LST-day maximum minus
the exact previous hourly cycle's maximum over identical valid timestamps
strictly after decision time. Both cycles use the V6 configured 45-minute
availability assumption, matching source-grid identity, and at least two
common valid hours. The source receipt does not certify historical availability.

For each station and fold, a no-intercept ridge slope was fit to prior
out-of-sample family B residuals from calibration dates. Each date had total
weight one, the penalty was 25 date units, and a fit required 15 distinct
eligible dates. The location adjustment was half of the slope times a feature
clipped at ±2°F, with the resulting correction clipped at ±1°F. Existing
family B scale and the observed-maximum location floor were preserved. Missing
features or insufficient calibration used exact family B fallback. No market
prices entered this screen.

The weather target is the existing Stage-1 ACIS proxy maximum, not an exact
settlement-certified measurement. All inputs were already present in the local
archive or pinned Git history; no data were collected, refreshed, or backfilled.

## Frozen identities

- Predeclaration: `PREDECLARATION.json`, SHA-256
  `1c08b0cdb02c8f8b27c9c65ec612e2cfcdb09f0f42e12c21907033a23436803a`.
- Outcome-free feature sidecar SHA-256:
  `58fda14f1e386b23a6d86ee5bddebd40353b69909c34739c1ee0e05490d4492e`.
- Feature manifest SHA-256:
  `290397647cc10a6f396ac87c1a6ffab638c3347f56438ec5b592255e44926545`.
- Parent family B predictions SHA-256:
  `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`.
- Scored prediction artifact SHA-256:
  `d057b3fe29b6aa69f0a8d4218c6bd42d18a6c12b6c1728af906005b5d6cef52e`.
- Scored metrics SHA-256:
  `8ead7623ef40d89cc1165ceebcac0301dc0fde687e703bc288050d8515d5dcf4`.

The frozen source uses the V6 receipt
`a117342f624415c9e58f4f2413dc28efdb1054a224587c8e46c2c25972550636`, the
fixed-LST rules hash `0d009c36e645d915f0e9e9d96787b138c36f7ec7f1108d39e5cdc66120e056bb`,
the Stage-1 panel manifest
`3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325`, and
the committed selected-cycle lineage from #71. The accepted-key source blobs
are hash-bound to commit `b9ccf78fa2fded18f93a5b52b5745b8fbee17ed8`.

## Reproduction artifacts

- `PREDECLARATION.md` and `PREDECLARATION.json`: frozen protocol and inputs.
- `PREFLIGHT.json`: exact test-key, fold, and feature-support checks before
  scoring.
- `inputs/HRRR_CYCLE_REVISION.csv.gz` and its manifest: outcome-free feature.
- `scored/predictions.csv.gz`, `scored/fold_corrections.json`, and
  `scored/metrics.json`: paired weather results.
- `scored/manifest.json`: output and input hashes.

This experiment is on branch `codex/r1-r7-composite-market-rps-v1`, task #73.
The frozen protocol was pushed before scoring. It is a retrospective
development result and must not be retuned on these exposed rows.
