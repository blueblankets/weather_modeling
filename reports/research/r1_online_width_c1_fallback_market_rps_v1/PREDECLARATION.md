# Fixed #45 online-width market-RPS screen with C1 fallback

Status: **FROZEN BEFORE MARKET-ROW SCORING**. This is one fixed-output,
existing-data screen of Researcher 4 task #45's already weather-gated online
hierarchical scale candidate. No model is fit or tuned here.

## Candidate policy and full panel

Use the immutable #45 predictions from result commit
`84a780584ff1d11c6ac65779a86c3a8f5cef8f5c`. On every key with saved #45 and
family-B predictions, use #45's frozen family-B location and saved
`candidate_scale_f`. The exact market panel contains 31,412 decisions; the
saved outputs match 29,979 of them. On the exact remaining 1,433 keys, all
KLAX across 34 station-dates, use the corrected C1 probability vector already
stored on the corresponding authoritative market row. The family-B comparator
uses the same C1 vector on those same keys. No other fallback, row removal, or
coverage substitution is allowed. The fallback-key identity is SHA-256
`b8d42d8781757d5580dd922e4566aef7f6a5e1fa5286110b2179f2fef2060229`, computed
over sorted canonical station/date/UTC-time keys separated by tabs and LF.

The market source is the authoritative corrected 31,412-decision panel from
commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`, with 840 station-dates,
eight stations, the 30-minute quote cutoff, and at most 15 minutes of forward
quote delay. Candidate and B predictions are bound to their immutable source
commits and hashes in `PREDECLARATION.json`.

## Mapping and evaluation

Use corrected D011 survival mapping `S(k)=P(T>=k)`: lower tail `1-S(c)`,
inclusive interior `S(f)-S(c+1)`, and upper tail `S(f+1)`. Reconstruct the
stored C1 and normalized midpoint RPS values as integrity checks. Score the
candidate policy, family B with the same fallback, C1, and normalized midpoint
against the same frozen winners. Market outcomes are used only after this
protocol and scorer are committed and published; they are never fit inputs.

Primary score is candidate-policy-minus-midpoint RPS, averaged within
station-date and then equally across the eight stations. Use 20,000 paired
station-stratified date-bootstrap draws with seed `20260911`. Report candidate
minus family-B policy, station effects and intervals, local-time bands, and
open-tail diagnostics.

Advance only if all of these hold:

- candidate-minus-midpoint RPS is at or below `-0.001` and its 95% interval
  upper endpoint is below zero;
- candidate-minus-family-B-policy RPS is at or below `-0.001` and its 95%
  interval upper endpoint is below zero;
- at least six of eight station point estimates improve against both
  comparators, with no station interval wholly adverse for either comparison;
- open-tail candidate RPS is no more than `0.001` worse than midpoint or the
  matched family-B policy;
- all 31,412 market keys are scored with exactly the frozen fallback key set.

## Scope and interpretation

The candidate already passed its separate exposed weather-CRPS gate and
independent output audit. This screen reuses the exposed retrospective panel;
prior market screens on it are not independent confirmation. A passing result
would be informational only and require fresh settlement and execution
confirmation. Midpoint RPS does not establish fills, profitability, or
production readiness. No new data will be collected, refreshed, or backfilled.

Exact source identities, metrics, and the scorer digest are in
`PREDECLARATION.json`.
