# Model Spread and Market Calibration Mispricing

## Key Finding (UPDATED 2026-07-08 — Multi-City Analysis with Corrected Method)

The market-implied uncertainty (sigma_k) has only a weak correlation with inter-model forecast spread (r=0.20 pooled across 12 cities). When weather models disagree strongly (high spread), the actual forecast error IS larger (r=0.21 between spread and |delta_mu|), but the market does not meaningfully adjust its priced uncertainty.

**Critical correction from v2 multi-city analysis**: The prior finding that sigma_k ≈ 2.4F and is constant was an artifact of using Gaussian CDF grid-search fitting on only 6 brackets per event. Using probability-weighted mean (pw_mean), the correct values are sigma_k = 1.60-1.99°F with day-to-day CV of 10-21%.

## Quantitative Evidence (Updated)

From the KXHIGH multi-city dataset (1974 events, 12 cities):

### Test 1: Constant Sigma

| Metric | Value |
|--------|-------|
| Pooled corr(spread, sigma_k) | 0.201 |
| Cities with |corr| < 0.15 | 7/12 |
| Mean sigma_k Q1-Q4 range | 0.06-0.23°F |
| Mean sigma_k CV | 14.2% |

sigma_k varies day-to-day (CV 10-21%) but is NOT meaningfully driven by model spread.

### Test 2: Directional Bias on High-Spread Days (Q4)

| City | Q4 delta_mu | p-value | Type |
|------|-------------|---------|------|
| KBOS | +1.70°F | 0.0000 | Coastal — market too COLD |
| KNYC | +0.83°F | 0.0021 | Coastal — market too COLD |
| KLAX | +0.57°F | 0.0069 | Coastal — market too COLD |
| KHOU | -1.08°F | 0.0075 | Inland — market too WARM |

**Note**: The prior finding of -0.93°F (market too warm) for KLAX was a fitting artifact from Gaussian CDF. The correct direction is POSITIVE (market too cold).

### Test 3: Sigma Ratio by Spread Quartile

- 8/12 cities show sigma ratio (realized/market) increasing from Q1 to Q4
- Q1 ratios: 0.76-1.52 (market sigma approximately correct on low-spread days)
- Q4 ratios: 0.77-1.66 (realized sigma often exceeds market sigma on high-spread days)
- **Low-spread overpricing NOT confirmed** (contrary to prior single-city finding)

### Why Model Spread Predicts Error

Pooled corr(model_spread, |delta_mu|) = 0.208. Higher inter-model spread genuinely means larger forecast errors. This is physically sensible — when GFS, HRRR, ICON, and GEM disagree, the ensemble is capturing genuine forecast uncertainty. The market's sigma_k does not respond to this signal.

## Mechanism (Revised)

Market makers likely use a baseline sigma estimate that is influenced primarily by season and city-climate characteristics, not by day-to-day meteorological uncertainty. When models disagree (high spread), the actual uncertainty is larger, but the market's sigma doesn't adjust. On high-spread coastal days, the market additionally has a systematic directional bias — it prices the distribution too cold.

**Why coastal cities show positive bias on high-spread days**: At KBOS/KNYC/KLAX, model disagreement on high-spread days often involves maritime airmass boundaries, frontal timing, or marine-layer evolution. In these regimes, the ensemble-mean temperature tends to be warmer than the market-implied mu_k, suggesting the market overcorrects for the uncertainty by pulling its estimate toward the cooler side.

## Actionable Implications (Updated)

1. **On high-spread coastal days (KBOS, KNYC, KLAX)**:
   - The market is directionally biased ~0.6-1.7°F too cold → skew probability mass toward warmer outcomes
   - Realized sigma ≈ market sigma on Q4 days → tail pricing may be fair
   - Trade: BUY (go long), NOT sell (contrary to prior recommendation)

2. **On high-spread days (all cities)**:
   - Realized sigma tends to be larger than market sigma → tail brackets may be underpriced
   - This is a long-tail position, not a directional one

3. **Low-spread overpricing**: NOT confirmed. Do not trade this pattern.

4. **Caveat**: These findings have NOT been backtested as a trading strategy. Statistical significance ≠ trading PnL after fills, fees, and spread.
