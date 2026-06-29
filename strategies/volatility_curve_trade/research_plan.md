# Research Plan

## Questions

1. **Is the sigma overpricing conditional on sigma_k itself?** The Q1 ratio (0.74) suggests the strategy should be filtered to low-sigma days only.

2. **Can we reduce the fee burden?** With 5 legs per event, fees are $0.05/event. If we can execute as a maker (1/3 inside spread), the gross PnL might survive.

3. **Does this generalize to other cities?** NYC and Chicago may have different sigma ratios.

4. **Is the effect seasonal?** Do summer days (narrower sigma) have a lower ratio than winter days (wider sigma)?

5. **Alternative execution**: Can we run this as a spread on a single event (buy 1, sell 1) instead of (buy 1, sell 3+)? Fewer legs = lower fees.

## Sources to Check

- Existing backtest results in `src/volatility_backtest.py`
- Resources in `resources/strategy_research/market_calibration_mispricing/`
- Kalshi fee schedule documentation

## Exit Criteria

1. Identify a conditional version of the trade with positive net PnL
2. Document whether maker execution changes the conclusion
3. Understand whether the effect is robust across time periods
