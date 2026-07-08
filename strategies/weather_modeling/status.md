# Strategy Status

Status: validated — ensemble beats market for **10/13 tracked cities** with Open-Meteo hourly features

## Latest Result (2026-07-07 18:00 UTC) — KDEN Wind-Direction Feature Tested, Deferred

### Key Finding: KDEN Wind-Direction Correction Tested — Structural Gap Confirmed

Wind-direction quadrant bias features (from Phase 2 analysis, R²=0.124) were tested as engineered Ridge features against KDEN's Section C gate. Results:

| Feature Set | 75/25 MAE | Advantage | Gate |
|---|---|---|---|
| BASELINE (4 model temps) | 3.101F | -1.173F | FAIL |
| MODEL+WIND (model + wind quadrants) | 2.802F | -0.874F | FAIL |
| MODEL+WIND+INTERACTION (best) | **2.780F** | **-0.852F** | FAIL |

**Conclusion**: Wind features improve MAE by 10.4% (+0.32F) but 0.85F structural gap remains vs market MAE (1.928F). KDEN's complex terrain problem requires 1-10km mesoscale data beyond this repo's capability. **KDEN deferred alongside KORD and KPHL.**

### Gate-Passing Cities (10 confirmed)

| City | Best Features | Ensemble MAE | Market MAE | Advantage | N |
|---|---|---|---|---|---|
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

### Failing Cities — All 3 Confirmed Structurally Hard

| City | Best MAE | Market MAE | Gap | Bottleneck | Status |
|------|---------|-----------|-----|-----------|--------|
| KPHL | 1.780F | 1.617F | +0.163F | Limited data; feature saturation | **DEFERRED** |
| KORD | 2.259F | 1.650F | +0.609F | Great Lakes thermal mass | **DEFERRED** |
| KDEN | 2.780F | 1.928F | +0.852F | Complex terrain (Chinook, mountain waves) | **DEFERRED** — wind features tested, structural gap confirmed |

### Research completed this cycle
- KDEN wind-direction bias correction: tested as Ridge feature (10.4% improvement), post-hoc additive (18.3% better), neither closes gate
- All 3 failing cities now confirmed as structurally hard — KPHL (data saturation), KORD (lake breeze), KDEN (complex terrain)
- NEXT_ACTIONS.md #2 resolved (do not deploy)
- Recommendation: Focus resources on 10 gate-passing cities (EV pipeline, market making, signal monitoring)
