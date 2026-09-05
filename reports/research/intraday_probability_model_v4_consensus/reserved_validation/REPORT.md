# Consensus-Centered V4 Reserved-Station Result

Status: **PASS PREDECLARED GATE; SUPERSEDED BY OPERATOR-BASELINE NO-GO**

## Frozen Evaluation

The V4 method was frozen after the KLAX/KATL/KAUS/KSEA development result and
then run once on the predeclared untouched stations KBOS, KDEN, KMSY, and KPHX.
The station source contracts, panel inputs, fold counts, threshold surface,
three time bands, calibration grid, and gate labels were committed at
`f0a6c1b` before these scores existed.

The evaluation contains 21,464 once-only held-out decisions on 420
station-dates. An independent validator reconstructed all 1,523,944 threshold
probabilities per model, all fold states, scores, uncertainty intervals, and
the verdict.

## Result

| Station | Dates | Adjusted CRPS | Deterministic remaining-max | Unadjusted distribution |
|---|---:|---:|---:|---:|
| KBOS | 120 | 2.0352 | 4.1958 | 3.0606 |
| KDEN | 120 | 2.2001 | 3.9197 | 2.9110 |
| KMSY | 90 | 1.8456 | 3.3360 | 2.5027 |
| KPHX | 90 | 1.0608 | 4.2994 | 2.8001 |

The equal-station mean difference is **-2.1653 F CRPS** versus deterministic
remaining maximum, with station-stratified 95% interval
**[-2.3400, -1.9916]**, and **-1.0390 F CRPS** versus the unadjusted
probabilistic remaining-maximum distribution, interval
**[-1.1455, -0.9289]**. Every station improves against both references, so the
exact predeclared gate returns `PASS_V4_RESERVED_STATION_GATE`.

## Audit Qualification

This is strong out-of-station replication, but the reference forecasts are
weaker than the best causal weather baseline available in the panel. They are
centered on the forecast maximum *remaining after the decision time*, whereas
the target is the maximum for the *whole day*. V4's time-band bias is therefore
partly repairing a known operator mismatch.

A fair promotion decision must additionally compare V4 with a causal
operator-aware baseline centered on:

`max(maximum temperature observed so far, consensus remaining maximum)`

with its uncertainty width selected on the same calibration dates. This audit
was identified after the frozen result and is explicitly supplemental; it may
invalidate promotion but may not be used to retune the V4 result.

## Calibration Note

The adjusted 90% interval coverage ranges from 85.5% (KBOS) to 95.5% (KPHX),
versus a nominal 90%. KBOS is undercovered, while KPHX is overcovered. This
heterogeneity is another reason to avoid production or Kalshi-performance
claims at this stage.

## Evidence

- `model_manifest.json`: hashes and scope
- `fold_manifests.json`: exact date partitions and fitted states
- `metrics.json`: station/date scores and uncertainty
- `validation_result.json`: independent reconstruction result
- `reserved_predictions.csv.gz`: gitignored row-level artifact, 7,158,171
  bytes, SHA-256
  `634bc526b2d989a9e4f9ae075a4317c56f521332aef3dad4b836fdd8cdd0240f`

No market prices, trading policy, PnL, or authoritative Kalshi settlement
labels are included in this result.

## Subsequent Decision

The predeclared operator-aware audit rejected V4. Against a probabilistic
baseline centered on the greater of maximum-so-far and remaining forecast
maximum, V4 is worse by 0.4715 F CRPS with 95% interval [0.3288, 0.6365]. See
`../OPERATOR_BASELINE_AUDIT_REPORT.md`. The original result remains a correct
comparison against its specified references, but it is not the promotion
decision.
