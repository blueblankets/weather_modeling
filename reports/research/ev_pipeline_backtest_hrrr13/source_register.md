# Source Register: 13-City EV Pipeline Backtest with HRRR-Enhanced Ensemble

**Mode**: Prior Strategy Refinement
**Date**: 2026-07-08
**Researcher**: default agent

## Source Count Summary

| Category | Count | Minimum |
|----------|-------|---------|
| Total substantive sources | 15 | 8 |
| Mechanism/microstructure/data-gen sources | 8 | 5 |
| Challenging/complicating sources | 3 | 3 |

## Source Register

### Mechanical / Microstructure / Data-Generation Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/weather_modeling/section_c_gate_results.csv` | Gate results CSV | Shows per-city ensemble MAE vs market MAE with 4MODEL+HRRR feature set | KDEN: ensemble 1.242F vs market 1.928F (+0.686F); KPHL: 1.043F vs 1.617F (+0.574F); KORD: 1.186F vs 1.650F (+0.464F) | N=180 test days OOS; gate methodology uses last 180 days of 912-day dataset | Three new cities have advantages comparable to KLAX (+0.701F) which produced +$23.38 maker PnL |
| 2 | `reports/research/hrrr_ensemble_integration/ensemble_results.csv` | HRRR analysis results | Per-city comparison of 4-model vs 5-model+HRRR vs GFS+HRRR ensembles | GFS+HRRR two-model nearly as good as 5-model for most cities; mean MAE improvement 0.74°F | Only tested on 2024-2026 ECMWF archive, not on full 10-year period | May be able to use simpler GFS+HRRR blend if 5-model coefficient training is out of scope |
| 3 | `reports/research/ev_pipeline_backtest/backtest_results.csv` | Original backtest output | Full per-trade data for original 10-city backtest (baseline) | 2,057 maker trades, $108.85 total, 65.8% WR across 10 cities | Uses 4-model Ridge only; 100% maker fill assumption | Direct comparison target for 13-city HRRR-enhanced run |
| 4 | `reports/research/ev_pipeline_backtest/per_city_results.csv` | Per-city PnL | Original per-city breakdown | KLAX: $0.1306/trade (74.2% WR); KHOU: -$0.0248/trade (54.9% WR); KPHX: $0.1096/trade (73.8% WR) | PnL variance across cities even with positive ensemble advantage | New cities with similar advantages may not replicate KLAX; edge translation is not monotonic |
| 5 | `scripts/research/ev_pipeline_historical_backtest.py` | Script source | Complete pipeline logic for reproducing and modifying the backtest | Uses `_ridge_predict()` function that computes weighted sum of 4 model temps + intercept; uses `get_sigma()` monthly CDF approach | Assumes Ridge coefficients already trained; no HRRR integration path | Need to modify prediction function to use blended 4-model+HRRR or train new 5-model coefficients |
| 6 | `strategies/weather_modeling/ridge_coefficients_4model.json` | Ridge coefficients JSON | Per-city GFS/ICON/GEM/ECMWF weighted coefficients | KLAX: gfs=0.976, icon=0.142, gem=-0.128, ecmwf=-0.002, intercept=1.031; KDEN: gfs=0.547, icon=0.574, gem=-0.238, ecmwf=0.038, intercept=17.618 | Trained on 2024-2025 data without HRRR as a feature | Existing coefficients are valid for the 4-model component; need to determine how to blend with HRRR |
| 7 | `strategies/weather_modeling/section_c_sigma_estimates.json` | Sigma estimates JSON | Per-city sigma by month for CDF bracket probability mapping | KLAX sigma_all=1.442F (range 0.77-2.09 by month); KDEN sigma_all=4.145F; KORD sigma_all=3.089F | Sigma estimated from 4-model residual distribution; may change with HRRR integration | Using existing sigma underestimates prediction accuracy for improved cities, making this backtest conservative |
| 8 | `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv` | Raw HRRR forecasts | Per-date HRRR daily max temperature forecasts for all 13 cities, 2024-2026 | 912 days per city; data sourced from Open-Meteo Historical Forecast API (ncep_hrrr_conus model) | Historical forecast data — reflects what HRRR predicted at 00Z, not the observed actual | Direct input for blended prediction — available for all 13 cities on all relevant dates |

### Challenging / Complicating Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 9 | `reports/research/ev_pipeline_backtest/per_city_results.csv` — KHOU row | Prior result | KHOU (-$5.48 maker) passed gate by +0.029F but still lost money | Gate-passing does not guarantee EV profitability; a small ensemble advantage (0.088F with HRRR) may not translate | Single backtest methodology; may underestimate low-advantage city PnL | KPHL advantage (+0.574F) is much larger, but KHOU/KSEA with HRRR (+0.088/+0.457F) are uncertain |
| 10 | `reports/research/ev_pipeline_backtest/per_city_results.csv` — KSEA row | Prior result | KSEA (-$0.65 maker) with +0.201F advantage (OM_only features) | Moderate ensemble advantage can still produce negative PnL due to bracket structure and settlement distribution | KSEA used OM_only features, not Ridge ensemble; HRRR lifts to +0.457F but mechanism differs | Corroborates that ensemble advantage → EV edge translation has noise; need sufficient margin |
| 11 | Original backtest results — KPHX ($0.1096/trade) vs KSEA (-$0.0029/trade) | Prior result | Demonstrated that cities with similar gate status can have 100x per-trade PnL differences | Gate-passing +0.144F (KPHX, $0.1096/trade) outperforms +0.201F (KSEA, -$0.0029/trade) | Explained by OM-only vs SAFE features | City-specific factors beyond ensemble advantage drive PnL — new cities might not follow KLAX pattern |

### Additional Repo Artifacts

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 12 | `data/external/ecmwf_archive/KPHL_ecmwf.csv` | ECMWF model data | Check data availability for KPHL (new city) | Contains temp_gfs_seamless, temp_icon_global, temp_gem_global, temp_ecmwf_ifs04, temp_ecmwf_ifs025 columns | May have gaps for specific dates in 2026 | Need to verify overlap with market data dates for all 3 new cities |
| 13 | `data/external/ecmwf_archive/KORD_ecmwf.csv` | ECMWF model data | Check data availability for KORD (new city) | Same schema as KPHL | Same caveats | Same verification needed |
| 14 | `data/external/ecmwf_archive/KDEN_ecmwf.csv` | ECMWF model data | Check data availability for KDEN (new city) | Same schema as KPHL | Same caveats | Same verification needed |
| 15 | `reports/research/hrrr_ensemble_integration/analysis_report.md` | HRRR full analysis report | Comprehensive documentation of HRRR integration methodology and results | HRRR improves ALL 13 cities (0.14°F to 1.83°F); KDEN 59.5% reduction; GFS+HRRR 2-model nearly as good as 5-model | All results from single OOS test (last 180 days); no walk-forward | Gives confidence in 2-model (GFS+HRRR) or blended approach as alternative to 5-model Ridge |
