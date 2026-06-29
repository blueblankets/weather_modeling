# Strategy Status

Status: rejected (delta_mu prediction component), needs_review (buy NO on between component)

## Latest Result

All existing scripts were run and verified in the scaffold. Key findings:

1. **Delta_mu prediction model**: FAILS. Ridge/Lasso regression shows ~0% improvement over baseline. All 6 Tier C features are zeroed out by Lasso. The features do not predict market mean error.

2. **Market confidence calibration**: Market is UNDERconfident (z^2 = 0.64), not overconfident. Tails are overpriced, not underpriced.

3. **"Buy NO on between brackets"**: Shows modest positive PnL at midpoint fill (Sharpe 0.40 full sample, 0.54 OOS) but negative at bid fills. This appears to be a structural mispricing of between brackets rather than a regime-conditional effect.

## Backtest Summary

| Strategy | Fill Level | Total PnL | Sharpe | OOS Holdout PnL |
|---|---|---|---|---|
| Buy NO on all between | Bid (worst) | -$1,187 | -0.37 | - |
| Buy NO on all between | Midpoint | +$1,299 | +0.40 | +$369.50 |
| Buy NO on all between | Ask (limit) | +$3,785 | +1.17 | - |
| Buy NO after rain | Midpoint | -$525.50 | -0.77 | - |
| Buy NO during eddy | Midpoint | -$211.00 | -0.88 | - |

## Known Risks

1. Bracket settlement logic must use Kalshi's result column or correctly implement inclusive upper bound + boundary overlap handling
2. The delta_mu features do not work — the physical model failure hypothesis is not supported
3. The "buy NO on between" edge is fragile — it disappears at bid fills
4. Only tested on KLAX daily high markets — not tested on other cities or low temperature contracts
5. No Kalshi fees included in PnL (Kalshi charges fees on winning contracts)
6. No position sizing or Kelly optimization applied

## Next Actions

1. Consider splitting the "buy NO on between" approach into a standalone strategy for cross-city testing
2. The current delta_mu prediction approach is abandoned — the features have no signal
3. Document the bracket settlement findings in shared resources (done)
4. Move to researching new strategy leads

## Deployment

Not deployed. No live orders should be placed.
