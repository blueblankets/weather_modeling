# Research brief — Researcher 2 R7 market RPS with C1 fallback

## Mode and trigger

**Prior Strategy Refinement.** New evidence trigger: task #62 independently reproduced the frozen Researcher 7 #53 composition’s exposed CRPS improvement from hash-pinned committed outputs. The next question is whether that fixed weather-distribution gain transfers to the corrected contract-probability score. This is not a fresh confirmation and will not alter the frozen model.

## Broad assessment

1. **Score the fixed #53 distribution on the existing corrected market benchmark with an explicit C1 fallback.** Highest value for this cycle: it directly checks contract-score transfer, fixes the old coverage gap through a new, predeclared prediction policy, and needs no new input data or model fit.
2. **Test receipt-timed sparse weather inputs such as GOES cloud state, NDFD, or MRMS.** These may add information during specific regimes, but available receipt/parse histories and matched event coverage remain incomplete; the shared event schedule and accepted 29-feature builder are blocked. The user has directed existing-data-only work, so no source collection or unaligned score is appropriate here.
3. **Refit another discrete head or tail correction on exposed dates.** This is low value and overlaps the rejected #15 head, active #59 composition, and active #64/#65 calibration/tail work. The audited settlement-aware head failed frozen KMSY and tail safeguards; it must not be repeated.
4. **Wire an improved arm into the prospective event producer.** This is foundational but does not resolve predictive performance; #21 still lacks a clean handoff of the upstream event-time 29-feature builder, and #48 chronology/source readiness is still under independent review.

The first path is the only one that can answer a new, decision-relevant question from fully committed inputs without expanding collection or duplicating active model fitting.

## Hypothesis

On the full 31,412-decision corrected benchmark, the frozen #53 distribution—used only on exact matching decision keys, with the authoritative C1 distribution used on every missing #53 key—will lower equal-station-date integer-bracket RPS relative to C1 and narrow the informational RPS gap to normalized Kalshi midpoint probabilities.

## Mechanism

#53 combines the prequential residual center from #48 with the chronological online width from #45. #62 reproduced a broad exposed continuous-score gain. Integer contract RPS tests whether that gain persists after mapping each distribution into the six ordered temperature brackets. Exact C1 fallback prevents the previous B mapping screen’s missing KLAX rows from silently changing the population; it also makes the all-key result the performance of a fully specified C1/#53 policy, rather than an imputed #53 model.

## Frozen scope and data

- Candidate: the single saved #53 center/scale output at commit ac17457c97db5069acb16c74c2d8aba00fff6a4a, SHA-256 41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264.
- Evaluation source: the existing corrected benchmark rows at commit 79768185f2a97ed9381e2f9e6b3c033eff791c9a, SHA-256 0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77; 31,412 fixed decision keys, 840 station-dates, eight stations.
- Candidate exact-key overlap expected from the frozen source lineage: 29,979 decisions; 1,433 benchmark decisions without #53, previously identified as KLAX. Any different count, duplicate key, nonfinite center, or nonpositive scale fails closed.
- Full-population policy: #53 on exact matches; exact row-wise frozen C1 fallback otherwise. No nearest-time matching, interpolation, new forecasts, refit, recalibration, feature selection, or changed eligibility.
- Label: the existing benchmark’s ACIS-proxy bracket winner. This is not an exact event-specific Kalshi settlement label.
- Comparator: frozen corrected C1 and normalized market-midpoint probabilities on the same exact benchmark keys.
- Bracket mapping: reuse S(k)=P(T>=k), with lower tail 1-S(c), inclusive interior S(f)-S(c+1), and upper tail S(f+1). Six contract probabilities must be finite, nonnegative, and sum to one.
- Primary estimand: all-key C1-fallback policy RPS minus C1 RPS. Secondary estimands: valid-only #53 minus C1 RPS; all-key policy minus normalized market-midpoint RPS; valid-only #53 minus midpoint RPS.
- RPS is the mean of the five squared cumulative-probability errors across the six ordered brackets. Average decision scores within station-date, then dates within station, then weight the eight stations equally.
- Uncertainty: paired station-stratified station-date bootstrap, 20,000 replicates, seed 20260911; report station point effects, intervals, local-time-band and tail/interior strata descriptively.

## Gates and falsification

- Fail closed unless source commit/hash, 31,412 unique benchmark keys, 42,657 unique candidate keys, and the expected 29,979/1,433 exact-key split all verify.
- Reproduce the published C1 RPS 0.08820384644044978 and market midpoint RPS 0.05653957119684724 within 2e-12; otherwise no candidate interpretation.
- The all-key policy passes the C1 development screen only if its paired 95% CI upper bound is below zero, at least six of eight station means improve, and no station’s 95% CI lower bound is above zero. These gates are inherited from the existing corrected mapping screen and are not relaxed.
- Report an informational midpoint beat only if the all-key policy-minus-midpoint 95% CI upper bound is below zero. Even a pass is exposed proxy evidence, not settlement-exact skill, executable edge, or profitability.
- The key coverage, fallback rate, station effects, time bands, and tail effects are fixed diagnostics; they cannot be used to tune or gate after the protocol is locked.
- One frozen candidate is evaluated. Candidate selection occurred among previously exposed research results, so confidence intervals are descriptive development uncertainty, not a multiple-testing-corrected confirmatory claim. No untouched dates are available in this cycle.

## Leakage, market, and artifact constraints

No weather or market data will be collected or downloaded. Frozen committed artifacts only. Market prices are post-lock comparators and never model inputs. Historical feature-ready timing remains partly assumed; ACIS is a proxy and may differ from the event’s named settlement source. Midpoints are not executable bids/asks and omit fees, slippage, latency, queue position, fills, and risk. The scorer will keep all row-level joins in memory and write only aggregate metrics; no prediction/label row files will be created or committed.

## Expected disposition

This experiment can decide whether the already-frozen #53 distribution improves the exposed contract-score screen under a complete, explicit fallback policy. It cannot promote #53. A positive result remains a candidate for a separately governed future/source-certified confirmation; a negative result closes the #53-to-market translation on these exposed rows without changing #53’s weather-only report.
