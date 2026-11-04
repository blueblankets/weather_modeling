# R7 #53 High-Disagreement Overlay (r1_r7_disagreement_overlay_v1)

**Verdict:** `REJECT_ON_EXPOSED_DEVELOPMENT_DATA`. Exposed ACIS-proxy development only; no trading or settlement claim.

## Frozen method

Compute total-variation distance `0.5*sum(abs(p53-p_midpoint))` on exact-time rows with exact #53 keys. For each UTC day, use the 90th percentile of distances from exact matched rows strictly earlier than the day minus seven calendar days. Require 1,000 past rows, 30 station-dates, and all eight stations; otherwise trigger no rows that day. Use NumPy's linear quantile definition and trigger only on strict `distance > threshold`. Triggered rows use the frozen #53 PMF; all others and missing-candidate rows use midpoint exactly. Threshold selection uses no outcome labels.

## Results

All-row policy RPS: 0.06116940; midpoint RPS: 0.05718719; delta: +0.00398222.
All-row paired calendar-date 95% interval: [+0.00221569, +0.00591153].
Matched-only delta: +0.00420323; paired interval: [+0.00239869, +0.00615225].
Triggered rows: 313 of 9,890 matched rows (3.2%); all-row trigger rate: 2.9%.
Triggered-row raw mean delta versus midpoint: 0.06941351972367023.
Station means improved: 0/8; open-tail delta: +0.00320145.

## Limits

- The winner_index is an ACIS proxy and historical quote rows do not bind event-rule versions or independently verified settlement.
- All exact-time rows and the #53 source output are exposed historical development evidence; intervals are descriptive only.
- Trigger thresholds use only past forecast/market PMF disagreement, but historical source-ready timing for #53 is not certified.
- This panel overlaps #66, #82, #83, #84, and #85; results are correlated and are not independent confirmation.
- Normalized midpoint PMFs are not executable bids or asks; fees, spread, latency, queue position, fills, liquidity, capital, and risk are not evaluated.
- No historical score establishes market inefficiency, trading edge, fresh confirmation, or production eligibility.

Aggregate metrics: `reports/research/r1_r7_disagreement_overlay_v1/metrics.json`.
