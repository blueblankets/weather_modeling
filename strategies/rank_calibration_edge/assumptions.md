# Assumptions

1. **Market prices at T-24h**: Snapshot prices represent the available trading opportunity. In practice, one would need to execute over a window, not at a single snapshot.

2. **Bid/ask fill**: PnL simulations use the bid (for selling YES/buying NO) and ask (for buying YES). These represent worst-case marketable fills. Limit orders placed inside the spread would improve PnL but may not fill.

3. **Kalshi result column is ground truth**: We use Kalshi's official result column for settlement verification, not reconstructed bracket_won logic. This correctly handles overlapping boundary cases.

4. **Fee assumption**: $0.01 per winning contract is the default estimate. Kalshi's actual fee structure may differ.

5. **No slippage**: Assumes full fills at the quoted bid/ask. In practice, thin markets may have partial fills or worse prices.

6. **Rank assignment**: Brackets are ranked by T-24h midpoint price within each event. This is deterministic and available at decision time.

7. **Sigma_k**: Computed from bracket prices at T-24h using the moment extraction method (midpoint-weighted Gaussian approximation). This is available at decision time.

8. **Single-contract sizing**: All PnL is per-contract. Actual position sizing would need to account for account size, risk limits, and market depth.

9. **No market impact**: Assumes positions are small enough not to move prices. Kalshi weather markets are relatively thin.

10. **No execution during market hours**: The strategy is a "set and forget" at T-24h. No intraday management.
