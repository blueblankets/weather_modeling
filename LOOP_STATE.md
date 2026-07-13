## Loop State

**Date**: 2026-07-12 (H11: Order-Flow State Prediction — HYPOTHESIS NOT CONFIRMED)

## Loop Control Guardrail
Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved)

### Completed Work

### H11: Order-Flow State Prediction — HYPOTHESIS NOT CONFIRMED (New Direction)
**[COMPLETED 2026-07-12]** Tested whether microstructure features (spread dynamics, bid-ask imbalance, volume anomalies) from 1-minute KXHIGH bracket candles predict 5-minute price direction. Spread compression IS statistically predictive (13/19 cities show compression→positive return, 9/19 significant at p<0.05; 18/19 show expansion→negative return relative to baseline). But the signal is consumed by the spread: 0/19 cities positive PnL, -$14,195.78 total across 299,543 trades.

#### Key findings
1. **Spread dynamics predict direction** — compression signals positive 5-min return (mean +1.69% vs +1.29% baseline). Expansion signals below-baseline returns. Statistically validated across 9-12/19 cities.
2. **BUT spread cost dominates** — 0/19 cities profitable. Per-trade loss -$0.0474. Typical KXHIGH spread (2-3¢) is 5-7× larger than the directional advantage (~$0.002 per trade).
3. **Bid-ask imbalance is uninformative** — KXHIGH prices drift upward during the day, making "bid rises more than ask" nearly universal. Zero sell signals generated.
4. **Volume features are degenerate** — 70-90% of 1-minute candles have zero trade volume. Volume anomaly features are uninformative in thin KXHIGH markets.
5. **Root cause**: Microstructure signal exists (directional prediction works) but is too weak to overcome the spread in KXHIGH. Would require maker execution to capture.

#### Files produced
- `reports/research/h11_order_flow_state_prediction/research_brief.md` — 18 sources
- `reports/research/h11_order_flow_state_prediction/source_register.md` — 18 sources
- `reports/research/h11_order_flow_state_prediction/analysis_report.md` — Full analysis
- `reports/research/h11_order_flow_state_prediction/h11_results_summary.json` — Full results JSON
- `scripts/research/h11_order_flow_state_prediction.py` — Analysis script

### H9: Observation-to-Settlement Nowcast — HYPOTHESIS CONFIRMED (New Direction)
**[COMPLETED 2026-07-13]** Tested whether a nowcast combining ASOS 1-minute observations (max-so-far) + ensemble mean forecast beats the market-implied bracket probability at intraday checkpoints (T-12h to T-3h). All 5 falsification criteria PASS. $16.46 PnL on 93 trades (Apr-Jun 2026 test set), 9/11 cities positive, per-trade edge 17.7¢. The first intraday hypothesis to pass all 5 falsification criteria for KXHIGH.

#### Key findings
1. **All 5 falsification criteria pass** — F1 (nowcast MAE < ensemble at 3/4 checkpoints), F2 (positive median EV at T-9h, 7/10 cities), F3 (83.3% T-6h events improvable), F4 (permutation p=0.0000), F5 (9/11 cities positive).
2. **Nowcast MAE beats stale ensemble**: At T-12h: 5.48 vs 6.87°F (+1.39°F); at T-6h: 2.34 vs 3.21°F (+0.87°F); at T-3h: 2.21 vs 8.17°F (+5.96°F).
3. **Per-trade edge**: 17.7¢ (taker), comparable to T-24h pipeline's ~21¢.
4. **T-12h dominates trade count**: 54/93 trades (58%) from the earliest checkpoint.
5. **Conservative margin (3°F)**: Only trade when nowcast says >=3°F above bracket boundary. This gives high win rate (66.7%) but low trade frequency (~3/month/city).
6. **Natural overlay to T-24h pipeline**: Can be added as an intraday secondary entry without new data infrastructure.

#### Files produced
- `reports/research/h9_observation_nowcast/` — Full research directory
- `scripts/research/h9_observation_nowcast.py` — Main analysis script

