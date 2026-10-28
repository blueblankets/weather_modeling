# NBM QMD daily-MaxT distribution screen v1

## Registration

- **Researcher:** Tavren Lune
- **Board task:** #7
- **Experiment ID:** `nbm_qmd_maxt_distribution_v1`
- **Branch/base:** `codex/research-cycle-20261028` / `392209f8e69b4a2e01093180af1d79dc76b13c3c`
**Registration state:** pre-score; this file and the machine-readable configuration must be committed before any candidate outcome score is produced.

## Question and mechanism

Can NOAA's NBM v4.3 probabilistic daily-maximum-temperature guidance add distribution-shape information that improves the accepted C1 full predictive distribution for Kalshi daily-high decisions? NBP publishes calibrated quantile guidance, so its lower and upper tails may contain information that a single logistic scale cannot represent. The candidate is the published forecast itself; this screen fits no correction and uses no market price as a feature.

## Frozen sample and baseline

Use only the 245 exact station-date decisions in `evaluation_keys.json` (SHA-256 `553acfbcb6ba56d0001aaf0edf4151a04c8c8e8f1a9a09018c37ad69f5c30d55`): eight stations, 2026-01-31 through 2026-03-31, exactly 05:00 station-local, 60 distinct event dates. This is exposed development evidence and is not fresh confirmation. Dates are deliberately before the separate geographic holdout period beginning 2026-04-01. No other times, stations, seasons, or version regimes are in scope.

The comparator is accepted C1 using `c1_location_f` and `c1_scale_f` from the root-cause benchmark row artifact at commit `792759098c80caa6df2a959313e7c8d5c63fa64e`, file SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`. Before the forecast lock, scripts may access only key identity and those two C1 fields. Labels, contract definitions, observed winner, C1 probability vectors, and market probabilities are prohibited from forecast generation and are accessed only in their separately staged scoring steps.

## Candidate and source identity

For each event-local date `D`, retrieve the public NOAA NBM archive object `https://noaa-nbm-grib2-pds.s3.amazonaws.com/blend.D/07/text/blend_nbptx.t07z`. Require the station block header `NBM V4.3 NBP GUIDANCE` and take the first `FHR=17` column from the same-date 07Z bulletin. The candidate fields are `TXNP1`, `TXNP2`, `TXNP5`, `TXNP7`, and `TXNP9`, mapped respectively to quantile levels 0.10, 0.25, 0.50, 0.75, and 0.90. No other candidate field is read.

Construct the inverse CDF by linear interpolation between these quantiles and linear extrapolation from the nearest adjacent quantile segment to probabilities 0 and 1. Reject missing, non-finite, or crossing values. Compute candidate CRPS exactly as twice the integral of quantile pinball loss over probability. Compute C1 CRPS analytically from its frozen logistic location and positive scale.

NOAA documents NBP full-text archive objects and describes `TXNP` quantiles as probabilistic guidance. The bulletin's 18-hour MaxT period is 12Z on the event UTC date through 06Z the next UTC date; the scored label remains the full station-local settlement-day maximum. The overlapping daytime forecast is treated as a predictor of that settlement outcome, not as the same time-window target. The mismatch is a material limitation and the screen does not claim settlement-window equivalence.

For each object, preserve URL, HTTP status, Last-Modified, ETag, Content-Length, retrieval time, raw SHA-256, compressed-file SHA-256, parser version, and per-station parsed values. Require `Last-Modified + 15 minutes <= decision UTC`. This archive timestamp rule is a conservative metadata proxy; it is not independent proof that an archived file was operationally received at that historical instant. Report this caveat and fail closed on missing, late, wrong-version, malformed, or changed-identity sources.

## Splits, search, metrics, and gates

There is no training interval: the candidate is a fixed public product and no parameter is fit. Report four chronological visible folds: 2026-01-31–02-14, 02-15–02-28, 03-01–03-15, and 03-16–03-31. These are stability summaries, not opportunities for fold-based selection. Search budget is one candidate definition, one deterministic distribution transform, and no tuning or ablations.

Primary: paired CRPS difference (candidate minus C1), averaging stations within each event-local date and then weighting event dates equally. Use 10,000 event-date cluster bootstrap replicates, resampling dates within calendar month, seed 20261028. Report the 95% percentile interval, station differences, fold differences, and coverage. Require at least 80% overall coverage and 70% at each station. An advance screen requires mean improvement of at least 0.01°F, bootstrap upper bound below zero, at least five of eight station differences nonpositive, no station degradation above 0.02°F, and at least three of four fold differences nonpositive.

Only after the weather-only forecasts are frozen and the weather score is committed, translate the forecast distribution to integer Fahrenheit settlement outcomes using half-away-from-zero rounding and the repository's canonical bracket-strike semantics. Compute normalized six-bracket RPS on the same available keys against the observed winner: sum the squared cumulative probability error over the five ordered bracket cutpoints, then divide by five. Compare with accepted C1 and normalized market midpoint. Market RPS may be no worse than market by more than 0.002. This is an informational proper-score comparison, not a backtest: no fills, fees, execution, or profit claim.

Reject if version/field/FHR identity or distribution checks fail, the availability/coverage gates fail, or the CRPS interval lower bound is above zero. Exposed-data improvement is not confirmation. Sealed-evaluation budget is zero; this researcher cannot promote the result. Any future promotion requires independent audit.

