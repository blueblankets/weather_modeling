# Loop State

|Date: 2026-07-11 (v134: H4 — Information-Void Market Making — HYPOTHESIS CONFIRMED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)

## Completed Work

### v132: METAR Observation-Based Spike Trading — H2 (New Direction)
**[COMPLETED 2026-07-11]** First systematic test of using hourly IFS analysis temperature observations (as METAR proxy) for KXHIGH bracket spike trading across all 13 core cities. **HYPOTHESIS FALSIFIED — 1/5 FALSIFICATION CRITERIA PASS (F1 trivial pass due to reanalysis data).** Key findings:
1. **F1 (prediction, trivial)**: Observed temp at T-4h correlates at r=0.96 with actual daily max — IFS reanalysis is a good proxy for actual temps.
2. **F2 (gap closure) FAIL**: Only 4/13 cities have monotonic gap closure. By 22 UTC (~5pm PDT/8pm EDT), many cities are already cooling from daily max.
3. **F3 (spike probability) FAIL**: 0/13 cities show empirical hit rate >5pp above market-implied probability. Mean |delta| = 3.0pp. Market-implied (21.2%) ≈ empirical (19.7%).
4. **F4 (simple rule PnL) FAIL**: "Buy YES at bid if obs within 1°F at T-4h" loses -$25.97 on 2,359 trades (19.0% positive events).
5. **F5 (city generality) PASS**: 5/13 cities have positive PnL, but individual signals are weak ($0.01-0.05/trade).

**Root cause**: The market already prices near-observation brackets efficiently. Real-time METAR data is widely available — the T-24h market accounts for it. Low-probability bracket trading is structurally loss-making at bid execution.

**Recommendation**: Do NOT deploy METAR spike trading. Do NOT pursue H2 further with this methodology.

See `reports/research/intraday_metar_spike_trading/analysis_report.md` (20 sources).

### v133: Intraday ML on Streaming Features — H3 (New Direction)
**[COMPLETED 2026-07-11]** First systematic test of Ridge regression on streaming hourly temperature observations (T-8h/T-12h/T-16h obs, rate-of-change, daily meteo features) for KXHIGH daily max temperature prediction across all core cities. **HYPOTHESIS FALSIFIED — ALL FALSIFICATION CRITERIA FAIL.** Key findings:
1. **C1 (accuracy) FAIL**: 0/8 cities improve. Mean ΔMAE = -3.28°F (streaming Ridge is 270% worse than GFS+ICON hourly-derived ensemble at 1.924°F baseline).
2. **C2 (bracket change) FAIL**: 98.3% change rate is spurious — predictions are so inaccurate they reliably pick wrong brackets.
3. **C3 (correlation) FAIL**: r = 0.826 vs actual temps (threshold: 0.90).
4. **Root cause**: Streaming obs at T-8h (midnight) are AFTER the daily max has already occurred for the target date. Single point measurements at intraday times are fundamentally less informative than physics-based NWP at T-24h.
5. **Worst cities**: KDEN MAE 8.488°F (Δ=-6.94°F), KSEA 6.936°F (Δ=-4.80°F), KPHL 5.877°F (Δ=-3.61°F). Best (least bad): KLAX 2.078°F (Δ=-0.60°F).
6. **4/13 cities had no valid walk-forward windows** (KATL, KPHX, KHOU, KBOS) — temporal data sparsity.

**Implication**: All three intraday hypotheses are now tested and rejected/not-confirmed:
- H1 (fresh forecasts, v131): NOT CONFIRMED — ensemble averaging dilutes freshness
- H2 (METAR observations, v132): FALSIFIED — market prices near-observation brackets
- H3 (ML on streaming features, v133): FALSIFIED — streaming obs less informative than T-24h ensemble

**Recommendation**: H3 rejected. Switch research focus to unified integration arc (stacking all proven T-24h improvements). See `resources/integration_arc_prompt.md`.

See `reports/research/intraday_ml_streaming_features/analysis_report.md` (20 sources).

