# Assumptions

1. **model_spread_24h is available at decision time**: The Open-Meteo multi-model spread from the most recent forecast run is available before the T-24h Kalshi price snapshot.

2. **Snapshot timing**: Prices at T-24h (midnight local time on event date) reflect the pre-event market consensus that incorporates available forecast information.

3. **Stationarity**: The relationship between model spread and market sigma is structural (driven by market maker behavior) and should persist as long as the market microstructure doesn't change.

4. **No lookahead**: All features (model_spread_24h, sigma_k, bracket prices) are available at the decision time. Actual temperature is never used.

5. **Bid/ask execution**: PnL uses bid (for selling YES/buying NO) and ask (for buying YES) at snapshot time. Market orders fill at these prices.

6. **Fees**: $0.01 per winning contract unless otherwise noted.

7. **Single-market trades**: Each bracket is traded independently. No portfolio-level constraints.
