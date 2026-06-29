# Deep Research Findings: Prediction Market Microstructure and the Optimism Tax

## Core Theoretical Framework

The favorite-longshot bias in prediction markets is explained by two complementary mechanisms:

### 1. Taker Over-Optimism (Bürgi, Deng, Whelan 2025/2026)
Takers accept the best available offer rather than posting their own limit order. They "prefer certainty of positive subjective return" — meaning they see a contract at 10¢ and mentally frame it as "90% chance to win $1" rather than computing expected value. This creates a winner's curse: takers consistently overpay. Makers, as the counterparty, capture the difference.

### 2. Probability Distortion (Kahneman & Tversky Prospect Theory)
People systematically overweight small probabilities. A true 5% probability feels like 10-15% to the average bettor. This means:
- Longshot YES contracts (1-20¢) are bought by takers who think they're better bets than they are
- This makes them overpriced → selling them (buying NO) is profitable
- The favorite side (80-99¢) is the opposite → slightly underpriced

### 3. The YES/NO Asymmetry (Becker 2026)
Takers disproportionately buy YES at longshot prices (41-47% of volume at 1-10¢) and avoid YES at near-certain prices (23% at 99¢). This directional preference means:
- **NO buyers consistently outperform YES buyers** at 69 of 99 price levels
- At 1¢: YES EV = -41%, NO EV = +23% (64pp difference!)
- The asymmetry is driven by psychology, not information — takers prefer affirmative bets

### 4. Why Weather is Particularly Inefficient (Becker 2026)
Weather has a 2.57pp maker-taker gap — second highest after entertainment/media. Finance has only 0.17pp. The difference: weather attracts participants who don't naturally think in probabilities, while finance attracts quantitative traders. Weather outcomes are also inherently noisy (σ ≈ 2F), making it hard for participants to learn from mistakes.

## Direct Implications for Our Strategy

Our volatility curve trade (buy rank 1, sell ranks 3+) is mechanically equivalent to:
- **Buying YES on the favorite** (rank 1 = highest probability = favorite bracket)
- **Buying NO on the longshots** (ranks 3+ = lower probability = longshot brackets)

The Becker paper confirms this is the correct structural position:
- Buying NO on longshots exploits the taker preference for YES longshots
- Buying YES on the favorite exploits the taker avoidance of YES on near-certain outcomes
- The 2.57pp maker-taker gap in weather suggests there's room for this to work

## What This Means for Future Strategy Development

1. **The favorite-longshot bias + YES/NO asymmetry is the mechanism** behind our best strategy. It's not about weather forecasting at all — it's about microstructure.

2. **The NWS>METAR condition adds an independent source of edge** by identifying days where Kalshi's resolution source will report a higher temperature than the market expects. This is a genuine information advantage, not a microstructure effect.

3. **The combination of microstructure + information advantage** is why the unified strategy outperforms either approach alone.

## Sources

- Becker, J. (2026). "The Microstructure of Wealth Transfer in Prediction Markets." jbecker.dev/research/prediction-market-microstructure
- Bürgi, C., Deng, W., & Whelan, K. (2025). "Makers and Takers: The Economics of the Kalshi Prediction Market." CEPR DP 20631.
- Ottaviani, M. & Sørensen, P.N. (2008). "The Favorite-Longshot Bias: An Overview of the Main Explanations." Handbook of Sports and Lottery Markets.
- Kahneman, D. & Tversky, A. (1979). "Prospect Theory: An Analysis of Decision under Risk." Econometrica 47: 263-291.
- Le, N.A. (2026). "Decomposing Crowd Wisdom: Domain-Specific Calibration Dynamics in Prediction Markets." arXiv:2602.19520.
