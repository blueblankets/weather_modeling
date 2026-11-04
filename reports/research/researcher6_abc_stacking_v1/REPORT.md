# Researcher 6: chronological A/B/C probability stacking

**Decision: NO ADVANCE.** A fixed combination of the three pre-existing
weather feature-family probability forecasts gave a very small pooled
retrospective improvement, but it did not meet the preregistered practical or
uncertainty gates. Do not promote this model.

## Hypothesis, inputs, and method

Earlier development analysis found complementary station-level performance:
the existing B residual/innovation model performed best pooled, but family C's
recent 5-minute observation changes performed comparatively well at KLAX and
family A's HRRR temperature-path features at KAUS. We tested whether the
information already captured by these separately fitted model families could
be combined into a more reliable distribution without collecting data or
refitting the source models.

The frozen inputs comprise the original A, B, and C out-of-fold prediction
gzip artifacts, together with the frozen full-history C1 parent. These have
exactly **42,657 matched decision keys, 28 chronological station folds, and
eight stations**, with dates from 2026-02-03 through 2026-06-29. The scorer
checks actual SHA-256 prediction identities, key parity, C1 parent labels and
location/scale identity, and reproduces all A/B/C stored grid CRPS scores to
1e-8°F. The three source families have predictions on **every** matched key:
complete-arm conditional coverage and all-decision coverage therefore equal
42,657/42,657 (100%) on this historical test universe.

Every test fold selects one of 15 fixed nonnegative simplex mixtures, using
steps of 0.25 for A and C and B=1-A-C. Selection minimizes earlier
station-date-mean grid CRPS with a 0.01°F times (wA²+wC²) penalty, which
favors B. Only earlier out-of-fold station-days at least seven calendar days
before the first date of the current fold may set the weight. The first fold
for each station uses B alone. There is no fitting to present-fold targets
or post-score choice of the best station/arm.

## Registered evaluation results

Primary score: 40–110°F unit-grid logistic-survival CRPS, averaged first
within station-date and then equally across event dates per station and
across all eight stations.

| Metric | Frozen B | Chronological A/B/C stack |
| --- | ---: | ---: |
| Mean station-date CRPS (°F) | 0.91372024 | 0.91342223 |
| Candidate minus frozen B (°F) | — | **−0.00029802** |

The paired station-date bootstrap 95% confidence interval is
**[−0.00278707, +0.00233431]°F**, using 2,000 station-stratified date-block
resamples (seed 20261103). The interval includes zero. The pooled effect is
smaller than the preregistered threshold of −0.002°F, so the advancement
gate fails, even though the point estimate is slightly favorable.

| Station | Station-date count | A/B/C minus B CRPS (°F) |
| --- | ---: | ---: |
| KATL | 90 | +0.00000000 |
| KAUS | 60 | −0.00085512 |
| KBOS | 120 | −0.00199059 |
| KDEN | 120 | +0.00744065 |
| KLAX | 124 | **−0.01523796** |
| KMSY | 90 | +0.00375435 |
| KPHX | 90 | +0.00314215 |
| KSEA | 120 | +0.00136241 |

The KLAX result suggests a useful *hypothesis* about short-term observation
trajectory information; the KDEN regression and mixed station results mean
this result cannot support a general model change. Fourteen of the 28 fold
mixtures used B alone; 14 assigned nonzero weight to A or C.

| Local decision clock | Decisions | A/B/C minus B CRPS (°F) |
| --- | ---: | ---: |
| 05:00–08:59 | 11,922 | −0.00245108 |
| 09:00–13:59 | 15,020 | +0.00232454 |
| 14:00–19:00 | 15,715 | −0.00241995 |

The time-band results are secondary diagnostics, not independently
significant or preregistered candidate switches. This scored prediction
artifact contains station and decision clock, but no consistent weather
regime labels; weather-regime-stratified conditional skill was **not**
evaluated. No such findings should be inferred from these diagnostics.

## Reproduction and evidence

Registration:
`experiments/registry/researcher6_abc_stacking_v1.json`, committed
before scoring at `0c2ba3b`, with frozen SHA-256
`c7f548534a080cc55813ef6a012473dd5e7745cff9789c2b146715101134b35f`.

```powershell
python -m pytest -q tests/test_researcher6_abc_stacking_v1.py
python scripts/research/score_researcher6_abc_stacking_v1.py
```

Three synthetic tests pass for no-history fallback, simplex tie behavior,
and use of older folds only. The scorer validates stored source hashes,
42,657 same-key predictions, B baseline reproduction, logistic survival
monotonicity, and bounded Kalshi integer-bracket mapping.

Full details and machine-readable identities:
`scored/metrics.json`, `scored/predictions.csv.gz` and
`scored/manifest.json`. These artifacts contain development weather-proxy
scores only and do not establish improved probabilities for the actual
exchange settlement operator.

## Decision and remaining limits

This is the one original preregistered score; no post-result retuning is
permitted under this experiment ID. Existing historical weather source
availability is assumption-based rather than verified first receipt. The
seven-day label embargo is a conservative training rule, not evidence
of exact retrospective label-publication timing. The confidence interval
recognizes same-date 15-minute correlation, but the entire 2026 period is
exposed development data.

The full prospective accepted-event 29-feature stream and matching
source-timed outcomes/quotes are unresolved on board tasks #21 and #11.
This experiment does not inspect Kalshi prices, establish exact
settlement-label consistency, test executable fees/fills, or claim a
trading edge. The observed KLAX complementarity merits future
independent confirmation only as a new predeclared station/regime hypothesis;
it is **not** an authorized station-specific deployment.
