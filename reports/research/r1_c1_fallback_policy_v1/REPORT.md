# Researcher 1 — #53 versus full-history C1

**Status: DEVELOPMENT POSITIVE — FRESH CONFIRMATION ONLY**  
**Board task:** #66  
**Branch:** `codex/c1b-seasonal-residual-modulation-v2`  
**Pre-score registration:** commit `8df5ace`

## Objective and method

This saved-output comparison asked whether the #53 prequential center plus
online width forecast beats the full-history C1 forecast on the same decisions,
and whether a C1 fallback is needed to retain the complete C1 denominator.
Neither model was fit or tuned. The evaluator loaded the exact prediction blobs
from commits `ac17457` (#53) and `a18556c` (full-history C1), checked their
SHA-256 identities, joined on station/fold/date/UTC decision time, and compared
the saved row CRPS values. Source prediction audits had independently passed:
R2's #53 reconstruction at `c5a7309` and the full-history C1 audit at
`a18556c`.

The target was weather CRPS over integer survival thresholds 40–110°F. Scores
were averaged within station-date, dates equally within each station, then
stations equally. Uncertainty used 20,000 paired station-stratified
station-date bootstrap draws. All dates are exposed development evidence.

## Key alignment and coverage

| Check | Result |
|---|---:|
| #53 rows | 42,657 |
| C1 rows | 42,657 |
| Exact common keys | 42,657 |
| Station-dates | 814 across 8 stations |
| Label and local-time mismatches | 0 |
| #53 coverage of C1 keys | 100% |
| C1 fallback rows | 0 |

The two estimands therefore use the same sample: the valid-key model comparison
and the all-C1-key policy with C1 fallback. No row was excluded from one arm
alone.

## Results

| Estimand | C1 CRPS (°F) | #53/policy CRPS (°F) | Difference (°F) | Paired 95% CI (°F) |
|---|---:|---:|---:|---:|
| Common keys | 0.927751 | 0.888662 | -0.039089 | [-0.046354, -0.031860] |
| All C1 keys with C1 fallback | 0.927751 | 0.888662 | -0.039089 | [-0.046351, -0.031944] |

All eight station point estimates improved. The all-key station effects were:

| Station | #53 minus C1 CRPS (°F) | 95% CI (°F) | Station-dates |
|---|---:|---:|---:|
| KATL | -0.065545 | [-0.090901, -0.041507] | 90 |
| KAUS | -0.014785 | [-0.026054, -0.003634] | 60 |
| KBOS | -0.069116 | [-0.092920, -0.044261] | 120 |
| KDEN | -0.018964 | [-0.047003, 0.007927] | 120 |
| KLAX | -0.028971 | [-0.042957, -0.014659] | 124 |
| KMSY | -0.069342 | [-0.093663, -0.046237] | 90 |
| KPHX | -0.011189 | [-0.031242, 0.008163] | 90 |
| KSEA | -0.034798 | [-0.048933, -0.021445] | 120 |

Every local-time point from 05:00 through 19:00 had full coverage. Descriptive
row-weighted mean deltas ranged from -0.080572°F at 18:15 to +0.006226°F at
11:45; there was no local-time gate in the frozen protocol.

All preregistered gates passed: both estimands improved by more than
`0.01°F`, both overall intervals were below zero, all eight stations improved
by point estimate, no station interval was wholly worse by `0.01°F`, and
coverage was 100%. The saved policy is eligible only for a future untouched
confirmation.

## Interpretation and limits

This is a substantial development comparison of #53 against full-history C1 on
identical rows. It does not show a new training gain: #53 was selected and
scored earlier, and these rows are exposed. Its historical source receipt times
are partly assumed and its target is the ACIS weather proxy. No Kalshi prices,
contract ladders, payouts, exact settlement operator, or fills were used. The
result is not Kalshi bracket RPS, executable edge, prospective confirmation,
or production evidence.

No new data were collected. No separate test suite was run; the evaluation
script verified the frozen input hashes and row/key invariants, while the
component outputs have the independent audits listed above.

**Decision:** preserve #53 as a strong exposed development lead for future
confirmation. Keep the current operational model unchanged. Do not retune this
candidate on these dates or describe the result as beating Kalshi.

## Artifacts

- Frozen protocol: `PREDECLARATION.md`
- Frozen configuration: `EXPERIMENT_CONFIG.json`
- Evaluator: `scripts/research/evaluate_r1_c1_fallback_policy_v1.py`
- Aggregate output: `scored/summary.json`
- Identity and result hashes: `RESULT_MANIFEST.json`