### H6: Marginal EV Persistence — HYPOTHESIS CONFIRMED (New Direction)
**[COMPLETED 2026-07-13]** Tested whether the T-24h pipeline's chosen bracket retains positive marginal EV at intraday checkpoints (T-23, T-22, T-18, T-12, T-9, T-6). Used the same 667 pipeline trades and 1-minute Kalshi data across 12 cities (San Antonio 1-min data unavailable).

#### Key findings
1. **All 4 checkpoints with data show positive median EV** — T-18h (+0.073¢ taker), T-12h (+0.061¢), T-9h (+0.061¢), T-6h (+0.049¢). The T-24h alpha persists at all accessible checkpoints.
2. **Adding a second unit at the best per-trade checkpoint DOUBLES the pipeline PnL** — combined $289.86 vs original $143.46 (102% improvement). The added checkpoint entries alone yield $146.40.
3. **T-22h and T-23h have zero price data** — markets are not liquid enough to trade so far from settlement; this is the only practical constraint on persistence.
4. **EV decays linearly with time** — slope 0.0018¢/hour closer to settlement (R²=0.92, p=0.043). The decay is slow enough that entering at T-18h still captures 83% of the T-24h per-contract PnL.
5. **Maker execution improves checkpoint EV by ~0.02¢** — from +0.049-0.073¢ (taker) to +0.074-0.093¢ (maker). Checkpoint entry via maker orders would further enhance economics.
6. **Placebo reversed signals lose money** — median reversed EV -0.049 to -0.073¢. Fee sensitivity passes.
7. **T-18h is the best checkpoint** — highest median EV (0.073¢ taker, 0.093¢ maker) and 87% positive EV rate.

#### Operational Policy
1. Enter T-24h position as currently done (full pipeline)
2. At T-18h, add a second unit if the same bracket's EV is still positive (maker or inside-spread entry)
3. At T-9h/T-6h, exit positions where EV has turned negative (majority of exit signals)
4. This policy approximately doubles the pipeline's PnL with the same forecast and bracket selection
5. No new forecast or observation data is needed — just the contemporaneous market price

#### Files produced
- `reports/research/marginal_ev_persistence/` — Full research directory
- `scripts/research/marginal_ev_persistence.py` — Main analysis
- `scripts/research/marginal_ev_persistence_deep.py` — Deep diagnostic
- `scripts/research/marginal_ev_pnl_estimate.py` — PnL impact

### v146: Mid-Day Momentum Convergence-Riding — STATISTICALLY SIGNIFICANT, SMALL EDGE (New Direction)
**[COMPLETED 2026-07-12]** Tested whether mid-day price momentum identifies winning bracket at T-9h. $33.10 PnL on 2,973 trades, 76.6% WR, 18 cities. All C1-C5 pass. Per-trade edge only 1.1¢.

### v145: Intraday Model-Update Price Adjustment — FALSIFIED (New Direction)
**[COMPLETED 2026-07-12]** Tested whether fresh NWP model runs (HRRR hourly, GFS 4x daily) produce systematic bracket price adjustments. 0/13 cities show any correlation.

## Next Actions
1. **H9: Observation-to-Settlement Nowcast — CONFIRMED.** First intraday hypothesis to pass all 5 falsification criteria. Natural overlay to T-24h pipeline.
2. **H6: Marginal EV Persistence — CONFIRMED.** All 4 accessible checkpoints show positive marginal EV. T-18h add policy.
3. **H11: Order-Flow State Prediction — FALSIFIED (2026-07-12).** Spread dynamics predict direction but signal is consumed by spread. Do NOT revisit with 1-min OHLC data. Would require depth data + maker execution (H13) to potentially monetize.
4. **H2 ASOS Observation Lag — FALSIFIED.** Do NOT revisit.
5. **Prepare for paper trading discussion** — Pipeline fully validated (all 5 criteria). Two intraday enhancements (H6+H9). Requires user authorization for deployment.
6. **Remaining untested intraday directions:**
   - H7 (real-fill execution gate)
   - H8 (forecast-publication latency with certified timestamps)
   - H10 (cross-bracket distribution checks with full book partitions)
   - H13 (fair-value-gated passive execution — microstructure monetization)
7. **Market making Phase 2 live tiny** — Deployment-ready, awaiting user auth.
