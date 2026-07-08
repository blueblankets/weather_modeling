# Experiment Log: Market Making

## 2026-07-06 — Live Order Book Analysis Tools Built

### Approach
1. Built `scripts/research/market_making_orderbook.py`:
   - Scans N series for open events, fetches order books for all brackets
   - Computes spread, depth, maker/taker viability per bracket
   - Continuous collection mode (`--collect N`) for time-series snapshots
   - Historical spread dynamics analysis (`--analyse`) using 1-min data (19 cities)

2. Built `scripts/research/market_making_depth_analysis.py`:
   - Full depth analysis: level counts, size concentration, slippage to N contracts
   - Maker strategy modeling: gross + rebate - exit fee per contract
   - Capacity estimation: max position at best bid based on bid/ask depth
   - Single bracket deep-dive with full order book visualization
   - Historical spread regression (hour, midpoint, volume)

### Key Discovery
The Kalshi public API provides FULL order book depth (`/markets/{ticker}/orderbook`, no auth).
Prior assumption that bid/ask sizes weren't available was incorrect.

### Live Order Book Scan (6 significant cities, 72 brackets)
- Maker-viable brackets: 72/72 (100%)
- Maker net profit range: 0.23c to 7.34c per contract
- Max position at best bid: 0-521 contracts (liquidity-limited)
- Median spread: 100 bps (universal)
- Total theoretical profit: ~$1,947 across all scanned brackets

### Historical Spread Dynamics (19 cities, 200K rows each)
- Median spread: 100 bps across ALL cities
- Tightest: LAX (187 bps mean), MIA (204), DEN (206)
- Widest: SFO (498 bps mean), SEA (457), DC (433), NOLA (395)
- Best hours: UTC 0-4 (US overnight)
- Worst hours: UTC 14-22 (US afternoon)

## 2026-07-06 — Spread Capture Simulation Built

### Approach
- Used 1-min KXHIGH data for LAX, CHI, NY (500K rows each)
- Simulated bid→ask flip (buy at bid close, sell at ask close, net of fees)
- Analyzed spread distribution by city, time, midpoint, volume
- Compared taker vs maker execution models

### Results
- Median 100 bps universal spread
- Maker strategy viable on all brackets; taker only on wide spreads
- LAX tightest, SFO widest
- Best hours UTC 0-4
- Spread widest at midpoints 50-70c

### Key Insight
The maker approach is structurally viable. Even conservative modeling (capture 1/3 of spread, 60% fill rate) shows positive expected value. The edge comes from the combination of maker rebate + narrowing spreads as settlement approaches.

## 2026-07-06 — Live Market Making Simulator (Next)

### Plan
Build a simulator that:
1. Queries live API for open events and order books
2. Posts virtual limit orders at strategic prices (1 tick inside the spread)
3. Re-queries after variable delay (30s-5min) to check fill status
4. Compares spread capture vs carry-to-settlement simulated PnL
5. Models multi-bracket simultaneous quoting

## 2026-07-06 — KXHIGH Fill Probability Model Completed

### Approach
1. Built `scripts/research/kxhigh_fill_tracker.py`:
   - Generalized from LOWT fill tracker, targets KXHIGH series for our 4 focus cities (ATL, BOS, DC, LAX)
   - Same virtual limit order methodology: entry at bid+1tick, re-query after delay, check fill status
   - Customized for KXHIGH's tighter spreads with `MIN_SPREAD_BPS = 20` threshold
   - Configurable delay (default 60s for fast-moving KXHIGH), rounds, size

2. Ran 15 rounds × 60s delay = 15 minutes of continuous collection
   - 4 KXHIGH cities, ~12 brackets per snapshot
   - 43 fill checks, 7 fills observed

### Results

**Fill Probability (within 60 seconds):**
- Overall fill rate: 16.3% (7/43)
- LAX: 25.0% — best KXHIGH city
- BOS: 22.2% — solid
- ATL: 14.3% — moderate
- DC: 0.0% — no viable bracket entries at all

**Critical Structural Discovery: 100bps Barrier**
~70-75% of KXHIGH brackets have exactly 100bps spread. At this width:
- bid+1tick == ask-1tick when mid ~0.50
- No room for inside-spread price improvement
- Maker entry must match best bid (no edge from rebate alone)

