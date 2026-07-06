# GFS vs Market Disagreement

## Hypothesis

GFS (Global Forecast System) provides daily high temperature predictions.
The Kalshi market's implied temperature (mu_k) also predicts the same quantity.
When GFS and mu_k disagree by > 1.5F, GFS is more accurate than the market
in specific cities (LA, Boston, DC, Atlanta), creating a directional
trading signal.

## Intended Market or Contract Type

KXHIGH (daily high temperature) event contracts in specific cities:
- **Primary targets**: KLAX, KBOS, KDCA, KATL (82-92% direction accuracy)
  - These cities survived walk-forward validation — signal persists in unseen H2 data
- **Secondary targets**: KSFO, KPHL, KNYC (66-76% direction accuracy)
  - Weaker but still directional; fewer trades
- **Avoid**: KMIA, KDEN, KSEA, KHOU, KPHX (market beats GFS)

## Time Horizon

- **Entry**: T-24h (when bracket prices stabilize)
- **Hold**: Until settlement (next day)
- **Horizon**: ~24-48 hours

## Why the Edge May Exist

1. **Partial information incorporation**: The Kalshi market receives forecast
   information from multiple sources. GFS is one input among many. The market
   partially but not fully incorporates GFS-specific information in cities
   where GFS has the lowest prediction error.

2. **Geographic information asymmetry**: GFS performs best in coastal and
   Mediterranean climates (LA, Boston) where large-scale synoptic patterns
   dominate. In these cities, market participants may overweight local factors
   (marine layer, urban heat island) vs the synoptic GFS prediction.

3. **Market structure**: The market appears to be systematically too conservative
   in adjusting to GFS predictions. When GFS says "warmer than consensus," the
   market moves partially but not fully, leaving room for the GFS-informed trader.

## Relevant Resources

- `resources/kalshi_weather_markets/` — Kalshi market mechanics
- `resources/meteorology/` — NWP model documentation
- `strategies/weather_modeling/` — Ridge ensemble model

## Data Required

- **Market data**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv`
- **GFS data**: `data/external/openmeteo_*_models.csv` (GFS seamless column)
- **mu_k computation**: From bracket prices via center-weighted average

## What Would Disprove the Strategy

1. The signal disappears on OOS data (2026 H2) — **Currently NOT disproven**
   (signal held or improved in H2 for KLAX, KBOS, KATL)
2. The signal does not survive fill costs (maker/taker fees) — **Partially tested**
   (PnL positive after fees with simplified bracket selection)
3. The signal is not actionable because specific brackets cannot be targeted
4. The signal becomes weaker as the market learns to incorporate GFS better
5. The signal is a statistical artifact (sufficiently advanced ML shows no edge)
