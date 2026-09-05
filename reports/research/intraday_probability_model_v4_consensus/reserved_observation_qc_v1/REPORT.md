# V4 Operator-Baseline Rerun After Observation QC

Status: **NO-GO V4 — the stronger-baseline rejection is unchanged**

The frozen V4 reserved-station experiment was rerun on the corrected KBOS,
KDEN, KMSY, and KPHX training views. The model method, thresholds, date-ordered
walk-forward folds, calibration procedure, and bootstrap policy were unchanged.

## Result

Against the causal probabilistic comparator centered on
`max(max_temp_so_far_f, consensus_remaining_max_f)`, V4 is worse by 0.47184 F
CRPS on the equal-station mean date score. The station-stratified 95% bootstrap
interval is [0.32902, 0.63704], entirely above zero.

Against the deterministic version of that comparator, V4 is worse by 0.01535 F
CRPS, with interval [-0.15199, 0.19766]. That comparison remains statistically
non-definitive.

The corrected audit SHA-256 is
`74096f13808628c2f663f742e87f8070f84a108fa3777e3662b58ebbd780a52c`.

## Effect of the correction

The V4 prediction artifact is byte-identical before and after observation QC:
SHA-256 `634bc526b2d989a9e4f9ae075a4317c56f521332aef3dad4b836fdd8cdd0240f`.
That is expected because V4 uses the consensus forecast and not
maximum-so-far. The correction affects the stronger comparator instead.

Relative to the pre-QC operator audit, the V4-minus-probabilistic-comparator
gap changes by +0.000325 F CRPS and the V4-minus-deterministic-comparator gap by
+0.001985 F. These are negligible relative to the observed gap and uncertainty
interval. The earlier V4 rejection was not caused by the isolated observation
spikes.

## Decision and next step

Do not advance V4. Its legacy internal reserved gate still passes against the
weaker frozen references, but the stronger causal comparison supersedes that
result for model selection.

Before choosing the next weather model, bind the exact Kalshi settlement
observation product, station/operator, rounding, and revision policy. ACIS
remains a non-authoritative research proxy until that gate passes.
