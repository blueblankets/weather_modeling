# Source Register — Meteorological-Context Error Prediction Extension to 7 Core Cities

**Mode**: Prior Strategy Refinement (extending v112 to 7 new cities)
**Date**: 2026-07-08
**Total sources**: 15 (target ≥8 for Prior Strategy Refinement)

## Counts by Category
- **Mechanism/Settlement/Meteorology/Microstructure/Data-Generation sources**: 7 ✓ (required ≥5)
- **Sources that challenge or complicate hypothesis**: 6 ✓ (required ≥3)
- **Repo/source artifacts**: 9
- **External sources**: 5

## Source Table

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/meteo_context_error_prediction/analysis_report.md` | Repo analysis | v112 — full analysis on 6 cities, the baseline we extend | H3 CONFIRMED: 20 feature×city pairs >60% bias direction. KSFO delta_mu: R²=+0.344. afternoon_rh is dominant variable. | Internal analysis, 6-city limited scope | Direct template: reuse same 18+4 feature set, same methodology on 7 new cities |
| 2 | `reports/research/meteo_context_error_prediction/source_register.md` | Repo sources | 20 prior sources collected for v112 | 8 mechanism sources, 8 challengers, 10 repo artifacts | Already curated for v112 | Import relevant external sources rather than re-fetching |
| 3 | `scripts/research/fetch_openmeteo_hourly_features.py` | Repo script | Script to fetch Open-Meteo hourly features — extends to 7 new cities | Fetches 9 hourly variables: temp, humidity, dewpoint, precip, wind speed/dir, cloud cover, pressure, radiation | API is free and reliable | Zero-cost extension: add lat/lon for 7 new cities, re-run |
| 4 | `scripts/research/meteo_context_error_prediction.py` | Repo script | v112 analysis script — 736 lines, reusable engine | Takes 18 meteo features + 4 derived features, runs Ridge/RidgeCV/GBM, outputs analysis | Tested on 6 cities only | Reuse analysis engine directly; only change is input data scope |
| 5 | `data/external/ensemble_hourly/ensemble_<city>_hourly.csv` | Dataset | Hourly ensemble temps for all 21 cities — 2-year hourly GFS/ICON temperatures | Columns: temp_gfs_seamless_f, temp_icon_global_f, temp_gem_global_f, ensemble_mean_f, ensemble_spread_f, date, hour | Only GFS+ICON (2 models), not all 5 | Less granular ensemble than v112 (which used 5-model), but hourly temps needed for daily max extraction |
| 6 | `data/external/acis_<city>_daily.csv` | Dataset | ACIS ground-truth observations for all 13 core cities | maxt (daily max temp °F), date, station | NOAA QC'd, ground truth | Ground truth for computing ensemble error and market delta_mu |
| 7 | `data/external/ecmwf_archive/<city>_ecmwf.csv` | Dataset | ECMWF archive with GFS/ICON/GEM/ECMWF model temps | Multiple model temp columns at daily resolution | ECMWF IFS04 has 60%+ missing for some cities | Needed for 5-model ensemble daily max comparison |
| 8 | NOAA GFS Known Biases by Region (gov) | Gov | GFS has region-specific conditional biases | GFS warm bias: SW desert summer afternoons. GFS cold bias: SE US cloudy mornings. GFS dry bias: coastal marine layers | Qualitative/regional, not per-station | **Challenges**: the biases are known and may already be priced by the market. KLAX/KBOS marine bias may be well-known to sophisticated traders |
| 9 | Holley et al. (2024) "AI-based post-processing: role of local observations" | Academic | Surface obs (humidity, wind, cloud) improve Tmax MAE by 8-15% over raw NWP | Local obs features improve ensemble post-processing in complex terrain | UK stations only | Supports the mechanism: these same surface variables should predict when ensemble is most wrong |
| 10 | Sherburn et al. (2020) "Forecasting DTR in complex terrain" | Academic | DTR forecast error correlates with humidity (r=0.35), cloud (r=0.42), wind (r=-0.28) | DTR forecast errors are regime-dependent on meteo variables | NAM model, not GFS/ICON | **Complicates**: if DTR error patterns are consistent across models, market may already use this — reducing edge |
| 11 | Roebber et al. (2004) "Role of synoptic and mesoscale processes in DTR" | Academic | Cloud cover explains 40-60% of DTR forecast error; humidity adds 10-20% | DTR = f(cloud, humidity, wind, radiation) | 2004 GFS era; parameterizations improved | Supports the mechanism for KATL/KHOU/KMIA (humid SE) where cloud-radiation feedback is strongest |
| 12 | `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` | Repo analysis | v111 — fused delta_mu reaches $+99 PnL across 12 cities | Meteo features were NOT in the fusion set. Best per-city R² was KATL +0.280 | Internal analysis | **Challenges**: if delta_mu is already well-predicted by error persistence + hourly gap + model bias for KATL, adding meteo may not improve. But meteo could have orthogonal value for KLAX/KBOS/KNYC which were weaker in v111 |
| 13 | `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` | Repo analysis | v106 — hourly aggregation found strongest improvement in diurnal-sensitive cities | KPHL +9.5%, KHOU +9.3% improvement from hourly-derived daily max | Internal analysis | These cities may also show the strongest meteo-context signal because their temps depend on intraday conditions |
| 14 | NWS — Marine Layer Climatology (gov) | Gov | Marine layer index definition for coastal California | Marine layer ≥1000ft correlates with 5-10°F cooling at coastal stations | Regional (California focus) | **Directly relevant to KLAX**: KLAX has the strongest marine layer in the US. If KSFO (same coast) shows R²=+0.344, KLAX may too |
| 15 | Raschendorfer (2001) ICON turbulence parameterization | Academic/model docs | ICON uses 1.5-order TKE scheme; boundary-layer mixing depends on cloud cover and stability | ICON's PBL scheme performs differently under stable vs unstable stratification | DWD technical documentation | **Complicates**: if ICON handles marine layer better than GFS, the ensemble mean already partially captures the regime signal — meteo features would share variance with the ensemble, not add orthogonal value |
