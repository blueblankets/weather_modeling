# V4 Causal Operator-Baseline Audit Result

Status: **NO-GO — V4 DOES NOT BEAT THE PROPER CAUSAL BASELINE**

## Result

The frozen reserved-station V4 distribution was compared with a baseline that
uses the greater of the temperature already observed and the forecast maximum
still to come. The probabilistic baseline selected one width on the same
calibration dates and grid as V4.

Across KBOS, KDEN, KMSY, and KPHX, V4 minus the operator-aware probabilistic
baseline is **+0.4715 F CRPS**, with station-stratified 95% interval
**[+0.3288, +0.6365]**. Positive is worse. V4 therefore fails decisively.

Against the deterministic operator-aware baseline, the pooled difference is
**+0.0134 F CRPS**, interval **[-0.1536, +0.1952]**. There is no reliable V4
improvement.

| Station | V4 CRPS | Operator deterministic | Operator probabilistic | V4 - probabilistic (date mean, 95% CI) |
|---|---:|---:|---:|---:|
| KBOS | 2.0352 | 1.8827 | 1.4736 | +0.6829 [+0.2728, +1.1473] |
| KDEN | 2.2001 | 1.6418 | 1.2196 | +0.9600 [+0.7952, +1.1393] |
| KMSY | 1.8456 | 1.1300 | 0.8906 | +0.9071 [+0.6001, +1.3143] |
| KPHX | 1.0608 | 2.3718 | 1.6711 | -0.6639 [-0.8053, -0.5210] |

KPHX is a genuine exception, but the architecture is not stable enough to
promote: the other three stations do not support it, and the pooled gate fails.

## What the earlier pass meant

The earlier predeclared gate was calculated correctly, but its comparison was
not demanding enough. Both references forgot heat already observed during the
day. V4's time-band bias restored some of that missing information, producing
an apparent large gain. Once the baseline itself uses the causal
maximum-so-far, most of that gain disappears or reverses.

This is a benchmark-design failure, not data corruption and not leakage in the
V4 fitting procedure. The frozen V4 result remains valid evidence about the
specified weak references; it is not evidence that V4 is the best available
weather distribution.

## Verification

- Exact frozen model config, row predictions, fold manifest, and four training
  view identities were verified before calculation.
- The audit reused the exact test dates and did not refit V4.
- Operator-aware width was chosen only on each fold's calibration dates.
- CRPS was averaged within date and then equally across stations.
- Six focused V4/audit tests pass.
- Two complete audit runs produced identical SHA-256
  `d70dcb00f1b5f9425f3aea917dd11dcd457a0ae371361efd4d4eaebe64e80c57`.

Full calculations, fold scales, station summaries, and 420 daily rows are in
`reserved_validation/operator_baseline_audit.json`.

## Decision and Next Step

Reject V4 as the compact baseline. Promote the causal operator-aware
probabilistic consensus to the current benchmark candidate, subject to a
separate audit of observation/label operator disagreement. Before any Kalshi
comparison, replace the ACIS proxy with exact first-published settlement-source
labels and align the intraday maximum-so-far observation operator to that same
source and rounding rule.
