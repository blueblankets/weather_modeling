# V5 Conditional-Width Retrospective Result

## Decision

`PASS_V5_CONDITIONAL_WIDTH_ENGINEERING_GATE`

Holding every V5 location fixed, conditional uncertainty width reduces the
equal-station, equal-date CRPS from 0.98672°F to 0.97052°F. The improvement is
0.01620°F, or 1.64%, with a station-stratified date-bootstrap interval for
`conditional - fixed` of `[-0.02131, -0.01120]`°F.

This is a small refinement, not the main source of skill. The preceding V5
location correction improved CRPS over the operator-aware benchmark by
0.33897°F. Conditional width adds another 0.01620°F while leaving those centers
unchanged.

| Station | Fixed V5 CRPS | Conditional CRPS | Date-weighted difference | 95% date interval |
|---|---:|---:|---:|---:|
| KATL | 1.1145 | 1.0898 | -0.02683 | [-0.04076, -0.01421] |
| KAUS | 0.9917 | 0.9895 | -0.00203 | [-0.01094, 0.00758] |
| KBOS | 1.2078 | 1.1804 | -0.02438 | [-0.04597, -0.00345] |
| KDEN | 1.0336 | 1.0053 | -0.02392 | [-0.04263, -0.00661] |
| KLAX | 0.9259 | 0.9086 | -0.01736 | [-0.02610, -0.00913] |
| KMSY | 0.8506 | 0.8442 | -0.00415 | [-0.01128, 0.00285] |
| KPHX | 0.6830 | 0.6834 | +0.00106 | [-0.00181, 0.00381] |
| KSEA | 1.0375 | 1.0049 | -0.03196 | [-0.05487, -0.01297] |

The CRPS columns above are decision-weighted within station; the primary
difference is date-weighted as predeclared. Negative differences favor
conditional width.

Seven of eight station point estimates improve, and KPHX's small adverse point
estimate is not distinguishable from zero. Removing any station leaves the
pooled point result favorable; leave-one-station-out differences range from
-0.01866°F to -0.01394°F. The result is therefore not carried by KPHX.

The improvement appears in every local-time band: approximately -0.02191°F
early, -0.01104°F midday, and -0.01901°F late. Median conditional scales range
from 0.766°F at KMSY to 1.354°F at KBOS, while the fixed model used one scale per
station/fold.

## Independent validation

The validator independently reconstructs:

- all input and output identities;
- unchanged parent folds, locations, and fixed probabilities;
- training-only preprocessing and log-error ridge fits;
- joint calibration-only L2 and multiplier selection;
- all 44,367 row-specific scales and probability vectors; and
- station, pooled, bootstrap, leave-one-out, and gate calculations.

Fifteen focused trainer/validator tests pass. A second complete training run
reproduced the prediction, fold, metric, and manifest artifacts exactly.

Prediction artifact: 15,172,296 bytes, SHA-256
`c92955caa1d6679f5646b2a5c861e5e8041807142c5c072dd2ba2a3501d1cc21`.

## Limits and next gate

This remains a retrospective engineering result on an already inspected
ten-month window with non-authoritative ACIS labels. It is not evidence of
Kalshi price edge or profitability. The accepted engineering candidate is now
the V5 operator-residual location plus conditional width. The next material
step is to extend the verified observation/label/panel construction over the
immutable full-history forecast table and confirm the frozen model on later or
otherwise locked historical dates.
