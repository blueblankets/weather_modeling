# Assumptions

1. **Market-implied sigma from bracket prices**: The moment extraction method (midpoint-weighted Gaussian approximation) correctly represents the market's belief about temperature uncertainty. The distribution is approximately normal.

2. **Taker fills at snapshot time**: PnL uses bid (for selling YES/buying NO) and ask (for buying YES) at the T-24h snapshot. These are worst-case fills.

3. **Fees**: $0.01 per contract per leg. Kalshi's actual fee structure may differ.

4. **No lookahead**: Actual temperature (for settlement) is not known at decision time.

5. **Rank stability**: Bracket ranks (by price) are stable between the T-24h snapshot and any closer snapshot. In thin markets, ranks could change.

6. **Equal leg sizing**: Each bracket leg is traded at 1 contract. In practice, a delta-neutral portfolio would require different sizing for each leg based on the bracket's vega/gamma exposure.
