# GEFS member-shape candidate market-RPS screen

**Status: scored, exposed development evidence only.**
**Experiment:** researcher2_gefs_shape_market_rps_v1
**Branch:** codex/researcher2-gefs-shape-market-rps-v1
**Pre-score freeze:** 4f1fc08

## Question

The task #2 GEFS member-shape/timing candidate was inconclusive on bounded weather CRPS and was not evaluated against Kalshi bracket RPS. Does its frozen saved location/scale distribution improve corrected six-bracket RPS versus C1 or the normalized midpoint?

## Method

The evaluator used only the task #2 prediction keys, candidate_location_f, and candidate_scale_f. Candidate probabilities used the symmetric logistic survival head and D011's exact six-contract mapping. It applied the candidate on all 29,979 exact benchmark matches and C1 fallback on all 1,433 unmatched KLAX decisions. The full 31,412-key, 840-station-date benchmark was retained.

The scorer reconstructed the frozen C1 and midpoint RPS row by row and reproduced their aggregate values within the declared tolerance. It did not use candidate labels, saved CRPS, or error columns, and it wrote only aggregate results. The immutable audit is AUDIT.json; exact identities and the pre-score census are in PREDECLARATION.md, KEY_PREFLIGHT.json, and PRE_SCORE_VALIDATION.json.

## Results

Lower RPS is better. Values are equal-station/equal-station-date means.

| Population | GEFS candidate policy | C1 | Normalized midpoint | Candidate minus C1 | Candidate minus midpoint |
|---|---:|---:|---:|---:|---:|
| All 31,412 decisions with C1 fallback | 0.085170 | 0.088204 | 0.056540 | -0.003034 [-0.004950, -0.001118] | +0.028630 [+0.024981, +0.032306] |
| 29,979 exact candidate matches | 0.084228 | 0.087122 | 0.056396 | -0.002893 [-0.004866, -0.000953] | +0.027832 [+0.024176, +0.031537] |

Intervals are nominal paired station-stratified station-date bootstrap intervals. The outcomes, model, and panel are exposed; these intervals are descriptive and do not account for model search or multiplicity.

Six of eight station means improve versus C1. The two station point regressions are KLAX (+0.005443) and KMSY (+0.001932). KLAX's nominal station interval is wholly adverse: [+0.001324, +0.010359]. The candidate beats the normalized midpoint at zero of eight stations; every station's candidate-minus-midpoint interval is positive.

The fixed outcome-tail diagnostic is adverse: on the 4,832 open-tail winner rows, candidate-minus-C1 RPS is +0.008267. Interior RPS improves by -0.004054 over 26,580 rows. The largest C1-relative time-band improvement is 10:00–12:00 local (-0.007683); before 08:00 the delta is +0.000189. Candidate RPS remains worse than midpoint in every time band.

## Decision

The frozen GEFS shape/timing output lowers C1-relative bracket RPS on this exposed panel, but it remains 0.02863 RPS worse than the normalized midpoint. The station and open-tail regressions prevent treating the pooled improvement as a safe model advance. The prior task #2 weather-CRPS result remains INCONCLUSIVE; this distinct metric screen does not reverse that registered verdict.

**Do not promote, refit, reweight, or tune the candidate using these dates.** Any later model change requires a new, fully specified experiment using training-only selection and untouched confirmation. This score is not exact-settlement validation, a causal market comparison, or an executable trading result.

## Limitations

- The evaluation uses ACIS-proxy contract outcomes, not certified event-specific settlement versions.
- Historical GEFS source availability was assumed in task #2, not proven from contemporaneous receipt and readiness records.
- The normalized midpoint is informational, not a bid or ask, and the benchmark can use quotes after the weather decision.
- No fees, spread crossing, queue position, fills, latency, liquidity, risk, or P&L were evaluated.
- No weather or market data were collected; no model was refit.

## Research handoff

1. **What changed:** A second frozen weather candidate has now been translated to corrected bracket RPS. Its C1-relative gain is smaller than its broad market deficit, and open-tail and KLAX weaknesses are visible.
2. **Broader hypotheses:** The hypothesis that GEFS member shape alone can close the market gap is less plausible on this scope. The possibility of useful center or interior information remains, but the repeated tail deficit and market gap point to more than a simple spread/skew correction.
3. **What could change the decision:** A settlement-bound, source-ready prospective stream with untouched station-dates and executable quotes; or a separately preregistered model evaluated on untouched dates. Neither is present here.
4. **Refine, expand, replace, or stop:** Stop tuning this fixed candidate on the exposed panel. Keep the raw result as a development lead only; continue distinct, already-authorized causal work and require an independent audit before any advancement.