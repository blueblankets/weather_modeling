# Station Residual Partial Pooling v1 — Final Report

- **Verdict:** rejected; no promotion and no trade decisions
- **Experiment:** `station_residual_partial_pooling_v1`
- **Research identity:** Researcher 2
- **Branch:** `codex/station-residual-partial-pooling-v1`
- **Forecast lock:** `1b38f2c`
- **Weather score checkpoint:** `fb06ec3`
- **Market scorer checkpoint:** `d97c2d3`

## Decision

The frozen pooled-center candidate improved the primary weather CRPS by
0.011488°F, meeting the aggregate weather threshold, but breached the station
safety limit at KATL, KDEN, and KPHX. On paired market keys, candidate RPS was
0.001082 below synchronized C1 by point estimate, but its 95% interval included
zero. Candidate RPS was 0.027745 worse than the normalized market midpoint,
with its entire paired 95% interval above zero. The market gate and station
safety gate fail. Reject this candidate and do not promote it.

The lower-open and upper-open tail Brier guardrail passes. That does not offset
the failed station and market gates.

## Hypothesis and frozen scope

The hypothesis was that a shared residual response with penalized station
intercept and slope deviations would reduce station-fit variance and improve
daily-maximum weather CRPS and Kalshi bracket RPS. The candidate retained the
frozen 25 feature columns, C1 absorbing floor, logistic distribution, and
fold-specific scale. Only the center was pooled.

The preregistered walk-forward schedule covers January 31 through June 29,
2026, across five synchronized 30-calendar-day test blocks and eight stations:
KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, and KSEA. It contains 55,219 eligible
weather forecast decisions and 1,057 station-dates. Each fit used a 60-day
causal calibration window and a two-day embargo. Forecasts were frozen before
labels and market data were scored. This is one bounded retrospective screen;
it does not establish performance at other stations, times, seasons, targets,
or source versions.

The weather target is the existing ACIS daily-maximum proxy, not settlement-
exact Kalshi truth. Accepted historical +30-minute LAV availability is not
certified receipt-time availability. No live trades, executable quote claims,
fees, fills, liquidity, or profitability were evaluated.

## Weather score

Scores are averaged within station-date, across dates within station, then
equally across stations. The primary paired event-date bootstrap resampled 30
dates within each of the five test blocks, sharing dates across stations and
forecast arms, for 10,000 draws with seed 20261028.

| Measure | Synchronized C1 | Pooled candidate | Candidate − C1 | 95% paired interval | Gate |
|---|---:|---:|---:|---:|---|
| Equal-station/date CRPS (°F) | 0.907837 | 0.896349 | −0.011488 | [−0.021545, −0.001592] | Aggregate pass |

The preregistered aggregate threshold was a reduction of at least 0.01°F with
the upper confidence bound below zero. The aggregate gate passes. The station
guardrail also required no station degradation above +0.02°F (and no KMSY
degradation above +0.01°F).

| Station | C1 CRPS (°F) | Candidate CRPS (°F) | Candidate − C1 (°F) | Station gate |
|---|---:|---:|---:|---|
| KATL | 1.039646 | 1.070331 | +0.030685 | Fail |
| KAUS | 0.992901 | 0.949436 | −0.043465 | Pass |
| KBOS | 1.006546 | 0.964942 | −0.041604 | Pass |
| KDEN | 0.932387 | 0.968923 | +0.036536 | Fail |
| KLAX | 0.907596 | 0.842271 | −0.065325 | Pass |
| KMSY | 0.828276 | 0.747354 | −0.080921 | Pass |
| KPHX | 0.676917 | 0.738338 | +0.061420 | Fail |
| KSEA | 0.878427 | 0.889199 | +0.010772 | Pass |

## Market score

Market comparison uses the exact intersection of the locked forecast and
accepted quote panel: 29,979 paired keys across 814 station-dates and all eight
stations. The quote panel has 31,412 keys; 1,433 KLAX quote rows had no
candidate forecast and were excluded without imputation. Another 25,240
forecast keys had no quote-panel match and are outside this paired comparison.
All 29,979 scored outcomes and midpoint RPS values matched independent
reconstruction from the accepted source rows.

The market benchmark is the normalized midpoint of the six bracket contracts.
Candidate bracket probabilities were formed from the frozen per-row logistic
distribution using the audited integer-settlement mapping:

- lower-open: `1 − S(c)`
- inclusive interior: `S(f) − S(c+1)`
- upper-open: `S(f+1)`
- `S(k) = P(integer settlement temperature >= k)`

