# Multi-City Model Spread / Sigma Mispricing Analysis Report

**Date**: 2026-07-07
**Mode**: New Direction
**Script**: `scripts/research/model_spread_sigma_mispricing_multicity_v2.py`

## Hypothesis

The Kalshi KXHIGH daily-high temperature market prices the same implied uncertainty (sigma_k) regardless of inter-model forecast spread, creating systematically exploitable mispricing by city: directional bias on high-spread days for coastal cities, and sigma overpricing on low-spread days.

## Key Findings

### Test 1: Constant Sigma Across Model Spread — PARTIALLY CONFIRMED

**Result**: sigma_k is NOT perfectly constant, but correlation with model_spread is very weak.

- Pooled corr(model_spread, sigma_k): **0.201** (positive but weak — sigma varies with spread slightly)
- 7/12 cities have |corr| < 0.15 (near-zero correlation)
- Sigma_k Q1-Q4 range across spread quartiles: **0.06-0.23°F** (very small variation)
- Mean sigma_k CV: **14.2%** (sigma varies day-to-day, but NOT because of model spread)

**Key insight**: sigma_k varies across cities (1.60-1.99°F) and day-to-day (CV 10-21%), but almost none of this variation is explained by model_spread. This is a structural pricing failure — the market uses some other signal (season, rolling window, or fixed constant) to set sigma_k.

### Test 2: Directional Bias on High-Spread Days — PARTIALLY CONFIRMED

**Result**: Significant directional bias exists in **4/12 cities** (3 coastal, 1 inland). Surprising direction: bias is POSITIVE (market too cold, not too warm) in coastal cities, except Houston.

| City | Q4 delta_mu | p-value | Type |
|------|-------------|---------|------|
| KBOS | +1.70°F | 0.0000 | Coastal — market too COLD on high-spread days |
| KNYC | +0.83°F | 0.0021 | Coastal — market too COLD |
| KLAX | +0.57°F | 0.0069 | Coastal — market too COLD |
| KHOU | -1.08°F | 0.0075 | Inland — market too WARM (opposite direction) |

**Contrast with prior single-city finding**: The original KLAX analysis found delta_mu = -0.93°F (market too warm) using Gaussian CDF fit with only 414 events. With pw_mean and 1974 events, the KLAX delta_mu is actually **+0.57°F** (market too cold). The original finding was an artifact of the fitting method.

**Mechanism revision**: On high-spread days at coastal cities, models disagree about marine-layer timing — the ensemble spread captures this uncertainty, but the market over-corrects by pricing the distribution median too low (too cold). This means the ensemble-mean forecast may be a better estimator than the market's implied temperature on high-spread days.

### Test 3: Sigma Ratio by Spread Quartile — CONFIRMED

**Result**: 8/12 cities show sigma ratio (realized/market) increasing from Q1 to Q4 — realized sigma catches up to market sigma on high-spread days.

- **Low-spread days**: realized sigma ≈ market sigma or slightly higher (NOT the expected overpricing). Q1 ratio ranges 0.76-1.52.
- **High-spread days**: realized sigma exceeds market sigma in most cities (Q4 ratio 0.77-1.66)
- The market sigma is NOT too wide on low-spread days — it's approximately correct or even too narrow (ratio > 1.0 in many cities)

**Contrast with prior finding**: The original KLAX analysis found Q1 ratio=0.70 (market too wide by 30%). The v2 analysis shows Q1 ratio=1.01 (market approximately correct). The original result was an artifact of the Gaussian fit overestimating sigma_k.

### Test 4: Spread Predicts |delta_mu| — CONFIRMED

**Result**: Pooled corr(model_spread, |delta_mu|) = **0.208** — higher model spread does predict larger forecast errors, but the market doesn't adjust sigma_k accordingly. This is the core mechanism: the market prices a sigma that does not change with spread, while actual errors DO increase with spread.

## Key Discovery: The sigma_k Is NOT Flat at 2.4F

The original resource note claimed sigma_k ≈ 2.4F regardless of conditions. With robust pw_mean estimation:
- **sigma_k ranges 1.60-1.99°F across cities** (not 2.4F)
- **sigma_k varies day-to-day with CV 10-21%** — it's not flat
- **But sigma_k is NOT driven by model_spread** (r=0.20 pooled)

This changes the trade strategy: the edge is NOT from sigma being too wide on low-spread days (it's actually about right). The edge is:
1. **Directional**: on high-spread days at coastal cities, the market is too cold by 0.6-1.7°F → skew probability mass cooler
2. **Sigma misalignment**: on high-spread days, realized sigma > market sigma → market tails are underpriced

## Falsification Check Results

| Check | Result | Outcome |
|-------|--------|---------|
| F1: Constant sigma (≥6 cities |corr|<0.15) | 7/12 pass | **PASS** |
| F2: Coastal directional bias (≥2 coastal cities p<0.05) | 3/6 significant | **PASS** |
| F3: corr(spread, |delta_mu|) > 0.10 | r=0.208 | **PASS** |
| F4: Sigma ratio increases Q1→Q4 (≥7/13 cities) | 8/12 | **PASS** |

**Overall**: Hypothesis PARTIALLY CONFIRMED with important revisions.

## What Was Corrected From Prior Analysis

1. **Gaussian CDF fit was unstable**: With only 6 brackets per event, the grid-search Gaussian fit produces delta_mu values of -6 to -16°F that are pure artifacts. The pw_mean method is the correct approach (validated in mu_k estimation comparison).
2. **Constant sigma at 2.4F was wrong**: The actual sigma_k is 1.60-1.99°F with day-to-day variation
3. **Directional bias direction was wrong**: It's POSITIVE (market too cold), not negative (market too warm) at coastal cities
4. **Low-spread overpricing was not replicated**: The sigma is approximately correct on low-spread days

## Implications for Trading

1. **High-spread coastal days**: Use the ensemble mean temperature (from Open-Meteo model_mean) as the estimate, and the market's mu_k will be 0.6-1.7°F too cold in KBOS, KNYC, KLAX. This creates a directional trade: buy/price YES contracts where the ensemble says warmer than the market.

2. **High-spread days all cities**: Since realized sigma exceeds market sigma on high-spread days, tail brackets (especially the "between" brackets far from the mean) are underpriced. This is a long-tail position.

3. **No actionable low-spread signal**: The original hypothesis that low-spread days have overpriced uncertainty was NOT confirmed. Don't trade this pattern.

4. **Quantified edge magnitude**: For KBOS, the Q4 directional bias is +1.70°F. With 5°F brackets, shifting the distribution 1.7°F warmer moves ~0.34 sigma → approximately 13-15% probability shift on the relevant bracket. At $0.10/trade edge per bracket, this is marginal but could be exploited in aggregate.

## Next Steps

1. Build a backtest: trade the directional bias on KBOS, KNYC, KLAX high-spread days
2. Compare directional vs sigma mispricing — which produces larger PnL?
3. Test whether the ensemble mean temperature (Open-Meteo model_mean_f) beats the market's mu_k specifically on high-spread days (this is a conditional Section C gate test)
4. Test joint hypothesis: combine directional and sigma signals into a single bracket-pricing model
