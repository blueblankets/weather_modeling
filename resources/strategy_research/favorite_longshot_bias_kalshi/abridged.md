# Favorite-Longshot Bias on Kalshi

## The Core Mechanism
Takers systematically overpay for YES contracts on longshots (1-20¢). This is driven by two forces:
1. **Taker over-optimism**: Buyers accept offers rather than posting limit orders
2. **Probability distortion**: People overweight small probabilities (Kahneman & Tversky)

## Key Numbers (Becker 2026, 72M trades)
- Weather maker-taker gap: **2.57 pp** (second highest category)
- At 1¢: YES EV = **-41%**, NO EV = **+23%** (64pp gap)
- NO outperforms YES at **69 of 99** price levels
- Makers: +1.12% avg. Takers: -1.12% avg.
- Pattern reversed 2021-2023 (takers won). Post-2024: makers win.

## Kalshi-Specific (Bürgi et al. 2025, 300K+ contracts)
- Takers lose ~32%, makers lose ~10% (makers lose less but both lose)
- Average pre-fee return: -20% across all contracts
- 5¢ contract: actual win rate 2% → loses 60%
- 95¢ contract: actual win rate 98% → small profit

## Implication for Strategy
The volatility curve trade (buy rank 1, sell ranks 3+) exploits this mechanically:
- Selling longshot YES (buying NO) captures the taker over-optimism premium
- Buying favorite YES captures the taker avoidance of near-certain outcomes
- Weather's 2.57pp gap is large enough to cover fees

## Source
Becker (2026): jbecker.dev/research/prediction-market-microstructure
Bürgi/Deng/Whelan (2025): CEPR DP 20631
