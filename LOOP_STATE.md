## Loop State

**Date**: 2026-07-13 (H9: Observation-to-Settlement Nowcast — HYPOTHESIS CONFIRMED)

## Loop Control Guardrail
Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved)

### Completed Work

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
- `reports/research/h9_observation_nowcast/research_brief.md` — 17 sources
- `reports/research/h9_observation_nowcast/source_register.md` — 17 sources
- `reports/research/h9_observation_nowcast/analysis_report.md` — Full analysis
- `reports/research/h9_observation_nowcast/h9_trades.csv` — 93 trade records
- `reports/research/h9_observation_nowcast/h9_nowcast_dataset.csv` — 27,393 nowcast evaluation records
- `reports/research/h9_observation_nowcast/h9_results_summary.json` — Full results JSON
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
- `reports/research/marginal_ev_persistence/research_brief.md` — 23 sources
- `reports/research/marginal_ev_persistence/source_register.md` — 23 sources
- `reports/research/marginal_ev_persistence/analysis_report.md` — Full analysis
- `reports/research/marginal_ev_persistence/deep_diagnostic.md` — Maker/taker, decay, city analysis
- `reports/research/marginal_ev_persistence/pnl_impact_estimates.md` — Dollar PnL impact
- `reports/research/marginal_ev_persistence/checkpoint_ev.csv` — 4002 checkpoint-priced rows
- `reports/research/marginal_ev_persistence/summary_results.json` — Summary stats JSON
- `reports/research/marginal_ev_persistence/deep_diagnostic_results.json` — Deep diagnostic JSON
- `reports/research/marginal_ev_persistence/pnl_estimates.json` — PnL estimates JSON
- `scripts/research/marginal_ev_persistence.py` — Main analysis script
- `scripts/research/marginal_ev_persistence_deep.py` — Deep diagnostic script
- `scripts/research/marginal_ev_pnl_estimate.py` — PnL impact script

### v146: Mid-Day Momentum Convergence-Riding — STATISTICALLY SIGNIFICANT, SMALL EDGE (New Direction)
**[COMPLETED 2026-07-12]** Tested whether mid-day price momentum identifies winning bracket at T-9h. $33.10 PnL on 2,973 trades, 76.6% WR, 18 cities. All C1-C5 pass. Per-trade edge only 1.1¢.

#### Key findings
1. **Statistically significant signal**: $33.10 PnL on 2,973 trades (18 cities), 76.6% WR. p=0.0000 binomial. All 18 cities pass per-city binomial test (p<0.001).
2. **But per-trade edge is tiny**: 1.1¢/trade (midpoint fill), 0.6¢/trade (worst-case). Compare to T-24h pipeline at ~21¢/trade.
3. **Only T-9h works**: T-12h too early (52% WR), T-6h too late (winner too expensive at 94¢ avg entry price).
4. **Fee/pass plays**: `biggest_increase` strategy. Buy bracket with largest price increase between T-24h and T-9h, enter at T-9h.
5. **Paradox**: High momentum (30%+) yields higher WR (88-95%) but negative PnL — the entry price is already too high. Sweet spot is medium momentum (10-30%), WR ~60-70%, entry at 30-50¢.
6. **The strategy does NOT solve intraday EV extension at meaningful scale.** Edge is too small for capital-efficient trading.

#### Falsification Check
- C1 total PnL > 0: **PASS** — $33.10 net
- C2 ≥60% cities profitable: **PASS** — 14/18 = 77.8%
- C3 max concentration < 30%: **PASS** — KDEN 22.8%
- C4 reversed signals: **PASS** — -$33.10
- C4 shuffled labels: **PASS** — p=0.0000
- C5 fee sensitivity: **PASS** — profitable at 200% fees

#### Files produced
- `reports/research/settlement_time_convergence/research_brief.md` — 15 sources
- `reports/research/settlement_time_convergence/source_register.md` — 25 sources
- `reports/research/settlement_time_convergence/analysis_report.md` — Full analysis
- `reports/research/settlement_time_convergence/midday_convergence_results.json` — v1 results
- `reports/research/settlement_time_convergence/midday_convergence_v2_results.json` — v2 results
- `reports/research/settlement_time_convergence/midday_convergence_v2_trades.csv` — v2 trades
- `reports/research/settlement_time_convergence/midday_momentum_v2_results.json` — momentum results
- `reports/research/settlement_time_convergence/midday_momentum_final_results.json` — final results
- `scripts/research/midday_convergence_analysis.py` — v1 analysis
- `scripts/research/midday_convergence_analysis_v2.py` — v2 ensemble-based analysis
- `scripts/research/midday_momentum_analysis.py` — momentum analysis
- `scripts/research/midday_momentum_v2.py` — v2 momentum analysis
- `scripts/research/midday_momentum_final.py` — final momentum analysis

### v145: Intraday Model-Update Price Adjustment — FALSIFIED (2026-07-12)
...
(Other completed work unchanged from 2026-07-12 — see prior LOOP_STATE for full details)

## Next Actions
1. **H9: Observation-to-Settlement Nowcast — CONFIRMED (2026-07-13).** First intraday hypothesis to pass all 5 falsification criteria. $16.46 on 93 test trades, 17.7¢ per trade. Natural overlay to T-24h pipeline. Next step: integrate as intraday secondary entry.
2. **H6: Marginal EV Persistence — CONFIRMED (2026-07-13).** All 4 accessible checkpoints show positive marginal EV. Adding a second unit at best checkpoint doubles pipeline PnL. Next operational step: implement T-18h add policy in the pipeline.
3. **H2 ASOS Observation Lag — FALSIFIED (2026-07-12).** Do NOT revisit H2 for core KXHIGH cities.
4. **Prepare for paper trading discussion** — Pipeline now passes all 5 falsification criteria. Two intraday enhancements confirmed (H6 + H9). Requires user authorization.
5. **Deploy ACIS collector as cron** — Keep ACIS data updated weekly.
6. **Remaining untested intraday directions:**
   - H7 (real-fill execution gate), H8 (forecast-publication latency), H10 (cross-bracket distribution), H11 (order-flow state)
   - H9 can be combined with H6 (marginal EV persistence) to create a comprehensive intraday entry policy
7. **Market making Phase 2 live tiny** — Deployment-ready, awaiting user auth.
