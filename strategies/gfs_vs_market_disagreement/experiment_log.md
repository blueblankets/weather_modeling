# Experiment Log

## 2026-07-06 — Delta_mu Prediction from Ensemble Forecasts (Initial)

### Hypothesis
Multi-model ensemble forecast predictions (GFS, ICON, GEM, ECMWF) can predict
the Kalshi market's implied temperature error (delta_mu = actual - mu_k),
because the market does not fully incorporate all available forecast information.

### Approach
1. Compute mu_k from bracket prices (12 cities, 1974 events, Jan-Jun 2026)
2. Merge with Open-Meteo model predictions for the same dates
3. Train Ridge and Lasso models with 4 feature configurations
4. Evaluate via TimeSeriesSplit (5-fold, gap=3)

### Results

**ML Model Performance:**
- Best feature set: model predictions + model-vs-market differences
- Pooled improvement: +9.9% (1.56F vs 1.71F baseline)
- Per-city best: KBOS +30.3%, KLAX +25.2%, KATL +24.0%

**Trading Signal Analysis:**
When |GFS - mu_k| > 1.5F, simple side-betting wins:

| City | N | Direction Correct | Verdict |
|------|---|-------------------|---------|
| KLAX | 84 | 92% | Strong signal |
| KBOS | 74 | 91% | Strong signal |
| KDCA | 90 | 82% | Good signal |
| KATL | 79 | 82% | Good signal |
| KSFO | 83 | 76% | Moderate |
| KPHL | 101 | 72% | Moderate |
| KNYC | 96 | 71% | Moderate |
| KHOU | 119 | 65% | Weak |
| KPHX | 56 | 61% | Weak |
| KMIA | 114 | 54% | None |
| KDEN | 121 | 51% | None |
| KSEA | 90 | 49% | None |

### Interpretation

The signal works in cities where GFS MAE < market mu_k MAE. This means
GFS is genuinely more accurate than the market's consensus in those cities.
The mechanism is not that GFS has hidden information, but that the market
systematically underweights GFS in cities where GFS happens to be very
accurate (LA: 1.12F, Boston: 1.68F).

### Code / Config
- `scripts/research/delta_mu_ensemble_prediction.py` — Full ML pipeline
- `scripts/research/delta_mu_ensemble_deep_analysis.py` — Trading signal analysis

### Next Steps
1. ~~Walk-forward validate on KLAX (split 2026 into H1/H2)~~ DONE
2. ~~Test bracket-level PnL with realistic fill assumptions~~ DONE
3. ~~Test ICON, GEM, ECMWF — which model has the strongest signal?~~ DONE (GFS dominant)
4. Test on LOWT data for cross-market validation

---

## 2026-07-06 — Walk-forward Validation + Bracket PnL (Experiment 2)

### Objective
1. Walk-forward: split Jan-Jun 2026 into H1 (Jan-Mar) and H2 (Apr-Jun). Does the KLAX signal persist in unseen data?
2. Bracket-level PnL: simulate buying the directional bracket when signal fires
3. Model comparison: ICON/GEM/ECMWF vs GFS
4. Optimal threshold: test 0.5-2.5F

### Approach
1. Built `scripts/research/walkforward_pnl_analysis.py` — comprehensive script
2. Walk-forward: per-city per-half analysis at 5 thresholds
3. Model comparison: all 4 models across all 12 cities
4. Bracket PnL: buy nearest bracket above/below mu_k at t24h midpoint, $100/trade

### Results

**Walk-forward — 4 strong cities at 1.5F:**

| City | H1 Win % | H2 Win % | Verdict |
|------|---------|---------|---------|
| KLAX | 90.4% | **93.8%** | Improved |
| KBOS | 85.2% | **93.6%** | Improved |
| KDCA | 84.3% | 79.5% | Stable |
| KATL | 81.2% | 83.0% | Stable |

All 4 strong cities pass walk-forward. KSFO/KNYC/KPHL (secondary targets) degraded in H2.

**Model comparison (avg across strong cities at 1.5F):**
| Model | Win Rate |
|-------|----------|
| **GFS** | **86.4%** |
| ICON | 66.2% |
| ECMWF | 61.0% |
| GEM | 55.2% |

GFS is dominant. No other model is close.

**Optimal threshold:** 2.0F (87.1% win rate, 251 signals, 84.4% lower80 bound)

**Bracket PnL (GFS, 1.5F, maker fees):**
| City | Trades | WR | Net PnL |
|------|--------|----|---------|
| KLAX | 84 | 64.3% | +$3,067.50 |
| KBOS | 72 | 69.4% | +$3,222.50 |
| KDCA | 90 | 64.4% | +$3,352.50 |
| KATL | 79 | 43.0% | +$1,088.00 |
| **Total** | **325** | **60.3%** | **+$10,730.50** |

### Interpretation
Signal is genuine, persistent, and survives realistic fees.
GFS is uniquely valuable — other NWP models do not provide a trading edge.
Bracket selection is the key implementation challenge (especially for KATL).

### Code / Config
- `scripts/research/walkforward_pnl_analysis.py`
- Reports: `reports/research/walkforward_pnl/`

### Next Steps
1. ~~Deploy live GFS vs mu_k monitor for target cities~~ DONE
2. ~~Implement smart bracket selection (pool probability-weighted)~~ DONE — found not materially better
3. Automated trade execution on Kalshi
4. Test on KXLOWT (min-temp) data

---

## 2026-07-06 — Smart Bracket Selection Analysis (Experiment 3)