### v134: Information-Void Market Making for KXHIGH — H4 (New Direction)
**[COMPLETED 2026-07-11]** First systematic test of H4 from the intraday research plan: using "information void" periods (no new model runs, overnight hours) as market making windows on KXHIGH. Tested across all 13 core cities using merged 1-min data (179K simulated orders, 81K fills). **HYPOTHESIS CONFIRMED — 4/5 FALSIFICATION CRITERIA PASS.** Key findings:
1. **C1 (fill rate) FAIL**: Void fill rate (44.3%) < non-void (48.6%), diff=-4.23pp, p=1.0000. Void periods have LOWER market activity, reducing fill rates.
2. **C2 (adverse selection) PASS**: Void adverse (7.3%) < non-void (7.9%), diff=-0.63pp, p=0.0000. Confirms the core mechanism: information voids reduce adverse selection.
3. **C3 (void PnL > $0) PASS**: $+0.0407/trade, p=0.0000. All 13/13 cities positive.
4. **C4 (multiple void definitions) PASS**: 2 void definitions show ≥2 effects (overnight, GFS).
5. **C5 (city generality) PASS**: 13/13 cities show positive void PnL.

**The true signal is the diurnal PnL pattern**:
- Late night 00Z-05Z (8pm-1am ET): **BEST** — $+0.051-0.064/trade, 41-46% fill, 5.9-6.5% adverse
- Overnight void 06Z-15Z (2am-11am ET): SAFEST — $+0.027-0.031/trade, 35-40% fill, 5.8-7.1% adverse
- Afternoon peak 16Z-23Z (12pm-7pm ET): MOST ACTIVE — $+0.034-0.063/trade, 47-53% fill, 7.4-8.7% adverse

**Root cause**: Information voids reduce adverse selection (good) but also reduce market activity (bad). The net effect on PnL is positive but attenuated vs non-void periods. The late-night window (00Z-05Z) combines the void advantage with active-ish markets for the best risk-adjusted returns.

**Recommendation**: Do NOT deploy standalone void-based MM strategy. Instead, use the diurnal pattern as a pre-filter for the existing maker strategy: scale quoting during late-night and afternoon hours, be more conservative during the overnight void (06Z-15Z).

**H4 does NOT solve the intraday EV extension problem** — it's an orthogonal MM optimization, not an EV pipeline improvement. The intraday gap remains open. See `reports/research/information_void_market_making/analysis_report.md` (20 sources).

### v130: Neural Network Weather Prediction — First MLP for Ensemble Temp (New Direction)
**[COMPLETED 2026-07-11]** First systematic test of neural network (MLP) for KXHIGH daily max temperature prediction from raw multi-model NWP outputs across all 13 cities. Two approaches: (A) per-city MLP (1×16, 120d windows) — ABANDONED, MAE 50-60°F vs Ridge 1.4-3.3°F (non-convergent, 120 training rows × 8 features is hopeless). (B) Cross-city MLP (2×[32,16], L2=1.0, pooled 13-city data, ~1560 rows/window) — HYPOTHESIS FALSIFIED. **0/13 cities improve.** Global MAE: Ridge 1.9066°F vs MLP 2.4025°F (+0.4959°F, +26.0%). Worst: KLAX (+0.596°F, +55.0%). Best: KDEN (+0.127°F, +3.9%). **All 4 falsification criteria fail.** Root cause: (1) 1560 training rows insufficient for MLP's 816 parameters — bias-variance tradeoff favors Ridge; (2) temperature prediction from ensemble means is approximately linear — Ridge captures nearly all explainable variance; (3) 120d rolling window already handles non-stationarity. This is the **fifth consecutive failure of non-baseline approaches** to improve the rolling Ridge (v115 output weighting, v116 augmented features, v118 quantile mapping, v128 input correction, v129 model exclusion, **v130 neural network**). **Recommendation**: Do NOT deploy neural networks for KXHIGH temperature prediction from ensemble means. Further improvements require new data sources (HRRR v5, EPS/SREF, hourly resolution), not new methods. See `reports/research/nn_weather_prediction/analysis_report.md` (15 sources).

### v129: Regime-Aware Model Exclusion (New Direction)
**[COMPLETED 2026-07-09]** First systematic test of **excluding** individual NWP models from the rolling Ridge ensemble on days when their meteorological regime produces extreme systematic bias (|bias| > 2.5°F with ≥50 samples), as an alternative to regime-conditional input correction (v128, falsified) or static city-specific subsets (v115/v117, confirmed). Tested across all 13 KXHIGH cities with rolling Ridge (120d) evaluation at two exclusion thresholds (2.5°F and 3.0°F). **HYPOTHESIS NOT CONFIRMED — PRIMARY FALSIFICATION CRITERION FAILS (C1: 0/13 cities ≥0.03°F improvement).**

