# Strategy Status

Status: backtesting

## Latest Result

Full backtest completed on 362 events from KLAX daily high data (Feb 2025 - Apr 2026).

### Distribution-Level Findings

| Metric | Value |
|---|---|
| Mean market sigma_k | 2.16F |
| Realized sigma (delta_mu) | 2.02F |
| Ratio (realized / implied) | 0.94 |
| Bootstrap significance | p < 0.001 |
| Q1 (low sigma) ratio | 0.74 |
| Q4 (high sigma) ratio | 1.03 |

### Volatility Trade: Buy Rank 1, Sell Ranks 3+

| Period | N (legs) | Gross PnL | Net PnL (w/ fees) | Sharpe |
|---|---|---|---|---|
| Full Sample | 1,810 | +$1,771 | -$39 | -0.01 |
| 2025 Train | 1,405 | +$984 | -$421 | -0.20 |
| 2026 Holdout | 405 | +$787 | +$382 | +0.63 |

## Key Conclusions

1. **The volatility overpricing signal is real at the distribution level** (p < 0.001). The market's distribution is systematically ~6% too wide.

2. **The effect is NOT uniform**: It's driven entirely by low-sigma days (Q1 ratio=0.74). On high-sigma days the market is well-calibrated or slightly underconfident (Q4 ratio=1.03).

3. **Fees kill the trade**: Gross PnL of +$1,771 is nearly wiped out by $1,810 in fees ($0.01 per leg). The edge per leg is approximately $0.01 — exactly the fee amount.

4. **The 2026 holdout is interesting but inconclusive**: Net +$382 with Sharpe 0.63, but N=405 and p=0.51.

## Known Risks

1. Fees are the dominant barrier. A 0.5 cent fee would make the trade profitable.
2. Only tested on KLAX daily high — may not generalize.
3. The effect is concentrated on low-sigma days — a conditional strategy might improve results.
4. No position sizing or Kelly optimization.
5. The strategy is sensitive to fill assumptions (currently taker fills at bid/ask).

## Next Actions

The strategy is directionally correct but not profitable net of fees with the current data and fee structure. Two paths forward:
1. Conditional on sigma_k (only trade on low-sigma days where ratio=0.74)
2. Reduce fee burden by executing fewer legs or as a maker

Given the fee barrier, this strategy is viable only in a lower-fee environment or with conditional execution.
