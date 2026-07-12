## Loop State

**Date**: 2026-07-12 (v146: Mid-Day Convergence Momentum — STATISTICALLY SIGNIFICANT, SMALL EDGE)

## Loop Control Guardrail
Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved)

||### Completed Work
||||
|||||### v145: Intraday Model-Update Price Adjustment (Model-Update Underreaction)
||||**[COMPLETED 2026-07-12]** Tested whether fresh NWP model runs (HRRR hourly daily-max, GFS/ICON ensemble hourly) produce systematic bracket price adjustments.
|||
|||#### Key findings
||1. **Phase 1 (ensemble hourly deltas)** — Mean Pearson r=0.0014. 0/6 cities show correlation. Mean direction match 0.331 (below 0.5 = anti-correlated).
||2. **Phase 2 (HRRR daily-max fresh forecasts)** — 0/13 cities show price response. Overall direction match 0.4177. HRRR deltas >10°F produce zero price adjustment.
||3. **The hypothesis is robustly FALSIFIED across all 13 core cities in both tests.**
||4. **Root cause**: Market prices are driven by trade flow, not model revaluation. HRRR/GFS/NBM data are freely available — no informational advantage. Ensemble hourly data tracks the diurnal cycle, not model updates. Brackets are discrete — a 3°F model shift may not change the probability of crossing any threshold.
||5. This closes an entire class of intraday strategies: "wait for fresh model data, then trade stale price."
||
|||#### Files produced
||- `reports/research/intraday_model_update_price_adjustment/research_brief.md` — 20 sources
||- `reports/research/intraday_model_update_price_adjustment/source_register.md` — 20 sources
||- `reports/research/intraday_model_update_price_adjustment/analysis_report.md` — Full analysis
||- `reports/research/intraday_model_update_price_adjustment/phase1_event_study_results.csv`
||- `reports/research/intraday_model_update_price_adjustment/phase1_block_test_results.csv`
||- `reports/research/intraday_model_update_price_adjustment/phase1_summary_results.json`
||- `reports/research/intraday_model_update_price_adjustment/phase2_hhrr_aligned_events.csv`
||- `reports/research/intraday_model_update_price_adjustment/phase2_summary_results.json`
||- `scripts/research/intraday_model_update_price_adjustment.py` — Phase 1 analysis
||- `scripts/research/intraday_model_update_hhrr_analysis.py` — Phase 2 analysis
|
|||||
||||### v146: Mid-Day Convergence Momentum — Intraday EV Extension via Convergence Riding (New Direction)
|||**[COMPLETED 2026-07-12]** Tested whether mid-day price momentum (largest price increase T-24h→T-9h) identifies the eventual winning bracket with sufficient edge for profitable intraday entry.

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

