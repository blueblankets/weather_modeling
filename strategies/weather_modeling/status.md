# Strategy Status

Status: backtesting — GFS bias correction tested, final frontier is market making

## Latest Result (2026-07-06) — GFS Per-City Additive Bias Correction

### Key Findings

#### 1. GFS Bias Correction: Mixed Results — Not Competitive with Ridge
- Tested per-city, per-month additive bias correction on raw GFS vs ACIS ground truth
- Trained on 2024-2025, tested on 2026

| City   | Raw GFS MAE | Bias-Corrected MAE | Delta  | Verdict     |
|--------|-------------|-------------------|--------|-------------|
| KLAX   | 1.087F      | 1.012F            | -0.075F| **BETTER**  |
| KBOS   | 1.645F      | 2.009F            | +0.363F| WORSE       |
| KDCA   | 1.693F      | 1.860F            | +0.167F| WORSE       |
| KATL   | 1.894F      | 1.567F            | -0.326F| **BETTER**  |
| **AVG**| **1.580F**  | **1.612F**        |**+0.032F**| **~same** |

- **Why it failed**: Per-month biases are too noisy with only 2 years of data (~60 train days/month).
  Some months show dramatic bias changes between years (e.g., KBOS June bias went from +2.07F trained
  to overcorrecting test data). 2024-2025 is one data point per month — add 2023 data and this may change.
- **4-model Ridge still wins** (static ensemble MAE ~1.49F on these 4 cities, ~1.65F overall).
- **Raw GFS alone is remarkably good at KLAX** (MAE=1.087F) and OK at KBOS (1.645F).

#### 2. Across All 13 Cities
- 6 cities improved, 6 worsened, 1 neutral
- Average delta: -0.015F (essentially zero improvement)
- Best improvers: KMIA (-0.44F), KATL (-0.33F), KNYC (-0.30F), KPHX (-0.23F)
- Worst regressors: KBOS (+0.36F), KSFO (+0.32F), KPHL (+0.24F), KDCA (+0.17F)

#### 3. Production Recommendation
- **Static 4-model Ridge remains the optimal production ensemble** — confirmed again
- Simple per-city bias correction on GFS is NOT a viable alternative to Ridge
- If more training data becomes available (2023+), revisit both seasonal models AND bias correction

### Live Trading Status (2026-07-06)
- **2 open paper trades** from July 5, both still pending settlement
  - KATL: Buy YES 89-90F (cool) at $0.33 — event date July 6
  - KDCA: Buy YES 88-89F (warm) at $0.30 — event date July 6
- Settlement expected July 7 UTC
- **Today's scan**: 2 combined signals detected (KATL + KDCA), both are same events as yesterday
  → correctly skipped as duplicates by executor
- **No new trades placed** today (no new unique actionable events)

### Files Created/Updated
- `scripts/research/gfs_bias_correction.py` — New per-city bias correction analysis pipeline
- `reports/research/gfs_bias_correction/bias_table.json` — Per-city per-month bias values (F)
- `reports/research/gfs_bias_correction/results.csv` — Full comparison vs raw GFS
- `LOOP_STATE.md` — Updated with current status

### Current State
1. **Static 4-model Ridge = production optimal** ✓ (confirmed by 3 independent tests)
2. **GFS bias correction not competitive** — mixed results, ~0.0F average improvement
3. **Weather modeling approaching exhaustion** — Ridge is optimal, seasonal/bias don't add value
4. **2 live paper trades pending settlement** (KATL + KDCA July 6)
5. **Next frontier: market making research** — per RESEARCH_DIRECTIONS.md priority #2

### Next Steps
1. **Monitor July 7 settlement** of KATL and KDCA paper trades (run --settle-only)
2. **Begin market making research** — higher-frequency Kalshi data analysis for bid/ask spread capture
3. If more training data (2023+) becomes available, re-test seasonal models and bias correction
