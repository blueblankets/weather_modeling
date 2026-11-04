# Prequential D011 Bracket-RPS Scale Calibration of Frozen R6 #55 (researcher2_prequential_asymmetric_bracket_scale_v1)

**Verdict:** `INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA`. Exposed development result only; no market edge or deployment claim.

## Frozen method

The scorer keeps #55's saved B location and selected asymmetric-logistic skew fixed, applying one pooled scale multiplier to b_scale_f once per UTC day. It fits only on exact matched outcomes strictly earlier than the seven-day embargo cutoff and minimizes D011 six-bracket RPS over the fixed 0.50–2.00 grid in 0.05 steps, equally weighting station-dates and stations. Insufficient history and no-improvement ties keep 1.00. Midpoint probabilities are evaluation-only. Missing candidate keys use corrected C1 exactly.

## All-key equal-station/date RPS

Adapted policy: 0.08288886; base #55+C1 fallback: 0.08292402; incremental delta: -0.00003517.
Corrected C1: 0.08820385; policy delta: -0.00531499.
Normalized midpoint: 0.05653957; policy delta: +0.02634929.
Paired 95% intervals: vs #55+C1 [-0.00013467, +0.00006436]; vs C1 [-0.00729841, -0.00335963]; vs midpoint [+0.02286009, +0.03002399].
Exact candidate keys: 29,979; C1 fallback keys: 1,433.

## Limits

- All candidate rows, bracket outcomes, and market summaries are exposed historical development evidence; intervals are descriptive only.
- The winner_index is an ACIS proxy and is not independently certified against event-specific Kalshi settlement.
- Normalized midpoint probabilities are used only for evaluation, not fitting, and are not executable prices.
- No fees, spread, slippage, latency, queue position, fills, liquidity, capital constraints, or risk are evaluated.
- No historical result establishes live edge, fresh confirmation, or production eligibility.

Aggregate metrics: `reports/research/researcher2_prequential_asymmetric_bracket_scale_v1/metrics.json`.
