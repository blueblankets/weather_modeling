# Strategy: Precipitation Edge (Rain Market)

**Slug**: precipitation_edge

## Hypothesis
Kalshi rain markets (KXRAIN*) are systematically mispriced — the market overpays for rain. Edge A (GFS forecast vs market price) was falsified but revealed a promising **rain overpricing pattern**.

## Market
- KXRAINNYC daily rain (Central Park, NYC) — primary test market
- KXRAIN*M monthly rain markets (12 city series) — expansion target
- Settlement: binary YES/NO on precipitation > 0 inches at specified station

## Time Horizon
- Daily rain: 1-2 days to settlement
- Monthly rain: 30-45 days to settlement

## Why the Edge Might Exist
1. **Asymmetric loss aversion**: Rain events are salient — traders may overpay for "protection" against getting caught in the rain
2. **Forecast availability bias**: People check the weather forecast and anchor on the "% chance of rain" number, treating it as a certainty
3. **GFS ensemble structure**: The GEFS 31-member ensemble produces raw member counts, not calibrated probabilities — systematic underprediction of rain probability

## Resources Used
- `reports/research/precipitation_markets/` — Market survey + Edge A analysis
- `data/external/acis_KNYC_daily.csv` — ACIS ground truth
- `scripts/research/precip_edge_a_analysis.py` — Edge A analysis script
- `scripts/research/precip_data_collector.py` — Data collection tool

## Required Data
- Kalshi KXRAIN market prices at T-24h (historical)
- ACIS precipitation data for settlement station
- Open-Meteo GFS precipitation forecasts (for context only — Edge A uses market-only)

## Falsification
The overpricing hypothesis is falsified if:
1. The $0.99 price correctly predicts rain in >90% of events (evaporating the EV)
2. The pattern does not replicate across other cities
3. Including older markets (Jan-Apr 2026) shows no overpricing
