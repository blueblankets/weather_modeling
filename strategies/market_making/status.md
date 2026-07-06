# Strategy Status

Status: researching — fill probability model built and validated on LOWT

## Latest Result (2026-07-06) — LOWT Fill Probability Analysis

### Key Finding
The inside-spread maker strategy is validated on LOWT brackets. **~20% of virtual limit orders fill within 2 minutes**, and the strategy shows consistently positive expected PnL. Carry-to-settlement is confirmed NOT viable on LOWT.

### Fill Probability Model (15 rounds × 120s, LOWT KXLOWTLAX/CHI/SFO)
| Metric | Value |
|--------|-------|
| Total fill checks | 136 |
| Fills within 2 min | 27 (19.9%) |
| Fill type: no_fill | 109 (80.1%) |
| Fill type: likely_full | 27 (19.9%) |

### Per-City Fill Rates (120s delay)
| City | Checks | Fills | Fill Rate |
|------|--------|-------|-----------|
| KXLOWTLAX | 56 | 14 | 25.0% |
| KXLOWTCHI | 48 | 10 | 20.8% |
| KXLOWTSFO | 32 | 3 | 9.4% |

### Fill Rate by Spread Tier
| Spread Tier | Checks | Fills | Fill Rate |
|-------------|--------|-------|-----------|
| 0-300bps | 46 | 4 | 8.7% |
| 301-500bps | 26 | 5 | 19.2% |
| 501-1000bps | 36 | 14 | 38.9% |
| 1000+bps | 28 | 4 | 14.3% |

### Best Brackets for Fill Rate (120s)
| Bracket | Fill Rate | Notes |
|---------|-----------|-------|
| KXLOWTLAX-26JUL06-T63 | 42.9% (6/14) | T63 cap, 800bps spread |
| KXLOWTLAX-26JUL06-B62.5 | 35.7% (5/14) | 1800bps spread |
| KXLOWTCHI-26JUL05-B66.5 | 25.0% (3/12) | 300bps spread |
| KXLOWTCHI-26JUL06-T67 | 21.4% (3/14) | 700bps spread |
| KXLOWTLAX-26JUL06-B56.5 | 16.7% (2/12) | 500bps spread |

### Inside-Spread vs Carry-to-Settlement (LOWT)
| Strategy | Obs | Mean PnL | Positive | Total PnL |
|----------|-----|----------|----------|-----------|
| Inside Spread (maker→taker) | 147 | +$0.4251 | 82.3% | +$62.49 |
| Carry to Settlement (taker→hold) | 302 | -$0.2622 | 0.0% | -$79.17 |

### Key Insights
1. **Inside-spread is structurally profitable**: 82.3% of brackets show positive per-contract PnL
2. **Carry-to-settlement is NEVER profitable**: 0/302 observations positive — mid is always below ask
3. **Fill rates are highest at 500-1000bps**: The Goldilocks zone for LOWT — wide enough for fills, not too wide for near-zero probability
4. **LAX fills best**: 25% within 2 min vs 9.4% for SFO
5. **Maker costs are negligible**: Entry (rebate + rebate) costs ~$0.005-$0.04 for 10 contracts vs $0.03-$0.12 exit taker fees
6. **No market crossing required**: 100% of fills were "likely_full" (bid crossed or level disappeared) — no partial fills detected in this run

## Backtest Summary (Historical Spread Capture, 1-min data)
### Null Simulation
- Self-cross spread capture (taker): Mostly unprofitable after fees
- Maker approach (collect rebate, exit as maker): Positive on most brackets
- **Key**: The edge comes from maker rebate + waiting for the inside spread to converge

## Known Risks and Limitations
1. **Liquidity illusion**: Depth may disappear when actual orders are placed
2. **Adverse selection**: Informed traders may take the other side of naive MM quotes — 20% fill rate suggests some adverse selection risk
3. **Competition**: Other market makers may tighten spreads below viability
4. **API rate limits**: 3 requests/s limits continuous collection frequency
5. **No historical depth**: Cannot backtest depth-based strategies on historical data
6. **Fill rate is time-dependent**: Overnight (UTC 0-4) vs daytime may differ significantly

## Next Actions
1. Run fill probability tests at different delays (30s, 60s, 120s, 300s) to model fill-vs-time curve
2. Model adverse selection risk — do filled orders tend to precede adverse price moves?
3. Multi-bracket MM: YES side vs NO side simultaneously
4. Extend fill tracking to KXHIGH (tighter spreads, potentially lower fill rates)
5. Add bid/ask spread forecasting to time entries
