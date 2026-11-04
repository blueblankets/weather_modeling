# Existing-data exact-time midpoint temperature calibration

Status: **FROZEN BEFORE OUTCOME SCORING**. This is one separately declared
market-model experiment. It uses only existing quote rows and proxy outcomes;
it does not fit weather features or collect data.

## Data and causal subset

The immutable input is the corrected market row artifact from commit
`79768185f2a97ed9381e2f9e6b3c033eff791c9a`, SHA-256
`0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`. Use
only the 10,652 `exact_minute` rows where all six selected quote timestamps
and the market-completion timestamp equal the decision timestamp. The
key-only preflight found 10,652 unique keys, 755 station-dates, all eight
stations, and 149 event dates from 2026-01-31 through 2026-06-29, with no
exact-minute row failing the timestamp equality. The exact key-set SHA-256 is
`27bb3a5475f92737c7546ecabfce49d250b1fab891817cdd2c76c09c537467a0`.

Preflight reads keys and quote timestamps only. It does not parse market
probabilities, winners, labels, or RPS values. It divides the first 74 sorted
event dates into warmup and the remaining 75 dates into five contiguous,
near-equal test blocks. Exact block boundaries and key hashes are frozen in
`PREFLIGHT.json`.

## Model and training

For each test block, transform the six-category normalized midpoint PMF `q`
using `p_i = q_i^gamma / sum_j(q_j^gamma)`. A `gamma` of 1 is the raw market
midpoint; smaller values flatten it and larger values sharpen it. Fit one
global `gamma` per block from only earlier exact-minute rows whose event dates
are at least seven calendar days before the test block. The fixed grid is
0.50–2.00 by 0.05. Select the value minimizing six-category RPS with equal
station-date weighting; ties within `1e-12` go to the value closest to 1.0,
then the smaller value. If training has fewer than 1,000 rows, 30 station-dates,
or all eight stations, use `gamma=1.0` for that block. Hold each selected value
fixed throughout its test block.

The training target is the existing `winner_index`, treated as an ACIS
daily-high proxy category. C1 is a comparison only; it is not fitted or mixed
into the market model. This is materially distinct from blocked task #24's
market/C1 linear pool and from R2 tasks #80/#81, which scale weather
distributions.

## Evaluation and stop gate

The primary comparison is calibrated midpoint PMF minus raw midpoint RPS on
concatenated outer-test dates. Report C1 context, block-level gamma and
training support, station/date uncertainty, local-time bands, and open-tail
RPS. Use 20,000 paired event-date bootstrap resamples stratified by station,
seed `20261104`.

Advance only if candidate-minus-market RPS is at most `-0.001` with a 95%
interval upper endpoint below zero; at least six of eight station points
improve; no station's point deterioration exceeds `+0.005` and no station
interval is wholly adverse; open-tail degradation is at most `+0.001`; and a
nonidentity `gamma` is selected in at least four of five blocks. A failed gate
means **NO ADVANCE** for this fixed calibration.

## Pre-score execution correction

The first scorer invocation parsed the existing source and completed the
past-only gamma fit for block one, then aborted while selecting test rows
because it tried to look up a warmup date in the outer-test block map. No
held-forward row was scored. The second invocation used the corrected selector
and computed row-level scores for all 2,416 held-forward rows, then aborted
before bootstrap summaries or output because it looked for bootstrap settings
under the wrong protocol section. No aggregate score or interval was emitted
or written. Both corrections are limited to implementation: the training rule,
model, data, split, and gates are unchanged. They are recorded in
`PREDECLARATION.json` before the completed result is emitted.

## Interpretation limits

The panel and proxy labels have been exposed by prior retrospective work, so
this is development evidence, not independent confirmation. The proxy target
does not establish exact Kalshi settlement, the quote-time rule version is
unbound, and midpoint RPS omits executable spread, fees, liquidity, latency,
fills, and risk. A pass cannot establish a contract-market edge or authorize
trading. No new data may be collected, refreshed, recovered, or backfilled.
