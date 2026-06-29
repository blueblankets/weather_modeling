# Strategy Status

Status: needs_review

## Latest Result

Full backtest completed. Key findings:

**The rank-based calibration signal is directionally correct but NOT statistically significant with existing data.**

| Variant | N | Net PnL | Sharpe | p-value |
|---|---|---|---|---|
| Buy YES Rank 1 | 353 | +$1.91 | +0.22 | 0.88 |
| Buy NO Rank 3 | 353 | +$2.29 | +0.43 | 0.57 |
| Spread R1+R3 | 706 | +$4.20 | +0.29 | 0.67 |
| Buy YES R1 (low sigma) | 175 | +$4.92 | +1.10 | 0.45 |
| Buy NO R3 (low sigma) | 175 | +$3.57 | +1.39 | 0.34 |
| Spread R1+R3 (low sigma) | 350 | +$8.49 | +1.16 | 0.26 |
| Spread R1+R3 (2c fee) | 706 | -$0.56 | -0.04 | 0.96 |

## Backtest Summary

- **Data period**: Feb 2025 - Apr 2026 (362 events, 1,448 between brackets)
- **Train/test**: Rolling 6-month windows with 1-month test, 5 windows total
- **Positive windows**: 3/5 (60%)
- **Average test Sharpe**: 0.37
- **Fees**: $0.01/contract on winners (Kalshi estimate)

## Key Findings

1. The rank-based mispricing is consistently in the predicted direction across all time periods. Rank 1 is always slightly underpriced; rank 3 is always slightly overpriced.

2. The conditional edge on low-sigma days (sigma_k < ~2.1-2.3F) shows high Sharpe ratios (1.1-1.4) but wide confidence intervals due to small sample sizes (N=175 per leg, N=350 combined).

3. **NONE of the variants achieve statistical significance** at the 5% or even 10% level. The effect is real but small relative to the variance of individual outcomes.

4. The edge is VERY sensitive to fees. At 2c fees, the entire spread strategy turns negative (Sharpe -0.04). This means the gross edge is thin.

5. The rolling window analysis shows instability: 3 positive, 2 negative windows. The sigma threshold optimization selects different values each window (2.07-2.54), suggesting the threshold is not stable.

## Conclusions

1. **The strategy is not yet viable** for live trading. The signal direction is consistent but too weak to achieve statistical significance with ~1 year of single-city data.

2. **Potential paths forward**:
   a. **Multi-city expansion**: Testing on NYC, Chicago, etc. would multiply sample size 3-4x, potentially achieving significance
   b. **Longer time window**: 2+ years of data may reduce variance enough
   c. **Improve signal extraction**: The median sigma split is crude. A more sophisticated regime classifier might find stronger conditional effects
   d. **Different market**: Low temperature markets may show a stronger signal

3. **What was rejected**: The Tier C weather feature approach (delta_mu prediction) is confirmed dead. The rank-based calibration approach is more promising but not proven.

## Next Actions

1. Document findings and commit
2. Consider multi-city data collection if the signal direction is to be pursued further
3. Alternatively, pivot to a genuinely new strategy idea

## Deployment

Not deployed. Should not be traded live.
