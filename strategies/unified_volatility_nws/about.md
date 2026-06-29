# Unified Volatility + NWS Resolution Strategy

## Hypothesis

The Kalshi LAX daily high temperature market has two independent, additive sources of edge:

1. **Volatility overpricing** (Le 2026): Weather markets are overconfident at short horizons — the market-implied distribution is ~6% too wide. This makes the modal bracket (rank 1) underpriced and the tail brackets (ranks 3+) overpriced.

2. **NWS CLI resolution premium**: Kalshi settles using the NWS Climate Report, which reports a daily high that is +0.77F higher than hourly METAR data (used by Weather Underground / other platforms). This creates a systematic warm-side bias on Kalshi specifically.

The combined strategy: on days when NWS > METAR (62% of days), buy the modal bracket and sell the tail brackets. On other days, don't trade. This concentrates trading on days where the resolution source advantage amplifies the volatility overpricing.

## Market

- **Target**: Kalshi KXHIGHLAX daily high temperature contracts
- **Mechanism**: Resolution source advantage + volatility overpricing
- **Execution**: Maker (limit orders at best bid/ask)
- **Time horizon**: T-24h to settlement

## Why It Might Work

1. **Volatility overpricing**: Market sigma (2.16F) > realized sigma (2.02F), ratio 0.94, p<0.001
2. **NWS resolution premium**: NWS > METAR on 62% of days, mean +0.77F, only 3.5% of days reverse
3. **Low correlation**: The two signals come from independent mechanisms (market microstructure vs data source)
4. **Survives fees**: Maker fees are 25% of taker = ~0.3¢ per typical bracket

## Best Results

| Variant | Filter | Net PnL | Sharpe | p-value |
|---|---|---|---|---|
| Vol trade (Buy R1, Sell R3+) | NWS>METAR days | +$1,668 | +0.97 | 0.084 |
| Vol trade (Buy R1, Sell R3+) | High spread + NWS>METAR | +$1,515 | +2.48 | 0.006 |
| Buy R1 only | High spread + NWS>METAR | +$640 | +3.93 | 0.092 |

## Relevant Resources

- `resources/strategy_research/prediction_market_calibration_literature/`
- `resources/strategy_research/cross_platform_arbitrage/`
- `resources/strategy_research/market_calibration_mispricing/`

## Falsification

1. The NWS>METAR condition stops separating good/bad trading days
2. Results don't replicate on other cities
3. Fee structure changes eliminate the edge
4. The Le (2026) overconfidence finding is specific to certain time periods or model versions
