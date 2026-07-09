# Loop State

Date: 2026-07-09 (v128: Regime-Conditional Per-Model Bias Correction — HYPOTHESIS NOT CONFIRMED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)

## Completed Work

### v128: Meteorological-Regime-Conditioned Individual NWP Model Bias Correction (New Direction)
**[COMPLETED 2026-07-09]** First systematic test of correcting individual NWP model temperatures for regime-dependent systematic bias (using meteorological features: humidity, cloud cover, marine suppression, wind direction, season) **BEFORE** ensemble aggregation, rather than predicting ensemble error/delta_mu from meteo features AFTER aggregation. Tested across all 13 KXHIGH cities with rolling Ridge (120d) evaluation. **HYPOTHESIS NOT CONFIRMED — PRIMARY FALSIFICATION CRITERION FAILS (C1: 0/13 cities ≥0.05°F improvement).**

#### Key findings
1. **Per-model regime biases are large and real (premise confirmed)** — individual NWP models have massive regime-dependent systematic errors: e.g., GEM underpredicts KATL clear-sky max by +3.82°F (n=211), ECMWF overpredicts KLAX "no marine" temps by -4.78°F (n=633), ICON underpredicts KSEA clear-sky by +4.30°F (n=106). This confirms the premise — models have strong regime-dependent biases.
2. **Regime-conditional input correction fails because rolling Ridge already adapts** — the 120d rolling Ridge implicitly captures regime information through its rolling weight window. When we correct GEM's temperature up by 3.8°F on clear days, Ridge simply reduces GEM's weight. The net ensemble effect is near-zero.
3. **9/13 cities improve (69.2%)** but mean Δ = only -0.0038°F. KHOU (-0.0396°F, -3.51%) and KNYC (-0.0389°F, -3.12%) are closest but still below the 0.05°F threshold.
4. **Root cause**: The 120d rolling window is the key — it's short enough (4 months) that it already adapts to seasonal and regime shifts. Any explicit regime correction is redundant because Ridge implicitly handles it through weight retraining.
5. **Same root cause as prior failures**: regime-conditional output weighting (v115), augmented features as Ridge regressors (v116), and now regime-conditional input correction — all fail because the rolling Ridge ensemble already captures regime information through weight adaptation.

#### Recommendation
- **Do NOT deploy** regime-conditional input correction for rolling Ridge ensemble
- **Do NOT pursue this approach further** — the 120d rolling window already implicitly captures regime information
- **The per-model regime bias CSV** (965 rows) is a reusable research asset for qualitative understanding
- **Alternative future direction**: Use regime biases to build city-specific model selection rules (e.g., drop GEM on clear-sky days at KATL) rather than correcting model temps

See `reports/research/regime_conditional_model_bias_correction/analysis_report.md` (20 sources).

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