### Objective
Replace naive "nearest bracket above/below mu_k" selection with pool-implied probability-weighted bracket selection. Expected: improve KATL's 43% bracket PnL win rate (direction signal is 82%).

### Approach
1. Built `scripts/research/smart_bracket_selection.py` — compares 3 strategies:
   - A. Naive nearest bracket (baseline)
   - B. Pool-probability-weighted: use all bracket midpoint prices to reconstruct probability distribution, select bracket with highest EV
   - C. Oracle: ex-post optimal bracket selection (upper bound)
2. Same 325 trades, 4 cities, 1.5F threshold

### Results

| Strategy | Trades | PnL | WR | Avg/Trade |
|----------|--------|-----|----|-----------|
| A. Naive | 325 | $10,730 | 60.3% | $33.02 |
| B. Prob-weighted | 325 | $10,714 | 58.5% | $32.96 |
| C. Oracle | 325 | $12,491 | 60.3% | $38.43 |

**Key finding**: Probability-weighted selection (B) doesn't improve over naive. The problem is structural: for KATL's narrow 1F brackets with 2F gaps, when mu_k=48.1F and actual=55.0F, the nearest warm bracket (50-51F) caps at 51F — way below 55F. Even the oracle bracket only gets to $1,710 (vs KLAX $3,526). The bracket design itself limits KATL's tradeability.

### Interpretation
Smart bracket selection is NOT the bottleneck. The 60.3% overall win rate and $10,730 PnL are real and actionable with the naive approach. KATL's structural issue requires a different approach (buy multiple brackets or use wider-side alternatives).

---

## 2026-07-06 — Live Signal Monitor Deployed (Experiment 4)

### Objective
Deploy a daily actionable signal monitor that checks GFS vs mu_k for the 4 strong cities on open Kalshi events.

### Approach
Built `scripts/research/live_signal_monitor.py` that:
1. Fetches GFS seamless forecast from Open-Meteo (5-day horizon)
2. Fetches open Kalshi events for each series (KXHIGHLAX, KXHIGHTBOS, KXHIGHTDC, KXHIGHTATL)
3. Retrieves live bracket prices, computes mu_k, compares with GFS
4. Outputs clean signal table with recommended bracket action

API details discovered:
- Events endpoint: GET /events?series_ticker=X&limit=100 (not /event/series/X/events)
- Market object has floor_strike, cap_strike, strike_type, yes_bid_dollars, yes_ask_dollars as strings
- Event date parsed from ticker suffix (e.g., KXHIGHLAX-26JUL06 = 2026-07-06)

### Result
Live scan at 2026-07-06 05:19 UTC:

| City | GFS | mu_k | Disc | Action |
|------|-----|------|------|--------|
| KATL | 86.2F | 90.8F | -4.56F | Buy YES 89-90F (cool) |
| KDCA | 93.6F | 88.1F | +5.54F | Buy YES 88-89F (warm) |
| KLAX | 74.3F | 74.7F | -0.39F | — |
| KBOS | 74.0F | 74.0F | 0.00F | — |

**2/4 cities have actionable signals at 2.0F threshold.**

### Code / Config
- `scripts/research/live_signal_monitor.py` — daily monitor
- `scripts/research/smart_bracket_selection.py` — bracket selection analysis
- Reports: `reports/research/smart_bracket_selection/` and `reports/research/live_signal_monitor/`

---

## 2026-07-07 — GFS vs Market Cron Deployment

### Hypothesis
Deploy the existing `live_signal_monitor.py` as a daily cron job producing persistent, actionable signal logs without manual polling.

### Approach
1. Created research brief and source register at `reports/research/gfs_disagreement_deployment/` (17 sources)
2. Ran `live_signal_monitor.py` live — confirmed it works: KBOS combined signal active (-2.85F disc)
3. Created `~/.hermes/scripts/gfs_daily_signal.sh` wrapper script
4. Registered cron job via `hermes cron create`:
   - Name: `gfs-vs-market-daily-signal`
   - Schedule: `0 14 * * *` (daily 14:00 PST / 21:00 UTC)
   - Workdir: project root
   - Script: `gfs_daily_signal.sh`
   - Repeat: infinite

### Results
- **Cron job created** (id: 07d2fb1bc14f), next run: 2026-07-08T14:00 PST
- **Live scan during deployment (2026-07-08 forecast)**:
  - KBOS: GFS=75.5F, mu_k=78.4F, disc=-2.85F [COMBINED SIGNAL — Buy YES 76-77F cool]
  - KATL: GFS=92.2F, mu_k=93.3F, disc=-1.07F (sub-threshold)
  - KDCA: GFS=85.1F, mu_k=84.0F, disc=+1.13F (sub-threshold)
  - KLAX: GFS=75.4F, mu_k=75.4F, disc=0.00F (no signal)
- Output saved to `reports/research/live_signal_monitor/signal_20260707_1731.json`
- Updated LOOP_STATE.md and NEXT_ACTIONS.md

### Interpretation
The cron deployment is complete. The signal is alive — KBOS shows a combined actionable signal on deployment day. The cron will produce daily snapshots automatically. After 30 days, compare signal frequency and direction accuracy against actual settled temperatures to validate signal persistence.

### Key Risk
No delivery notification yet. Signal data is saved to disk but not pushed to user unless the user checks the output file. Future enhancement: add Telegram/Discord delivery for actionable signals.

### Code / Config
- `~/.hermes/scripts/gfs_daily_signal.sh` — cron wrapper
- Hermes cron job: `gfs-vs-market-daily-signal` (id: 07d2fb1bc14f)
- Reports: `reports/research/gfs_disagreement_deployment/research_brief.md`, `source_register.md`