#### Key findings
1. **Regime-conditional exclusion degenerates to static (permanent) exclusion** for most cities. At 2.5°F threshold, KATL ICON/GEM/ECMWF are excluded in 8-10 regimes each spanning all conditions → effective 100% exclusion rate. KLAX ECMWF excluded on 92.1% of days. KSFO GEM excluded on 97.2% of days. When exclusion is nearly universal, the approach is equivalent to v115's permanent subset dropping.
2. **6/13 cities improve (46.2%)** at 2.5°F threshold, but mean Δ = only -0.0033°F. Best city: KHOU (-0.0193°F, -1.71%) — the best individual city improvement across ANY regime-conditional approach. But still below the 0.03°F threshold.
3. **At 3.0°F threshold, only 2/13 cities improve** and KATL degrades by +0.0309°F (ECMWF exclusion on 10 regimes + GEM exclusion on 6 regimes leaves only GFS+HRRR, a 2-model Ridge that underperforms).
4. **Regime exclusion accuracy is near-random (46-57%)** — on excluded days, the exclusion helps only ~half the time. The rolling Ridge is already learning to downweight these models on the same days.
5. **Root cause**: Same as v128 — the 120d rolling Ridge already captures regime information through weight adaptation. Regime-aware exclusion is redundant with the Ridge's implicit adaptive weighting.

#### Larger pattern
v129 confirms the **fourth consecutive failure of regime-conditional approaches** to improve the rolling Ridge ensemble:
| v115 | Regime-conditional output weighting | 5/13 cities, marginal |
| v116 | Augmented features as Ridge regressors | 12/13 degrade |
| v128 | Regime-conditional input correction | 0/13 ≥0.05°F |
| **v129** | **Regime-aware model exclusion** | **0/13 ≥0.03°F** |

**All fail for the same root cause**: the 120d rolling window is short enough that it naturally adapts to seasonal and regime shifts. Any explicit regime conditioning is redundant with what Ridge already learns through weight retraining.

#### Recommendation
- **Do NOT deploy** regime-aware model exclusion
- **Do NOT pursue any further regime-conditional approaches** for rolling Ridge temperature prediction — this research direction is exhausted
- **The v128 per-model regime bias CSV** (965 rows) is a reusable research asset for qualitative understanding but its four derivative approaches have all been tested and rejected
- **Next research directions should focus on non-ensemble-aggregation approaches**: market microstructure, execution optimization, cross-market signals, or fundamentally different prediction methods (e.g., neural network temperature prediction from raw NWP grid data, not ensemble aggregation)

See `reports/research/regime_model_exclusion/analysis_report.md` (20 sources).

### v127: Ensemble-Confidence-Conditional Inside-Spread Market Making for KXHIGH (New Direction)
**[COMPLETED 2026-07-09]** First systematic test of using the rolling Ridge ensemble's time-varying residual sigma (90d) to predict bracket-level spread regimes and adverse selection risk across 7 KXHIGH cities (LAX, NYC, CHI, SFO, MIA, PHX, DEN) using merged_1min Jan-Jun 2026 data. **HYPOTHESIS PARTIALLY CONFIRMED — 2/5 FALSIFICATION CRITERIA PASS, 2 PARTIAL, 1 INCONCLUSIVE.**

#### Key findings
1. **Sigma-spread correlation is CITY-DEPENDENT, not universal.** DEN shows strong positive correlation (r=+0.90) — high sigma → wider spreads, confirming the hypothesis. But coastal/desert cities show NEGATIVE correlation (LAX r=-0.37, PHX r=-0.67) — high sigma → tighter spreads, opposite of the hypothesis. Zero correlation for NYC/CHI/MIA.
2. **Adverse selection increases with sigma for LAX and DEN** (+3.9pp and +2.9pp respectively) but REVERSES for PHX (−7.9pp). Sigma is a real adverse selection predictor for specific cities, not universal.
3. **Sigma does NOT solve the 100bps barrier** — inside-spread MM viability is sigma-independent. The 100bps barrier is structural, not conditional on ensemble uncertainty.
4. **Practical deployable signals**: (a) LAX low-sigma aggressive MM (adverse 8.2% vs high-sigma 12.1%) — trade aggressively on low-sigma LAX days; (b) DEN low-sigma MM (r=+0.90, adverse 15.6% vs 18.5%) — clear low-sigma = trade, high-sigma = pause signal.

