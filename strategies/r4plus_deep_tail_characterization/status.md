# Strategy Status

Status: backtesting — R4+ characterization complete

## Latest Result (2026-07-05)

Deep tail bracket overpricing is confirmed across 19 cities (14.8M rows of 1-minute data), but concentrated geographically.

### Core Finding: R4+ Edge is Structural but City-Dependent

| Metric | All 19 Cities | Top 6 Significant Cities |
|--------|---------------|--------------------------|
| Total R4+ PnL | **+$60.15** | +$43.37 (72% of total) |
| Trades | 8,427 | ~2,519 |
| Mean Sharpe | 1.16 | 2.96 |
| Win Rate | 96.7% | 98.3% |

### Rank Decomposition (Monotonic Edge)

Edge increases monotonically with bracket rank:
- R1 (center): **-$149.76**, Sharpe **-1.89** — selling the center loses
- R2: -$34.63, Sharpe -0.46
- R3 (near tail): **+$8.78**, Sharpe **+0.20**
- R4 (deep tail): **+$26.68**, Sharpe **+1.26**
- R5: **+$19.58**, Sharpe **+2.70**
- R6+ (extreme): **+$13.89**, Sharpe **+9.58**

R4+ contributes **87%** of total tail PnL ($60.15 of $68.93). The mispricing compounds with tail depth.

### City Selectivity — The Key Insight

Only 6/19 cities are statistically significant (p<0.05):

| City | PnL | Sharpe | p-value | Climate |
|------|-----|--------|---------|---------|
| Phoenix | +$8.06 | **5.48** | **<0.0001** | Desert |
| Houston | +$7.60 | **3.36** | **0.0009** | Warm coastal |
| Los Angeles | +$9.31 | **2.74** | **0.002** | Warm coastal |
| Miami | +$6.13 | **2.13** | **0.019** | Subtropical |
| Minneapolis | +$7.23 | **2.08** | **0.029** | Cold inland |
| Las Vegas | +$5.02 | **1.95** | **0.036** | Desert |
| Denver | +$7.45 | 1.53 | 0.068 | Semi-arid |
| Philadelphia | +$6.05 | 1.41 | 0.103 | Temperate |
| Dallas | +$3.83 | 1.12 | 0.251 | Temperate |
| OKC | +$2.94 | 0.75 | 0.439 | Temperate |
| ... | ... | ... | ... | ... |
| NOLA | -$3.08 | -0.66 | 0.461 | Humid subtropical |
| DC | -$5.18 | -0.95 | 0.290 | Temperate |
| Boston | -$5.01 | -1.02 | 0.288 | Cold coastal |

0 cities show significant negative edge — the R4+ signal is either positive or noise, never reliably negative.

### Practical Execution Concern: Fillability

R4+ brackets have **median trade volume = 0** across all 19 cities. 45-65% of observations have zero trade volume. Median bid prices are $0.02-$0.04. The quoted bid may not be fillable at size — this is the #1 risk for moving to paper trading.

### Time-to-Expiry Edge

The edge is strongest in the 6-12h TTE window (Sharpe 31, WR 99.5%) but most trades (79%) occur in 12-24h window where Sharpe is still strong (2.7). Edge does NOT require last-minute entry — it's present at intraday timeframes.

## Known Risks
1. **Fill probability**: Zero median trade volume on R4+ brackets
2. **City concentration**: 72% of PnL from 6/19 cities — diversification is limited
3. **Small per-trade**: Avg $0.0073/trade — substantial scaling needed for meaningful PnL
4. **Fee sensitivity**: Maker fee erodes but does not eliminate edge
5. **Multiple comparison**: 19 cities tested, only 6 significant — Bonferroni threshold is 0.05/19=0.0026; only Phoenix survives this correction

## Recommended Entry Specification (for paper trading)
- **Target cities**: Phoenix, Los Angeles, Houston, Miami, Las Vegas, Minneapolis
- **Target brackets**: Ranks 4+ (deepest tails)
- **Entry**: Sell at best available bid (maker limit order)
- **Exit**: Hold to settlement
- **Note**: Fillability is unvalidated — paper trading must verify whether R4+ bids can actually be filled
