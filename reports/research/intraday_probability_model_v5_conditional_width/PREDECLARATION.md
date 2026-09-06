# V5 Conditional-Width Predeclaration

## Question

With V5's location prediction frozen, can a small causal width model improve
the full predictive distribution over V5's station/fold fixed width?

This experiment is deliberately narrower than the rejected V3 conditional-
width architecture. V3 changed the location and width together and transferred
poorly. Here the accepted V5 location, folds, ridge parameters, corrections,
and test probabilities are immutable. Only the logistic scale may change.

## Method frozen before execution

For each existing station/fold, reconstruct V5 locations from the already
frozen fold model. Fit a ridge model on training rows only to predict
`log(abs(label - frozen V5 location) + 0.5)`, with each training date receiving
equal total weight. Jointly select one of four L2 penalties and a multiplicative
scale factor from 0.50 through 2.00 in 0.05 steps on calibration-date dense
CRPS. The larger penalty and then smaller multiplier win exact ties. The fixed
comparator is the parent V5 probability forecast with its already selected
station/fold scale.

The six width signals are:

1. progress from 05:00 to 19:00 local time;
2. forecast headroom above the hottest observation so far;
3. GEFS forecast spread;
4. disagreement among forecast models;
5. number of missing forecast sources; and
6. absolute magnitude of V5's frozen residual correction.

Missing values use training-fold medians. Scaling uses training-fold statistics.
The resulting scale is clipped to 0.75–12.0°F. There is no post-result feature,
penalty, optimizer, or scale-range adjustment.

The log-error ridge formulation replaced a computationally wasteful direct-
CRPS gradient draft before any model output was run or inspected. It retains
the same six signals and gate while making the calculation closed-form and
reproducible.

## Gate

The conditional-width model advances only if all four conditions hold:

- the pooled station-stratified 95% interval is wholly below zero;
- at least six of eight station point estimates improve;
- no station interval is wholly adverse; and
- the pooled point estimate remains favorable after removing each station in
  turn.

The last condition prevents KPHX or any other single station from carrying the
result. Required diagnostics also cover local-time bands, scale quantiles, and
50%/90% interval coverage.

Even a pass is only a retrospective engineering result. The period has already
been inspected, labels remain non-authoritative ACIS weather proxies, and no
Kalshi price or profitability claim is permitted.
