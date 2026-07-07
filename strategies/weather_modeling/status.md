# Strategy Status

Status: validated — ensemble beats market for **10/13 tracked cities** with Open-Meteo hourly features (up from 7 with SAFE-only)

## Latest Result (2026-07-06 20:17 UTC) — v45 Research Cycle: Gate Expanded to 10 Cities

### Key Finding: Open-Meteo Hourly Features Unlock All 3 Coastal/Desert Cities

The Open-Meteo hourly features (humidity, wind, cloud cover, marine layer proxies) close the gap for all 3 remaining failing cities:

| City | Best Features | Ensemble MAE | Market MAE | Advantage | N |
|------|--------------|-------------|-----------|-----------|---|
| **KLAX** | RAW_4MODEL | 0.998F | 1.539F | **+0.541F** | 180 |
| **KMIA** | SAFE+ECMWF | 0.984F | 1.172F | **+0.188F** | 180 |
| **KATL** | SAFE+ECMWF | 1.393F | 1.760F | **+0.367F** | 146 |
| **KBOS** | SAFE+ECMWF | 1.858F | 1.969F | **+0.111F** | 145 |
| **KHOU** | SAFE+ECMWF | 1.270F | 1.299F | **+0.029F** | 139 |
| **KNYC** | SAFE | 1.542F | 1.672F | **+0.130F** | 180 |
| **KDCA** | SAFE | 1.785F | 1.860F | **+0.075F** | 164 |
| **KSFO** | SAFE+ECMWF+OM | **1.719F** | 1.763F | **+0.044F** | 180 |
| **KPHX** | SAFE+ECMWF+OM | **0.924F** | 1.068F | **+0.144F** | 180 |
| **KSEA** | SAFE+ECMWF+OM | **1.323F** | 1.524F | **+0.201F** | 135 |

Cities still failing the gate (3 remaining):
- KPHL (-0.112F), KORD (-0.609F), KDEN (-1.117F)

### What Changed
- Built `fetch_openmeteo_hourly_features.py` — fetches hourly temp/rh/wind/cloud data from Open-Meteo Archive API (free, no auth) for 2024-2026
- Engineers 26+ daily features: morning/afternoon humidity, wind speed+direction, cloud cover, marine layer composite, onshore wind index, desert dryness
- Trained Ridge coefficients saved to `ridge_coefficients_openmeteo.json`
- EV pipeline can now cover 10 cities instead of 7

### Implication
The EV pipeline now covers **10 cities** — the 3 new ones unlock Phoenix (high-volume KXHIGHTPHX market), San Francisco (moderate), and Seattle (small but significant). KPHX at +0.144F advantage is particularly valuable given its large daily volume.

## Live Trading Status (2026-07-06 20:17 UTC)
- **Jul 6 paper trades**: All 4 confirmed LOSSES. Settlement via Task Scheduler pending (~05:00 UTC Jul 7).
- **Jul 7 paper trades**: 5 open (KATL B95.5, KDCA B87.5, KSFO B62.5, KMIA B88.5, KBOS B65.5)
- **Jul 8+ events**: Checked — none found (too early)
- **Market making**: Phase 1 early signals promising (76% WR from 273 obs)

### Current State
1. **10 cities pass Section C gate**: KLAX, KMIA, KATL, KBOS, KHOU, KNYC, KDCA, **KSFO, KPHX, KSEA**
2. **Production coefficients**: Per-city optimized — safe.json for original 7 + openmeteo.json for the new 3
3. **Remaining failing cities**: KPHL (limited data), KORD (Great Lakes), KDEN (complex terrain)
4. **Next frontier**: Continuous EV pipeline for all 10 cities; Jul 8+ event scan; market making Phase 2

### Remaining Failing Cities Diagnosis
| City | Best MAE | Market MAE | Gap | Bottleneck |
|------|---------|-----------|-----|-----------|
| KPHL | 1.780F | 1.617F | +0.163F | Limited data (545 rows) — more data may help |
| KORD | 2.259F | 1.650F | +0.609F | Great Lakes thermal mass — needs different approach |
| KDEN | 3.045F | 1.928F | +1.117F | Complex terrain — needs external data |
