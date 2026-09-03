# Untouched-Station Dense Distribution V3 Result

Date: 2026-09-02

Verdict: **NO_GO_CONDITIONAL_WIDTH_FAILS_UNTOUCHED_STATION_GATE**

## Result

Conditional width did not generalize. The equal-station mean date-level CRPS difference was 0.3268°F (positive is worse), with a station-stratified 95% interval of [0.2844, 0.3709].

Across 14,358 held-out decisions and 270 station-dates, decision-weighted CRPS was 5.7161°F for conditional width, 5.3829°F for fixed width, 6.8978°F for climatology, and 3.5153°F for deterministic consensus.

| Station | Dates | Decisions | Fixed CRPS | Conditional CRPS | Mean date difference | 95% date CI | Consensus CRPS |
|---|---:|---:|---:|---:|---:|---:|---:|
| KATL | 90 | 4,966 | 6.9447 | 7.3320 | 0.3869 | [0.3354, 0.4373] | 4.2636 |
| KAUS | 60 | 3,067 | 4.9044 | 5.1909 | 0.2932 | [0.2465, 0.3467] | 3.2478 |
| KSEA | 120 | 6,325 | 4.3887 | 4.7022 | 0.3002 | [0.1937, 0.4126] | 3.0575 |

## Interpretation

Every station is worse under conditional width, and every station's confidence interval is entirely above zero. The negative result is therefore broad, not driven by one city. The calibrated location-plus-width models also trail deterministic consensus at all three stations, so the next repair should start with the distribution center rather than merely changing the width formula.

This does not mean probabilistic weather modeling is useless. It means the KLAX-selected location regression and conditional-width parameterization do not transfer unchanged. The next candidate should be a simpler distribution centered on the physically meaningful forecast consensus (with max-so-far handled explicitly), then add only residual bias and width adjustments that clear forward validation.

## Claim boundary

These labels are lineage-certified ACIS daily maxima but remain non-authoritative Kalshi settlement proxies. The max-so-far/ACIS operator mismatch persists at all three stations. No market-price, edge, PnL, or deployability conclusion follows from this test.

## Next action

Retire the unchanged KLAX conditional-width architecture as the cross-station candidate. Predeclare a simpler consensus-centered V4 on the four now-development stations (KLAX, KATL, KAUS, KSEA), reserve new stations as untouched validation, and require it to beat deterministic consensus and a fixed-width probabilistic baseline before any Kalshi comparison.
