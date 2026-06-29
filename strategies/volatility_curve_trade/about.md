# Volatility Curve Trade

## Hypothesis

The Kalshi LAX daily high temperature market systematically overprices uncertainty. The market-implied standard deviation (sigma_k) of the temperature distribution is wider than the realized standard deviation of forecast errors. This means the market consistently pays too much for optionality — wing brackets (low-probability outcomes) are overpriced and center brackets (high-probability outcomes) are underpriced relative to the true distribution.

A short-volatility trade — buying the modal bracket and selling tail brackets — should profit from the systematic sigma compression without taking a directional view on temperature.

## Market

- **Target**: Kalshi KXHIGHLAX daily high temperature contracts
- **Contract type**: All bracket types (between, less, greater)
- **Time horizon**: T-24h snapshot to settlement
- **Execution**: Taker fills at bid/ask (conservative)

## Why It Might Work

1. **Distribution-level evidence**: The mean market-implied sigma_k (2.16F) exceeds the realized sigma of delta_mu (2.02F) across 355 events. The ratio is 0.94, meaning the market's distribution is ~6% wider than reality. A bootstrap test confirms this is highly significant (p < 0.001).

2. **The effect is concentrated on low-uncertainty days**: When the market prices a narrow sigma (Q1, mean=1.72F), the realized sigma is only 1.27F — a ratio of 0.74. On these days the market is massively overpaying for uncertainty. On high-sigma days (Q4, ratio=1.03), the market is well-calibrated or slightly underconfident.

3. **Plausible mechanism**: Market makers quote prices across all brackets simultaneously, likely using a fixed sigma estimate. When conditions are actually less uncertain than average (e.g., a stable weather pattern with high model agreement), the market doesn't tighten its sigma — it leaves it at the baseline. The result is systematic overpricing of tail brackets on low-uncertainty days.

## Relevant Resources

- `resources/strategy_research/market_calibration_mispricing/`
- `resources/market_mechanics/rounding_and_settlement.md`
- `strategies/volatility_curve_trade/src/volatility_backtest.py`

## Data Required

- Kalshi T-24h bracket prices with bid/ask and result (existing KLAX dataset)
- ACIS daily high temperatures for ground truth (existing)

## Falsification Criteria

1. The sigma overpricing (ratio < 1.0) does not persist in a separate time period or city
2. The volatility trade PnL is negative under realistic fill assumptions
3. The strategy cannot be adjusted to account for changing market conditions (e.g., model upgrades)
4. Fees exceed gross PnL in all reasonable scenarios — currently fees nearly equal gross PnL, which is borderline
