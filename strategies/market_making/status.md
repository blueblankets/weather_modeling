# Strategy Status

Status: researching — LOWT fill probability validated; KXHIGH fill probability measured

## Latest Result (2026-07-06) — KXHIGH Fill Probability Analysis

### Key Finding
The inside-spread maker strategy has **limited viability on KXHIGH** due to structural spread tightness. Most KXHIGH brackets across all 4 focus cities trade at exactly 100bps spreads, which leaves NO room for a 1-tick inside spread maker entry (bid+1tick >= ask-1tick). Only brackets with 200+bps spreads are viable for maker entry, and those are a minority.

**Overall KXHIGH fill rate: 16.3% (7/43) within 60 seconds** — comparable to LOWT's 19.9% within 120s, but on a much smaller set of viable brackets.

### KXHIGH Fill Probability (15 rounds × 60s, 4 focus cities)
| Metric | Value |
|--------|-------|
| Total fill checks | 43 |
| Fills within 60s | 7 (16.3%) |
| Inside-spread viable brackets (/snapshot) | ~3-4 of ~12 (25-30%) |
| Fill type: no_fill | 36 (83.7%) |
| Fill type: likely_full | 7 (16.3%) |

### Per-City Fill Rates (KXHIGH, 60s delay)
| City | Series | Checks | Fills | Fill Rate | Notes |
|------|--------|--------|-------|-----------|-------|
| LA | KXHIGHLAX | 8 | 2 | 25.0% | Best KXHIGH fill rate |
| Boston | KXHIGHTBOS | 9 | 2 | 22.2% | Solid |
| Atlanta | KXHIGHTATL | 21 | 3 | 14.3% | Most checkable brackets |
| DC | KXHIGHTDC | 5 | 0 | 0.0% | 100bps brackets, never enough spread |

### Structural Issue: 100bps Barrier
**100bps spread = bid+1tick == ask-1tick** for most brackets when mid ~0.50.
This means there is literally no room to improve the best bid by 1 tick.
Maker entry must match the existing best bid (no price improvement), which
eliminates the maker edge.

Viable brackets (200+ bps) are typically:
- T caps (close to 0 or 1.00, wider spread)
- Brackets near the edges of the temperature distribution
- At-the-money brackets with active two-sided markets

### Key Insights
1. **KXHIGH maker strategy is structurally limited**: ~70-75% of brackets have 100bps spreads with zero inside room
2. **Where it works, it's comparable to LOWT**: 16.3% fill rate vs 19.9% for LOWT (LOWT has wider delays though)
3. **Carry-to-settlement is NEVER profitable**: 0/270 observations positive on KXHIGH too — mid always below ask
4. **Inside-spread PnL is positive but thin**: +$0.046 mean per bracket, 55.6% win rate (vs LOWT: +$0.425, 82.3%)
5. **LAX is the best KXHIGH city for maker fills**: consistent with LOWT findings
6. **DC is the worst**: all brackets at 100bps, zero viable inside entries

### Comparison: KXHIGH vs LOWT
| Dimension | LOWT | KXHIGH |
|-----------|------|--------|
| Typical spread | 300-3300bps | 100-500bps |
| Inside-room brackets | ~80% | ~25-30% |
| Fill rate (viable brackets) | 19.9% (120s) | 16.3% (60s) |
| Inside-spread mean PnL | +$0.425 | +$0.046 |
| Inside-spread win rate | 82.3% | 55.6% |

## LOWT Fill Probability (Previous Result — 2026-07-06)
### Fill Probability Model (15 rounds × 120s, KXLOWTLAX/CHI/SFO)
| Metric | Value |
|--------|-------|
| Total fill checks | 136 |
| Fills within 2 min | 27 (19.9%) |
| Fill type: no_fill | 109 (80.1%) |
| Fill type: likely_full | 27 (19.9%) |

### Inside-Spread vs Carry-to-Settlement (LOWT)
| Strategy | Obs | Mean PnL | Positive | Total PnL |
|----------|-----|----------|----------|-----------|
| Inside Spread (maker→taker) | 147 | +$0.4251 | 82.3% | +$62.49 |
| Carry to Settlement (taker→hold) | 302 | -$0.2622 | 0.0% | -$79.17 |

## Known Risks and Limitations
1. **100bps spread barrier**: On KXHIGH, most brackets have exactly 100bps spreads, making 1-tick inside spread impossible. This is a structural issue, not a data artifact.
2. **Adverse selection**: LOWT's 20% fill rate suggests informed traders may be taking the other side. KXHIGH is even tighter.
3. **Competition**: Spreads at 100bps are at the minimum tick — this is the spread floor. No room for further tightening.
4. **API rate limits**: 3 requests/s limits continuous collection frequency.
5. **Fill rate is time-dependent**: Overnight (UTC 0-4) vs daytime may differ significantly.
6. **Sample size**: KXHIGH fill tracking only has 43 checks so far — needs more runs.
7. **LOWT has 4x better PnL per fill**: +$0.425 vs +$0.046 per bracket.

## Next Actions
1. **Run KXHIGH fill tracking at different delays** (120s, 300s) to compare fill-vs-time curves
2. **Model adverse selection risk** — do filled orders predict adverse price moves?
3. **Multi-bracket MM**: YES side vs NO side simultaneously (especially on KXHIGH with inside-room brackets)
4. **Spread forecasting**: Build a model to predict when a bracket will have >100bps spread (making it viable for maker entry)
5. **Add KXHIGH at different times of day** — spreads may widen during US afternoon/morning volatility
