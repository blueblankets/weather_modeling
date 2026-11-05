# Report: prequential trailing station center-bias correction

**Owner:** Researcher 3
**Board task:** #97
**Experiment:** researcher3_online_center_bias_v2
**Branch:** codex/researcher3-online-center-bias-v2
**Development scope:** 42,657 frozen C1+B decisions, eight stations, 28 folds, February 3–June 29, 2026
**Verdict:** NO_ADVANCE

## Result

The fixed trailing station-bias correction worsened equal-station/date mean CRPS by **0.015570°F**: parent 0.927751°F, candidate 0.943321°F. It improved only one of eight station means. The preregistered development gate failed.

The primary 30-calendar-day joint moving-block 95% interval for candidate-minus-parent CRPS was **[-0.005976, +0.043295]°F**, which includes zero. The secondary station-stratified date bootstrap was **[+0.003383, +0.027988]°F**, consistent with a mean deterioration.

| Gate | Requirement | Result | Outcome |
|---|---:|---:|---|
| Practical pooled gain | ≤ −0.010°F | +0.015570°F | Fail |
| Moving-block CI | Upper bound < 0 | [−0.005976, +0.043295]°F | Fail |
| Station consistency | At least 6 of 8 improve | 1 of 8 | Fail |
| Worst station regression | ≤ +0.020°F | +0.061932°F at KDEN | Fail |
| 99th percentile row degradation | ≤ +0.250°F | +0.895323°F | Fail |

## Station results

| Station | Parent CRPS (°F) | Candidate CRPS (°F) | Change (°F) | Active / total station-days |
|---|---:|---:|---:|---:|
| KATL | 1.074649 | 1.114560 | +0.039911 | 39 / 90 |
| KAUS | 0.967676 | 0.969511 | +0.001835 | 12 / 60 |
| KBOS | 1.141640 | 1.149069 | +0.007429 | 39 / 120 |
| KDEN | 0.953968 | 1.015900 | +0.061932 | 95 / 120 |
| KLAX | 0.903578 | 0.878329 | −0.025249 | 100 / 124 |
| KMSY | 0.826995 | 0.833104 | +0.006109 | 36 / 90 |
| KPHX | 0.658595 | 0.658820 | +0.000226 | 10 / 90 |
| KSEA | 0.894910 | 0.927277 | +0.032367 | 76 / 120 |

The correction activated on 407 of 814 station-days; exact-parent fallback was used on 407. Only complete 57-decision days counted as history, and at least 15 prior complete days were required. Descriptive time-band changes were −0.011158°F early, +0.029856°F midday, and +0.034164°F late. These are diagnostics from the exposed panel, not newly selected strategies.

## Frozen method and audit

For target date D, the candidate averaged same-station label-minus-parent center errors over complete prior dates D−37 through D−8, applied that one offset to every intraday decision, and preserved the parent logistic scale and threshold grid. It used no market prices, payouts, or trades.

The initial v1 declaration was stopped at preflight because its folds hash was mistyped; **no v1 candidate score was computed**. The manifest points to folds SHA-256 e3ba376ecdf1ea6fc2fda33615511d61c257c917e942af6ef15deaeabed968ee. The v2 registration uses a byte-identical copy from the producing worktree, and changes no method or gate.

The corrected preflight passed all input hashes, 42,657 unique rows, eight stations, and 28 folds. Reconstructed parent CRPS matched the frozen values exactly (maximum absolute difference 0.0). Focused tests passed: **4 passed**; Python compilation and Git whitespace checks also passed.

## Scope and next step

This is a single exposed retrospective development result on ACIS proxy labels. The parent’s historical source-availability assumptions were not newly certified. No Kalshi price, exact settlement, fresh confirmation, or profitability evaluation was performed. The result rejects this fixed update on this panel; do not retune its window, lag, support threshold, or station rules against the same exposed outcomes. The next useful evidence would come from a separately preregistered candidate evaluated on newly collected, causally timestamped outcomes and paired market quotes.

## Artifacts and identities

- Research brief and source register: reports/research/researcher3_online_center_bias_v2/BRIEF.md
- Frozen declaration: experiments/registry/researcher3_online_center_bias_v2.json
- Corrected preflight: reports/research/researcher3_online_center_bias_v2/preflight.json
- Metrics: reports/research/researcher3_online_center_bias_v2/scored/metrics.json
- Prediction rows: reports/research/researcher3_online_center_bias_v2/scored/predictions.csv.gz
- Score manifest: reports/research/researcher3_online_center_bias_v2/scored/manifest.json
- Declaration SHA-256: d89565842ac518dd8eee279f0ec84173f8ce3c0fb81cc6062882b922d5456f5b
- Metrics SHA-256: 2eea35ec62a6ce331f5f8dc33e8d63f8b802748d8608e03c483242cabbbc8d54
- Predictions SHA-256: 837c8eac4e789688c4d33c0d35933fd699e6eed9071ebf30661e55d2bf8f2f4e
- Score commit: 68586ca99fb11405cd41589e63280ac8277b283b