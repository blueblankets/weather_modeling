# KLAX Dense Distribution V3 Research Brief

Date: 2026-09-02

Status: **PREDECLARED; IMPLEMENTATION NOT YET RUN**

## Decision

The accepted V2 result at 65/70/75 F remains a bounded pipeline and broad-skill
benchmark. It is not promoted to a market-facing model. V3 will estimate one
coherent weather-only distribution over the integer daily maximum and will be
evaluated on the same chronological KLAX pilot folds before any station or
market expansion.

Seasonal climatology is not a gating benchmark in this experiment. A corrected
date-weighted expanding climatology remains a sanity reference. The scientific
comparison is fixed-width versus conditional-width dense distributions; the
eventual decision benchmark is a separately locked comparison with complete
contemporaneous Kalshi bracket distributions after the weather model is frozen.

## Data and claim boundary

- Input: the independently accepted 17,180-row KLAX V2 training view covering
  302 event dates from 2025-09-01 through 2026-06-29.
- Target source: the existing bound `label_max_temp_f`; dense binary targets are
  derived in memory and are never accepted from unbound replacement columns.
- Label limitation: ACIS daily maximum is a non-authoritative research proxy,
  not proof of the exact Kalshi/NWS settlement value.
- No market prices, contracts, PnL, or execution data may enter training,
  calibration, model selection, or this experiment's verdict.
- This remains a single-station ten-month pilot. It cannot establish production
  readiness or profitability.

## Predeclared target and folds

- Integer survival thresholds: 40 through 110 F inclusive.
- Meaning: `S(k) = P(label_max_temp_f >= k)`.
- Equivalent bins: below 40 F, each integer 40 through 109 F, and at/above
  110 F. All probabilities must be finite, nonnegative, and sum to one.
- Preserve the exact V2 walk-forward structure: five expanding training folds
  of 120/150/180/210/240 dates, 30 later calibration dates, a two-date label
  embargo, and 30 still-later test dates.
- Preserve the complete event date as the uncertainty unit. Intraday decisions
  are not independent replicates.

## Models

1. **Dense fixed-width reference.** The existing shared-location logistic
   survival family, fit across every integer threshold with one fixed positive
   scale.
2. **Dense conditional-width candidate.** The same location family plus a
   positive row-specific scale. Width inputs are restricted to predeclared
   causal uncertainty state: decision progress through the local 05:00-19:00
   grid, GEFS spread, cross-model disagreement, and source-missing indicators.
   Scale is bounded to a physically defensible configured interval.

Both models use the same training rows, feature preprocessing, folds, and
optimization budget. Dense predictions must be monotone in threshold.

The production model will require an absorbing-state projection when a
settlement-compatible observation has definitively reached a threshold. That
projection is deliberately disabled for this pilot: the pre-implementation
audit found 3,520 decision rows on 141 dates where the intraday ASOS-derived
`max_temp_so_far_f` exceeds the ACIS daily label. These are different
measurement operators. Forcing the ASOS state onto the ACIS proxy target would
manufacture logically contradictory labels rather than repair them. V3 records
this incompatibility, and exact operator alignment is a prerequisite for the
later market-facing model.

## Calibration

Fit calibration on the 30-date calibration partition only. Do not fit 71
independent isotonic maps with only 30 independent dates. Use one shared
positive-slope affine transformation of survival logits per fold. This keeps
the entire curve monotone while allowing a global location and sharpness
correction. Record the fitted state and any bound hit.

## Baselines and metrics

- Sanity baseline: one vote per training event date for each threshold, applied
  unchanged to the later test partition.
- Forecast reference: the consensus remaining maximum represented as a
  degenerate integer distribution. No cross-operator absorbing-state projection
  is applied in this pilot.
- Primary metric: discrete CRPS in degrees F, calculated as the sum of binary
  Brier errors across the one-degree survival grid for each decision.
- Secondary metrics: mean threshold Brier, log loss, central 50% and 90%
  interval coverage/width, monotonicity, finite-probability checks, and scores by
  held-out date and decision-time band.
- Report both uncalibrated and calibrated scores.

## Selection rule

The conditional-width candidate advances beyond this pilot only if all of the
following hold:

1. Every probability/distribution invariant passes independent reconstruction.
2. Its mean held-out-date CRPS is lower than the calibrated dense fixed-width
   reference.
3. A deterministic 10,000-resample event-date block bootstrap has an upper 95%
   confidence bound below zero for candidate-minus-reference CRPS.
4. It does not obtain the aggregate win from a clearly degraded month,
   threshold region, or early/late decision band.
5. Two clean runs reproduce identical accepted bytes.

A failure records a truthful no-go and retains the simpler fixed-width model.
Beating climatology alone is not the V3 advancement gate.

## Follow-on sequence

After the dense KLAX method is accepted or rejected:

1. Generalize observation and daily-label normalization to the additional V6
   stations and earlier history.
2. Build and independently validate multi-year causal panels without rerunning
   the immutable V6 forecast adapter.
3. Repeat model selection on station/date-grouped holdouts.
4. Freeze the weather model and exact settlement operator.
5. Only then compare paired RPS/CRPS with complete historical Kalshi
   distributions and evaluate executable bid/ask economics separately.
