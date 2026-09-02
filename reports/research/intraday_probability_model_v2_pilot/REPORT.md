# KLAX Intraday Probability Model V2 Pilot

Date: 2026-09-02

Verdict: **GO_FOR_BOUNDED_KLAX_MODEL_RESEARCH**

This is the first real model fit on the recovered V6 history. It is a
weather-only, monotone survival-probability baseline for whether KLAX daily
maximum temperature reaches 65, 70, and 75 degrees F. It does not use Kalshi
prices, contracts, PnL, or execution data.

## Evaluation design

- Accepted training view: 17,180 decisions on 302 event dates
- Walk-forward folds: 5
- Expanding training windows: 120, 150, 180, 210, and 240 dates
- Calibration window: 30 later dates per fold
- Label embargo: 2 dates between calibration and test
- Test window: 30 still-later dates per fold
- Held-out coverage: 150 dates and 8,545 decisions, each test date used once
- Uncertainty unit: complete held-out event date, not intraday row

Each fold fits median imputation, standardization, and one missing indicator per
feature using only its training dates. The monotone shared-location logistic
model is also fit only on training dates. Per-threshold isotonic calibration is
fit only on the later calibration dates and applied only to the still-later
test dates. Labels used for fitting must be published before the test begins.

## Results

Mean binary Brier score across decisions and thresholds (lower is better):

| Predictor | Brier score |
|---|---:|
| Calibrated weather model | 0.090351 |
| Raw weather model | 0.121720 |
| Training-fold climatology | 0.160435 |
| Deterministic forecast consensus | 0.222430 |

The held-out-date mean difference between the calibrated model and climatology
is -0.070081 Brier. A deterministic 10,000-resample event-date block bootstrap
gives a 95% interval of [-0.089829, -0.051154]. Because its upper bound is below
zero, the model clears the predeclared bounded research gate.

## Independent verification

The independent validator reconstructed:

- all five expanding date partitions and two-date embargoes;
- every training-fold median, mean, standard deviation, and missing indicator;
- the raw shared-location survival probabilities from stored model state;
- each calibration-only isotonic fit and monotone projection;
- the training-only climatology and deterministic consensus baselines;
- all 25,635 held-out threshold probabilities, targets, and four bracket
  probabilities; and
- all 150 held-out-date Brier values and the bootstrap verdict.

It accepted the exact prediction key set and reported `PASS`. Seven focused
tests cover split disjointness, label availability, fold-only preprocessing,
feature leakage, bootstrap determinism, optimizer behavior, and rejection of a
semantically changed probability artifact even after its file hash is refreshed.
Two complete real training runs reproduced identical predictions, fold state,
and metrics bytes.

## Defect found before acceptance

The first uncommitted run inherited an optimizer that initialized the latent
temperature at 0 F. With the V2 learning rate and step count, it could not reach
the physical KLAX range and correctly failed the gate. The V2 fitter now starts
from a fixed 70 F intercept while retaining the same convex objective. A focused
ordered-temperature test confirms that fitting reduces loss in the expected
direction. The failed artifacts were overwritten and never committed.

## Claim boundary

`GO_FOR_BOUNDED_KLAX_MODEL_RESEARCH` is not production approval and is not a
profitability claim. The result covers one station, ten months, three coarse
thresholds, and ACIS daily maxima that remain non-authoritative proxies for the
exact Kalshi/NWS settlement record. LCD observation availability is also based
on a conservative historical delay assumption rather than receipt timestamps.

The next scientific gates are per-threshold calibration/skill diagnostics,
seasonal and decision-time stability, simpler feature ablations, and expansion
to more stations and longer history before freezing a model or opening market
data.

