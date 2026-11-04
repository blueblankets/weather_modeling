# Existing-Data Observation-Age Width Adjustment (researcher2_observation_age_width_v1)

**Verdict:** `INCONCLUSIVE_ON_EXPOSED_DEVELOPMENT_DATA`. This is exposed development evidence, not fresh confirmation or a trading-edge claim.

## Frozen experiment

The candidate keeps the committed #53 prequential center and width. Once per UTC day it fits one pooled beta from strictly earlier #53 rows with a seven-day embargo, requiring at least 1,000 rows, 30 station-dates, and all eight stations. Beta is chosen from 0.00–1.00 in 0.05 steps by equal-station/date CRPS; ties and no improvement keep beta at zero. The selected width factor is capped at 2.0 and uses only the age of the latest quality-accepted temperature available under the existing 15-minute archive-delay assumption. Missing temperature ages use the frozen #53 distribution exactly.

## Weather CRPS

Equal-station/date baseline #53 CRPS: 0.88866234 F.
Age-adjusted CRPS: 0.88866041 F; delta: -0.00000193 F.
Paired station-date 95% interval for delta: [-0.00000855, +0.00000359] F. Improved station means: 4/8.

## Six-bracket market RPS

Corrected C1: 0.08820385; age policy: 0.08324486; delta vs C1: -0.00495899.
Normalized midpoint: 0.05653957; age-policy delta vs midpoint: +0.02670529.
Paired 95% intervals: vs C1 [-0.00672457, -0.00314287]; vs midpoint [+0.02308249, +0.03034787].
Exact candidate keys: 29,979; C1 fallback keys: 1,433.

## Interpretation

The age adjustment did not pass its primary incremental weather-CRPS gate: the point change is negligible, the paired interval crosses zero, and only four of eight station means improve. The prequential fit selected beta `0.00` on 42,218 of 42,657 rows and `0.05` on 439 rows.

The complete #53-plus-age policy scored better than corrected C1 on the market benchmark, but the preregistered screen did not separately score unmodified #53 market RPS. That C1 comparison therefore cannot isolate any market-RPS change caused by observation age; the direct incremental weather-CRPS comparison is the evidence for the age feature. The policy remains worse than normalized midpoint by `0.02670529` RPS, with its full paired 95% interval above zero. This experiment found no evidence that observation age moves the model toward beating the market.

## Data checks and limits

Age source parity matched 42,003 keys; 654 keys used exact #53 fallback. No new weather or market data were collected.

- All 2026 candidate rows and outcomes are exposed historical development data; intervals are descriptive and do not provide fresh confirmation.
- Observation availability uses the frozen 15-minute archive-delay assumption; actual receipt times are not certified.
- The outcomes are ACIS proxies, not independently verified event-specific Kalshi settlements.
- Historical normalized midpoint probabilities are informational, not executable quotes; fees, spread, slippage, latency, queue position, fills, liquidity, capital, and risk are not evaluated.
- A model-score improvement does not establish live edge or production readiness.

Aggregate metrics: `reports/research/researcher2_observation_age_width_v1/metrics.json`.
