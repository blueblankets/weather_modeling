# Loop State

**Date**: 2026-07-12 (v137: Volume Tiebreaker Overlay — NOT CONFIRMED)

## Loop Control Guardrail
Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved)

## Completed Work

### v136: Delta_mu Fusion Overlay Test + C5 Fee Sensitivity (New Direction)
**[COMPLETED 2026-07-11]** Tested whether the v111 multi-signal delta_mu fusion ($+99 standalone PnL) adds value as a Kelly-style overlay on the full unified EV pipeline (v135, $118.66). **HYPOTHESIS NOT CONFIRMED — overlay destroys PnL (-$26.94, -22.7%).**

**C5 Fee Sensitivity: CONFIRMED PASS** — pipeline profitable at all ±20% fee variations. Closes deferred gate from v135.

#### Key findings
1. **Delta_mu model has deceptive in-sample accuracy** (90%+ DirAcc on training series) but this is a persistence artifact from temporal autocorrelation of ensemble errors. On OOS trade events, alignment with trade direction is 48.3% (near-random).
2. **Overlay destroys value** regardless of threshold: Kelly overlay (-$26.94), conservative overlay (-$25.60).
3. **Aligned vs misaligned PnL difference is tiny** ($0.276/trade vs $0.218/trade) — not enough to justify skipping 99 trades.
4. **Delta_mu fusion is NOT additive to the unified pipeline.** The pipeline's rolling ECDF + subset selection already captures whatever delta_mu signal exists.
5. **C5 PASS**: All fee levels profitable. Pipeline is robust to ±20% fee variation.

#### Root cause analysis
The delta_mu overlay fails because its signal is not orthogonal to the pipeline's bracket selection. The pipeline's rolling ECDF already captures market temperature error through its bracket-level P(hit) estimates. The "error persistence" features used for delta_mu prediction (lagged ensemble errors, rolling MAE) are observable to the market at T-24h and are already incorporated into prices. The overlay's 48.3% OOS alignment is indistinguishable from random.

#### Files produced
- `scripts/research/delta_mu_overlay_unified_pipeline.py` — 650-line analysis script
- `reports/research/delta_mu_overlay_unified_pipeline/research_brief.md` — Research brief (20 sources)
- `reports/research/delta_mu_overlay_unified_pipeline/source_register.md` — Source register (20 sources)
- `reports/research/delta_mu_overlay_unified_pipeline/analysis_report.md` — Full report
- `reports/research/delta_mu_overlay_unified_pipeline/results.json` — Summary results
- `reports/research/delta_mu_overlay_unified_pipeline/trades_with_delta_mu_pred.csv` — Trade-level predictions
- `strategies/weather_modeling/unified_ev_pipeline/status.md` — Updated (C5 confirmed PASS)

### v137: Volume Tiebreaker Overlay on Unified EV Pipeline (New Direction)
**[COMPLETED 2026-07-12]** Tested whether the validated buy_highest_vol signal ($+96.99 standalone) adds value as a disagreement-add overlay on the unified EV pipeline (v135, $118.66). **HYPOTHESIS NOT CONFIRMED — 2/5 criteria pass. Overlay destroys PnL (-$25.00, -21.1%).**

#### Key findings
1. **Overlap 26.8%** — signals are orthogonal but disagreement PnL is **negative** (-$0.08/trade), reversing the prior fusion study finding (+$0.12/trade on older pipeline)
2. **Volume-on-agreement IS profitable** (+$0.15/trade) but not additive — EV already trades these brackets
3. **Only 2/6 cities positive** (KSFO +$2.00, KHOU +$1.53)
4. **Placebo strongly passes** (p=0.9962) — negative PnL is significantly worse than random, confirming genuine harm
5. **Volume-only events** (EV had no trades): 1,749 events, +$105.47 — genuine additive value but not an "overlay" (EV intentionally skipped these events)

#### Root cause analysis
The unified pipeline's ECDF selection is smarter than the older Gaussian CDF pipeline. When it skips the volume bracket, it's because that bracket has negative expected value. The ECDF improvement (v119, +$59.64) captured the same bracket-selection edge that volume was providing on the older pipeline — volume signal is no longer orthogonal to the improved pipeline.

#### Comparison to delta_mu overlay (v136)
| Dimension | Delta_mu (v136) | Volume (v137) |
|-----------|:---------------:|:-------------:|
| Best combined | $91.72 | $93.66 |
| Delta | -$26.94 | -$25.00 |
| Standalone signal | +$99 (v111 fusion) | +$96.99 (core 13) |

Both overlays fail in remarkably similar magnitude. The unified pipeline captures all available signal.

