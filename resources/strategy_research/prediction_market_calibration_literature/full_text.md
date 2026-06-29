# Prediction Market Calibration Literature

## Key Papers

### 1. Le (2026) — "Decomposing Crowd Wisdom"

**Source**: arXiv:2602.19520v1 [stat.AP]
**Data**: 292M trades, 327K binary contracts on Kalshi and Polymarket
**Core Finding**: Calibration is domain-specific, horizon-dependent, and trade-size-sensitive.

**Weather Market Specifically**:
- **Short horizon (<48h)**: Overconfident — slopes 0.69-0.97 (prices too extreme)
- **Long horizon (1mo+)**: Underconfident — slope 1.37
- **Domain intercept**: -0.086 (significantly overconfident, 95% CI [-0.115, -0.057])
- Weather + Entertainment are the ONLY domains with significant overconfidence (politics, sports, crypto, finance are all underconfident)

**Calibration Slope Interpretation**:
- slope < 1.0: Overconfident (prices too extreme — high prices too high, low prices too low)
- slope = 1.0: Perfectly calibrated
- slope > 1.0: Underconfident (prices compressed toward 50%)

**Four Components of Variance**:
| Component | Variance | Description |
|---|---|---|
| Universal horizon effect | 30.2% | All domains underconfident at long horizons |
| Domain-by-horizon interactions | 26.0% | Different calibration trajectories per domain |
| Trade-size scale effect | 16.5% | Large trades amplify underconfidence on Kalshi |
| Domain-specific biases | 14.6% | Persistent biases per domain |

**Key Insight for Trading**: Weather markets are the only domain where prices are consistently too extreme at short horizons. A recalibration strategy that compresses weather prices toward 50% (reducing the prices of high-probability brackets, increasing prices of low-probability brackets) should be profitable.

---

### 2. Bürgi, Deng, Whelan (2025) — "Makers and Takers"

**Source**: CESifo Working Paper No. 12122 / UCD Working Paper 2026-001
**Data**: Transaction-level data on 300,000+ Kalshi contracts (2021-April 2025)
**Core Finding**: Favorite-longshot bias exists on Kalshi across all categories.

**Key Results**:
- Average return: ~ -20% across all contracts
- Makers: -9.64% average return
- Takers: -31.46% average return
- Low-price contracts (<10¢): lose >60% of investment
- High-price contracts (>50¢): yield small positive returns

**Theoretical Model**:
- Makers are better-informed (or more rational) than takers
- Makers post limit orders, takers accept them
- Makers may be "slightly over-optimistic" about low-probability events
- Quote-driven microstructure with bid-ask spreads creates the bias pattern

**Fee Structure** (confirmed):
- Taker fee = $0.07 × C × (1-C) per contract (rounded up)
- Maker fee = 25% of taker fee (pre-2025: makers paid 0)
- No maintenance, inactivity, or overnight fees
- ACH deposits/withdrawals: free

---

### 3. Bergring (2025) — "Mechanisms, Efficiency and Probabilistic Accuracy"

**Source**: Aalto University thesis
**Key Claim**: Kalshi's microstructure "does not diverge from optimal prediction" — prices are well-calibrated on average despite the favorite-longshot bias. The bias is a feature of the microstructure, not a bug.

---

### 4. Rothschild & Sethi (2016) — "Trading Strategies and Market Microstructure"

**Source**: Journal of Prediction Markets
**Finding**: Persistent price disparities between Intrade and Betfair for identical contracts created cross-platform arbitrage opportunities. This supports the idea that similar contracts on Kalshi, Polymarket, Robinhood, and IBKR may have exploitable price differences.

---

## Implications for Kalshi Weather Trading

1. **Weather is uniquely overconfident at short horizons**. This is the opposite of politics (underconfident). A strategy that fades extreme weather prices (sells high-probability brackets, buys low-probability brackets) targets this known bias.

2. **Fee structure matters enormously**. The difference between maker and taker execution is 4x on fees. All strategies should be designed for maker execution.

3. **The favorite-longshot bias** means low-price brackets underperform more than high-price brackets overperform. Selling the cheapest brackets (rather than buying them) is the correct direction.

4. **Cross-platform arbitrage** between Kalshi, Polymarket, Robinhood, and IBKR for identical weather outcomes is an underexplored area with precedent in the literature.
