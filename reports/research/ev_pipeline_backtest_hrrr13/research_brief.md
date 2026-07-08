# Research Brief: 13-City EV Pipeline Backtest with HRRR-Enhanced Ensemble

## Mode

Prior Strategy Refinement — Re-run the validated EV pipeline backtest with HRRR-enhanced ensemble predictions across ALL 13 Section C gate-passing cities.

## Hypothesis

The EV pipeline, when re-run with HRRR-enhanced 5-model ensemble predictions across all 13 gate-passing cities (was 10), will produce total maker PnL of at least +$165 (vs original +$108.85 with 10-city 4-model), with all 3 new cities (KPHL, KORD, KDEN) individually profitable.

## Mechanism

The HRRR 3km CONUS model provides daily max temperature forecasts at 3km resolution, which captures mesoscale effects (Chinook winds, lake breezes, coastal convergence) that 13-25km global models miss. When integrated into the Ridge ensemble, HRRR improves MAE for ALL 13 cities (mean Δ=0.74°F). Three previously gate-failing cities (KPHL, KORD, KDEN) now pass with advantages of +0.574F, +0.464F, and +0.686F respectively — comparable to or better than KLAX (+0.701F), which was the strongest individual city in the original backtest (+$23.38 maker PnL).

If the ensemble advantage maps to EV edge similarly to the original backtest, the 3 new cities should each contribute $8-15 in additional PnL, and the 10 existing cities should show improved per-trade metrics from better prediction accuracy.

## New Evidence Trigger

The HRRR ensemble integration (completed 2026-07-08, v87 research cycle) fundamentally changed the ensemble's capabilities:
1. 13/13 cities now pass the Section C gate (was 10/13)
2. Mean MAE improvement of 0.74°F across all cities
3. KDEN: 3.068F → 1.242F (-59.5%), KORD: 2.229F → 1.186F (-46.8%), KPHL: 1.801F → 1.043F (-42.1%)
4. Even already-strong cities improved: KLAX 0.982F→0.838F, KSEA 2.900F→1.067F

This is sufficient new evidence to justify re-running the EV pipeline backtest.

## Prior Repo Artifacts Consulted

1. `strategies/weather_modeling/section_c_gate_results.csv` — Updated gate results showing 13/13 cities passing with 4MODEL+HRRR
2. `reports/research/ev_pipeline_backtest/backtest_results.csv` — Original 10-city backtest output (baseline comparison)
3. `reports/research/ev_pipeline_backtest/per_city_results.csv` — Per-city PnL from original backtest
4. `reports/research/ev_pipeline_backtest/analysis_report.md` — Full analysis of original backtest methodology
5. `reports/research/hrrr_ensemble_integration/ensemble_results.csv` — HRRR-enhanced ensemble MAE per city
6. `reports/research/hrrr_ensemble_integration/analysis_report.md` — HRRR integration analysis
7. `scripts/research/ev_pipeline_historical_backtest.py` — Original backtest script (721 lines, reusable)
8. `scripts/research/hrrr_ensemble_integration.py` — HRRR analysis script (shows data access method)
9. `strategies/weather_modeling/ridge_coefficients_4model.json` — 4-model Ridge coefficients
10. `strategies/weather_modeling/section_c_sigma_estimates.json` — Per-city sigma estimates
11. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market data
12. `data/external/ecmwf_archive/` — ECMWF backfill data (4 model temps per city)
13. `strategies/weather_modeling/status.md` — Strategy status
14. `strategies/weather_modeling/experiment_log.md` — Full experiment log (HRRR entry)

## Source Register

Minimum: 8 sources (Prior Strategy Refinement requirement).

### Mechanical / Microstructure / Data-Generation Sources

