# Consensus-Centered Distribution V4 — Development Brief

Date: 2026-09-02

## Why V4 exists

The KLAX-selected V3 conditional-width architecture failed on every untouched
station.  Conditional-minus-fixed CRPS was positive at KATL, KAUS, and KSEA,
and both learned distributions trailed the deterministic forecast consensus.
The failure points first to the learned distribution center, not merely to the
width formula.

V4 therefore removes the high-dimensional location regression and learned
conditional width.  It asks a smaller question: can a simple, causally fitted
probability distribution centered on the existing forecast consensus beat the
raw deterministic consensus across multiple development stations?

## Development and untouched sets

Development stations are KLAX, KATL, KAUS, and KSEA.  Their V2/V3 results are
already known, so they may be used to design and falsify V4.

Before opening any new model result, reserve KBOS, KDEN, KMSY, and KPHX as the
next untouched validation set.  Their NCEI Page-2 ledgers each have all ten
required months in `ok` status.  They span northeast coast, mountain/high
plains, Gulf humidity, and desert heat.  The remaining stations stay unused.

No V4 parameter may be changed after the reserved-station panels or scores are
opened.  If V4 fails its development gate, do not spend the reserved set.

## Frozen V4 method

For each station and walk-forward fold:

1. Use `consensus_remaining_max_f` as the unadjusted location.
2. Divide decisions into the same three local-time bands used in V3 stability
   reporting: 05:00–09:59, 10:00–14:59, and 15:00–19:00.
3. On training dates only, estimate one additive consensus-residual mean per
   band.  Give each event date one vote by first averaging residuals within
   date and band.
4. Form the candidate location as consensus plus the training-only band bias.
5. On calibration dates only, select one station/fold logistic scale from
   0.75°F through 12.00°F in 0.25°F increments by minimum dense CRPS.  Break
   ties toward the smaller scale.
6. Use no post-hoc probability calibration and no conditional-width features.

The same scale search is applied independently to an unadjusted
consensus-centered probabilistic comparator.  The other comparator is the raw
deterministic consensus distribution.

The dense threshold grid remains 40–110°F in 1°F steps for comparability with
V3.  Seven development labels fall below 40°F across the four stations; this
truncation must be reported and the reserved validation may not silently change
the grid.

Walk-forward timing remains 120 training dates, 30 calibration dates, a
2-date label embargo, and 30 test dates per fold.  Use the maximum complete
fold count already fixed by causal coverage: KLAX 5, KATL 3, KAUS 2, KSEA 4.

## Primary development gates

V4 advances to the four reserved stations only if both paired comparisons
clear all of these conditions:

- equal-station mean date-level CRPS difference is below zero;
- station-stratified 95% bootstrap upper endpoint is below zero;
- no development station has a date-block 95% interval entirely above zero.

The paired comparisons are:

1. bias-corrected consensus distribution minus deterministic consensus;
2. bias-corrected consensus distribution minus unadjusted probabilistic
   consensus.

Report per-station, per-fold, and local-band differences, 50%/90% interval
coverage and width, chosen scales, learned band biases, and exact exclusions.

## Causality and claim limits

- All training, calibration, embargo, and test dates remain ordered and
  disjoint.
- Bias uses training labels only; scale uses calibration labels only.
- Each test date appears once per station.
- Market prices, outcomes, and PnL are forbidden.
- ACIS remains a non-authoritative settlement proxy.
- ASOS max-so-far is not used as an absorbing floor because its measurement
  operator demonstrably differs from ACIS.
- A development PASS selects an architecture for reserved-station validation;
  it is not deployability evidence.

