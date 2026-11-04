# Fixed market-RPS screen of saved Researcher 5 #51 output

Status: **FROZEN BEFORE MARKET-ROW SCORING**. This is one evaluation of the
already-scored #51 forecast artifact. It does not fit or tune a model, replay
the #51 weather score, or collect data.

## Candidate and panel

The candidate is Researcher 5 task #51's saved 42,657-row survival output from
commit `03fcc7ea0a20ce5382dc6cf9ba06103358aefa44`, SHA-256
`435f7b9893ceef6893c4cba93a52171418d7565ece1ebe6fb2f003330009a275`. The
original family-B comparator is the immutable 42,657-row artifact from commit
`82ca1ebbe6acee3c9b9782fe2447e1a038d6ee04`, SHA-256
`1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`.

The market panel is the existing corrected 31,412-row artifact from commit
`79768185f2a97ed9381e2f9e6b3c033eff791c9a`, SHA-256
`0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`. Its
31,412 unique rows cover 840 station-dates and all eight frozen stations. The
#51 output matches 29,979 panel keys. On the exact remaining 1,433 keys—all
KLAX across 34 station-dates—the candidate and B policy both use the stored
corrected C1 probability vector from that same market row. The frozen fallback
key-set SHA-256 is
`b8d42d8781757d5580dd922e4566aef7f6a5e1fa5286110b2179f2fef2060229`. No
other fallback, key substitution, panel shrinkage, or row removal is allowed.

The candidate's saved 71-point survival vector is used directly. Its
location-scale reconstruction and its embedded B center/scale are checked
against the pinned evaluator and original B artifact before scoring. This
preflight reads keys and forecast fields only; it does not read winners, market
probabilities, labels, or RPS fields. Exact expected counts and key hashes are
in `PREDECLARATION.json`, and the achieved check is recorded in
`PREFLIGHT.json`.

## Scoring and advance gate

Use corrected D011 integer settlement mapping `S(k)=P(T>=k)`: lower tail
`1-S(c)`, inclusive interior `S(f)-S(c+1)`, and upper tail `S(f+1)`. Score the
candidate, family B with the same fallback, corrected C1, and normalized
Kalshi midpoint on the exact same 31,412 rows. Reconstruct the stored C1 and
midpoint RPS as integrity checks.

The primary comparison is candidate minus normalized midpoint RPS, averaging
decisions within station-date, then dates within station, then weighting the
eight stations equally. Use 20,000 paired event-date bootstrap resamples
stratified by station, seed `20260911`. Also report candidate minus B, station
effects and intervals, local-time bands, and open-tail RPS (winner index 0 or
5).

Advance only if all frozen conditions pass:

- Candidate minus midpoint RPS is at most `-0.001`, with its 95% interval upper
  endpoint below zero.
- Candidate minus the matched B policy RPS is at most `-0.001`, with its 95%
  interval upper endpoint below zero.
- At least six of eight station point estimates improve against both
  comparators, with no station interval wholly adverse for either comparison.
- Open-tail candidate RPS is no more than `0.001` worse than midpoint or
  matched B.
- All 31,412 panel keys are scored with the exact frozen C1 fallback keys.

A failed condition means **NO ADVANCE** for this fixed candidate. A pass would
remain exposed retrospective evidence and would require a separately frozen
fresh settlement and execution confirmation.

## Scope and limits

The protocol is distinct from #51's weather-only development score, R2 task
#67's #55 market screen, R1 task #69's no-score for #59, and R1 task #78's #45
width screen. The exact market panel has already been exposed in prior
retrospective screens. This result cannot be treated as independent
confirmation. The #51 weather target is an ACIS proxy, source availability was
assumed, and exact Kalshi settlement-source parity is not certified. Midpoint
RPS does not include spreads, fees, liquidity, latency, fills, or risk.

No model fitting, tuning, data collection, refresh, backfill, or external
source access is part of this task. The scorer refuses to read outcome fields
until the protocol, scorer, and key-only preflight are committed, pushed, and
the worktree is clean.
