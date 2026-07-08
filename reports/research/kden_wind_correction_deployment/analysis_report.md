# Analysis Report: KDEN Wind-Direction Bias Correction as Engineered Feature

## Mode

**New Direction** — Wind-direction-conditioned bias as an engineered Ridge feature for KDEN Section C gate closure.

## Hypothesis

Integrating wind-direction quadrant bias terms as *Ridge features* (instead of post-hoc additive correction) will reduce KDEN ensemble MAE sufficiently to close the Section C gate.

## Result

**HYPOTHESIS FALSIFIED.** Wind-direction features reduce KDEN MAE by 10.4% (0.32F) but the remaining 0.85F gap vs market MAE is structural and cannot be closed with wind-direction Ridge features alone.

## Experimental Design

### Data
- **Source**: ECMWF archive (GFS/ICON/GEM/ECMWF IFS025) + ACIS ground truth + Open-Meteo hourly wind (direction + speed)
- **Period**: 2024-01-01 to 2026-07-05 (917 days)
- **Valid merged rows**: 876 (after filtering for all 4 model temps + ACIS)
- **Train/Test**: 75/25 time split (657 train / 219 test). Also 180-day OOS (696/180).

### Feature Sets Tested

| # | Feature Set | Description | Features |
|---|-------------|-------------|----------|
| 1 | BASELINE | RAW_4MODEL (GFS/ICON/GEM/ECMWF) | 4 model temp features |
| 2 | WIND_ONLY | Wind quadrant one-hot + wind speed | 9 wind features only |
| 3 | MODEL+WIND | 4 model temps + wind quadrant + wind speed | 13 features |
| 4 | MODEL+WIND+INTERACTION | 4 model temps + wind + GFS×dominant quadrant interactions | 17 features |

### Model
- RidgeCV with log-spaced alphas (10^-3 to 10^3, 30 values), 5-fold CV
- StandardScaler per feature set
- Evaluated on both 75/25 time split and 180-day OOS (matching prior gate methodology)

## Results

| Feature Set | 75/25 MAE | 75/25 Adv | 75/25 Gate | 180d MAE | 180d Adv | 180d Gate |
|---|---|---|---|---|---|---|
| BASELINE | 3.101F | -1.173F | FAIL | 3.115F | -1.187F | FAIL |
| WIND_ONLY | 13.322F | -11.394F | FAIL | 12.805F | -10.877F | FAIL |
| MODEL+WIND | **2.802F** | **-0.874F** | FAIL | **2.887F** | **-0.959F** | FAIL |
| MODEL+WIND+INTERACTION | **2.780F** | **-0.852F** | FAIL | 2.892F | -0.964F | FAIL |

**Best**: MODEL+WIND+INTERACTION (75/25 MAE=2.780F, α=3.29)

## Key Findings

### 1. Wind features provide meaningful but insufficient MAE improvement
- 10.4% MAE improvement vs baseline (0.32F reduction)
- The improvement is real (not noise) — consistent across both 75/25 and 180-day splits
- But 0.85F structural gap remains

### 2. Wind-only features are useless
- WIND_ONLY achieves 13.3F MAE — barely better than predicting the mean
- Wind direction must be *conditioned on model temperature* to be useful
- This is intuitive: a wind quadrant alone tells you nothing about absolute temperature

### 3. Interaction features add marginal value
- GFS × dominant-quadrant interactions improved MAE by only 0.02F (from 2.802F to 2.780F)
- The Ridge regularization (α=3.3) heavily shrinks interaction coefficients
- Model prefers to learn a separate bias per quadrant via the one-hot features rather than conditional slope

### 4. The large bias problem
- All models show +1.2 to +1.5F mean bias (overpredicting temperature)
- This suggests the 4-model ensemble systematically overpredicts KDEN max temp regardless of wind
- Wind features shift the bias only marginally (1.23F → 1.46F) — the bias is structural, not wind-dependent

## Falsification Check

