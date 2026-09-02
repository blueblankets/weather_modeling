# KLAX Model V2 Stability Audit

Date: 2026-09-02

Status: **PASS WITH ONE NON-DEFINITIVE THRESHOLD SLICE**

This post-fit audit is bound to the exact independently validated prediction
artifact with SHA-256
`6d855cc0ae444e61d3965cfdacf5e166530614237b584a35a50a5bb50fc80898`.
It does not refit or select a model.

## Findings

All 17 threshold, month, fold, and local-time diagnostic slices have a lower
model Brier point estimate than their training-fold climatology. Sixteen slices
have enough dates for a date-block interval; 15 of those intervals are entirely
below zero.

### By threshold

| Threshold | Positive rate | Model | Climatology | Difference | 95% date-block interval |
|---|---:|---:|---:|---:|---:|
| 65 F | 94.66% | 0.0458 | 0.0671 | -0.0214 | [-0.0527, 0.0053] |
| 70 F | 63.31% | 0.1493 | 0.2348 | -0.0855 | [-0.1149, -0.0560] |
| 75 F | 19.96% | 0.0760 | 0.1794 | -0.1034 | [-0.1324, -0.0743] |

The 65 F point estimate improves, but its interval crosses zero. This threshold
is highly imbalanced, so the evidence does not establish a reliable gain there.
The 70 F and 75 F gains are independently supported by their date-block
intervals.

### Across time

- All five 30-date test folds improve with intervals below zero. The weakest is
  fold 5: -0.0168 with interval [-0.0236, -0.0089].
- February through June each improve with intervals below zero. January has
  only one held-out date and therefore receives no interval.
- Early, middle, and late local-time bands all improve with intervals below
  zero. Their Brier gains are similar, about -0.068 to -0.072.
- The June improvement is the weakest monthly gain (-0.0163), consistent with
  the weaker fifth fold and worth monitoring as more history is added.

## Interpretation

The aggregate result is not driven by one fold or one part of the trading day.
However, performance is not yet proven at every threshold, and the later-history
gain is smaller. The correct next step is compact, predeclared feature ablation
and expansion to other stations/history—not market evaluation or production
deployment.

The audit remains limited by the same source assumptions as the model: one
station, ten months, ACIS proxy outcomes, and conservatively assumed historical
LCD availability.

