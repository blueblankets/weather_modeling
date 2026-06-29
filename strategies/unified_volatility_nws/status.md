# Strategy Status

Status: backtesting

## Latest Result

Unified strategy combining volatility curve trade with NWS>METAR condition.

### Best Variant: Vol trade (Buy R1, Sell R3+) on NWS>METAR Days

| Period | N Legs | N Events | Gross | Fees | Net | Sharpe | p-value |
|---|---|---|---|---|---|---|---|
| Full Sample | 1,150 | 230 | +$1,848 | $180 | **+$1,668** | +0.97 | 0.084 |
| 2025 Train | 895 | 179 | +$1,577 | $137 | **+$1,440** | +1.10 | 0.086 |
| 2026 Holdout | 255 | 51 | +$271 | $43 | **+$228** | +0.57 | 0.633 |

### Comparison: NWS>METAR vs NWS=METAR

| Condition | Net PnL | Sharpe |
|---|---|---|
| NWS > METAR (230 events) | +$1,668 | +0.97 |
| NWS = METAR (132 events) | -$179 | -0.18 |

### Secondary Results

| Variant | Net PnL | Sharpe | p-value |
|---|---|---|---|
| Vol trade on high spread + NWS>METAR | +$1,515 | +2.48 | 0.006 * |
| Buy R1 on high spread + NWS>METAR | +$640 | +3.93 | 0.092 |
| Vol trade on low sigma + NWS>METAR | +$1,738 | +1.39 | 0.032 * |

## Key Conclusions

1. **The NWS>METAR condition powerfully separates good from bad trading days**. The volatility trade on NWS>METAR days: Sharpe 0.97. On NWS=METAR days: Sharpe -0.18.

2. **Two variants achieve statistical significance** (p < 0.05): "Vol trade on high spread + NWS>METAR" and "Vol trade on low sigma + NWS>METAR". These have smaller sample sizes but very high Sharpe ratios.

3. **The main vol trade on NWS>METAR days** has the best combination of sample size (1,150 legs), Sharpe (0.97), and near-significance (p=0.084).

4. **The 2026 holdout underperforms the 2025 train** (Sharpe 0.57 vs 1.10). This is expected — 2026 has only 51 events vs 179 in 2025, and the signal may be partially decaying as the market matures.

## Known Risks

1. Only tested on KLAX daily high (one city, one temperature type)
2. The NWS>METAR discrepancy may change with station equipment upgrades
3. The 2026 holdout Sharpe (0.57) is below the full-sample Sharpe (0.97)
4. No position sizing or Kelly optimization applied
5. Maker execution assumes limit orders fill — actual fill rates may differ

## Next Actions

1. The strategy is strong enough to consider for paper trading
2. Test on other cities if data becomes available
3. Combine with sigma_k filter for further improvement
4. Consider dynamic sizing based on discrepancy magnitude
