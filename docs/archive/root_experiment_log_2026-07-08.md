> **HISTORICAL — NON-AUTHORITATIVE.** This root-level experiment log is retired.
> Current evidence is indexed by `/reports/research/INDEX.md`.

# Experiment Log — Meteological-Context Error Prediction

## v113: 7-City Extension (2026-07-08)
**Mode**: Prior Strategy Refinement
**Hypothesis**: Exogenous meteorological features predict ensemble error, delta_mu, and bias direction for 7 new core cities (KLAX, KHOU, KATL, KMIA, KNYC, KBOS, KDCA).
**Falsification**: 4/4 criteria PASS

### Inputs
- 7 new Open-Meteo hourly features files (KLAX through KDCA, 920 rows each)
- Existing ECMWF/ACIS/HRRR data
- 120d rolling Ridge ensemble (GFS/ICON/GEM/ECMWF/HRRR)
- 18 meteo features + 4 derived features
- Ridge/RidgeCV for H1, H2, H3 analysis

### Results
- **H1 (Error Regime)**: REJECTED — only KMIA afternoon_rh r=0.208 >0.20. Best regression R²=+0.037 (KLAX). No desert cities.
- **H2 (Delta_mu)**: BREAKTHROUGH — KMIA ΔR²=+0.2624 (Ridge), KBOS ΔR²=+0.2205 (RidgeCV), KHOU ΔR²=+0.1547 (RidgeCV). 3 cities with positive ΔR² vs v112's 1.
- **H3 (Bias Direction)**: CONFIRMED — 92 pairs >55%, 24 >60%. KHOU afternoon_rh 66.5% (beats v112 best).

### Next Steps
- Merge KMIA/KBOS/KHOU meteo features into v111 fusion model
- Add KHOU afternoon_rh (66.5%), KNYC wind_dir (63.7%), KBOS morning_rh (61.6%), KMIA rh_mean (61.3%) as bias direction overlays
- Write combined 13-city meteo-context bias direction deployment catalog

## v112: 6-City Baseline (2026-07-08)
**Mode**: New Direction
**Hypothesis**: Exogenous meteorological variables (humidity, cloud, wind, pressure, radiation, marine suppression) predict ensemble error and market delta_mu beyond model temps alone.
**Falsification**: 1/4 criteria PASS, 2 partially confirmed

### Inputs
- 6 cities with Open-Meteo hourly features (KSFO, KSEA, KPHX, KDEN, KORD, KPHL)
- 120d rolling Ridge 5-model ensemble
- 18 meteo features + 4 derived features
- Ridge, RidgeCV, GBM models

### Results
- **H1 (Error Regime)**: PARTIALLY CONFIRMED — KDEN R²=0.142, KPHX R²=0.097; only 1/126 pairs r>0.20
- **H2 (Delta_mu)**: PARTIALLY CONFIRMED (KSFO only) — KSFO RidgeCV ΔR²=+0.1299
- **H3 (Bias Direction)**: CONFIRMED — 20 pairs >60%, 4 cities represented. KSEA morning_rh 64.1%
