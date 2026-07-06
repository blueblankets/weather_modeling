# Loop State

Date: 2026-07-06 (update 7)

## Current Objective

GFS vs market disagreement signal — fully validated through walk-forward testing,
bracket-level PnL simulation, model comparison, and threshold optimization.

## Completed This Cycle

### 1. Walk-forward Validation
**Script**: `scripts/research/walkforward_pnl_analysis.py`

Split Jan-Jun 2026 into H1 (Jan-Mar, train) and H2 (Apr-Jun, test). GFS vs market
disagreement signal at 1.5F:

| City | H1 (N) | H1 Win% | H2 (N) | H2 Win% | Verdict |
|------|--------|---------|--------|---------|---------|
| KLAX | 52 | 90.4% | 32 | **93.8%** | Improved |
| KBOS | 27 | 85.2% | 47 | **93.6%** | Improved |
| KDCA | 51 | 84.3% | 39 | 79.5% | Stable |
| KATL | 32 | 81.2% | 47 | 83.0% | Stable |

**All 4 strong cities pass walk-forward.** Signal is not an artifact.

### 2. Model Comparison
GFS is dominant over ICON, GEM, and ECMWF for this trading signal:

| Model | Avg Win% (4 strong cities) |
|-------|---------------------------|
| **GFS** | **86.4%** |
| ICON | 66.2% |
| ECMWF | 61.0% |
| GEM | 55.2% |

GFS is the only model with a strong, exploitable disagreement signal.

### 3. Optimal Threshold
| Threshold | N Signals | Win Rate | Sharpe-like |
|-----------|-----------|----------|-------------|
| 2.5F | 190 | 86.4% | 2.64 |
| **2.0F** | **251** | **87.1%** | **2.34** |
| 1.5F | 327 | 86.4% | 2.01 |

**2.0F is recommended** — best balance of signal count and quality.

### 4. Bracket-Level PnL Simulation
Simplified strategy: buy nearest bracket above/below mu_k when |GFS-mu_k|>1.5F.
$100/trade, maker fees (0.5%):

| City | Trades | WR | Net PnL |
|------|--------|----|---------|
| KLAX | 84 | 64.3% | +$3,067.50 |
| KBOS | 72 | 69.4% | +$3,222.50 |
| KDCA | 90 | 64.4% | +$3,352.50 |
| KATL | 79 | 43.0% | +$1,088.00 |
| **Total** | **325** | **60.3%** | **+$10,730.50** |

Even with taker fees (1.5%): +$10,405.50 net.

### 5. Files Created/Updated
- `scripts/research/walkforward_pnl_analysis.py` — New comprehensive analysis script
- `reports/research/walkforward_pnl/` — New report directory with:
  - `walkforward_gfs.csv` — GFS walk-forward at 5 thresholds across 12 cities
  - `model_comparison.csv` — All 4 models, all cities, both halves
  - `threshold_optimization.csv` — Optimal threshold analysis
  - `pnl_maker_fees.csv` / `pnl_taker_fees.csv` — Bracket PnL trades
  - `walkforward_pnl_summary.json` — Machine-readable summary
- `strategies/gfs_vs_market_disagreement/` — All docs updated with new findings
  - `status.md` → status: **validated**
  - `about.md` → updated with walk-forward confirmation
  - `experiment_log.md` → added Experiment 2
  - `research_plan.md` → all questions answered

## Next Steps

1. Deploy live GFS vs mu_k monitor for KLAX/KBOS/KDCA/KATL
2. Smart bracket selection (pool-implied probability-weighted, not nearest bracket)
3. Automated trade execution on Kalshi
4. Test on KXLOWT (min-temp) for cross-market signal validation
5. Monitor for signal decay as market learns the edge

## Blocker
None. Research loop continues.
