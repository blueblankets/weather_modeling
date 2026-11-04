# Predeclaration: frozen R6 #55 market-bracket RPS

**Experiment:** `researcher2_r6_asymmetric_market_rps_v1`  
**Owner:** Researcher 2 / TropoQuill  
**Branch:** `codex/researcher2-r6-asymmetric-market-rps-v1`  
**Base:** `392209f8e69b4a2e01093180af1d79dc76b13c3c`  
**Status:** frozen before any candidate probability scoring

## Question and scope

The already frozen Researcher 6 task #55 asymmetric logistic distribution improved exposed weather CRPS against B. This experiment asks whether that fixed distribution improves integer-contract RPS against corrected C1 and how it compares with the existing normalized Kalshi midpoint probabilities. This is a model translation/evaluation only; it does not refit or select skew parameters.

Use the exact 31,412 benchmark decision keys, eight stations, and 840 station-dates in the corrected market decomposition artifact. The saved #55 file has 42,657 unique keys; the pre-score key-only census found 29,979 exact matches and 1,433 unmatched benchmark keys, all at KLAX. Use #55 at exact matches and the benchmark's frozen C1 distribution for every unmatched key. The all-key population remains fixed. Also report exact-match-only results on the same candidate-covered keys.

## Frozen inputs and candidate

- Candidate commit: `92b3c69d7976d076fd79ca1ed082db04746cead1`
- Candidate file: `reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz`
- Candidate bytes/SHA-256: `2,768,389` / `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46`
- Benchmark commit: `79768185f2a97ed9381e2f9e6b3c033eff791c9a`
- Benchmark file: `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`
- Benchmark bytes/SHA-256: `16,518,194` / `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`

Only saved `b_location_f`, `b_scale_f`, and `selected_skew` are used from the candidate artifact. The candidate location must equal the saved B location exactly within 1e-12. For integer threshold `k`, use the #55 split-logistic survival: `logistic((mu-k)/(s*(1+e)))` below `mu`, and `logistic((mu-k)/(s*(1-e)))` at or above `mu`. Translate thresholds using the benchmark's canonical less/between/greater strike definitions. Do not read candidate labels, CRPS, absolute errors, or coverage fields for model construction.

## Metrics and gates

Primary estimand is all-key equal-station/date candidate-policy RPS minus corrected C1 RPS. The candidate passes its C1 development screen only if the paired station-stratified 95% CI upper bound is below zero, at least six of eight station means improve, and no station-specific 95% interval has a lower bound above zero. The separate informational midpoint condition is a 95% CI upper bound below zero for candidate-policy minus midpoint. If that condition fails, report clearly that the candidate does not beat the midpoint.

RPS is the mean of five squared cumulative probability errors across six ordered outcomes. Aggregate decisions within station-date, dates within station, then equally weight eight stations. Use 20,000 paired station-date bootstrap replicates, resampling dates within each station, seed `20260911`. Report exact-match-only sensitivity, per-station effects, frozen local-time groups, and open-ended outcome brackets (winner indices 0 and 5) versus interior outcomes. No other subgroup or candidate is scored.

Before interpreting #55, reproduce the benchmark C1 RPS `0.08820384644044978` and midpoint RPS `0.05653957119684724` within absolute tolerance `2e-12`. Any input/hash/key mismatch, invalid probability, or baseline mismatch is `NO_SCORE`.

## Exposure and limits

This is exposed historical development evidence. ACIS proxy outcomes are not verified event-specific contract settlement records; normalized historical midpoints are not executable prices. No new weather or market data are collected. No model fitting, candidate tuning, or execution/profit claim is permitted. A pass can support only a separate fresh-confirmation discussion, not production use.

