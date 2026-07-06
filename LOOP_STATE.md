# Loop State

Date: 2026-07-06 (update 11)

## Current Objective

KXHIGH fill probability measured: 16.3% within 60s, but limited by 100bps spread barrier (~25-30% of brackets viable).
LOWT fill probability validated previously: 19.9% within 120s, 82.3% win rate.
Market making research progressing — Phase 4 (multi-bracket) in progress.
2 paper trades (KATL + KDCA July 6) pending settlement expected July 7 UTC.
Next: adverse selection modeling, or run fill tracking at different delays/times.

## Completed This Cycle

### 1. KXHIGH Fill Probability Analysis
**Script**: `scripts/research/kxhigh_fill_tracker.py` — New analysis

Generalized fill tracker from LOWT version. Ran 15 rounds × 60s = 15 min on 4 focus cities (ATL, BOS, DC, LAX).

| Metric | Value |
|--------|-------|
| Overall fill rate (60s) | 16.3% (7/43) |
| LAX fill rate | 25.0% (2/8) |
| BOS fill rate | 22.2% (2/9) |
| ATL fill rate | 14.3% (3/21) |
| DC fill rate | 0.0% (0/5) |
| Inside-spread win rate | 55.6% |
| Carry-to-settlement win rate | 0.0% |

**Critical structural finding**: ~70-75% of KXHIGH brackets trade at exactly 100bps spreads.
At 100bps and mid ~0.50, bid+1tick == ask-1tick — literally no room for inside-spread maker entry.
The 1-tick improvement strategy is structurally blocked on most KXHIGH brackets.

**Viable brackets** (200+bps spreads) are typically T-caps or brackets near temperature distribution edges.
LAX has the most viable brackets; DC has none.

### 2. Files Created/Updated
- `scripts/research/kxhigh_fill_tracker.py` — New KXHIGH fill probability tracking tool
- `data/market_making/kxhigh_fill_tracking_20260706_061106.csv` — 43 fill check rows
- `data/market_making/kxhigh_fill_analysis_summary_20260706_061106.json` — Aggregated summary
- `strategies/market_making/status.md` — Updated with KXHIGH findings + comparison table
- `strategies/market_making/experiment_log.md` — Added KXHIGH experiment entry
- `strategies/market_making/research_plan.md` — Updated Phase 4 status
- `LOOP_STATE.md` — Updated

### 3. Live System Status
- Settlement check: KATL + KDCA July 6 not yet settled (still today's date UTC)
- Live scan: KATL GFS-only signal, KDCA combined signal — both correctly deduplicated as existing orders
- No new trades placed today

## Next Steps

1. **Check July 7 settlement** — KATL and KDCA July 6 paper trades resolve tomorrow UTC.
2. **Run KXHIGH fill tracking at longer delays** (120s, 300s) to compare fill-vs-time curves.
3. **Model adverse selection risk** — do filled orders predict adverse price moves?
4. **Spread forecasting** — predict when a KXHIGH bracket will widen beyond 100bps (making it viable).
5. **Multi-bracket MM modeling** — YES side vs NO side simultaneous quoting.

## Blocker
None.
