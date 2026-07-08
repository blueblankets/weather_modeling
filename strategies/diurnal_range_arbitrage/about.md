# About: Diurnal Range Arbitrage

## Hypothesis
The joint distribution of daily high (KXHIGH) and low (KXLOWT) temperatures implied by Kalshi bracket prices is inconsistent with the physically constrained diurnal temperature range, producing a cross-market arbitrage opportunity when the market-implied range deviates significantly from the ensemble-forecast range.

## Intended Market
Cross-market trades pairing KXHIGH (max temp) and KXLOWT (min temp) contracts for the same city and date at T-24h.

## Time Horizon
T-24h to settlement (next-day settlement for both KXHIGH at ~06:00 UTC and KXLOWT at ~14:00 UTC).

## Why the Edge Might Exist
1. KXHIGH and KXLOWT are separate contracts with separate liquidity pools, trading separately at T-24h
2. The same physical air mass determines both max and min — they are meteorologically linked
3. The hourly ensemble provides a physically consistent joint prediction (same model run predicts both max and min)
4. The market may not price the joint distribution — traders in one market may be unaware of pricing in the sibling market

## Relevant Resources
- `data/external/ensemble_hourly/ensemble_*_hourly.csv`: 20 stations of hourly GFS+ICON forecasts
- `data/external/acis_*_daily.csv`: Ground truth min/max temps
- `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv`: KXHIGH T-24h prices
- `data/processed/KXLOWT*_normalized.csv`: KXLOWT T-24h prices
- `strategies/weather_modeling/`: Prior 4-model max-temp ensemble

## Data Required
- Hourly ensemble forecasts (GFS+ICON hourly) for daily min and max
- KXHIGH T-24h bracket prices (13 cities, 181 days)
- KXLOWT T-24h bracket prices (KMDW: 66 events, KSFO: 60 events, KLAX: 185 events)
- ACIS ground truth for both max and min temps

## What Would Disprove the Strategy
1. The hourly ensemble min temp does NOT beat the KXLOWT market mu_k MAE (Section C gate fails)
2. Even when the gate passes, cross-market trades have no positive EV after bid-ask costs
3. The range delta is dominated by ensemble bias and does not contain market mispricing signal

## Status
The cross-market strategy was tested and REJECTED. However, the hourly ensemble min-temp Section C gate PASSED for all 3 tested cities — this is a major ancillary discovery that enables future KXLOWT EV pipeline work.
