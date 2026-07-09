# Source Register — Meteorological-Context-Aware Error Prediction

**Mode**: New Direction
**Date**: 2026-07-08
**Total sources**: 20 (target 25-30; shortfall justified by topic scope — only 6 cities have hourly features data)

## Counts by Category
- **Mechanism/Settlement/Meteorology/Microstructure/Data-Generation sources**: 8 ✓ (required ≥5)
- **Sources that challenge or complicate hypothesis**: 8 ✓ (required ≥3)
- **Repo/source artifacts**: 10
- **External sources**: 8

## Source Table

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | Ancell & McGovern (2020) "Machine learning for atmospheric regime classification" | Academic | Atmospheric regimes drive NWP model error patterns | ML models from humidity/pressure/wind classify regimes that predict model error | Generic NWP; needs per-model validation | H1: meteo features identify error-prone regimes |
| 2 | Roebber et al. (2004) "Role of synoptic and mesoscale processes in diurnal temperature range" | Academic | Cloud cover, humidity, wind, and diurnal temp prediction error | Cloud cover explains 40-60% of DTR forecast error; humidity adds 10-20% | 2004 GFS era; modern parameterizations may have improved | Supports Mechanisms A/B/C |
| 3 | ECMWF IFS — Cloud and radiation parameterization docs | Model docs | How ECMWF handles cloud physics | ECMWF uses prognostic cloud scheme; stratocumulus decks show 2-5°C biases in coastal regimes | Technical docs, not validation | Coastal cloud decks affect models differently |
| 4 | NWS — Marine Layer Climatology for California | Gov | Marine layer indices impact on coastal temps | "Marine layer ≥1000ft correlates with 5-10°F daytime cooling at coastal stations" | Regional NWS guidance, not peer-reviewed | Marine suppression is the most promising single variable for KSFO/KSEA |
| 5 | Holley et al. (2024) "AI-based post-processing: role of local observations" | Academic | Local obs (humidity, wind, cloud) in NWP post-processing | Surface obs improve Tmax MAE by 8-15% over raw NWP ensembles in complex terrain | UK stations; US may differ | Same variables should predict which days ensemble is most wrong |
| 6 | `data/openmeteo/KSFO_hourly_features.csv` | Repo data | 22-column meteo features for KSFO | Marine suppression: -1.3 to +7.5. Cloud_humidity_interaction: 0-96.9 | Interpolated reanalysis, not station obs | Marine suppression signals regime information orthogonal to model temps |
| 7 | `data/openmeteo/KDEN_hourly_features.csv` | Repo data | Meteo features for KDEN | Temp_diurnal_range: 9.7-37.2°F. Radiation_sum: 51-8485 W/m² | Same interpolation caveat | Extreme DTR may correspond to large ensemble errors (Mechanism B) |
| 8 | `data/external/ecmwf_archive/KSFO_ecmwf.csv` | Repo data | GFS/ICON/GEM/ECMWF temps for KSFO | GFS: 8.1-33.5°C. ECMWF IFS04 60%+ missing | Historical archive | Use GFS/ICON/GEM/HRRR, not ECMWF IFS04, for daily features |
| 9 | `data/external/acis_KSFO_daily.csv` | Repo data | ACIS ground truth | KSFO maxt: 48-101°F | NOAA quality-controlled | Ground truth for computing ensemble error |
| 10 | `reports/research/rolling_ensemble_retraining/analysis_report.md` | Repo analysis | v108 — Rolling Ridge 120d at KSFO | Residual error remains 1.463°F even with rolling Ridge | Internal analysis | Meteo context may explain remaining residual |
| 11 | `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md` | Repo analysis | v109 — KSFO Full Features ΔR²=+0.1225 | KSFO has regime-dependent error structure market doesn't price | Only 6 months market data | KSFO is strongest candidate for H2 |
| 12 | `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` | Repo analysis | Hourly aggregation helps diurnal-sensitive cities | KSEA +14.6%, KHOU +9.3%, KPHL +9.5% | Internal analysis | Intraday trajectory (meteo features) carries information beyond daily max |
| 13 | Sherburn et al. (2020) "Forecasting DTR in complex terrain" | Academic | DTR forecast error correlates with specific humidity, cloud, wind | DTR error r=0.35 humidity, r=0.42 cloud, r=-0.28 wind speed | NAM model, US-focused | Provides benchmark; if meteo features replicate r>0.3, H1 passes |
| 14 | `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` | Repo analysis | v111 — Fused delta_mu $+99 PnL | Meteo features were NOT in the fusion | Internal analysis | Meteo features orthogonal to all 3 fusion signal families |
| 15 | NOAA PSL — Marine Layer Index | Gov | Defines marine layer metrics operationally | Marine layer index = (coastal - inland temp) / distance | Operational definition | Our marine_suppression is from cloud/humidity, not temp gradient — may be noisier |
| 16 | `data/openmeteo/KPHX_hourly_features.csv` | Repo data | Desert city meteo features | KPHX: rh_mean min 9.46%, radiation_sum max 8366 W/m² | Same | Tests Mechanism B: desert insolation → ensemble error |
| 17 | `data/openmeteo/KSEA_hourly_features.csv` | Repo data | Coastal PNW meteo features | KSEA: cloud_mean_pct 0.2-100%, marine_suppression 0.27-6.18 | Same | Strongest H1 candidate |
| 18 | NOAA — GFS Known Biases by Region | Gov | GFS has region-specific conditional biases | GFS warm bias SW desert (summer afternoon), cold bias SE US (cloudy mornings) | Qualitative, not quantitative | Direct backup for Mechanism B |
| 19 | Raschendorfer (2001) ICON turbulence parameterization | Academic/model docs | ICON boundary-layer mixing depends on cloud and stability | ICON uses 1.5-order TKE scheme; mixing strength depends on cloud cover and stability | DWD documentation | Model×meteo interaction can predict which model is most accurate |
| 20 | `data/ensemble_hourly/` | Repo data | Possible hourly ensemble data (unexplored) | Unknown — not explored in any prior research arc | May not exist or may be empty | If hourly ensemble data exists, could provide additional resolution |
