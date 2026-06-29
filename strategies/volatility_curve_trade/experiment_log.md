# Experiment Log

## 2026-06-29 Initial Backtest

**Hypothesis**: The market's implied sigma is systematically too wide, creating a short-volatility opportunity.

**Data**: KLAX daily high markets, 362 events, Feb 2025 - Apr 2026. All bracket prices at T-24h with Kalshi result column.

**Analysis**:
1. Computed market-implied sigma_k per event via moment extraction
2. Computed realized sigma as std(delta_mu) across the sample
3. Tested ratio via bootstrap (p < 0.001)
4. Built volatility trade: buy rank 1 (modal bracket) at ask, sell ranks 3+ at bid

**Results**:
- Ratio = 0.94 (market sigma too wide by ~6%), highly significant
- Effect driven by Q1 (low sigma days): ratio = 0.74
- Volatility trade gross PnL: +$1,771
- Net PnL after $0.01/leg fees: -$39
- Fees ($1,810) nearly equal gross PnL ($1,771)

**Interpretation**: The sigma overpricing is real at the distribution level but the per-leg edge (~$0.01) is exactly the fee amount. The strategy is directionally correct but not profitable net of fees with current execution assumptions.

**Next steps**: Test conditional version (low sigma only), test maker execution, test on other cities.
