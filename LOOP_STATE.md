# Loop State

Date: 2026-07-07 (update — Online CDF Recalibration analysis COMPLETED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### Online CDF Recalibration: Spread-Conditional Sigma + Rolling Bias Correction (New Direction) — COMPLETED 2026-07-07
**Mode**: New Direction — First-ever test of dynamic (spread-conditional) sigma estimation + rolling-window bias correction as post-hoc recalibration layers for the CDF-based EV pipeline.

**Result**: **PARTIALLY CONFIRMED — +$14.84 (+9.1%) improvement.** Rolling bias correction works (primary driver); spread-conditional sigma adds no material value.

**Key findings**:
1. **Rolling bias correction** (60-day window) improves maker PnL from $162.34 to $178.99 (+$16.65, +10.3%) — this is the effect with optimal window size
2. **Spread-conditional sigma** changes <0.01% of trades — spread has near-zero predictive power for sigma (R² < 0.07 for 10/13 cities; best: KSFO R²=0.186)
3. **1,020 trades flipped direction** (8.6%) — the bias correction shifts enough EV to flip trade direction
4. **Flipped trades swing from -$16.66 (baseline) to +$16.62 (recal)** — a $33.28 directional correction
5. **9/13 cities improve**, 4 decline (KBOS, KORD, KDEN, KHOU, KSEA) — these hard cities have noise-dominant bias estimates
6. **Window sweep**: 60d > 30d > 14d > 7d — longer windows dominate, suggesting structural (not regime) bias
7. **CDF calibration robustness confirmed**: even non-uniform (spread-conditional) sigma scaling doesn't change EV rankings
8. **Practical impact**: rolling bias correction is a 10-line code change with zero new data/API/infrastructure cost
9. See `reports/research/online_cdf_recalibration/analysis_report.md` for full results

### Ensemble Disagreement → Delta Mu Prediction (New Direction) — COMPLETED 2026-07-07
**Mode**: New Direction — First-ever test of ensemble disagreement features (model spread) as predictors of the market's implied temperature error (delta_mu = actual_temp - market_mu_k).

**Result**: **PARTIALLY CONFIRMED (correlation) — REJECTED (trading edge).** The spread→error correlation exists (pooled r=0.21, KPHL r=0.46, KBOS r=0.37, KDCA r=0.32) and directional bias on high-spread days is confirmed for 4 cities (KBOS +0.77°F, KHOU -0.67°F, KSFO +0.70°F, KMIA +0.30°F). However, a simple directional-bias trading strategy fails at bracket-level execution costs: -$3.14 maker PnL, p=0.670, not significant.

**Key findings**:
1. Spread vs |delta_mu| Pearson r=0.2079 pooled across 1,974 events
2. 6/12 cities show significant correlation (all coastal except KATL)
3. Coastal correlation r=0.24, inland r=0.11 — mechanism is geographically structured
4. Top spread decile has 2.27°F |delta_mu| vs bottom 1.34°F (+70%)
5. Directional bias on high-spread days: KBOS (+0.77F, p=0.012), KHOU (-0.67F, p=0.004), KSFO (+0.70F, p=0.018), KMIA (+0.30F, p=0.021)
6. Trading fails because signal-to-cost ratio is too small for bracket-level execution
7. OOS (May-Jun): +$2.14 maker (p=0.352) — positive but not significant, regime-dependent
8. This is the **second failed delta_mu prediction approach** (Tier C physical features in weather_model_error_lax_t24h was the first)
9. See `strategies/ensemble_disagreement_delta_mu/analysis_report.md` for full 8-step analysis

### Directional Bias Backtest (Prior Strategy Refinement) — COMPLETED 2026-07-07
**Mode**: Prior Strategy Refinement — Backtest the v95 directional bias findings (KBOS +1.70°F, KNYC +0.83°F, KLAX +0.57°F, KHOU -1.08°F) using actual bracket prices, fills, and fees.

**Result**: **HYPOTHESIS PARTIALLY REJECTED with one actionable signal.** Coastal LONG (KBOS/KNYC/KLAX buy YES) is NOT tradeable — execution costs consume the edge. However, **KHOU SHORT (sell YES on high-spread days) is STRONGLY CONFIRMED.** 

**KHOU Short YES — Validated Signal**:
- 21 trades, +$3.89 maker, $0.185/trade, 90.5% WR
- Permutation test: p=0.008 (significant at 99%)
- Time-split consistent (H1 +$2.52, H2 +$1.37)
- Reversed signal loses money (PASS)

**Key correction to v95**: The v95 recommendation to trade KBOS/KNYC/KLAX on high-spread days was premature. Those cities' bias is real but the LONG direction (paying the ask spread) erodes the edge. Only KHOU's SHORT direction (selling YES) naturally aligns with capturing bid-side premium on high-uncertainty days.

### Multi-City Model Spread / Sigma Mispricing (New Direction) — COMPLETED 2026-07-08

**Result**: **HYPOTHESIS PARTIALLY CONFIRMED with critical corrections.** The constant-sigma failure is real (pooled corr(spread, sigma_k)=0.201; 7/12 cities |corr|<0.15) but the sigma is NOT flat at 2.4°F as previously claimed — it's 1.60-1.99°F with day-to-day variation. The directional bias on high-spread coastal days is POSITIVE (market too cold), not negative (market too warm), opposite the prior Gaussian-fit finding. KBOS (+1.70°F, p=0.0000), KNYC (+0.83°F, p=0.0021), KLAX (+0.57°F, p=0.0069). Low-spread overpricing NOT replicated. Model spread DOES predict |delta_mu| (r=0.208).

**Key findings**:
1. 1974 events across 12/13 KXHIGH cities analyzed
2. sigma_k = 1.60-1.99°F (not 2.4F), CV=10-21%, near-zero correlation with spread
3. 4 cities show significant directional bias on high-spread days (3 coastal)
4. Direction is POSITIVE (market too cold) — trade BUY, not SELL
5. Low-spread overpricing NOT confirmed (Q1 ratio 0.76-1.52)
6. Prior single-city analysis was contaminated by Gaussian CDF fitting artifacts
7. See `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/analysis_report.md`

### LAX KXLOWT EV Pipeline Backtest (New Direction) — COMPLETED 2026-07-08
**Mode**: New Direction — Run the full EV pipeline on LAX LOWT (min temp) using T-24h prices (v93) and HRRR-enhanced ensemble, testing GFS+HRRR direct mean and 4-model Ridge.

**Result**: **HYPOTHESIS PARTIALLY CONFIRMED with critical caveat.** GFS+HRRR direct mean generates +$20.24 maker PnL (212 trades, $0.0955/trade) BUT the permutation test is borderline (p=0.0500) and win rate is only 14.2%. The edge comes from structural SELL bias (market overpricing), not temperature prediction skill. The 4-model Ridge produces higher PnL (+$28.08, p=0.0035) but fails Section C gate (MAE=3.344°F vs market 1.556°F) — PnL is spurious.

**Key findings**:
1. GFS+HRRR direct mean: 212 trades, +$20.24 maker, p=0.0500 (borderline), 14.2% WR
2. 4-model Ridge: 228 trades, +$28.08 maker, p=0.0035, but Section C gate FAILS
3. LAX LOWT per-trade PnL ($0.0955) is comparable to KMDW/KSFO combined ($0.0940) but with much lower WR (14.2% vs 52.8%)
4. LAX does NOT add a strong new LOWT signal — same structural issue as v91
5. Recommendation: LAX LOWT not viable as standalone; KXHIGH max-temp remains primary focus

### LAX KXLOWT T-24h Data Collection (New Direction) — COMPLETED 2026-07-07
**Mode**: New Direction — Collect T-24h candlestick prices for LAX KXLOWT events, filling the data gap that prevented LAX inclusion in the LOWT EV pipeline.

**Result**: **HYPOTHESIS CONFIRMED.** All 4 falsification checks passed. Collected 438 rows across 73 resolved events (Dec 2025–Mar 2026), 100% midpoint coverage, 0 degenerate events. 

**Section C Gate**: GFS+HRRR direct mean **PASSES** (-0.016F advantage), while 4-model Ridge FAILS (+0.056F). This is a new discovery — the simpler GFS+HRRR model outperforms the full Ridge ensemble for LAX min temp. LAX joins KSFO as the only LOWT cities with a verified Section C gate pass.

**Key findings**:
1. LAX LOWT mu_k MAE = 1.556F (pw_mean), second-best among LOWT cities
2. GFS+HRRR simple average (no training) passes Section C gate at -0.016F advantage
3. 4-model Ridge fails by only 0.056F — difference is not statistically significant
4. ICON/GEM add noise for coastal LAX min temp — simpler model wins
5. LAX has 10x wider spreads and 10x lower volume than KXHIGH — liquidity constraints bind

**Mode**: New Direction — Add HRRR (3km CONUS) daily min temperature forecasts to the LOWT 3-model ensemble and test whether it closes the Section C gate for KXLOWT markets.

**Result**: **PARTIALLY CONFIRMED.** HRRR improves min-temp ensemble for 2/3 LOWT cities (KLAX +10.1%, KSFO +9.3%) but degrades Chicago (-4.6%). The Section C gate closes for **KSFO** (3-model FAIL → 4-model PASS). KMDW already passed with the 3-model alone (different OOS methodology vs v91). LAX cannot be evaluated due to missing T-24h market data.

#### Section C Gate Results (with 4-model)

| City | 3-Model MAE | 4-Model MAE | Market mu_k MAE | 3-Gate | 4-Gate |
|------|-------------|-------------|-----------------|--------|--------|
| KLAX | 1.504°F | 1.352°F | N/A (no T-24h data) | N/A | N/A |
| KMDW | 1.700°F | 1.681°F | 1.877°F | **PASS** | **PASS** |
| KSFO | 1.078°F | **0.990°F** | 1.025°F | FAIL | **PASS** |

#### Ensemble MAE Improvement

| City | 3-Model | 4-Model (+HRRR) | GFS+HRRR | Δ(3→4) | Δ% |
|------|---------|-----------------|---------|--------|-----|
| KLAX | 1.504°F | **1.352°F** | 1.277°F | +0.152°F | +10.1% |
| KMDW | 1.611°F | 1.684°F | 1.739°F | -0.073°F | -4.6% |
| KSFO | 1.158°F | **1.050°F** | 1.219°F | +0.107°F | +9.3% |

#### EV Pipeline With HRRR-Enhanced Ensemble

| City | Model | Trades | Maker PnL | Taker PnL | Inside PnL | WR |
|------|-------|--------|-----------|-----------|------------|-----|
| KMDW | 3-model | 198 | +$9.95 | +$20.32 | +$15.14 | 48.0% |
| KSFO | 4-model (+HRRR) | 105 | **+$18.53** | +$25.72 | +$22.12 | 61.9% |
| **TOTAL** | | **303** | **+$28.48** | **+$46.04** | **+$37.26** | **52.8%** |

#### Comparison with v91 (original LOWT 3-model)

| Metric | v91 | HRRR-enhanced | Δ |
|--------|-----|--------------|---|
| KMDW trades | 66 | 198 | +132 |
| KMDW maker PnL | +$18.23 | +$9.95 | -$8.28 |
| KSFO trades | 60 | 105 | +45 |
| KSFO maker PnL | +$18.38 | +$18.53 | +$0.15 |
| Total trades | 126 | 303 | +177 |
| Total maker PnL | +$36.61 | +$28.48 | -$8.13 |

**Key finding**: KSFO's PnL improved slightly (+$0.15) with HRRR while maintaining strong WR (61.9%). KMDW's WR dropped to 48% (near-random) even though the gate passes — suggesting the 3-model ensemble's edge for Chicago min temp comes from bracket selection rather than absolute accuracy, consistent with v90 findings.

#### Ridge Coefficients (4-model)

| City | GFS | ICON | GEM | HRRR | Intercept |
|------|-----|------|-----|------|-----------|
| KLAX | 0.137 | 0.283 | 0.197 | **0.285** | 7.01 |
| KMDW | 0.252 | 0.116 | 0.051 | **0.575** | -0.26 |
| KSFO | 0.027 | 0.014 | 0.319 | **0.557** | 4.90 |

**Note**: The remaining "Previously Completed Work" sections from v92 back are unchanged.

## Automated (Do Not Touch)

### KXLOWT EV Pipeline Backtest (New Direction) — COMPLETED 2026-07-08
**Result**: PARTIALLY CONFIRMED with critical caveat. EV pipeline profitable (+$36.60 maker, 81.0% WR) but Section C gate fails. Permutation test p=0.996. Recommendation: HRRR integration for min temp.

### KXHIGH Historical Adverse Selection Analysis (New Direction) — COMPLETED 2026-07-08
**Result**: HYPOTHESIS STRONGLY CONFIRMED. Maker fills on KXHIGH do NOT systematically suffer from adverse selection. Only 7.5% adverse fills across 179K simulated orders. Net PnL +$0.0419/trade, 92.7% positive rate. All 13 cities pass.

### CDF Calibration Quality for Bracket-Level EV Estimation (New Direction) — COMPLETED 2026-07-08
**Result**: HYPOTHESIS FALSIFIED for absolute probability estimation (Brier Skill Score -0.211). BUT: EV ranking robust to sigma ±50% (0.0% events change). Edge from bracket selection, not absolute prob.

### Mu_k Estimation Method Comparison (New Direction) — COMPLETED 2026-07-08
**Result**: PARTIALLY CONFIRMED. Probability-weighted mean is best (1.6% MAE reduction, 5/10 cities improve). Recommendation: switch default mu_k to pw_mean.

### 13-City HRRR-Enhanced EV Pipeline Backtest (Prior Strategy Refinement) — COMPLETED 2026-07-08
**Result**: +$162.33 maker (+49% over baseline). ALL 13 cities profitable. Previously losing KHOU/KSEA turned.

### HRRR High-Resolution Forecast Integration (New Direction) — COMPLETED 2026-07-08
**Result**: HRRR improves ensemble for 13/13 cities (avg +0.74°F). All 3 previously "structurally hard" cities (KPHL, KORD, KDEN) now pass Section C gate.

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