| # | URL/path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication |
|---|----------|------|----------------|---------------------|-------------------|-------------|
| 1 | `strategies/weather_modeling/section_c_gate_results.csv` | Gate results | Shows 13/13 pass with 4MODEL+HRRR | KDEN: 3.068F→1.242F (Δ=-1.827F, 59.5% improvement) | N=180 test days per city; OOS from last 180 days | KDEN now has +0.686F advantage — strong candidate for EV profitability |
| 2 | `reports/research/hrrr_ensemble_integration/analysis_report.md` | HRRR analysis report | Documents per-city MAE improvements with HRRR | GFS+HRRR 2-model is nearly as good as 5-model for most cities | Two-model approach loses ECMWF & ICON diversity | Could use GFS+HRRR-only model for simplicity if 5-model doesn't load |
| 3 | `reports/research/ev_pipeline_backtest/analysis_report.md` | Original backtest report | Baseline comparison for the 13-city re-run | Maker PnL +$108.85, taker +$66.22 across 10 cities | 100% fill rate assumed for maker | New run should use same methodology for fair comparison |
| 4 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Market price data | Event-level bracket prices at T-24h with settlement outcomes | Contains KPHL, KORD, KDEN data with ground truth and settlement results | Some cities may have fewer 2026 events | Check event availability for 3 new cities |
| 5 | `data/external/ecmwf_archive/KPHL_ecmwf.csv` | ECMWF model temps | 4-model GFS/ICON/GEM/ECMWF temps for KPHL | 2024-2026 daily data, 4 model columns in Celsius | May have gaps on specific dates | Need to merge with HRRR data for full feature set |
| 6 | `strategies/weather_modeling/section_c_sigma_estimates.json` | Sigma estimates | Per-city sigma by month for CDF bracket probability | KLAX sigma_all=1.442F, KDEN sigma_all=4.145F± | KDEN sigma from old 4-model joint distribution — may change with HRRR | Use existing sigma as approximation; re-estimation would be more accurate but adds scope |
| 7 | `scripts/research/ev_pipeline_historical_backtest.py` | Backtest script | Full reusable pipeline logic | Uses _ridge_predict() with 4-model coefficients and Open-Meteo fallback | Specific to 4-model, no HRRR support | Need to add HRRR feature capability; may need new ridge coefficients |
| 8 | `strategies/weather_modeling/ridge_coefficients_4model.json` | Ridge coefficients | 4-model GFS/ICON/GEM/ECMWF weighted coefficients per city | Per-city coefficients for each model | Trained on 2024-2025 data, no HRRR weights | Need to decide: use existing 4-model coefs + add weight for HRRR? Or train new 5-model coefs? |

### Sources that Challenge / Complicate the Hypothesis

| # | URL/path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication |
|---|----------|------|----------------|---------------------|-------------------|-------------|
| 9 | KHOU original backtest result (-$5.48 maker PnL) | Prior result | KHOU lost money despite passing the gate (+0.029F advantage, now +0.088F with HRRR) | Gate-passing does not guarantee profitability; small advantage gives thin margin | Small N, single backtest methodology | New cities with 0.088-0.686F advantage are not guaranteed profitable |
| 10 | KSEA original result (-$0.65 maker PnL) | Prior result | KSEA lost money with +0.201F advantage (OM_only) | Even moderate advantage can produce negative PnL due to bracket structure | KSEA had OM-only features, not Ridge ensemble | HRRR lifts KSEA to +0.457F — but still need to check |
| 11 | `reports/research/ev_pipeline_backtest/per_city_results.csv` | Prior results | KLAX ($0.1306/trade, 74.2% WR) and KPHX ($0.1096/trade, 73.8% WR) dominate | High-advantage cities produce strong PnL, but there's variance | Cities with similar advantage may not replicate KLAX's performance | KDEN advantage (+0.686F) vs KLAX (+0.701F) — similar, but KDEN has higher intrinsic volatility |

### Additional Repo Artifacts

| # | URL/path | Type | Why it matters |
|---|----------|------|----------------|
| 12 | `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv` | Raw HRRR data | Provides per-date HRRR temps for all 13 cities — needed to merge with ECMWF archive |
| 13 | `data/external/ecmwf_archive/KDEN_ecmwf.csv` | ECMWF archive | KDEN 4-model temps — verify overlap with market data dates |
| 14 | `strategies/weather_modeling/ridge_coefficients_openmeteo.json` | Alternative coefficients | Open-Meteo based coefficients (possible alternative ensemble) |
| 15 | `resources/research_brief_template.md` | Template | Formal structure for this brief |

**Source counts**: 15 total sources (exceeds 8 minimum). 8 mechanism/data/microstructure sources (exceeds 5 minimum). 3 challenging sources.

