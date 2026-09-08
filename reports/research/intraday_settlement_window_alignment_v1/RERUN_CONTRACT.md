# Fixed-LST repair and retrospective rerun contract

Frozen before the corrected panel rebuild or model evaluation. This is a
target-window bug repair, not a feature search or new confirmation experiment.

Reuse all eight immutable QC-panel input bindings from the original index
`0c34687cd6d50060c47c442934117d1fe617d422a17346bebdea6d44edc1f07b`.
Apply only the reviewed fixed-offset rules with hash
`0d009c36e645d915f0e9e9d96787b138c36f7ec7f1108d39e5cdc66120e056bb`.
Forecast UTC records, event labels, decision clocks, availability gates,
issuance selection, source grids, QC policy, and label values remain fixed.
Archive old artifacts; corrected panels/views live under
`data/processed/intraday_settlement_window_alignment_v1/` with versioned
configs, manifests, validation and comparisons in this report directory.

Acceptance requires identical ordered materialized keys and schema; full
threshold comparisons; current observations, current-time slopes/residuals,
supplemental current fields, selected cycles/grids, and label identities
unchanged. Every change must be attributable to the settlement-day window.
KPHX must remain unchanged. Reconstruct raw source dates against recorded LST.
Explicitly report structurally different windows separately from numeric changes.

After all corrected panels and views pass, rerun V5 operator-residual and
conditional-width under the existing model configurations, modifying only
parent artifact bindings and output identifiers. Preserve ridge/width grids,
120-date initial training, calibration, embargo, fold counts, score thresholds,
equal-date/equal-station weighting, seeds and 10,000-draw station-stratified
date bootstrap. Verify retained decision keys and fold date lists match before
interpreting paired performance changes. If coverage differs, disclose it and
provide a matched comparison; do not silently redefine the protocol.

Primary repair diagnostic: corrected-minus-old equal-station/equal-date CRPS
on identical held-out decisions, with the original bootstrap procedure.
Also report V5 versus its corrected operator baseline; conditional versus
fixed width; center MAE, station and decision-time results, calibration and
interval coverage. No favorable result is required to accept a correct repair.
No hyperparameter or inclusion retuning is allowed after results. The old
heuristic center floor may be reproduced for comparability, but is not a
guaranteed settlement probability bound. No new absorbing floor is introduced.

NBM's separate historical civil-window experiment is superseded as misaligned.
Assess its local source support for the displaced hour and rerun if the frozen
source evidence permits; missing required valid times must remain a NO-GO,
not imputed. A worker-owned active residual-innovation experiment receives an
exact versioned corrected-parent rerun dependency, without editing its worktree.
Neither old nor corrected exposed dates constitute fresh confirmation.

Preserve the ACIS proxy interpretation, five-minute ASOS operator mismatch,
known KLAX revision disagreement, and unproven KAUS/KDEN/KLAX revision policy.
No raw V6 recollection, cloud execution, market fitting, or main-branch merge.