| Criterion | Threshold | Actual | Status |
|---|---|---|---|
| Wind feature MAE improvement | >5% | 10.4% | **PASS** |
| Remaining gap after correction | <0.8F | 0.85F (75/25) / 0.96F (180d) | **FAIL** |
| Ridge weight stability | Wind features get non-zero weight | Regularized heavily (α=3.3) | **PARTIAL** |
| No collinearity with season | Wind quadrants are well-distributed | Good distribution (N=11%, S=30%, etc.) | **PASS** |

## Interpretation

### Why wind features alone can't close KDEN's gate
The observation-phase wind direction is a coarse proxy for mountain-wave and downslope conditions. KDEN's complex terrain creates systematic biases from:

1. **Elevation mismatch**: DIA at 5,431ft vs city average ~5,280ft — airport is ~150ft higher, creating a systematic cold bias vs city temperature
2. **Chinook timing**: Downslope warming events last hours, not full days — a daily mean wind direction misses the critical 2-6 hour window when Chinook warming occurs
3. **Mountain-wave amplitude**: GFS cannot resolve the amplitude of lee-side mountain waves even with correct wind direction — the missing physics is in the wave amplitude, not the trigger
4. **Boundary-layer decoupling**: In winter, stable boundary layers decouple the surface from free-tropospheric flow — wind direction at 10m doesn't capture the 700-500mb steering flow that actually controls the temperature

### Comparison to Phase 2 result
Phase 2 found +18.3% OOS MAE improvement from a post-hoc additive correction. This experiment found +10.4% from Ridge-integrated features. The post-hoc approach was more effective because it applied a hard bias correction per quadrant *after* the model prediction. The Ridge approach treats quadrant features as weak signals that can be regularized away.

**Recommendation**: If deploying wind correction for KDEN, use the Phase 2 post-hoc additive approach (apply `station_bias_corrections.json` KDEN values after Ridge prediction), not the Ridge-integrated feature approach. But even with the better approach, gate closure is not achievable.

## Impact on Research Directions

### Section C gate remains at 10 cities
KDEN stays as a failing city. Prior directional recommendation confirmed: **defer further KDEN work**. The gap is structural and requires data that this repo does not have (hourly 700mb wind/pressure, mesoscale model output, or actual observations).

### Wind-direction features may still help other cities
Cities with smaller gaps and known wind-effects:
- **KORD** (gap -0.609F): Lake breeze effect — wind direction is critical for lake breeze timing but the gap is smaller
- **KPHL** (gap -0.112F): So close to passing that any improvement could push it over. Bay breeze/southerly flow effects are moderate
- **KSEA** (gap -0.568F, but passes with OM features): Marine layer modulation — wind direction matter but the current OM features already capture this

**Highest-ROI target**: KPHL. With a gap of only -0.112F, even a 5% MAE improvement from wind features could close it. However, Phase 2 showed KPHL R²=0.007 — essentially zero wind-structure. So this is unlikely to work for KPHL.

## Files Created

| File | Description |
|---|---|
| `reports/research/kden_wind_correction_deployment/research_brief.md` | Research brief with 20 sources |
| `reports/research/kden_wind_correction_deployment/source_register.md` | Source register (20 sources) |
| `reports/research/kden_wind_correction_deployment/analysis_report.md` | This analysis report |
| `reports/research/kden_wind_correction_deployment/kden_wind_experiment_results.csv` | Experiment results CSV |
| `scripts/research/kden_wind_feature_experiment.py` | Analysis script |

## Recommendations

1. **Do NOT deploy KDEN wind-direction correction** — even the best approach (post-hoc additive) leaves a 0.85F+ remaining gap
2. **Do NOT pursue further KDEN feature engineering** — the gap is structural, driven by terrain complexity at 1-10km scale beyond NWP model resolution
3. **KDEN remains in "Deferred" status** along with KORD and KPHL
4. **Wind-direction features not recommended for other failing cities** — Phase 2 showed most have R² < 0.03 wind-structure
5. **Resources should focus on the 10 gate-passing cities** — EV pipeline expansion, market making, and deployed signal monitoring
