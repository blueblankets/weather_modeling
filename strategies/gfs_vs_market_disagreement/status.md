# Strategy Status

Status: **validated** — signal confirmed via walk-forward testing + live monitor deployed

## Latest Result (2026-07-06) — Smart Bracket Selection Analysis + Live Monitor

### 1. Smart Bracket Selection Analysis
Three strategies compared on 325 trades across KLAX/KBOS/KDCA/KATL:

| Strategy | Trades | PnL | WR | Avg/Trade |
|----------|--------|-----|----|-----------|
| A. Naive nearest bracket (baseline) | 325 | $10,730 | 60.3% | $33.02 |
| B. Pool-probability-weighted | 325 | $10,714 | 58.5% | $32.96 |
| **C. Oracle (ex-post optimal)** | **325** | **$12,491** | **60.3%** | **$38.43** |

**Key finding**: Probability-weighted bracket selection (B) doesn't materially improve over naive (A) — only $16 difference. The main limitation is structural: for cities with narrow 1F brackets and 2F gaps (KATL), even the optimal bracket only achieves 43% WR. The oracle bound (+$1,760 vs naive) shows ceiling: ~16% improvement possible through bracket selection, but the real value is in the direction signal itself.

**KATL bracket structure insight**: KATL uses 4 narrow brackets (1F each, 2F spacing). When mu_k=48.1F and actual=55.0F, the nearest warm bracket (50-51F) caps at 51F — way below 55F. The bracket doesn't pay out despite correct direction. This is a structural limitation of KATL's bracket design, not a selection problem. Strategy may need to buy multiple brackets or use wider-side alternatives.

### 2. Live Signal Monitor Deployed
`scripts/research/live_signal_monitor.py` — fetches GFS forecast + live Kalshi bracket prices for the 4 strong cities. Produces a daily actionable signal table.

**Live scan (2026-07-06 UTC):**
| City | GFS | mu_k | Disc | Signal | Action |
|------|-----|------|------|--------|--------|
| KATL | 86.2F | 90.8F | -4.56F | **STRONG** | Buy YES 89-90F (cool) |
| KDCA | 93.6F | 88.1F | +5.54F | **STRONG** | Buy YES 88-89F (warm) |
| KLAX | 74.3F | 74.7F | -0.39F | Weak | — |
| KBOS | 74.0F | 74.0F | 0.00F | Weak | — |

**2/4 cities have actionable signals today (>=2.0F threshold).**

### 1. Walk-forward Validation

Split Jan-Jun 2026 into H1 (Jan-Mar) and H2 (Apr-Jun). Tested GFS vs market disagreement signal at 1.5F threshold.

**Direction accuracy at 1.5F (GFS):**

| City | H1 (Jan-Mar) | H2 (Apr-Jun) | Verdict |
|------|-------------|-------------|---------|
| KLAX | 90.4% (N=52) | 93.8% (N=32) | **Signal holds** — improves |
| KBOS | 85.2% (N=27) | 93.6% (N=47) | **Signal holds** — improves |
| KDCA | 84.3% (N=51) | 79.5% (N=39) | **Signal holds** — slight decay |
| KATL | 81.2% (N=32) | 83.0% (N=47) | **Signal holds** — stable |
| KSFO | 82.9% (N=41) | 69.0% (N=42) | **Weakened** — no longer actionable |
| KNYC | 76.1% (N=46) | 66.0% (N=50) | **Weakened** |
| KPHL | 75.9% (N=54) | 68.1% (N=47) | **Weakened** |
| KHOU | 69.0% (N=42) | 62.3% (N=77) | Weak |
| KPHX | 60.9% (N=23) | 60.6% (N=33) | No signal |
| KMIA | 47.9% (N=73) | 63.4% (N=41) | No signal |
| KDEN | 51.7% (N=58) | 50.8% (N=63) | No signal |
| KSEA | 51.6% (N=31) | 47.5% (N=59) | No signal |

**Key finding**: The 4 strong cities (KLAX, KBOS, KDCA, KATL) all pass walk-forward. KLAX and KBOS actually **improve** in H2. KSFO, KNYC, KPHL degrade — they were borderline signals that do not hold up.

### 2. Model Comparison

