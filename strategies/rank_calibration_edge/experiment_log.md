# Experiment Log

## 2026-06-28 Initial Discovery + Full Backtest

**Hypothesis**: Rank-based bracket mispricing exists in KLAX daily high markets.

**Data**: KLAX daily high T-24h market prices (Feb 2025 - Apr 2026, 362 events, 1,448 between brackets).

**Analysis**: Built proper backtest with rolling 6-month train/1-month test windows. Tested 11 strategy variants including single-leg (buy YES rank 1, buy NO rank 3/4), spreads, fee sensitivity, and sigma-conditional filters.

**Results**: Directionally correct but NOT statistically significant. Best variant: spread buy YES rank 1 + buy NO rank 3 on low sigma days (Sharpe 1.16, p=0.26). Fee sensitivity kills the edge at 2c/contract.

**Interpretation**: The rank-based signal is real and consistent in direction but too weak for the available data (1 year, single city) to achieve significance. Could benefit from multi-city expansion or longer time series.

**Next steps**: Either (a) collect multi-city data to increase sample size, or (b) pivot to a new strategy idea.
