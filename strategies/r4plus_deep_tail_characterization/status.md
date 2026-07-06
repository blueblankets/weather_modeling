# Strategy Status

Status: needs_review — fillability risk blocks deployment

## Latest Result (2026-07-05)

Deep tail bracket overpricing is structurally confirmed but deployment-blocked by fillability.

### Core Finding: R4+ Edge is Real but Unfillable

| Metric | All 19 Cities | Top 6 Cities (p<0.05) | Bonferroni-Surviving |
|--------|---------------|----------------------|----------------------|
| Total R4+ PnL | +$60.15 | +$43.37 | Phoenix, Houston, LA |
| Mean Sharpe | 1.16 | 2.96 | 3.25-5.48 |
| Win Rate | 96.7% | 98.3% | 98.7% |
| **% with trade vol > 0** | **~9.5%** | **~9.5%** | **~9.5%** |

### Rank Decomposition (Monotonic Edge)

Edge increases monotonically with bracket rank. R4+ contributes **87%** of total tail PnL.

| Rank | PnL | Sharpe | Win Rate | Fillability Issue |
|------|-----|--------|----------|-------------------|
| R1 (center) | -$149.76 | -1.89 | 52% | Liquid but loses |
| R2 | -$34.63 | -0.46 | 72% | — |
| R3 (near tail) | +$8.78 | +0.20 | 86% | ~10% have trade volume |
| R4 (deep tail) | +$26.68 | +1.26 | 94% | **~9% have trade volume** |
| R5 | +$19.58 | +2.70 | 97% | **~8% have trade volume** |
| R6+ (extreme) | +$13.89 | +9.58 | 99% | **~5% have trade volume** |

### Multiple Comparison Reality

- **Bonferroni survivors** (p < 0.05/19 = 0.0026): Phoenix (p<0.0001), Houston (p=0.0009), LA (p=0.0018)
- **Uncorrected p < 0.05**: Add Miami, Minneapolis, Las Vegas
- **Corrected statement**: 3/19 cities survive strict correction. The edge is real but geographically concentrated.

### Fillability: The Blocking Issue

**Critical finding from 14.8M rows of 1-minute data**: Only 9.5% of R4+ bracket observations have any trade volume. The quoted bid is a standing quote, not an executable price.

| Bid Price | Observations | % with Trade Volume |
|-----------|-------------|---------------------|
| $0.01 | 16,971 | 8.5% |
| $0.02 | 14,177 | 8.5% |
| $0.03 | 10,776 | 9.4% |
| $0.04 | 7,326 | 10.1% |
| $0.05 | 4,076 | 14.1% |

Even at $0.05 (near the R4 price boundary), only 14% of minutes have any trade activity. A maker order at the quoted bid is unlikely to fill in a reasonable timeframe.

**Per the master prompt's deployment guide**: This sends the strategy back to Step 5 (backtest) to recost with realistic fill rates. Until fill probability can be reliably estimated from the data, the strategy should not advance to paper trading.

## Known Risks

1. **Fill probability (BLOCKING)**: 90%+ of R4+ observations have zero trade volume. Stale bids are not executable.
2. **City concentration**: 72% of PnL from 6/19 cities — 3 survive correction
3. **Small per-trade**: Avg $0.007/trade — needs massive scale for meaningful PnL
4. **Fee sensitivity**: Maker fee erodes but does not eliminate edge
5. **Multiple comparison**: 3/19 survive Bonferroni correction

## Next Actions

1. **Fillability analysis**: Determine actual fill rate from 1-minute data. If a bracket has zero trade volume in the last N hours, can it be filled?
2. **Recost backtest**: If fill rate is 10%, expected PnL drops 90%. Re-evaluate.
3. **Consider alternative**: Higher liquidity strategies (short R2-R3 instead of R4+) may have lower edge but higher fillability.
