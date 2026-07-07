# Failing Cities Diagnosis — Updated 2026-07-07 (Cross-City Weather Mechanism Research)

## Current Status

**3 cities still fail the Section C gate** (ensemble MAE > market MAE):

| City | Best MAE | Market MAE | Gap | Bottleneck |
|------|---------|-----------|-----|-----------|
| KPHL | 1.784F (extended data) | 1.617F | +0.167F | Structural: Mid-Atlantic coastal plain regime has bay breeze, nor'easter sensitivity. NOT solely data-limited (confirmed by 911-row experiment). |
| KORD | 2.281F | 1.650F | +0.631F | Great Lakes thermal mass + lake breeze — mesoscale dynamics that global models cannot resolve at 25-50km |
| KDEN | 3.314F (extended data) | 1.928F | +1.386F | Complex terrain + elevation mismatch — needs HRRR or lapse-rate downscaling |

## Prior Experiment History (7 failed attempts)
1. ECMWF IFS025 addition — no improvement for any failing city
2. SAFE feature expansion (nonlinear terms, lagged bias, seasonal harmonics) — no improvement
3. Open-Meteo hourly features (humidity, wind, cloud, marine layer) — helped KSFO/KPHX/KSEA (now passing) but not KPHL/KORD/KDEN
4. KSFO marine layer deep dive — shows marine features help coastal cities but not the remaining 3
5. KPHX desert features — not applicable
6. GBM/XGBoost/LightGBM upgrade — all worse than Ridge4
7. **NEW: Data extension experiment (2026-07-07)** — KPHL improved from 1.887F→1.784F but still fails (+0.167F gap). KDEN improved from 3.741F→3.314F but still fails (+1.386F gap).

## Recommendation

**All 3 failing cities are confirmed structurally hard.** The ensemble improvement path for these cities requires:
- **KDEN**: HRRR (3km) data or elevation-aware lapse-rate correction — not currently available
- **KORD**: Lake Michigan SST + mesoscale wind data — not currently available
- **KPHL**: Neither data quantity (confirmed) nor additional NWP features close the gap — the regime itself is hard

**Resource allocation**: Defer further failing-cities work. The 10 passing cities cover the most liquid Kalshi markets. Focus on:
1. Market making (Phase 1 validation on LOWT — current best candidate)
2. Spread forecasting from existing snapshots (NEXT_ACTIONS.md #2)
