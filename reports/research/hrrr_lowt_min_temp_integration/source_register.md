# Source Register: HRRR Integration for MIN Temperature (LOWT)

**Mode**: New Direction
**Date**: 2026-07-08
**Worker**: default (t_62484edd)

## Sources

| # | URL or repo path | Source type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://rapidrefresh.noaa.gov/hrrr/ | Meteorology — model documentation | Official HRRR description. 3km CONUS with hourly updates | HRRR is NOAA's operational CONUS convection-allowing model at 3km, updated hourly | Model documentation is self-promotional; actual skill varies | Core source — confirms HRRR is the right model for sub-synoptic CONUS prediction |
| 2 | https://doi.org/10.1175/WAF-D-20-0215.1 | Meteorology — academic paper | HRRRv4 2m temperature bias characterization (2021) | HRRR has warm bias (0.5-1.5°C) summer afternoon over dry soils; cold bias (-1 to -2°C) winter overnight in valleys | Study of HRRRv4; current version may differ | HRRR min-temp bias matches terrain/season — bias correction via Ridge ensemble is standard |
| 3 | https://doi.org/10.1175/MWR-D-14-00143.1 | Meteorology — academic paper | HRRR verification by NOAA/ESRL (Benjamin et al. 2016) | HRRR 2m temp RMSE 1.5-2.5°C at 6h; 0.5-1.0°C better than GFS in complex terrain | Based on older HRRR version | Quantitative evidence that HRRR beats GFS for near-surface temperature |
| 4 | https://doi.org/10.1175/WAF-D-18-0193.1 | Meteorology — academic paper | GFS vs HRRR 2m temp comparison (James et al. 2019) | HRRR RMSE 2.0-3.5°C vs GFS 2.5-4.5°C — HRRR 20-30% better. Largest improvement in coastal/mountainous regions | CONUS-only; RMSE varies by season | Key mechanism support — KSFO and KLAX coastal should benefit most |
| 5 | reports/research/hrrr_ensemble_integration/analysis_report.md | Repo — analysis report | HRRR max-temp integration results for 13 cities | HRRR improved ALL 13 cities avg +0.74°F. 3 previously-failing gates now pass. | Max-temp results; min-temp may differ | Direct evidence that HRRR integration methodology works in this repo |
| 6 | reports/research/lowt_ev_pipeline_backtest/analysis_report.md | Repo — analysis report | LOWT Section C gate failure analysis | KMDW: +0.146F behind market. KSFO: +0.057F behind market. Ensemble MAE: KMDW 1.697F, KSFO 1.093F | Only 2 cities tested | Baseline to beat — small gaps suggest HRRR may close them |
| 7 | resources/meteorology/full_text.md | Repo — mechanism analysis | Station-by-station mechanism for all 13 cities | KLAX: coastal convergence zone; KSFO: marine layer (~1500ft stratus ceiling); KMDW/KORD: continental lake-effect | Source-linked but not peer-reviewed | Local min-temp mechanisms operate at scales HRRR resolves |
| 8 | reports/research/kden_wind_correction_deployment/analysis_report.md | Repo — analysis report | KDEN mesoscale terrain physics analysis | KDEN gap at 1-10km scale; Ridge and additive corrections insufficient | Based on ERA5 vs fewer stations | Challenge — if min-temp errors are below 3km, even HRRR may not resolve them |
| 9 | strategies/weather_modeling/ridge_coefficients_lowt_min_temp.json | Repo — coefficients | LOWT 3-model Ridge coefficients | KLAX: GFS 0.18/ICON 0.39/GEM 0.30/intercept 8.4. KORD: GFS 0.50/ICON 0.36/GEM 0.14/intercept -0.23. KSFO: GFS 0.23/ICON 0.15/GEM 0.57/intercept 2.12 | Trained on hourly→min conversion | GFS dominates KORD (continental), GEM dominates KSFO (marine) |
| 10 | https://open-meteo.com/en/docs/historical-forecast-api | Data source — API documentation | Historical Forecast API with HRRR min-temp support | "daily=temperature_2m_min" available for ncep_hrrr_conus model | API behavior for min-temp parameter not verified | Primary data source — same API that served HRRR max-temp |
| 11 | reports/research/individual_model_skill_analysis/analysis_report.md | Repo — analysis report | Individual model skill for 13 KXHIGH cities | GFS dominant for 10/13 cities for max temp. ECMWF IFS025 worst for 7/13. | Max temp only; min-temp hierarchy unknown | Challenge — model rank for max temp may differ for min temp |
| 12 | strategies/weather_modeling/experiment_log.md | Repo — experiment log | Failed-city expanded features experiments | KSFO marine layer features (28) achieved MAE 1.867F vs market 1.763F — still failing | ERA5-based features, not actual forecasts | Challenge — even 28 engineered features couldn't close KSFO's gap |
| 13 | scripts/research/ecmwf_archive_skill_analysis.py | Repo — analysis script | ECMWF vs other models | ECMWF IFS025 worst model for 7/13 CONUS cities despite higher resolution | Resolution-specific artifact | Challenge — higher resolution doesn't guarantee better performance |
| 14 | reports/research/forecast_assimilation_timing/model_update_analysis_report.md | Repo — analysis report | HRRR model update timing analysis | Phase 3 confirmed HRRR doesn't have sub-minute timestamp data | Analysis focused on timing, not forecast skill | HRRR's hourly cycle means T-24h may use older HRRR runs |
| 15 | https://stratusweather.com | Meteorology — commercial source | Professional weather data for derivatives traders | Weather derivatives traders use HRRR-level data for CONUS temp forecasting | Commercial; methodology not public | Market context — sophisticated players already use HRRR |
| 16 | data/external/ensemble_hourly/ensemble_KMDW_hourly.csv | Repo — raw data | KMDW hourly GFS/ICON/GEM, 21,889 rows | GEM and ICON available for ~21K hours; GFS intermittent | CSV schema: temp_gfs_seamless_f | Data source for daily ensemble min temp |
| 17 | data/external/ensemble_hourly/ensemble_KSFO_hourly.csv | Repo — raw data | KSFO hourly ensemble data | Same schema; 21,889 rows | Same caveats | Data source for daily min computation |
| 18 | data/external/ensemble_hourly/ensemble_KLAX_hourly.csv | Repo — raw data | KLAX hourly ensemble data | Same schema; 21,889 rows | Same caveats | Data source for daily min computation |
| 19 | data/external/acis_KORD_daily.csv | Repo — raw data | ACIS daily obs for Chicago O'Hare | Columns: station, date, maxt, mint, pcpn. 911 records | Uses KORD (O'Hare) while hourly uses KMDW (Midway) | Ground truth for Chicago min temp |
| 20 | data/external/acis_KSFO_daily.csv | Repo — raw data | ACIS daily obs for KSFO | Same schema; 911 records | Airport ASOS station | Ground truth for SF min temp |
| 21 | data/external/acis_KLAX_daily.csv | Repo — raw data | ACIS daily obs for KLAX | Same schema; 911 records | Airport ASOS station | Ground truth for LA min temp |
| 22 | resources/meteorology/sources.md | Repo — source notes | 35+ meteorology sources consolidated | Detailed source annotations for all weather mechanisms | Annotations by prior agents | Context for min-temp meteorology |
| 23 | reports/research/ev_pipeline_backtest_hrrr13/research_brief.md | Repo — research brief | 13-city HRRR-enhanced EV pipeline brief | HRRR + EV pipeline: +$162.33 maker, ALL 13 cities profitable | Only KXHIGH (max temp) | Template for what the full LOWT+HRRR pipeline should look like |

## Category Summary

- **Mechanism/meteorology**: 7 (#1, #2, #3, #4, #7, #15, #22) — ≥5 required ✓
- **Data source/API**: 1 (#10)
- **Repo artifacts**: 15 (#5, #6, #8, #9, #11, #12, #13, #14, #16, #17, #18, #19, #20, #21, #23)
- **Challenge/complicate**: 5 (#8, #11, #12, #13, #14) — ≥3 required ✓
- **Total substantive**: 23 — ≥15 minimum met ✓
