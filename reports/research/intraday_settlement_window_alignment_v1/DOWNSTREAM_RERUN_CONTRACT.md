# Downstream repair protocol (frozen before corrected residual scoring)

Reuse the exact frozen residual V1 feature list, full intraday train/calibration
samples, fold dates, alpha and scale grids, and exact-05 evaluation keys. Join
unchanged current residual fields from the identity-checked residual package to
the corrected V5 training views. Refit C1 and reproduce C0 from corrected V5
fold models, verifying every exact-05 C0 prediction against corrected V5 OOF.

For innovation V2, keep the existing historical aligned innovations (current
observations/cycles are invariant), refit zero-intercept equal-station second
stage against corrected historical C0 OOF targets, and use the highest corrected
C0 fold per station. Rebuild July-August running-day observations and forecast
valid-time sets using fixed LST and existing local immutable caches. Preserve
selected cycles, current values, bias history, all 393 original evaluation keys,
labels, clipping and missing-innovation fallback. Missing required cache records
must be recorded and block a complete score, never imputed or dropped to improve
results. Reuse exposed labels only as a retrospective repair comparison.

Audit old and corrected probabilities and scores independently. All outputs
live beneath this report directory, never in the original experiment outputs.
No model/feature search, new confirmation claim, raw V6 job, or cloud collection.
