# Strategy Status — Model Spread / Sigma Mispricing

**Status**: researching — multi-city analysis COMPLETED, hypothesis partially confirmed with important revisions

## Latest Result (2026-07-07) — Multi-City Model Spread / Sigma Mispricing (New Direction)

**Mode**: New Direction — Multi-city (13 KXHIGH cities, 1974 events) test of the constant-sigma hypothesis using robust pw_mean mu_k estimation.

**Result**: **HYPOTHESIS PARTIALLY CONFIRMED with important corrections to prior single-city findings.**

### What Was Found

1. **Constant-sigma failure confirmed**: Pooled corr(model_spread, sigma_k) = 0.201. 7/12 cities show near-zero correlation (|corr| < 0.15). Sigma_k varies only 0.06-0.23°F across spread quartiles. The market prices sigma_k that barely responds to forecast uncertainty.

2. **Directional bias on high-spread coastal days CONFIRMED**: 4/12 cities show significant Q4 bias (p<0.05): KBOS (+1.70°F), KNYC (+0.83°F), KLAX (+0.57°F), KHOU (-1.08°F). **Direction is POSITIVE** (market too cold, not too warm) — opposite of the prior single-city Gaussian fit finding. This matters: the trade is to go LONG, not SHORT.

3. **Low-spread overpricing NOT confirmed**: Q1 sigma ratios range 0.76-1.52. The market sigma is approximately correct on low-spread days (not overpriced by 30% as originally claimed). The edge comes from spread Δ rather than low-spread overpricing.

4. **Model spread DOES predict error magnitude**: corr(spread, |delta_mu|) = 0.208 — higher spread means larger actual errors. The market misses this link.

### Method Correction

The prior analysis used Gaussian CDF grid-search fitting which produced artifactually large negative delta_mu (-6.7°F mean) and inflated sigma_k (3.4°F). The correct method (probability-weighted mean, validated in v90) produces:
- delta_mu mean: -0.03°F (no systematic bias)
- sigma_k mean: 1.81°F (physically reasonable for daily max temp)
- sigma_k CV: 14.2% (stable but not perfectly constant)

### Falsification Check
- F1 (constant sigma): **PASS** (7/12 cities |corr|<0.15)
- F2 (coastal bias): **PASS** (3/6 coastal cities significant)
- F3 (spread→error): **PASS** (r=0.208 > 0.10)
- F4 (ratio increase): **PASS** (8/12 cities)

See `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/analysis_report.md` for full details.

## Known Risks

1. **Single period**: All data is Jan-Jun 2026. Seasonal patterns (summer vs winter model spread) not tested.
2. **No backtest yet**: The directional findings are statistically significant but have not been tested as a trading strategy (fill levels, fees, execution).
3. **Small effect size**: KBOS Q4 bias is +1.70°F (strongest), but this is only 25% of events. Per-event PnL may be marginal.
4. **Direction reversal**: The bias direction is OPPOSITE the prior finding. If the prior analysis used a better method, or if the data period matters, the direction could change again with more data.
5. **Only KXHIGH tested**: KXLOWT min-temp markets may have different dynamics.

## Next Actions

1. Build a backtest: trade KBOS, KNYC, KLAX on high-spread days (directional)
2. Test conditional Section C gate: does ensemble mean beat market mu_k specifically on high-spread days?
3. Test joint sigma + directional signal as a bracket-pricing model
4. Investigate what DOES drive sigma_k variation (if not model spread)
