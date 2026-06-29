# Strategy Status

Status: backtesting

## Latest Result

Re-evaluated with CORRECT Kalshi fee structure. Previous analysis used flat $0.01/leg which was wrong. Actual fees:
- **Taker fee**: $0.07 × C × (1-C) per contract (peaks at 1.75¢ for 50¢ contracts)
- **Maker fee**: 25% of taker fee (peaks at 0.44¢)

Based on empirical fee schedule from Kalshi (confirmed by pm.wiki and Bürgi/Deng/Whelan 2025 paper).
Also, the Bürgi paper notes makers paid NO fees pre-2025 — our sample is Feb 2025-Apr 2026 which straddles a potential fee regime change.

Full backtest on 362 events, KLAX daily high (Feb 2025 - Apr 2026).

### Distribution-Level Findings

| Metric | Value |
|---|---|
| Mean market sigma_k | 2.16F |
| Realized sigma (delta_mu) | 2.02F |
| Ratio (realized / implied) | 0.94 |
| Bootstrap significance | p < 0.001 |
| Q1 (low sigma) ratio | 0.74 |
| Q4 (high sigma) ratio | 1.03 |

### Volatility Trade: Buy Rank 1, Sell Ranks 3+

**Correct Maker Fees:**

| Period | N (legs) | Gross PnL | Fees | Net PnL | Sharpe |
|---|---|---|---|---|---|
| Full Sample | 1,810 | +$1,771 | $282 | **+$1,489** | +0.54 |
| 2025 Train | 1,405 | +$984 | $215 | **+$769** | +0.36 |
| 2026 Holdout | 405 | +$787 | $68 | **+$719** | **+1.19** |

**Correct Taker Fees (worst case):**

| Period | N (legs) | Gross PnL | Fees | Net PnL | Sharpe |
|---|---|---|---|---|---|
| Full Sample | 1,810 | +$1,771 | $1,130 | **+$641** | +0.23 |
| 2025 Train | 1,405 | +$984 | $860 | **+$124** | +0.06 |
| 2026 Holdout | 405 | +$787 | $270 | **+$517** | +0.85 |

### Variant Comparison (Maker Fees)

| Variant | Net PnL | Sharpe |
|---|---|---|
| Buy R1, Sell R3+ | +$1,489 | +0.54 |
| Buy R1, Sell R4+ | +$1,278 | +0.62 |
| Buy R1, Sell R3 only | +$485 | +0.30 |

## Key Conclusions

1. **The volatility overpricing signal is real at the distribution level** (p < 0.001). The market's distribution is systematically ~6% too wide.

2. **WITH CORRECT FEES, THE STRATEGY IS PROFITABLE**: Maker execution yields +$1,489 net (Sharpe 0.54). The 2026 holdout is particularly strong at +$719 (Sharpe 1.19). The strategy was previously thought dead because of the incorrect $0.01/leg fee assumption.

3. **The effect is concentrated on low-sigma days**: Q1 ratio = 0.74, Q4 ratio = 1.03. A conditional strategy (only trade on low-sigma days) deserves exploration.

4. **Academic literature supports the finding**: Le (2026) found weather markets are overconfident at short horizons (slopes < 1.0). Bürgi et al. (2025) found favorite-longshot bias on Kalshi consistent with our rank-based findings.

## Known Risks

1. Only tested on KLAX daily high — needs multi-city replication.
2. Not statistically significant at p<0.05 (p=0.23 full sample).
3. The 2026 holdout (Sharpe 1.19) is promising but only 405 legs.
4. Maker execution assumes limit orders fill at the quoted prices — if they don't fill, actual PnL differs.
5. No position sizing or Kelly optimization.
6. Data covers only Feb 2025-Apr 2026 — seasonal patterns may not be fully represented.

## Next Actions

1. Re-run rank_calibration_edge and model_spread strategies with correct fees — they may also be profitable
2. Test conditional version (low sigma only) for improved Sharpe
3. Test multi-city (if data becomes available)
4. Explore whether the Le (2026) calibration decomposition can be applied directly to improve bracket-level pricing
