# KXHIGH Research — Comprehensive Summary

> Generated: 2026-07-05 23:18 PT | Task: t_e52311d0
> Status: Live data collection in progress (120s + 300s fill tracking)

---

## Settlement Status

- **2 open paper trades**: KATL + KDCA July 6 events, filled at $0.33 and $0.30
- **Status**: NOT YET SETTLED — events settle July 7
- **Action**: Run `--settle-only` after July 7 00:00 UTC

---

## The 100bps Spread Barrier

**83.3% of KXHIGH brackets trade at exactly 100bps** — the minimum tick-implied spread (1 cent / 1 cent = 100bps). At mid ~0.50, `bid + 1tick ≈ ask - 1tick`, meaning there is **zero inside-spread room** for market makers on most KXHIGH brackets.

### City Spread Availability

| City | >100bps % | Max Spread | Maker Viable |
|------|-----------|------------|-------------|
| LAX | 25% | 200bps | Best |
| MIA | 25% | 300bps | Good |
| THOU | 25% | 200bps | Good |
| HLV | 16.7% | 800bps | Occasional |
| TMIN | 8.3% | 200bps | Rare |
| TPHX | 0% | 100bps | Never |

### Key Behavior

- Once a bracket breaks above 100bps, it **stays above** (100% persistence across 43 observations)
- The barrier is structural (minimum tick), not behavioral
- **No reliable way to predict which 100bps bracket will widen next**

---

## Fill Probability (60s Delay)

| Metric | Value |
|--------|-------|
| Overall fill rate | 16.3% (7/43) |
| Best city | LAX (25%, 2/8) |
| Worst city | DC (0%, 0/5) |
| Inside-spread win rate | 55.6% |
| Inside-spread mean PnL | +$0.046/bracket |
| Carry-to-settlement | NEVER profitable (0/270 obs) |

**Multi-delay data pending** (120s + 300s runs in progress).

---

## Adverse Selection

**Result: NO adverse selection detected** — 2 favorable fills, 2 adverse, 3 neutral.

When a maker fill occurs, the price does NOT systematically move against the fill:
- LAX ($0.57 entry): ask moved from $0.59 → $0.61 (favorable, +$0.40)
- ATL ($0.34 entry): ask moved from $0.37 → $0.36 (adverse, +$0.20 but could have been worse)
- Net: no evidence fills predict adverse price movements

Small sample (7 fills). Multi-delay runs will add data.

---

## Multi-Bracket (YES+NO Simultaneous) Quoting

| Metric | Value |
|--------|-------|
| Brackets supporting both sides | 3/72 (4.2%) |
| Average dual spread capture | 4.67 cents |
| Requires spread >200bps | YES |

**Dual-side MM is not currently viable** in KXHIGH. The 100bps barrier means most brackets only have room on ONE side. Only 3 brackets (all in non-primary cities: HLV, THOU, MIA) support dual-side quoting.

---

## Conclusion & Recommendations

### What Works
1. **Selective bracket entry**: Only enter brackets CURRENTLY >100bps spread
2. **City focus**: Prioritize LAX for best fill rates; avoid DC
3. **Adverse selection safety**: Fills don't predict adverse moves — comfortable holding to mid

### What Doesn't Work
1. **Spread forecasting**: Cannot predict which 100bps bracket will widen
2. **Dual-side MM**: KXHIGH spreads too tight for both sides
3. **Carry-to-settlement**: Confirmed NEVER profitable
4. **Bracket entry at 100bps**: bid+1tick ≈ ask-1tick → no maker room

### Next Cycle Priorities
1. Run `--settle-only` July 7 for first real PnL capture
2. Analyze multi-delay fill data (120s + 300s CSVs)
3. Investigate LAX-specific behavior (consistently best city)
4. Consider: is KXHIGH MM viable at all with 16.3% fill rate?
