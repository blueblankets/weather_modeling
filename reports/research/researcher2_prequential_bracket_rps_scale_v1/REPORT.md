# Prequential D011 Bracket-RPS Scale Calibration (researcher2_prequential_bracket_rps_scale_v1)

**Verdict:** `INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA`. Exposed development result only; no market edge or deployment claim.

## Frozen method

The scorer keeps #53's prequential center fixed and applies one pooled scale multiplier selected once per UTC day from exact matched outcomes strictly earlier than the seven-day embargo cutoff. The fit minimizes D011 six-bracket RPS over the fixed 0.50–2.00 grid in 0.05 steps, equally weighting station-dates and stations; insufficient history and no-improvement ties keep 1.00. Midpoint probabilities are evaluation-only. Missing candidate keys use corrected C1 exactly.

## All-key equal-station/date RPS

Adapted policy: 0.08316924; base #53+C1 fallback: 0.08324448; incremental delta: -0.00007524.
Corrected C1: 0.08820385; policy delta: -0.00503461.
Normalized midpoint: 0.05653957; policy delta: +0.02662967.
Paired 95% intervals: vs #53+C1 [-0.00017867, +0.00003132]; vs C1 [-0.00687911, -0.00321927]; vs midpoint [+0.02301691, +0.03031909].
Exact candidate keys: 29,979; C1 fallback keys: 1,433.

## Interpretation

The fitted multiplier lowered RPS versus the unmodified #53+C1-fallback policy by `0.00007524`, but the paired interval crosses zero, the point change misses the preregistered `0.001` practical threshold, and only five of eight station means improve. The fit selected `0.90` on 2,151 exact rows, `0.95` on 18,886 rows, and left `1.00` on 8,942 rows.

The calibrated policy remains `0.02662967` RPS worse than normalized midpoint, with its entire paired interval above zero. Open-tail RPS worsened versus #53 while interior RPS improved slightly. This is not evidence of a market beat or of a dependable incremental model gain.

## Limits

- All candidate rows, bracket outcomes, and market summaries are exposed historical development evidence; intervals are descriptive only.
- The winner_index is an ACIS proxy and is not independently certified against event-specific Kalshi settlement.
- Normalized midpoint probabilities are used only for evaluation, not fitting, and are not executable prices.
- No fees, spread, slippage, latency, queue position, fills, liquidity, capital constraints, or risk are evaluated.
- No historical result establishes live edge, fresh confirmation, or production eligibility.

Aggregate metrics: `reports/research/researcher2_prequential_bracket_rps_scale_v1/metrics.json`.