### v144: HRRR Integration for Non-Core KXHIGH Cities (New Direction)
||**[COMPLETED 2026-07-12]** Collected HRRR daily max data for 7 non-core cities (6,461 records).
||Tested 3-model (GFS+ICON+HRRR) vs 2-model (GFS+ICON) rolling Ridge ensemble.
||
||#### Key findings
||1. **HRRR improves MAE for 5/7 non-core cities** — KSAT +12.5%, KLAS +10.9%, KOKC +5.2%, KAUS +2.1%, KMSP +2.2%. KDFW (-2.2%) and KMSY (-1.1%) degrade slightly.
||2. **HRRR reduces sigma for ALL 7 cities** — mean sigma reduction 0.24°F.
||3. **PnL does NOT improve** despite MAE improvement — non-core PnL $41.66 vs v143 $51.47.
||4. Root cause: bracket selection shifts with 3-model predictions, and isotonic calibrators trained on 2-model data don't transfer optimally.
||5. **All 5 falsification criteria PASS** — pipeline remains fully validated.
||
||#### Recommendation
||Reverted to 2-model (GFS+ICON) for non-core cities. HRRR code path kept for future re-evaluation.
||HRRR collection scripts and analysis are durable research artifacts.
||
||#### Files produced
||- `reports/research/hrrr_noncore_integration/` — Full research directory with brief, source register, analysis report, data
||- `scripts/research/hrrr_noncore_collect.py` — HRRR data collection for 7 non-core cities
||- `scripts/research/hrrr_noncore_integration.py` — Ensemble comparison (MAE + gate)
||- `scripts/research/hrrr_noncore_final_comparison.py` — Fixed-coefficient comparison
||- `scripts/research/hrrr_noncore_ev_test.py` — Standalone EV pipeline test
||
|||### v143: Fee Sensitivity Test — C5 PASSES — Full Pipeline Validation Complete
|||**[COMPLETED 2026-07-12]** Closed the last deferred falsification gate. All ±20% fee variation levels profitable.
|||
|||#### Key findings
|||1. **C5 PASSES** — All fee levels profitable ($156.41 to $157.16). Fee sensitivity slope: +$1.87 per 100% fee change.
|||2. **Taker execution at baseline: $134.99** — Still profitable even worst-case.
|||3. **All 5 falsification criteria now pass** — pipeline is fully statistically validated.
|||
|||#### Falsification Check
|||- C1 paired permutation: **PASS** — p=0.0000
|||- C2 city generality: **PASS** — 13/13 = 100%
|||- C3 concentration: **PASS** — max 19.2%
|||- C4 all placebos: **ALL PASS** — reversed signals, shuffled labels, random outcomes, shifted dates
|||- C5 fee sensitivity: **PASS** — all ±20% levels profitable
|||
|||#### Files produced / updated
|||- `scripts/research/fee_sensitivity_test.py` — Fee sensitivity test script
|||- `reports/research/unified_ev_pipeline/research_brief_c5_fee_sensitivity.md` — 10 sources
|||- `reports/research/unified_ev_pipeline/fee_sensitivity_results.json` — C5 results
|||- `reports/research/unified_ev_pipeline/fee_sensitivity_report.md` — C5 report
|||- `reports/research/unified_ev_pipeline/analysis_report.md` — Updated (C5 now PASS)
|||- `strategies/weather_modeling/unified_ev_pipeline/status.md` — Updated
|||- `strategies/weather_modeling/unified_ev_pipeline/experiment_log.md` — Updated
||
|||### v142: Non-Core Probability Calibration — ALL PLACEBOS PASS
|||**[COMPLETED 2026-07-12]** Applied global isotonic regression calibration to non-core Gaussian CDF p_hit values. **All falsification criteria pass for the first time.**
|||
|||#### Key findings
|||1. **Calibration gap reduced from +0.131 to +0.004** — non-core calibrated p_hit (0.268) now matches actual WR (0.264).
|||2. **Random-outcomes placebo FIXED** — p=0.0000 (was p=1.0000 in v141). All 4 placebos pass.
|||3. **$156.77 PnL**, 747 trades, 37.9% WR, 13/13 cities profitable. PnL reduced -10.4% from v141 due to more conservative p_hit.
|||4. **Training on pipeline's own selected trades is essential** — previous attempts using all-bracket or synthetic-bracket training failed.
|||5. **Core cities unaffected** — 425 trades, $105.30 PnL (unchanged).
|||
|||#### Files produced / updated
|||- `scripts/research/ev_pipeline_unified.py` — Calibration module + two-pass main
|||- `reports/research/unified_ev_pipeline/research_brief_calibration_fix.md` — 15 sources
|||- `reports/research/unified_ev_pipeline/source_register_calibration_fix.md` — 15 sources
|||- `reports/research/unified_ev_pipeline/analysis_report.md` — Updated with calibration results
|||- `reports/research/unified_ev_pipeline/full_stack_trades.csv` — 747 calibrated trades
|||- `strategies/weather_modeling/unified_ev_pipeline/status.md` — Updated
|||- `strategies/weather_modeling/unified_ev_pipeline/experiment_log.md` — Updated

(Previous cycles v141-v134 unchanged — see prior LOOP_STATE for full details.)

|||## Next Actions
|||1. **v146: Mid-Day Convergence Momentum — STATISTICALLY SIGNIFICANT, SMALL EDGE (1.1¢/trade).** Does NOT solve intraday EV extension at scale. The T-9h momentum signal is real (all C1-C5 pass) but too small for capital-efficient use.
|||2. **Prepare for paper trading discussion** — Pipeline now passes all 5 falsification criteria. Requires user authorization.
|||3. **Deploy ACIS collector as cron** — Keep ACIS data updated weekly.
|||4. **Remaining untested intraday directions**:
|||   - Revisit H2 (METAR spike trading) with proper 1-5 minute ASOS/IEM data instead of hourly IFS proxy — **this is the highest-remaining-intraday priority**
|||   - Cross-bracket relative-value arbitrage
|||5. **Market making Phase 2 live tiny** — Deployment-ready, awaiting user auth.
|||6. **KXRAIN direction**: Do NOT pursue monthly EV pipeline. CLI vs ICAO resolved.