#### Root cause analysis
Sigma as a single-number uncertainty measure is too coarse for universal MM conditioning. For coastal/desert cities, the market has private information sources (marine layer for LAX, deterministic desert heat for PHX) that decouple market spreads from ensemble uncertainty. The primary spread driver in KXHIGH markets is bracket rank distance from mu_k, not event-level ensemble confidence.

#### Recommendation
- **Deploy LAX sigma-conditioned MM overlay**: trade inside-spread on low-sigma (Q1) LAX days. Expected 3.9pp adverse selection reduction.
- **Deploy DEN sigma-conditioned MM overlay**: trade on low-sigma, pause on high-sigma days.
- **Do NOT deploy sigma conditioning for NYC/CHI/MIA/PHX/SFO** — no consistent relationship.
- **Do NOT pursue sigma-based MM conditioning as a global KXHIGH solution** — the 100bps barrier remains the primary constraint.
- **LOWT inside-spread remains the primary MM venue** (tighter spreads, higher per-trade profit).

See `reports/research/ensemble_confidence_market_making/analysis_report.md` (22 sources).

### v126: Rolling Residual Distribution (Rolling ECDF) for EV Pipeline Bracket Selection (New Direction) — 2026-07-09

**Mode**: New Direction — First test of building the ECDF-based CDF from a rolling window (30/60/90/120/180d) of recent ensemble residuals rather than from the static (all-history) residual pool, across all 12 KXHIGH core cities with market data.

**Result**: **HYPOTHESIS CONFIRMED — ALL 4 FALSIFICATION CRITERIA PASS.** Rolling ECDF (60-120d window) consistently beats static ECDF. Best: **90d window achieves $+186.07 (+$45.50, +32.4%)** vs static ECDF at $140.57. 60d achieves $+183.38 with highest win rate (46.6%). All windows (60-180d) produce positive deltas. Bracket selection changes for 16-24% of common events (well above 10% threshold).

| Metric | Static ECDF | Rolling 90d ECDF | Delta |
|--------|:-----------:|:----------------:|:-----:|
| Maker PnL | $140.57 | **$186.07** | **+$45.50 (+32.4%)** |
| Trades | 773 | 962 | +189 |
| Win rate | 40.9% | **46.0%** | +5.1pp |
| Bracket changes vs static | — | **19.6%** | — |

#### Key findings
1. **Rolling ECDF changes bracket selection for 16-24% of events** — materially more than any sigma-perturbation approach (0%). Confirms the residual distribution's shape changes over time and affects EV rankings.
2. **60-90 day window is optimal** — matches the regime coherence timescale (~1 season). 90d highest PnL, 60d highest win rate.
3. **30d window is too noisy** — -$49.06 delta vs static (only ~30 residuals per city).
4. **180d reverts toward static** — spans >2 seasons, re-creating the dilution problem.
5. **Rolling ECDF adds more tradeable events** (942-966 vs 773) — sharper distributions cross the EV threshold more often.
6. **Mechanism**: Rolling Ridge adapts weights to recent regimes but ECDF was using all-history residuals — a mismatch. Rolling ECDF fixes this by using only recent residuals.

#### Root cause: Regime tracking
The rolling Ridge (120d) adapts to current conditions (marine layer, heatwave, winter storm). The static ECDF included residuals from all regimes, diluting the signal. A 60-90d window naturally tracks the seasonal error regime without explicit seasonal modeling. This is fundamentally different from the failed spread-conditional sigma approach (which tried linear sigma adjustment) — rolling ECDF non-parametrically captures changes in skew, kurtosis, and tail behavior that no linear sigma model can represent.

#### Recommendation
- **DEPLOY rolling ECDF (90d or 120d)** in EV pipeline. Zero-cost code change.
- Combined with v119 ECDF improvement: **+$105.14 (+74.8%) over original Gaussian CDF baseline**.
- Do NOT use 30d rolling ECDF.
- Rolling ECDF is orthogonal to city-specific model subsets (v117), 3d EWMA error trend (v116), and all prior improvements.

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