Which weather model produces the strongest disagreement signal? Tested GFS, ICON, GEM, ECMWF at 1.5F threshold, average across both halves:

| Model | KLAX | KBOS | KDCA | KATL | Avg |
|-------|------|------|------|------|-----|
| **GFS** | **92.1%** | **89.4%** | **81.9%** | **82.1%** | **86.4%** |
| ICON | 63.7% | **74.8%** | 71.3% | 55.0% | 66.2% |
| ECMWF | 48.7% | 69.7% | 70.1% | 55.4% | 61.0% |
| GEM | 65.9% | 51.7% | 51.3% | 51.9% | 55.2% |

**GFS is dominant.** No other model comes close. ICON is second-best (KBOS, KDCA) but still 12-20 percentage points behind GFS. GEM is noise.

### 3. Optimal Threshold

Tested 0.5F, 1.0F, 1.5F, 2.0F, 2.5F across KLAX+KBOS+KDCA+KATL (both halves):

| Threshold | N Signals | Win Rate | Excess Return | Sharpe-like | Lower80 |
|-----------|-----------|----------|--------------|-------------|---------|
| 2.5F | 190 | 86.4% | +36.4% | 2.64 | 83.2% |
| **2.0F** | **251** | **87.1%** | **+37.1%** | **2.34** | **84.4%** |
| 1.5F | 327 | 86.4% | +36.4% | 2.01 | 83.9% |
| 1.0F | 417 | 82.3% | +32.3% | 1.58 | 79.9% |
| 0.5F | 521 | 79.0% | +29.0% | 1.27 | 76.7% |

**2.0F is optimal**: highest win rate (87.1%) and best lower80 bound. Higher thresholds get too few signals (2.5F=190 vs 2.0F=251). Lower thresholds dilute signal quality. **Recommended threshold: 2.0F.**

### 4. Bracket-Level PnL Simulation

Simulated buying the directional bracket at t24h midpoint price. Capital: $100/trade. 325 trades across KLAX/KBOS/KDCA/KATL at 1.5F threshold.

| Scenario | Trades | Win Rate | Gross PnL | Fees | Net PnL | Avg/Trade |
|----------|--------|----------|-----------|------|---------|-----------|
| Maker (0.5%) | 325 | 60.3% | $10,893 | $162.50 | **$10,730** | $33.02 |
| Taker (1.5%) | 325 | 60.3% | $10,893 | $487.50 | **$10,406** | $32.02 |

**Per-city breakdown (maker):**

| City | Trades | WR | Net PnL |
|------|--------|----|---------|
| KBOS | 72 | 69.4% | $3,222.50 |
| KDCA | 90 | 64.4% | $3,352.50 |
| KLAX | 84 | 64.3% | $3,067.50 |
| KATL | 79 | 43.0% | $1,088.00 |

**Note**: KATL's lower win rate (43%) is because the bracket selection strategy (nearest bracket above/below mu_k) doesn't match KATL's bracket structure. Direction signal is 82% correct but bracket selection caps realized PnL. A smarter bracket selection algorithm (pool-implied probability-weighted) would improve KATL results.

### 5. Overall Assessment

**Confirmed**: GFS vs market disagreement signal is genuine, persistent, and actionable.
- Walk-forward validated across 4 cities ✓
- GFS is the only model that provides a strong signal ✓
- PnL positive after fees ✓
- Optimal threshold: 2.0F ✓

**Known limitations**:
- Only 6 months of data (Jan-Jun 2026) — seasonal bias possible
- Simplified bracket selection (nearest bracket to mu_k) may underperform actual trading
- No slippage model (assumes fill at midpoint)
- KATL bracket selection needs improvement
- Signal frequency: ~2 trades/week/strong city at 1.5F; ~1.5/week at 2.0F

## Next Actions
1. [DONE] ~~Deploy live monitoring: check GFS vs mu_k daily for target cities~~ — **Cron deployed 2026-07-07** (job: `gfs-vs-market-daily-signal`)
2. Automated trade execution script (buy bracket on Kalshi when signal fires)
3. Smart bracket selection: use pool-implied probabilities, not nearest bracket
4. Backtest on KXLOWT (min-temp) data
5. Monitor for signal decay as market participants learn the edge
