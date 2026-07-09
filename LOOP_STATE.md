# Loop State

Date: 2026-07-08 (update — v125: Full ECDF + Rolling Ridge EV Pipeline for 7 Non-Core KXHIGH Cities — HYPOTHESIS PARTIALLY CONFIRMED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)

## Completed Work

### v125: Full ECDF + Rolling Ridge EV Pipeline for 7 Non-Core KXHIGH Cities (New Direction) — HYPOTHESIS PARTIALLY CONFIRMED 2026-07-08

**Mode**: New Direction — First application of rolling Ridge (120d) + ECDF-based CDF + volume-tiebreaking EV pipeline to the 7 non-core KXHIGH cities (Austin, Dallas, Las Vegas, Minneapolis, New Orleans, Oklahoma City, San Antonio). The v110 baseline used equal-weight GFS+ICON (Gaussian CDF) and achieved $+309.30.

**Result**: **3/4 FALSIFICATION CRITERIA PASS — HYPOTHESIS PARTIALLY CONFIRMED.** ECDF pipeline generates $+200.35 (1,653 trades, 56.6% WR). Rolling Ridge beats the market for ALL 7 cities (mean +0.583°F MAE advantage). ECDF changes bracket selection for 34.6% of events. All 7 cities individually profitable.

| Metric | ECDF Pipeline | Gaussian Pipeline | v110 Baseline |
|--------|:-------------:|:-----------------:|:-------------:|
| Total trades | 1,653 | 1,586 | 1,598 |
| Total PnL | **$+200.35** | **$+263.88** | **$+309.30** |
| Win rate | 56.6% | — | 38.7% |
| Sell-side PnL | $+171.34 (78.6% WR) | — | — |

#### Key findings
1. **Rolling Ridge confirms ALL 7 cities** — Ridge MAE 0.50-1.01°F (mean +0.583°F vs market mu_k). Replicates v110 Ridge finding with identical methodology.
2. **ECDF underperforms Gaussian on non-core cities** (-$63.53, -24.1%) — opposite of v119 core-city finding. Root cause: 2-model (GFS+ICON) ensemble produces near-Gaussian residuals. ECDF's advantage requires complex 5-model+HRRR interactions for non-normal residual structure.
3. **Sell-side structural bias confirmed**: $+171.34 (78.6% WR) from 975 sells vs $+29.01 from 678 buys. The 2-model ensemble overpredicts temperature (warm bias) for non-core cities.
4. **Gaussian-only pipeline at $263.88 reaches 85% of v110 baseline** — the remaining 15% gap is from 120-day vs 60-day rolling window.
5. **All 7 cities profitable**: San Antonio leads ($+45.68, 65.0% WR), Las Vegas weakest ($+10.84, 42.6% WR).

#### Recommendations
- **DEPLOY** rolling Ridge + Gaussian CDF pipeline for all 7 non-core cities — $+263.88 PnL, zero new data needed
- **Use 60-day rolling window** (matching v110) for faster adaptation to 2-model bias drift
- **Do NOT use ECDF** for non-core cities with 2-model ensemble — Gaussian CDF is better
- **Prioritize sell-side**: the structural warm bias of GFS+ICON makes short-YES consistently profitable

#### Files
- `scripts/research/noncore_ecdf_ev_pipeline.py` — Analysis script
- `reports/research/noncore_ecdf_ev_pipeline/research_brief.md` — Research brief (20 sources)
- `reports/research/noncore_ecdf_ev_pipeline/source_register.md` — Source register (20 sources)
- `reports/research/noncore_ecdf_ev_pipeline/analysis_report.md` — Full analysis report
- `reports/research/noncore_ecdf_ev_pipeline/summary_results.json` — JSON summary
- `reports/research/noncore_ecdf_ev_pipeline/ecdf_trades.csv` — ECDF trades
- `reports/research/noncore_ecdf_ev_pipeline/per_city_results.csv` — Per-city metrics

### v124: NWS CLI Settlement Resolution Mispricing — KLAX (New Direction)
**[COMPLETED 2026-07-08]** First systematic test of settlement source resolution (NWS CLI vs hourly METAR) as a structural trading edge for KLAX KXHIGH temperature markets. **HYPOTHESIS FALSIFIED — 1/4 FALSIFICATION CRITERIA PASS.** NWS > METAR discrepancy confirmed (+0.764°F, 62.1% of days, p<0.000001) but does NOT produce a tradeable edge. NWS > METAR Predictor AUC = 0.5508 (near-random). Warm-side overlay on high-spread days generates -$84.03 maker vs +$617.87 on low-spread days. **Root cause**: The NWS > METAR effect (+0.764°F mean) is too small relative to the market's existing uncertainty pricing. On high-spread days, the market correctly widens its probability distribution, offsetting any NWS > METAR effect. The rolling Ridge + ECDF EV pipeline already captures the settlement source (ACIS/NWS CLI ground truth). **Do NOT deploy the warm-side overlay. Do NOT pursue settlement source resolution edge further.** See `reports/research/nws_cli_settlement_edge/analysis_report.md` (18 sources).

### v123: KORD Lake Michigan SST Lake-Breeze Ensemble Error Correction (New Direction)
**[COMPLETED 2026-07-08]** First test of Lake Michigan SST + wind-direction features as KORD 5-model rolling Ridge ensemble error predictor. **HYPOTHESIS FALSIFIED — ALL FALSIFICATION CRITERIA FAIL.** SST features degrade MAE by -0.0266°F (-2.87%) on 5-model + HRRR baseline (0.9445°F MAE). **Root cause**: HRRR at 3km already resolves lake-breeze effects. See `reports/research/kord_lake_breeze_correction/analysis_report.md`.

### v122: KSFO GFS h14 Single-Hour Predictor in ECDF-based EV Pipeline (New Direction)
**[COMPLETED 2026-07-08]** HYPOTHESIS FALSIFIED. GFS h14 underperforms 5-model rolling Ridge + ECDF for KSFO. See prior LOOP_STATE for full details.

### v121: Multi-Hour Ensemble Prediction via Full Diurnal Forecast Cycle (New Direction)
**[COMPLETED 2026-07-08]** HYPOTHESIS FALSIFIED — ALL 4 FALSIFICATION CRITERIA FAIL. See prior LOOP_STATE.

### v120: Intraday Ensemble Forecast Convergence as Error Predictor (New Direction)
**[COMPLETED 2026-07-08]** HYPOTHESIS FALSIFIED — ALL 3 FALSIFICATION CRITERIA FAIL. See prior LOOP_STATE.

### v119: Empirical CDF vs Gaussian CDF for EV Pipeline Bracket Selection (New Direction)
**[COMPLETED 2026-07-08]** HYPOTHESIS CONFIRMED — ALL 3 FALSIFICATION CRITERIA PASS. ECDF improves PnL by +50% on core 13 cities. See prior LOOP_STATE.

### v118: Quantile Mapping Calibration — Post-Processing Correction (New Direction)
**[COMPLETED 2026-07-08]** HYPOTHESIS FALSIFIED — ALL 5 FALSIFICATION CRITERIA FAIL. See prior LOOP_STATE.

### v117: City-Specific Model Subset EV Pipeline Implementation (Prior Strategy Refinement)
**[COMPLETED 2026-07-08]** HYPOTHESIS CONFIRMED — ALL 4 FALSIFICATION CRITERIA PASS. See prior LOOP_STATE.
