# Fixed-center uncertainty mixture result

**Historical result: rejected.** The mixture closed 2.89% of the C1-to-Kalshi RPS gap. It reduced overall RPS by 0.000915, below the 0.002 preregistered development threshold. It materially worsened forecasts at New Orleans and on open-ended winning brackets. The target was 90% gap recovery. No production change was made.

| Evaluation | Decisions | C1 RPS | Mixture RPS | Kalshi RPS | Change vs C1 |
|---|---:|---:|---:|---:|---:|
| All matched | 31,412 | 0.08820 | 0.08729 | 0.05654 | -0.00092 |
| Exact-minute | 10,652 | 0.08664 | 0.08527 | 0.05719 | -0.00138 |
| 14:00 local or later | 10,066 | 0.05662 | 0.05605 | 0.02141 | -0.00057 |
| New Orleans | 2,087 | 0.07972 | 0.08350 | 0.05574 | +0.00377 |
| Open-ended winners | 4,832 | 0.08685 | 0.09142 | 0.07335 | +0.00456 |

The paired station-date bootstrap 95% interval for the overall change was [-0.00166, -0.00018]. The New Orleans interval was [+0.00251, +0.00509] and the open-ended-winner interval was [+0.00230, +0.00674]. Six of eight airport averages improved. The model changed 25,337 decisions after the cold-start period. Top bracket accuracy moved from 49.43% to 49.70%, versus 65.93% for Kalshi. See `METRICS.json` for the airport and intraday breakdowns.

## Validation and scope

The frozen preregistration and code were published at `a69397696787603001d13fba8933f2fd057ff197` before fitting. The existing eight-airport benchmark has 840 station-dates. The weather-only fit used strictly earlier calendar dates with a seven-day label embargo and kept every original C1 latent median. No observations, forecasts, or quotes were collected. Earlier source-ready and settlement publication clocks are historical assumptions. These dates are exposed.

Four synthetic tests verify exact contract cuts, median preservation, valid probabilities, the training embargo and fallback, and balanced aggregation. A deterministic reproduction emitted the same overall numbers. A separate calculation verified all row probabilities, the fixed median comparisons at contract cuts, the top pick rate and RPS to displayed precision. The reproduced prediction array SHA-256 is `5283a93d3d1e26fed06a69468f03bcfece3c7967c036b7634f766152462f39f1`.

## Capacity of a fixed median

The previous single-width hindsight model reached 0.05986 RPS. A separate mathematical diagnostic on this cohort found an RPS infimum of 0.03132 even with a fixed continuous median if the entire shape can respond to the eventual outcome. For each of the five contract cuts, a CDF to the left of the fixed median is at most 0.5 and one to the right is at least 0.5. The lowest possible per-cut squared error is 0.25 when the true binary threshold outcome conflicts with that constraint or the cut coincides with the median, and zero otherwise. The limiting CDFs approach these per-cut minima together. This is a model-capacity diagnostic using the final winner, not achievable or prospective skill. It shows that merely retaining the median does not mathematically rule out the 90% target.

This fit's small gains and repeated New Orleans and tail regressions argue against tuning another scale mixture on these same dates. A materially separate question is how much Kalshi's confidence shape would improve C1 if the shape were translated to the C1 median using only contemporaneous quotes. That test should preserve the C1 forecasts and require exact-time quote eligibility. Any market-assisted result must be reported as such.
