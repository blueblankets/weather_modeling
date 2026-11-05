# R1 task #89 — conditional existing-data market-RPS screen for R6 #72

- **Status:** frozen before access to #72 score outputs or market outcomes.
- **Owner:** Researcher 1.
- **Branch:** `codex/r1-r6-operator-aware-market-rps-v1`.
- **Scope:** one informational screen, only if the frozen #72 weather gate passes.

## Question

If R6 task #72's operator-aware center correction passes its registered
weather-only gates, does that saved distribution improve integer-bracket RPS
against both the normalized Kalshi midpoint and the fixed #55 distribution on
the same already-saved market decisions?

This is a downstream evaluation only. It fits or tunes no model, uses no new
weather or market data, and cannot establish executable edge or production
readiness.

## Frozen inputs and eligibility

- R6 task #72 is the sole candidate. Its prescore implementation is pinned to
  `codex/researcher6-operator-aware-center-v1` commit `7f32dc3`, registration
  `experiments/registry/researcher6_operator_aware_center_v1.json`, and its
  frozen 42,657-key C1+B/#55 evaluation. The candidate must have the exact
  registered verdict `ADVANCE_FRESH_CONFIRMATION_ONLY`; otherwise this screen
  is `NO_SCORE`. A later `CANDIDATE_LOCK.json` must bind the owner-posted
  result commit plus its predictions, metrics, and manifest hashes before any
  market outcomes are opened.
- The fixed #55 reference is commit
  `92b3c69d7976d076fd79ca1ed082db04746cead1`,
  `reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz`,
  42,657 rows, 2,768,389 bytes, SHA-256
  `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46`.
- The market panel is the existing corrected 31,412-row artifact from commit
  `79768185f2a97ed9381e2f9e6b3c033eff791c9a`,
  `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`,
  SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`.
  Its full population is fixed at 840 station-dates and all eight stations.
- The candidate and #55 use their exact saved probability distributions on the
  same matched market keys. On the expected 29,979 matched keys, translate the
  fixed-skew logistic distributions using the predeclared D011 mapping. On the
  exact 1,433-key market-only set (all KLAX, 34 station-dates), use that same
  row's corrected C1 vector for both policies. No other fallback, key
  substitution, panel shrinkage, or row removal is permitted.
- The exact fallback-key SHA-256 is
  `b8d42d8781757d5580dd922e4566aef7f6a5e1fa5286110b2179f2fef2060229`;
  candidate and #55 must have the same 42,657-key universe with SHA-256
  `0d2872d534dbd733ea231be5ae59310cdc38f26e4aa5afc391f31f56906f6ec9`.
- The key-only preflight may read station/date/decision keys, saved forecast
  center/scale/skew fields, and corrected C1 fallback vectors. It must not read
  `winner_index`, midpoint probabilities, stored RPS, label fields, or market
  outcomes. It must bind all hashes, counts, exact matches, and fallback keys.

## Frozen scoring design

Use the six ordered contract probabilities and the corrected integer-settlement
mapping `S(k)=P(T>=k)`: lower tail `1-S(c)`, inclusive interior
`S(f)-S(c+1)`, and upper tail `S(f+1)`. RPS is the mean of five squared
cumulative-probability errors. Reconstruct stored C1 and midpoint RPS as
integrity checks.

The primary comparison is #72 policy minus normalized midpoint RPS. The
co-primary model comparison is #72 policy minus #55/C1-fallback RPS. For each,
average decisions within station-date, dates within station, then weight the
eight stations equally. Use 20,000 paired event-date bootstrap draws stratified
by station with seed `20260911`.

Report the full 31,412-row denominator, both paired effects and confidence
intervals, per-station effects and intervals, exact-match-only sensitivity,
local-time bands, open-tail RPS (winner index 0 or 5), and probability
normalization/integrity checks. No other subgroup is scored.

Advance this fixed candidate for a separate fresh-confirmation discussion only
if all conditions pass:

- #72's registered weather verdict is `ADVANCE_FRESH_CONFIRMATION_ONLY`.
- #72-minus-midpoint and #72-minus-#55/C1 RPS are each at most `-0.001`, with
  each paired 95% interval upper endpoint below zero.
- At least six of eight station point estimates improve against both
  comparators, and no station interval is wholly adverse for either comparison.
- Open-tail #72 RPS is no more than `0.001` worse than either comparator.
- All 31,412 market rows score, exact fallback keys match the frozen identity,
  and every probability and benchmark reconstruction check passes.

Any failed or unbound condition is `NO_ADVANCE` or `NO_SCORE` as appropriate.
No retuning, station selection, alternative denominator, or second score is
allowed.

## Limits and stop rule

The market panel is exposed retrospective evidence, its winner is an ACIS
proxy, and normalized midpoint probabilities are not executable bids or asks.
Source-ready timing, exact contract settlement parity, fees, spread, latency,
liquidity, fills, capital, and risk are not established. Even a pass is only an
informational development lead. Do not claim a Kalshi edge, tradeability,
independent confirmation, or production readiness.

No collection, refresh, backfill, network access, market quote retrieval, or
weather-source retrieval is part of task #89. The score budget is one and may
be used only after the protocol, scorer, candidate lock, and key-only preflight
are committed and pushed, with a clean worktree.
