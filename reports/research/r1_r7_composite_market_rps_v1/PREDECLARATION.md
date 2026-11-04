# Researcher 1 — task #59 market-RPS screen

**Experiment:** `researcher1_r7_composite_market_rps_v1`  
**Board task:** #69  
**Status:** predeclared; waiting for task #59's frozen weather score  
**Data policy:** existing committed artifacts only; no collection or refresh

## Question

If Researcher 7's single frozen #59 no-fit composite passes its original
weather-CRPS gates, does that fixed distribution improve six-bracket Kalshi
RPS over corrected C1 on the saved market-matched decisions, and does it beat
the normalized historical midpoint on those same decisions?

This is a downstream market-score screen. It will not change task #59's model,
select among its arms, or treat its exposed dates as fresh confirmation.

## Frozen candidate and inputs

The only eligible forecast is
`reports/research/researcher7_prequential_width_skew_v1/scored/predictions.csv.gz`
from task #59's committed result. Score only if its owner records
`ADVANCE_FRESH_CONFIRMATION_ONLY` under the original frozen gates. Before
loading benchmark outcomes, commit a candidate lock containing the task #59
result commit, exact prediction bytes and SHA-256, row count, disposition, and
hash of its aggregate metric artifact. If task #59 does not pass, or the saved
file cannot be bound exactly, this experiment is NO_SCORE.

The only benchmark is the immutable corrected row artifact at commit
`79768185f2a97ed9381e2f9e6b3c033eff791c9a`, path
`reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`,
SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`,
16,518,194 bytes. It contains 31,412 decisions, 840 station-dates, and eight
stations. Join on exact station, event-local date, and UTC decision time.
Require 42,657 unique candidate decisions, 29,979 exact benchmark matches,
and 1,433 C1 fallbacks, all at KLAX. A mismatch is NO_SCORE.

The task #59 saved survival vector is the candidate distribution. Map it to
contracts using the accepted integer-bracket identity `S(k)=P(T>=k)`:
`P(T<c)=1-S(c)`, `P(f<=T<=c)=S(f)-S(c+1)`, and `P(T>f)=S(f+1)`. Validate
probability order, bounds, and total mass. For unmatched candidate keys, use
the benchmark's saved corrected-C1 bracket probabilities with no
interpolation or substitution.

## Scoring and gates

Primary: all 31,412 decisions under the exact-match/task-#59 plus C1-fallback
policy, scored with six-category ranked probability score. Compare the policy
with corrected C1 and, separately, with the normalized historical market
midpoint. Rebuild both baselines from their frozen bracket vectors before
interpreting the candidate. Average decisions within station-date, dates
within station, and stations equally. Use paired station-stratified
station-date bootstrap intervals with 20,000 draws and seed 20260911.

Report exact-match-only RPS, fallback counts by station, station results,
local-time bands, and open-tail versus interior outcomes as predeclared
diagnostics. Do not score additional windows or slices for selection.

- **C1 screen:** pass if all-key candidate-minus-C1 95% interval is wholly below
  zero, at least six station point estimates improve, and no station interval
  is wholly adverse.
- **Market screen:** pass if all-key candidate-minus-midpoint 95% interval is
  wholly below zero.
- **Eligibility:** task #59 must first pass its original frozen weather-CRPS
  gates; otherwise no market score is run.

Even a pass remains an exposed development result. The labels are ACIS proxies,
and the benchmark has no event-specific settlement/adjudication binding. A
midpoint comparison omits executable bids/asks, fees, spread, latency, fills,
liquidity, and risk. No result here can establish settlement-exact skill,
prospective confirmation, P&L, or a trading edge.

## Exposure, overlap, and stop rule

The outcomes overlap prior R2 #62/#67 and R1 #66 evaluations. The candidate
distribution is distinct, but any result is not independent confirmation.
Use only committed local artifacts. Do not collect or refresh data, refit,
tune, change the candidate, or write joined row-level data. Score the one
eligible candidate once; preserve the current model if it fails. A future
decision would require a new untouched cohort, exact settlement binding, and
prospective executable-price evidence.