## Falsification Criteria

1. **New cities unprofitable**: If KPHL, KORD, KDEN combined show negative maker PnL, the hypothesis is partially falsified — HRRR improves prediction but does not translate to tradeable edge for these cities.
2. **Total PnL decrease**: If the 13-city total maker PnL is less than the 10-city baseline (+$108.85), the HRRR-enhanced ensemble introduces noise rather than signal for EV trading.
3. **KHOU/KSEA remain negative**: If KHOU and KSEA still lose money despite HRRR improvements (KHOU +0.088F, KSEA +0.457F advantage), the translation from ensemble advantage to EV edge has a structural problem for marginal-edge cities.
4. **All 3 new cities have <50% win rate**: Even if PnL is positive, a win rate below 50% for new cities suggests the signal is not reliable enough for live trading.
5. **Per-trade PnL < $0.02 maker**: If the new cities produce average maker PnL below $0.02/trade, the edge exists but may be too small to justify the operational complexity.

## Data Plan

**Data required**:
1. Existing market data: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` (already loaded in original script)
2. Existing ECMWF archive: `data/external/ecmwf_archive/*_ecmwf.csv` (4 model temps per city, 2024-2026)
3. HRRR raw data: `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv` (per-date HRRR max temps, 2024-2026)
4. Sigma estimates: `strategies/weather_modeling/section_c_sigma_estimates.json` (per-city sigma)

**Ensemble approach**: Since we don't have formal 5-model Ridge coefficients (HRRR-trained), I will:
- Load the existing 4-model Ridge coefficients (trained on GFS/ICON/GEM/ECMWF)
- For cities, compute the 4-model Ridge prediction normally
- Then compute a blended prediction: `pred_hrrr = 0.7 * ridge_4model + 0.3 * hrrr_temp`
  - The 0.3 weighting is conservative relative to the HRRR integration analysis showing ~0.2-0.4 weight in the Ridge for HRRR
  - OR: compute simple average of 4-model Ridge + HRRR (more conservative)
- For comparison, also test: `pred = hr_temp` (HRRR standalone), `pred = (ridge + hrrr) / 2` (simple ensemble)

Better approach: Directly use the HRRR temps as the prediction where available, and blend with Ridge for the 4-model cities. The HRRR integration analysis showed that HRRR alone often beats the 4-model ensemble. But the Ridge+HRRR combination is best. Since we don't have 5-model Ridge coefficients, I'll use a weighted blend guided by the HRRR analysis results.

**Plan**: 
1. For each city and date, compute the 4-model Ridge prediction (same as original backtest)
2. Load HRRR temp for that date
3. Compute blended prediction: `pred = 0.6 * ridge_pred + 0.4 * hrrr` — this is conservative (analysis showed HRRR often gets higher weights in Ridge)
4. Also compute simple average as sensitivity check
5. Run the full EV pipeline using this blended prediction

## Leakage Risks

- **HRRR data is historical forecast data** (not actuals) — it's the forecast HRRR made at 00Z for that day's max temp. This is legitimate OOS data since the HRRR forecast was available at T-24h, matching the market data snapshot time.
- **Same time split as original**: The backtest uses 2026 data (Jan-Jun) with models trained on 2024-2025. No leakage from the 2026 data into training.
- **Sigma estimates**: Using sigma estimated from 2024-2025 training period only — no 2026 data contamination.

## Validation Split

- Same methodology as original backtest: 2026-01-01 to 2026-06-30 (full out-of-sample period)
- Models trained on 2024-2025 only
- Time-based, no shuffling (preserves temporal ordering)
- Walk-forward not used (consistent with original backtest for fair comparison)

## Execution Constraints

- Same as original backtest: 1 contract per trade, 100% fill rate assumed for maker, T-24h snapshot
- Kalshi fee schedule: $0.0055/contract taker fee, $0.0025/contract maker rebate
- 3 execution models: taker, maker (midpoint), maker (1/3 inside spread)
- Minimum EV threshold: |EV| >= $0.01 after fees
- Minimum spread of $0.02 for maker entry
- 3 new cities (KPHL, KORD, KDEN) may have different liquidity profiles — but at 1-contract size this is not a constraint

## Result Summary

(TBD — fill after analysis)