**Inside-Spread vs Carry-to-Settlement (KXHIGH):**
- Inside-spread: +$2.08 total, +$0.0462 mean, 55.6% win rate
- Carry-to-settlement: -$40.41 total, -$0.1497 mean, 0.0% win rate

### Key Insights
1. KXHIGH maker strategy is structurally limited by the 100bps spread floor
2. Where it works (200+bps brackets), fill rates are comparable to LOWT
3. Carry-to-settlement is NEVER profitable on either market
4. LAX remains the best city for maker fills across both markets
5. Inside-spread PnL is much thinner on KXHIGH: +$0.046 vs +$0.425 on LOWT

### Data Saved
- `scripts/research/kxhigh_fill_tracker.py` — New KXHIGH fill tracking tool
- `data/market_making/kxhigh_fill_tracking_20260706_061106.csv` — 43 fill check rows
- `data/market_making/kxhigh_fill_analysis_summary_20260706_061106.json` — aggregated summary

### Approach
1. Built `scripts/research/lowt_fill_tracker.py`:
   - Continuous depth collection on KXLOWTLAX/CHI/SFO (3 cities)
   - Virtual limit orders at bid+1tick (maker entry)
   - Re-query after 120s delay, check fill status (level crossed/disappeared)
   - Accumulate per-bracket fill probability statistics
   - Also compute carry-to-settlement PnL for comparison

2. Ran 15 rounds × 120s delay = 30 minutes of continuous collection
   - 3 LOWT cities, ~20 brackets per round
   - 136 fill checks across all rounds

### Results

**Fill Probability (within 2 minutes):**
- Overall fill rate: 19.9% (27/136)
- LAX: 25.0% — best city for fills
- CHI: 20.8% — solid
- SFO: 9.4% — worst, likely due to wider/lower-liquidity brackets

**Fill Rate by Spread Tier:**
- 0-300bps: 8.7% — too tight, low fill probability
- 301-500bps: 19.2% — decent
- 501-1000bps: 38.9% — GOLDILOCKS zone, best fill rate
- 1000+bps: 14.3% — very wide, fills rare

**Inside-Spread vs Carry-to-Settlement:**
- Inside-spread (maker→taker): +$62.49 total, +$0.4251 mean, 82.3% win rate
- Carry-to-settlement (taker→hold): -$79.17 total, -$0.2622 mean, 0.0% win rate

### Key Insights
1. Inside-spread maker strategy validated: ~20% fill rate within 2 min, 82%+ positive PnL
2. Carry-to-settlement is NEVER profitable on LOWT — mid always below ask
3. Best fill rates at 500-1000bps spreads (39% vs 9% at tight spreads)
4. LAX best city for fills, SFO worst
5. All fills were "likely_full" (bid crossed or level disappeared from book) — no partials detected

### Data Saved
- `data/market_making/fill_tracking_20260706_045405.csv` — 136 fill check rows
- `data/market_making/fill_analysis_summary_20260706_045405.json` — aggregated summary
- `scripts/research/lowt_fill_tracker.py` — the collection + analysis tool

### Next Steps
1. Test fill probability at different delays (30s, 60s, 300s) to build fill-vs-time curve
2. Model adverse selection risk
3. Extend to KXHIGH (tighter spreads)
4. Add spread forecasting to time entries

## 2026-07-07 — Spread Forecasting Model (NEXT_ACTIONS.md #2) Completed

### Objective
Build a classification model predicting which KXHIGH brackets will have maker-viable spreads (>$0.02), using only existing 1-minute merged data — no new data collection.

### Approach...

### Objective
Build a classification model predicting which KXHIGH brackets will have maker-viable spreads (>$0.02), using only existing 1-minute merged data — no new data collection.

### Approach
1. Loaded 1-minute merged data for 7 liquid cities (LAX, PHX, MIA, ATL, NYC, CHI, HOU)
2. Filtered to active quotes with midpoints in [0.2, 0.8] (the price region where market making is practical)
3. Target: binary — spread > $0.02 (at least 1 tick of inside room)
4. Features: 20 features including lagged spread, rolling 30m spread, hour-of-day features, midpoint, volume, ensemble spread, individual model temps, strike type, days-to-settlement
5. Models: Logistic regression (interpretable) + LightGBM (non-linear)
6. Validation: Temporal 70/30 split by event date, walk-forward (14-day train, 5-day test), cross-city generalization (train 5 cities, test 14 held-out)

### Results

