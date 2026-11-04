# Market-RPS screen of the frozen online width candidate

Status: **FROZEN BEFORE MARKET-ROW SCORING**. This is a saved-output screen of
Researcher 4 task #45's already-scored online hierarchical width candidate. It
does not fit or tune a weather model.

## Candidate and population

Use the immutable #45 predictions from result commit
`84a780584ff1d11c6ac65779a86c3a8f5cef8f5c`, which passed its frozen weather
gate and its independent output audit. The candidate retains the exact family B
location and changes only the logistic scale using #45's previously frozen
past-only station/time calibration. Compare it with the unchanged family B
location and scale on the same keys.

The benchmark population is the authoritative corrected 31,412-decision
eight-station market panel from commit
`79768185f2a97ed9381e2f9e6b3c033eff791c9a`: 840 station-dates, the existing
30-minute quote cutoff, and at most 15 minutes of forward quote delay. Every
benchmark key must have both frozen #45 and B forecasts. If coverage is not
exactly 31,412/31,412, stop with no score; do not shrink or replace the panel.

## Mapping and score

For each saved weather distribution, use the corrected D011 survival mapping
`S(k)=P(T>=k)`: lower tail `1-S(c)`, inclusive interior `S(f)-S(c+1)`, and
upper tail `S(f+1)`. Reconstruct the stored C1 and normalized midpoint RPS
columns from the market source as integrity checks. Score the #45 candidate,
family B, C1, and normalized Kalshi midpoint against the same frozen market
winner index. No prices enter model fitting.

Primary score is candidate-minus-midpoint RPS, averaged within station-date and
then equally across the eight stations. Use 20,000 paired station-stratified
date-bootstrap draws with seed `20260911`, matching the authoritative
benchmark. Report candidate-minus-B RPS, station and local-time effects, and
open-tail diagnostics.

The screen advances only if all of the following hold:

- candidate-minus-midpoint RPS is at or below `-0.001` and its 95% interval
  upper endpoint is below zero;
- candidate-minus-B RPS is at or below `-0.001` and its 95% interval upper
  endpoint is below zero;
- at least six of eight station point estimates improve against both market
  midpoint and family B, with no station interval wholly adverse for either
  paired comparison;
- open-tail candidate RPS is no more than `0.001` worse than midpoint or B.

Any pass is informational and requires fresh settlement and execution
confirmation. Historical midpoint RPS alone cannot establish fills,
profitability, or production readiness. The market panel and forecast outputs
are exposed retrospective evidence. No new data will be collected, refreshed,
or backfilled.

Exact hashes, source paths, and numerical gates are recorded in
`PREDECLARATION.json`. The scorer verifies the committed candidate audit,
source manifests, exact key population, corrected mapping, and committed
protocol before its one score run.
