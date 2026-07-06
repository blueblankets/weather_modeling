# Strategy Status

Status: needs_review — deep fillability analysis confirms structural blocker

## Latest Result (2026-07-05) — Deep Fillability Analysis (19 cities, 14.8M rows)

Deep tail bracket overpricing is structurally confirmed, but **fillability cannot be resolved** — the strategy is fundamentally illiquid.

### Core Finding: R4+ Fillability is 12.1%, PnL Adjusted to +$7.30

| Metric | All 19 Cities | Fill-Adjusted |
|--------|---------------|---------------|
| Total R4+ PnL | +$60.15 | **+$7.30** |
| Per-rank fillability | R4: 17% / R5: 12% / R6: 9% | diminishing with depth |
| Bonferroni survivors | PHX (8.7% fill), HOU (8.2%), LA (20.2%) | Only LA fillable |
| Weighted avg R4+ fillability | **12.1%** | Across 5M R4+ minutes |

### Conditional Fillability — Golden Pockets Exist But Don't Rescue

| Condition | Effect on Fillability |
|-----------|----------------------|
| **Hour of day** | UTC 15-20 (11 AM-4 PM ET): 25-30% vs UTC 0-5: 5-15% → **2-3x improvement** |
| **Time-to-expiry** | TTE 3-6h: 28-48% best; TTE 12-24h: 8-23% worst |
| **Bid price** | bid=$0.08: 22.8% vs bid=$0.00: 7.4% |
| **Combined best (LA, peak hours)** | ~46% fillability — still not enough for reliable execution |

### Bid Persistence: Bids DO Move, But Fills Are Rare Per Minute

- R4+ bids change **32-89 times** per bracket-event (active quoting)
- Only 5-21% of brackets have completely unchanged bids
- **56-66%** of R4+ brackets see at least one trade during their lifetime
- BUT: per-minute fill rate is 12% — orders placed on a specific bid may wait hours to fill

### City Ranking by R4+ Fillability

| City | R4+ Fillability | PnL | Bonferroni? |
|------|----------------|-----|-------------|
| Los Angeles | **20.2%** | +$9.31 | ✓ |
| New York | 17.2% | -$3.34 | ✗ |
| Chicago | 16.9% | +$1.81 | ✗ |
| Austin | 14.0% | +$4.14 | ✗ |
| Miami | 13.9% | +$6.13 | ✗ (p=0.019) |
| Atlanta | 13.6% | — | ✗ |
| **Phoenix** | **8.7%** | +$8.06 | ✓ (p<0.0001) |
| **Houston** | **8.2%** | +$7.60 | ✓ (p=0.0009) |

### Interpretation: Strategy is Blocked, Not Dead

The R4+ deep tail strategy has a **genuine edge** that survives multiple comparison correction. The fillability problem is structural — these are low-liquidity contracts that attract little trading volume by design.

**What this means**: The backtested +$60.15 PnL is misleading because it assumes 100% fill rate. After adjusting for 12.1% weighted fillability, realistic PnL drops to +$7.30. Conditional optimization (best hours + TTE + bid price) might push this to ~$15-20, but that's still far below paper-trading viability.

**Most promising path forward**: Focus on LA (20.2% fillability, Bonferroni-surviving) with conditional execution (UTC 15-20, TTE 3-6h). One city, optimized conditions alone, could salvage some edge.

## Known Risks

1. **Fill probability (BLOCKING, STRUCTURAL)**: 12.1% fillability across all cities. Even best-case conditional execution reaches ~46% in LA.
2. **City concentration**: Best fillability cities (LA, NY, Chicago) don't all have edge. Highest-edge cities (PHX, HOU) have worst fillability.
3. **Small per-trade**: Avg $0.007/trade — needs massive scale.
4. **Fee sensitivity**: Maker fee erodes but doesn't eliminate edge.
5. **Strategy status**: **Cannot advance to paper trading until fillability is resolved.** This is a structural limit of the market, not an analysis gap.

## Next Actions

1. **R3 alternative**: R3 has ~22% fillability (2x R4+) and +$8.78 PnL. Test R3-only tail selling.
2. **LA-focused execution**: Build a strategy targeting only LA R4+ with conditional timing.
3. **Weather modeling (user priority)**: The ensemble discrepancy signal (Sharpe 13.52) is stronger than the pure tail selling signal and may have better timing/fillability.
4. **Switch to LOWT**: Daily-low temperature contracts may have different liquidity profile.