| Metric | LogReg | GBT |
|--------|--------|-----|
| Mean AUC (7 cities) | 0.880 | 0.905 |
| AUC range | 0.838-0.923 | 0.854-0.948 |
| Mean F1 | 0.806 | 0.882 |
| Cross-city AUC (14 held-out) | 0.871-0.945 | — |
| Walk-forward AUC | 0.848-0.868 | — |

### Key Findings

1. **Strong predictive power**: AUC > 0.85 across all tested cities
2. **Spread persistence dominates**: spread_lag1 is the #1 feature (mean coefficient +4.18, 100% same sign across all cities)
3. **Ensemble spread is NOT useful**: Weak, direction-inconsistent — contradicts the hypothesis that "model disagreement = market uncertainty = wider spreads"
4. **Other strong features**: rolling 30m spread, midpoint level, hour-of-day, volume
5. **Excellent generalization**: A model trained on 5 cities works on 14 held-out cities with AUC 0.871-0.945

### Practical Implications

The model confirms that spread state is highly predictable from simple features. In a live system, a logistic regression (20 features, <1MB) can act as a pre-scan filter:
- Skip brackets where last spread ≤ $0.02 (since spread is highly persistent)
- Prioritize brackets with recently observed wide spreads
- Re-scan brackets that the model predicts as likely to have widened

### Artifacts Created
- `scripts/research/spread_forecast_model.py` — Full model pipeline (training, walk-forward, cross-city test, report generation)
- `reports/research/spread_forecasting/research_brief.md` — 15 sources, full brief with falsification
- `reports/research/spread_forecasting/source_register.md` — 15 categorized sources
- `reports/research/spread_forecasting/model_results.md` — Full results report
- `reports/research/spread_forecasting/model_results.json` — Machine-readable results

### Status
Phase 4 sub-task "spread forecasting" is COMPLETE. Queue for Phase 5 (live tiny) once GCP VM data collection completes.

## 2026-07-08 — KXHIGH Historical Adverse Selection Analysis (New Direction) — COMPLETED

### Objective
Test whether KXHIGH maker limit order fills systematically suffer from adverse selection, using the full 1-minute merged OHLC dataset across ALL 13 gate-passing cities.

### Approach
1. Loaded 1-minute merged OHLC data for all 13 gate-passing cities (LAX, MIA, ATL, BOS, HOU, NYC, DC, SFO, PHX, SEA, PHL, CHI, DEN)
2. For each 1-min candle with spread >$0.03, simulated maker buy at bid_open+1tick and maker sell at ask_open-1tick
3. Used bid_high/ask_low touch detection to determine fills (more realistic than close-based detection)
4. Measured adverse selection as midpoint change 5min post-fill < -$0.005 (1 tick)
5. Aggregated by city, spread tier, hour, model-update proximity
6. Tested 5 falsification criteria

### Results
- 179,074 simulated maker order attempts across ALL 13 cities
- 81,214 fills (45.4% fill rate)
- **Only 7.5% of fills show adverse midpoint movement**
- Mean adv_5min: -$0.0001 (essentially zero)
- **Net PnL: +$0.0419/trade, 92.7% positive**
- Buy/sell symmetric: 7.4% vs 7.5% adverse
- Model update windows SAFE: 7.3% adverse vs 7.5% non-update
- KLAX worst city: 10.4% adverse; KDCA/KSEA best: 5.8%
- All 5 falsification criteria PASSED

### Key Findings
1. **Adverse selection concern resolved** — 7.5% is far below the 40% threshold
2. **Informed trading at model updates is economically negligible** — confirmed forecast-assimilation finding
3. **KKHIGH inside-spread market making is viable** — the 100bps spread barrier is now the binding constraint, not adverse selection

### Artifacts Created
- Brief: `reports/research/kxhigh_adverse_selection_historical/research_brief.md` (18 sources)
- Source register: `reports/research/kxhigh_adverse_selection_historical/source_register.md` (18 sources)
- Analysis report: `reports/research/kxhigh_adverse_selection_historical/analysis_report.md`
- Script: `scripts/research/kxhigh_adverse_selection_historical.py`
- Full results: `reports/research/kxhigh_adverse_selection_historical/adverse_selection_results.csv`
- Per-city results: `reports/research/kxhigh_adverse_selection_historical/per_city_adverse_selection.csv`

### Status
Phase 1 (Historical Validation) of market making strategy is COMPLETE. Phase 2 (Live Tiny) is the next step.