#### Files produced
- `scripts/research/volume_tiebreaker_overlay.py` — Analysis script
- `reports/research/volume_tiebreaker_overlay/research_brief.md` — Research brief (20 sources)
- `reports/research/volume_tiebreaker_overlay/source_register.md` — Source register (20 sources)
- `reports/research/volume_tiebreaker_overlay/analysis_report.md` — Full report
- `reports/research/volume_tiebreaker_overlay/overlay_analysis.csv` — 418 events with overlap
- `reports/research/volume_tiebreaker_overlay/per_city_results.csv` — Per-city stats
- `reports/research/volume_tiebreaker_overlay/summary_results.json` — JSON summary

- **Full stack PnL**: $118.66 (644 trades, 35.6% WR, 13/13 cities profitable)
- **Baseline (v119)**: $103.87 (782 trades, 24.6% WR, 12/12 profitable)
- **C1 (paired permutation)**: PASS — p=0.0000, full stack > baseline on 90 common events
- **C2 (city generality)**: PASS — 13/13 = 100% profitable
- **C3 (concentration)**: PASS — max 24.9% (KSEA)
- **C4 (placebos)**: PARTIAL — reversed signals PASS, shuffled labels PASS. Random outcomes p=0.072 (CLOSE, does not pass at 0.05 threshold)
- **C5 (fee sensitivity)**: DEFERRED

#### Key findings
1. **Integration is sound** — all six improvements stack without interference. Combined PnL ($118.66) > baseline ($103.87).
2. **Marginal improvement is modest** (+$14.79, +14.2%) — the individual improvements overlap more than expected when combined.
3. **Random-outcomes placebo p=0.072** — the edge exists (passes reversed signals and shuffled labels strongly) but is moderate relative to outcome noise.
4. **Non-core cities contribute** across all 7 but at lower volume (140-181 training days each). KAUS leads ($3.18, 54 trades).
5. **Breakout cities**: KPHX 63.2% WR, KSEA 55.9% WR, KLAX 45.7% WR.
6. **7 core cities missing** due to ECMWF data sparsity (data starts later for KATL, KBOS, KDCA, KNYC, KDEN, KPHL, KORD).

#### Root cause analysis
The full-stack integration shows the pipeline is structurally sound but the marginal benefit of stacking all improvements is modest relative to the baseline. This is expected: each improvement targets a different part of the pipeline (feature selection, training window, probability model, execution price), but the signal-to-noise ratio in the common events is limited. The real value is operational: a single deployable pipeline with all validated improvements, ready for production use.

#### Files produced
- `scripts/research/ev_pipeline_unified.py` — 1295-line unified pipeline
- `reports/research/unified_ev_pipeline/research_brief.md` — Research brief
- `reports/research/unified_ev_pipeline/source_register.md` — 25 sources
- `reports/research/unified_ev_pipeline/analysis_report.md` — Full report
- `reports/research/unified_ev_pipeline/full_stack_trades.csv` — 644 trades
- `reports/research/unified_ev_pipeline/baseline_trades.csv` — 782 baseline trades
- `reports/research/unified_ev_pipeline/per_city_results.csv` — Per-city stats
- `reports/research/unified_ev_pipeline/summary_results.json` — JSON summary
- `reports/research/unified_ev_pipeline/placebo_results.json` — Placebo results
- `strategies/weather_modeling/unified_ev_pipeline/status.md` — Strategy status

### v134: Information-Void Market Making for KXHIGH — H4
**[COMPLETED 2026-07-11]** HYPOTHESIS CONFIRMED (4/5 criteria). Late-night (00Z-05Z, 8pm-1am ET) = $+0.06/trade with 6% adverse. Use as maker pre-filter. Does NOT solve intraday EV extension.

### v133: Intraday ML on Streaming Features — H3
**[COMPLETED 2026-07-11]** HYPOTHESIS FALSIFIED. All three intraday hypotheses (H1, H2, H3) now tested and rejected. H4 confirmed as MM-only optimization.

### Earlier cycles
v130-v132, v128-v129, v119-v127, v110-v118 — See prior LOOP_STATE for full details.

## Next Actions
1. ~~**Fee sensitivity analysis** — C5 CONFIRMED PASS (v136).~~ ✅ Done
2. **Add non-core ACIS ground truth** — improves non-core training data quality and volume.
3. ~~**Add delta_mu fusion overlay (v111)** — **NOT additive** (v136). Do not deploy.~~ ✅ Done
4. ~~**Add volume tiebreakers** (v114, $+122) — **NOT additive** (v137). Do not deploy.~~ ✅ Done
5. **Deploy rolling Ridge weekly retrain cron job** — script exists, needs scheduling.
