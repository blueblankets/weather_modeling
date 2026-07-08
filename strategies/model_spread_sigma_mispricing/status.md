# Strategy Status — Model Spread / Sigma Mispricing

**Status**: researching — directional backtest COMPLETED, hypothesis partially rejected with one actionable signal

## Latest Result (2026-07-07) — Directional Bias Backtest (Prior Strategy Refinement)

**Mode**: Prior Strategy Refinement — Backtest the directional bias finding from v95 (4 cities show significant Q4 delta_mu bias) using actual bracket prices, bid/ask spreads, and fees.

**Result**: **HYPOTHESIS PARTIALLY REJECTED with one actionable signal.** The coastal LONG direction (KBOS, KNYC, KLAX buy YES) is NOT tradeable — edge does not survive execution costs. However, **KHOU SHORT direction (sell YES) is STRONGLY CONFIRMED.**

### KHOU Short YES — Validated Signal

- 21 trades over 6 months (Jan-Jun 2026)
- **+$3.89 maker PnL ($0.185/trade)**
- **90.5% win rate**
- **Permutation test: p=0.008 (significant at 99%)**
- Time-split: H1 +$2.52, H2 +$1.37 (consistent)
- Reversed signal: -$3.89 (direction is correct)
- Mechanism: On high-spread days (model_spread ≥ 6.3°F) in Houston, actual highs are systematically cooler than the market expects by -1.03°F. Selling YES captures premium with 90.5% reliability.

### Coastal LONG (KBOS, KNYC, KLAX) — Not Tradeable

- KBOS: 20 trades, +$0.94 maker (p=0.502, not significant)
- KNYC: 14 trades, -$0.57 maker (p=0.612)
- KLAX: 14 trades, -$0.15 maker (p=0.925)
- The directional bias is real (v95 confirmed) but the LONG direction requires paying the ask spread, which consumes the edge

### Critical Correction to Prior v95 Recommendation

The v95 multi-city analysis recommended "Build backtest for directional bias on KBOS/KNYC/KLAX high-spread days." The backtest reveals that only the SHORT direction (KHOU) is actionable. The coastal cities' bias (+0.57 to +1.70°F) is real in raw delta_mu but cannot be traded profitably at current KXHIGH liquidity levels.

See `strategies/model_spread_sigma_mispricing/directional_backtest/analysis_report.md` for full details.

## Known Risks

1. **Single city**: The only actionable signal is KHOU. Single-city concentration risk is high.
2. **Small sample**: 21 trades is a small N. The 90.5% WR is fragile — one more loss drops it to 86% and reduces total PnL by $0.30.
3. **Seasonality**: Gulf moisture / convection patterns are strongest in spring-summer. Winter performance is unknown.
4. **No OOS period**: All data is Jan-Jun 2026. True out-of-sample validation requires data beyond June 2026.
5. **Capacity**: KHOU is not the most liquid city. 1-5 contract trades are safe; larger sizes face adverse selection.

## Next Actions

1. Transfer the KHOU short-YES signal to LOWT (min temp) markets
2. Test KMDW/KORD for a similar "models overestimate" pattern
3. Get full-year data to test seasonal robustness
4. Scale cautiously — KHOU is a niche overlay, not a primary strategy
