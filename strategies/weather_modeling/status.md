# Strategy Status

Status: backtesting — ECMWF added, 4-model ensemble built

## Latest Result (2026-07-05) — ECMWF Backfill + 4-Model Ensemble

### ECMWF Data
- Backfilled ECMWF IFS04 and IFS025 from Open-Meteo archive API for all 13 cities
- IFS025: 876/909 days coverage (96%) vs IFS04: 431/909 days (47%)
- Data saved to `data/external/ecmwf_archive/<station>_ecmwf.csv`

### 4-Model Ridge Ensemble (GFS + ICON + GEM + ECMWF IFS025)

Test on 2026 data (178 events per city):

| City | GFS MAE | Ridge3 MAE | Ridge4 MAE | ECMWF Improvement | 
|------|---------|-----------|-----------|-------------------|
| KLAX | 1.09F | 1.00F | **0.97F** | +0.03F |
| KMIA | 1.56F | 1.04F | **1.02F** | +0.02F |
| KATL | 1.89F | 1.56F | **1.49F** | +0.07F |
| KHOU | 1.67F | 1.63F | **1.56F** | +0.07F |
| KPHX | 1.70F | 1.38F | **1.38F** | +0.01F |
| KBOS | 1.65F | 1.70F | **1.59F** | +0.11F |

**ECMWF helps most in**: Boston (+0.11F), Atlanta (+0.07F), Houston (+0.07F)
**ECMWF hurts in**: Chicago (-0.13F), New York (-0.13F), Washington DC (-0.10F)

### Market vs 4-Model Ensemble (★★★ KEY FINDING)

| Metric | Market (mu_k) | GFS | Ridge4 |
|--------|---------------|-----|--------|
| MAE vs actual | **1.61F** | 1.96F | 1.89F |
| Advantage > 0 | — | 63% | **53%** |

The market still beats both the 3-model and 4-model ridge ensembles overall (MAE 1.61F vs 1.89F).

**Directional edge - market too warm by >2F**: When ridge4_pred < mu_k by >2F (market thinks it's warmer than it will be):
- Market error: -1.96F (actual is cooler than market thinks)
- Ridge4 |error|: 1.90F **vs** Market |error|: 2.34F → **Ridge4 is 19% more accurate**
- This is the regime for selling warm-side tails

**Per-city ensemble beats market in**: LA (+37%, p=0.0002), Boston (+23%, p=0.007), Atlanta (+22%, p=0.018)

### Current State

1. 4-model ensemble (with ECMWF) is now available but not a breakthrough over 3-model
2. The directional signal (ensemble colder than market = sell warm-side) is confirmed
3. ECMWF helps most in cities with worse GFS coverage (coastal/NE)
4. Overall market beats ensemble — consistent with earlier finding that markets are efficient at central temperature estimation

### Next Actions
1. Integrate ensemble discrepancy signal into paper scanner as third signal
2. Consider LOWT expansion for more data (3 cities available)
3. Investigate why ECMWF hurts in some cities (overfitting on limited coverage?)
4. The simple mean ensemble is dramatically worse than GFS (due to ECMWF/GEM/GFS temperature offsets) — confirms ridge weighting is essential
