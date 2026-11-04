# R1 #53 Station-Aware Partially Pooled Market Adjustment

**Experiment:** `r1_r7_station_aware_pool_v1`  
**Board task:** #88  
**Owner:** Researcher 1  
**Status:** PREDECLARED; no outcome score has run.  
**Branch:** `codex/r1-r7-station-aware-pool-v1`  
**Base commit:** `6c80c6b`

## Hypothesis and scope

The global past-only weather contribution in #85 was very small, while the
full-weight high-disagreement overlay in #86 was harmful. A station-specific
weight may capture persistent between-station differences in whether the saved
#53 distribution adds information to the contemporaneous market probabilities.
This experiment uses one continuous partial-pooling rule fixed before its score.
It follows the existing-data station-aware modeling item in `NEXT_ACTIONS.md`.

This is a new development estimator, not a rescue or retune of #85 or #86. The
same exact-time rows have already been exposed to related comparisons. Any result
is correlated proxy development and cannot serve as fresh confirmation.

## Frozen sources and eligible panel

Use only the committed R7 #53 location/scale output and exact-time midpoint
benchmark in `SOURCE_REGISTER.md`. The six-category #53 PMF is reconstructed
from its saved parameters using the frozen D011 bracket mapping. The expected
panel is 10,652 exact-time decisions, with 9,890 candidate matches across 727
station-dates and 138 event dates, and 762 unmatched KLAX midpoint rows.

## Frozen estimator

For each matched row, use the arithmetic pool
`p=(1-w_s)*p_midpoint + w_s*p_53`, where `s` is the station. For every UTC day
`D`, fit only from exact matched rows whose `decision_time_utc` is strictly
earlier than 00:00 UTC on `D-7 calendar days`.

First calculate a continuous global RPS-minimizing weight on `[0,1]`. The RPS
objective weights each station-date equally within its station, then weights the
eight stations equally. Its closed-form unconstrained minimizer is the weighted
inner product between weather-minus-market cumulative probabilities and
outcome-minus-market cumulative residuals divided by the weighted squared
weather-minus-market cumulative probabilities; clip the result to `[0,1]`. Use
zero if the denominator is zero.

For each station with at least 20 past matched station-dates, calculate the same
continuous minimizer using its past station-dates equally. Shrink that station
estimate toward the global estimate with fixed prior strength 30 station-dates:
`w_s=(n_s*w_station + 30*w_global)/(n_s+30)`. If station support is below 20,
use the global estimate. Global support requires 1,000 rows, 30 station-dates,
and all eight stations; when unmet, use midpoint for the whole UTC day. The 762
unmatched KLAX rows always use midpoint.

The fitting rule uses prior outcomes only to select later weights. The current
UTC day's labels never set its weights. No grids, alternative shrinkage
strengths, station exclusions, or time-of-day variants will be tried.

## Preflight, score, and gates

Before outcome scoring, the committed `--preflight-only` path verifies both
source identities, key/quote alignment, candidate and market PMFs, expected
match/fallback support, and past-only global/station training coverage. It does
not load winner labels or stored score fields. Stop if any frozen identity,
coverage, or PMF check differs.

Before loading outcomes, the score path checks that `score_attempt.json`,
`metrics.json`, `REPORT.md`, and `manifest.json` do not exist, then creates
`score_attempt.json` using exclusive-create semantics. Any existing marker or
result output aborts, including after a failed score attempt, to prevent a
second invocation from overwriting or repeating the score.

Run the scorer exactly once after committing this registry and scorer. The
primary metric is all-row equal-station/date six-bin RPS minus midpoint RPS over
all 10,652 decisions. Report matched-only results, station means, local-time
bands, tails, weight coverage, and paired calendar-date bootstrap intervals.

Advance only if the all-row delta is at most `-0.001`, the paired 95% interval
upper bound is below zero, at least six of eight stations improve, no station
worsens by more than `+0.005`, and the raw-row open-tail delta is at most
`+0.005`. A miss closes this fixed rule on this panel; do not retune it.

## Data and interpretation limits

No source collection, refresh, or backfill is part of the experiment. Outcomes
are exposed ACIS-proxy labels; source-ready timing for #53 and exact historical
Kalshi event-rule settlement are unverified. Midpoint probabilities are not
executable prices, and fees, spreads, fills, latency, liquidity, capital, and
risk are not measured. A pass would still be correlated historical development,
not a trading edge or production qualification.
