# Assumptions

1. The multi-city dataset's T-24h prices are correctly computed (candlestick at 24h before close)
2. `t24h_midpoint = (t24h_yes_bid + t24h_yes_ask) / 2` is a fair estimate of fair value
3. Maker execution: buy YES at ask price, sell YES (buy NO) at bid price
4. Rank 1 = highest YES midpoint price (= most likely bracket = closest to center)
5. Ranks 3+ = all brackets with rank >= 3 (= tail brackets)
6. Maker fee = 0.25 * 0.07 * price * (1 - price) per contract (Kalshi maker fee formula)
7. Taker fee = 0.07 * price * (1 - price) per contract
8. No position sizing — equal 1-contract bets
9. `result` column from Kalshi API is the ground truth settlement outcome
10. No slippage beyond bid/ask spread
