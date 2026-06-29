# NWS CLI vs METAR Resolution Edge

## Hypothesis

Kalshi temperature contracts settle using the NWS Climate Report (CLI), which captures intra-hour temperature spikes that hourly METAR observations (used by Weather Underground) miss. This creates a systematic resolution discrepancy: Kalshi's official daily high is, on average, +0.77F higher than the maximum of hourly METARs for the same station and day.

On Kalshi specifically, warm-side brackets are therefore slightly undervalued relative to what the METAR-implied weather would predict. This edge is strongest on high model-spread days, where the discrepancy reaches +1.00F.

## Market

- **Target**: Kalshi KXHIGHLAX daily high temperature contracts
- **Contract type**: All bracket types
- **Time horizon**: T-24h snapshot to settlement
- **Mechanism**: Resolution source advantage — Kalshi's NWS CLI settlement vs the hourly METAR data that most participants likely use for their probability estimates

## Why It Might Work

1. **NWS > METAR on 62% of days** (mean +0.77F). Only 3.5% of days have NWS < METAR. This is a systematic, directional bias in the resolution source itself.

2. **17% of days have |NWS-METAR| >= 2F** (one full Kalshi bucket width). These days can flip a NO to a YES.

3. **Model spread predicts the discrepancy**: Q4 high-spread days have +1.00F mean discrepancy vs +0.48F for Q1 low-spread. This is physically intuitive — volatile weather produces brief intra-hour temperature spikes that the NWS CLI captures but hourly METARs miss.

4. **The mechanism is resolution-source-specific**: The edge exists because different platforms use different data sources for the same underlying metric. Most participants likely use METAR data (easier to access) for their probability models, not realizing Kalshi's NWS CLI systematically reports higher temperatures.

## Relevant Resources

- `resources/strategy_research/cross_platform_arbitrage/`
- `resources/kalshi_weather_markets/`
- wethr.net/market-resolution

## Data Required

- ACIS NWS daily high temps (existing)
- IEM hourly METAR data for KLAX (existing)
- Kalshi T-24h bracket prices (existing)

## Falsification Criteria

1. The NWS > METAR bias does not persist when tested on other cities
2. A strategy based on the discrepancy cannot produce positive net PnL
3. The discrepancy is already priced into Kalshi markets
4. The effect disappears after controlling for known market biases (favorite-longshot, volatility overpricing)
