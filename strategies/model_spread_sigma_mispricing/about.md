# Model Spread / Sigma Mispricing

## Hypothesis

The Kalshi daily high temperature market prices the same uncertainty (sigma_k ≈ 2.4F) regardless of the actual inter-model forecast spread. On high-spread days, the market is too warm by ~1F (directional bias). On low-spread days, the market overprices uncertainty (sigma too wide by ~30%). Both are market failures that can be exploited.

## Market

- **Target**: Kalshi daily high temperature markets (KLAX)
- **Contract type**: All bracket types (between, greater, less)
- **Time horizon**: T-24h snapshot to settlement

## Why It Might Work

1. **sigma_k is nearly constant** across all model spread quartiles (2.36-2.44F). Correlation with actual spread: r = -0.04. This is a structural pricing failure — market makers use a baseline sigma and don't condition on current conditions.

2. **Directional bias on high-spread days**: -0.93F mean delta_mu. When models disagree, the actual tends ~1F cooler. This makes physical sense — at LAX, model disagreement often centers on marine layer / stratus evolution, and the cooler (cloudier) outcome is more likely than the market expects.

3. **On low-spread days**: The market sigma is ~30% wider than realized sigma. The market overpays for uncertainty on "easy" forecast days. This means tail brackets (especially in the middle of the distribution) are overpriced.

## Relevant Resources

- `resources/strategy_research/model_spread_uncertainty/full_text.md`
- `resources/kalshi_weather_markets/full_text.md`

## Data Required

- Kalshi bracket prices at T-24h (exists)
- model_spread_24h from Open-Meteo multi-model forecasts (exists in ml_dataset.csv)
- sigma_k computed from bracket prices (exists in ml_dataset.csv)

## Falsification Criteria

1. The constant-sigma finding does not replicate in a different time period
2. The directional bias on high-spread days is not statistically significant out-of-sample
3. The sigma ratio pattern does not pass a robustness check (different spread metrics)
4. Any PnL from exploiting this pattern does not survive conservative fill and fee assumptions