Thresholds were evaluated directly even when contract boundaries fell outside
the 40–110°F weather CRPS grid; no model fit or distribution was changed. The
selected normalized BBO midpoint quotes may complete up to 15 minutes after
the weather decision. They are an informational, potentially future-advantaged
comparator, not causal-at-decision or executable trading evidence.

| Equal-station/date RPS | Score | Candidate − comparator | 95% paired interval | Gate |
|---|---:|---:|---:|---|
| Synchronized C1 | 0.085222 | — | — | Comparator |
| Pooled candidate | 0.084141 | −0.001082 vs C1 | [−0.002355, +0.000179] vs C1 | No robust C1 improvement |
| Market midpoint | 0.056396 | +0.027745 candidate vs market | [+0.024045, +0.031474] | Candidate fails market gate |

The market gate required candidate RPS to beat the midpoint with an upper
confidence bound below zero. The candidate instead loses to the midpoint with
the entire interval above zero, and it loses by point estimate at every
station.

| Station | C1 RPS | Candidate RPS | Market midpoint RPS | Candidate − market |
|---|---:|---:|---:|---:|
| KATL | 0.097530 | 0.100392 | 0.064709 | +0.035683 |
| KAUS | 0.085272 | 0.084770 | 0.058188 | +0.026582 |
| KBOS | 0.105299 | 0.102554 | 0.069591 | +0.032963 |
| KDEN | 0.080539 | 0.085300 | 0.058607 | +0.026693 |
| KLAX | 0.080981 | 0.072376 | 0.039634 | +0.032742 |
| KMSY | 0.084815 | 0.074270 | 0.055735 | +0.018534 |
| KPHX | 0.067302 | 0.072872 | 0.044877 | +0.027995 |
| KSEA | 0.080039 | 0.080593 | 0.059827 | +0.020766 |

Tail Brier candidate-minus-C1 deltas were −0.000332 for lower-open brackets
(95% interval [−0.002486, +0.001887]) and −0.000603 for upper-open brackets
(95% interval [−0.001126, −0.000109]). Both meet the frozen maximum allowed
increase of +0.005.

## Interpretation and next research direction

Partial pooling improved aggregate continuous weather scores, but its harms at
KATL, KDEN, and KPHX invalidate a global acceptance. On the matched bracket
panel it did not establish a paired improvement over C1 and was materially
worse than market midpoints at every station. The result rejects this candidate
for the declared scope and does not justify changing project defaults.

The highest-value follow-up is to diagnose why the accepted market midpoint is
so much better on this exact paired panel, station by station, while preserving
quote-time and settlement-label limits. Any new hypothesis should be registered
as a separate experiment before looking at its held-out scores and should not
overlap active work on GEFS member shape, METAR updates, or GOES features.

## Reproducibility and audit

- Forecast file SHA-256: `581432e0db394e67e7c4c16d6a2371b1bc244feb25efd687b96ce6a80229e294`
- Forecast manifest SHA-256: `f7621e9acf2d7c8c5148029a405bf5ca96e11cd1192d7f39a5fbb9b7c3456fd9`
- Weather summary SHA-256: `c0f5ba29425bcc775473e07dcdc0d803185c42eaeecb75d91a96937021634474`
- Weather scored rows SHA-256: `1ea9f01a1da5ca32fe3faa6fd1e672847bfb8c5a65650e5c4560e6e317d84ba2`
- Market preflight SHA-256: `b3547113fac9420e9361f17a38178d36be41f7218da705ef8e56ad46612b7624`
- Accepted market source SHA-256: `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`
- Market scorer SHA-256: `0e13c78795f5e396c067acbc4c58c37d627407e3c464e68ff1864fba83697348`
- Market summary SHA-256: `ba5fdc9cf07b5620d56b61f14d39a3bdbd76d53aaeb0e80e20a2a618d81080b0`
- Market scored rows SHA-256: `446c2894c52fa2da734c42ccd1cce6df0bfd1b3cda99fba9c30ce9665bb79b97`
- Paired market key SHA-256: `72445aafe4e758b52f2ed7ec71248fe26bc7e59b4dd702e4017c4f29e9290e41`
- Independent reconstructions reproduced the weather metrics and market row
  scores, aggregate RPS, tail Briers, and paired intervals.
- Focused market scorer tests: **4 passed**; Python compilation passed.
- No trade decisions were emitted. This branch result is not integrated into
  `main`.
