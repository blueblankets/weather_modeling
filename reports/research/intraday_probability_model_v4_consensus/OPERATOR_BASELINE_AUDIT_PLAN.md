# V4 Causal Operator-Baseline Audit Plan

Status: **PREDECLARED AFTER RESERVED RESULT; NO V4 RETUNING PERMITTED**

## Why this audit is required

The frozen V4 reserved-station result beat its two predeclared references, but
both references were centered only on `consensus_remaining_max_f`. That field
predicts the maximum still to come after each decision. The target is the
maximum for the entire local day. A decision made after the day's peak should
not forget the temperature already observed.

The stronger causal reference location is therefore:

`max(max_temp_so_far_f, consensus_remaining_max_f)`

Both inputs are available at the decision time. This does not add a new weather
source or use the future label.

## Frozen supplemental comparison

Use the exact reserved-station test rows, folds, 40-110 F threshold grid, and
scale-search grid already stored by V4. Do not refit or change V4.

Compare V4's stored adjusted distribution against:

1. a deterministic survival distribution at the causal operator-aware
   location; and
2. a logistic survival distribution at that location, with one width selected
   only on the same fold's calibration dates.

Compute CRPS per decision, average within event date, and give every station
equal weight. Use 10,000 date-block bootstrap resamples with the frozen seed.

## Gate

V4 survives the audit only if both equal-station pooled 95% interval upper
bounds are below zero and no station is clearly degraded against either
operator-aware reference (a station's entire 95% difference interval above
zero). Otherwise the correct conclusion is that the earlier pass relied on a
weak comparator.

This post-result audit may reject or qualify V4. It may not be used to alter
V4's biases, widths, time bands, folds, or threshold surface.
