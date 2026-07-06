# Loop State

Date: 2026-07-06 (update 8)

## Current Objective

GFS vs market disagreement signal — live monitor deployed, bracket selection analyzed.
Next: automated trade execution script and combined signal with Ridge ensemble.

## Completed This Cycle

### 1. Smart Bracket Selection Analysis
**Script**: `scripts/research/smart_bracket_selection.py`

Compared 3 strategies across 325 trades (KLAX/KBOS/KDCA/KATL):

| Strategy | Trades | PnL | WR |
|----------|--------|-----|----|
| Naive (baseline) | 325 | $10,730 | 60.3% |
| Prob-weighted | 325 | $10,714 | 58.5% |
| Oracle (upper bound) | 325 | $12,491 | 60.3% |

**Key finding**: Pool-probability-weighted selection does NOT meaningfully improve PnL (+$16 vs naive). KATL's 43% WR is a structural bracket-design problem (narrow 1F brackets, 2F gaps), not a selection problem. The oracle bound (+$1,760) shows only ~16% ceiling from better bracket choice.

**Implication**: The naive nearest-bracket approach is good enough for production. Focus effort elsewhere.

### 2. Live Signal Monitor Deployed
**Script**: `scripts/research/live_signal_monitor.py`

Daily actionable signal dashboard that:
- Fetches GFS seamless 5-day forecast from Open-Meteo
- Fetches open Kalshi events and live bracket prices for 4 strong cities
- Computes mu_k, compares with GFS, produces clean signal table

**Live scan (2026-07-06 UTC):**

| City | GFS | mu_k | Disc | Signal | Action |
|------|-----|------|------|--------|--------|
| KATL | 86.2F | 90.8F | -4.56F | STRONG | Buy YES 89-90F (cool) |
| KDCA | 93.6F | 88.1F | +5.54F | STRONG | Buy YES 88-89F (warm) |
| KLAX | 74.3F | 74.7F | -0.39F | — | — |
| KBOS | 74.0F | 74.0F | 0.00F | — | — |

**2/4 cities actionable today.** The signal is real and current.

### 3. Files Created/Updated
- `scripts/research/smart_bracket_selection.py` — New analysis script
- `scripts/research/live_signal_monitor.py` — New daily monitor script
- `reports/research/smart_bracket_selection/` — New report dir with trade CSVs + summary
- `reports/research/live_signal_monitor/` — New report dir with JSON signal output
- `strategies/gfs_vs_market_disagreement/status.md` — Updated with latest findings
- `strategies/gfs_vs_market_disagreement/experiment_log.md` — Added Experiments 3 & 4

## Next Steps

1. **Automated trade execution script** — read live_signal_monitor output, place orders on Kalshi (requires API credentials)
2. **Combined signal** — GFS vs mu_k + Ridge ensemble discrepancy = richer signal
3. **Test KXLOWT cross-validation** — does the GFS signal work on min-temp data?
4. **Monitor for signal decay** — re-run walk-forward as more data accumulates

## Blocker
None. Research loop continues.
