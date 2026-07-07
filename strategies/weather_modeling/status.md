# Strategy Status

Status: validated — ensemble beats market for 7/13 tracked cities with engineered SAFE features (up from 4 with raw 4-model)

## Latest Result (2026-07-07 02:46 UTC) — Section C Gate Expanded: 7 Cities Pass

### Key Finding: SAFE Features Unlock 3 Additional Gate-Passing Cities

The engineered SAFE features (model disagreement, lagged bias, trend, ECMWF) expand the gate from 4 cities → **7 cities**:

| City | Best Features | Ensemble MAE | Market MAE | Advantage | N |
|------|--------------|-------------|-----------|-----------|---|
| **KLAX** | RAW_4MODEL | 0.998F | 1.539F | **+0.541F** | 180 |
| **KMIA** | SAFE+ECMWF | 0.984F | 1.172F | **+0.188F** | 180 |
| **KATL** | SAFE+ECMWF | 1.393F | 1.760F | **+0.367F** | 146 |
| **KBOS** | SAFE+ECMWF | 1.858F | 1.969F | **+0.111F** | 145 |
| **KHOU** | SAFE+ECMWF | 1.270F | 1.299F | **+0.029F** | 139 |
| **KNYC** | SAFE | 1.542F | 1.672F | **+0.130F** | 180 |
| **KDCA** | SAFE | 1.785F | 1.860F | **+0.075F** | 164 |

Cities still failing the gate (market beats ensemble):
KPHX (-0.424F), KPHL (-0.112F), KSFO (-0.247F), KORD (-0.631F), KSEA (-0.798F), KDEN (-1.211F)

**Implication**: The EV pipeline can now be built for 7 cities instead of 4. The engineered features (SAFE) are especially valuable for Gulf Coast (KHOU), Northeast (KNYC, KDCA), and ECMWF-boosted models.

### KHOU Deep Experiment Result
Best KHOU ensemble (SAFE+ECMWF): MAE=1.270F vs market=1.299F (gap=-0.029F). While narrow, this confirms KHOU marginally passes the gate — the first time KHOU has been actionable.

### Per-City Best Feature Set (for EV pipeline production)

- KLAX, KMIA, KATL: SAFE+ECMWF Ridge (gives lowest overall MAE)
- KBOS: SAFE+ECMWF Ridge (required — raw 4-model fails by 0.018F)
- KHOU: SAFE+ECMWF Ridge (required — raw 4-model fails by 0.048F)
- KNYC, KDCA: SAFE Ridge without ECMWF (ECMWF slightly worse for these two)
- Failing cities: need fundamentally different approach (not just more features)

### Live Trading Status (2026-07-07 03:05 UTC)
- **Jul 6 paper trades**: All 4 confirmed LOSSES (bid=0.000). Settlement via Task Scheduler pending (~05:00 UTC).
- **Jul 7 paper trades**: 5 open (KATL B95.5, KDCA B87.5, KSFO B62.5, KMIA B88.5, KBOS B65.5)
  - Current market value: $0.485, cost: $0.445, unrealized: **+$0.040**
  - KATL B95.5: bid 0.100 (+$0.065) — market thinks higher than model
  - KMIA B88.5: bid 0.055 (+$0.015) — positive EV signal holding
  - KSFO B62.5: bid 0.130 (-$0.020) — marine layer suppressing
  - KBOS B65.5: bid 0.085 (-$0.015) — model may be underestimating
  - KDCA B87.5: bid 0.110 (-$0.005) — near certain loss (overcast)
- **Jul 8+ events**: NONE found. Next check: tomorrow's cycle.

### Current State
1. **7 cities pass Section C gate**: KLAX, KMIA, KATL, KBOS, KHOU, KNYC, KDCA
2. **Production ensemble**: Per-city optimized (SAFE features for most, raw 4-model for KLAX)
3. **Open issue**: KHOU passes by only 0.029F — very narrow edge, high risk of flip-flopping
4. **Failing cities**: Gulf Coast humidity (KPHX), coastal marine layer (KSFO, KSEA), inland variability (KORD, KDEN), Mid-Atlantic east-coast (KPHL) — these need different features or model architecture

### Next Steps
1. ~~Build/update EV pipeline coefficients for all 7 gate-passing cities using their optimal feature set~~ **DONE** — saved as `ridge_coefficients_safe.json`
2. Run live EV scan against Jul 8+ events when available (checked: none at 03:00 UTC)
3. For failing cities: **Expanded features tested — KSFO improved to +0.076F gap but no city passed.** Next: try external humidity/wind data for coastal cities (KSFO, KSEA) and humidity for KPHX.
4. No further ensemble improvement is likely without fundamentally new features or model architectures (GBM/XGBoost already tested and worse than Ridge). Coastal cities (KSFO, KSEA) respond best to marine layer + nonlinear features.

### Failing Cities Diagnosis
| City | Best MAE | Market MAE | Gap | Bottleneck |
|------|---------|-----------|-----|-----------|
| KPHX | 1.337F (GFS+Bias) | 1.068F | +0.269F | Desert microclimate — needs humidity data |
| KPHL | 1.780F (Raw 4-model) | 1.617F | +0.163F | Limited data (545 rows) — more data may help |
| KSFO | 1.839F (SAFE+Expanded) | 1.763F | +0.076F | **Closest to passing** — marine layer features working |
| KORD | 2.259F (GFS+Bias) | 1.650F | +0.609F | Great Lakes thermal mass — needs different approach |
| KSEA | 2.092F (Expanded only) | 1.524F | +0.568F | Marine layer helps but far from market |
| KDEN | 3.045F (SAFE+Expanded) | 1.928F | +1.117F | Complex terrain — needs external data
