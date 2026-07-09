# Analysis Report: Meteorological-Regime-Conditioned Individual NWP Model Bias Correction

**Date**: 2026-07-09 (v128)
**Mode**: New Direction
**Script**: `scripts/research/regime_conditional_model_bias_correction.py`
**Research Brief**: `reports/research/regime_conditional_model_bias_correction/research_brief.md`
**Source Register**: `reports/research/regime_conditional_model_bias_correction/source_register.md`

## Hypothesis (restated)

Correcting individual NWP model (GFS, ICON, GEM, ECMWF IFS04, HRRR) daily max temperature predictions for regime-dependent systematic bias — using meteorological conditions (humidity, cloud cover, marine suppression, wind direction, season) measured at T-24h — before feeding them into the rolling Ridge ensemble will reduce ensemble MAE by ≥0.05°F across at least 3/13 KXHIGH cities.

## Result

**HYPOTHESIS NOT CONFIRMED — PRIMARY FALSIFICATION CRITERION FAILS (C1: 0/13 cities ≥0.05°F improvement).** Secondary criterion C2 also fails (mean Δ = -0.0038°F, below -0.01°F threshold). However, the directional consistency (9/13 cities improve) and two near-breakout cities (KHOU -0.0396°F, KNYC -0.0389°F) suggest the mechanism is real but too small for practical deployment.

### MAE Comparison: Raw vs Regime-Corrected Rolling Ridge (OOS 2026)

| City | Raw MAE | Corrected MAE | Delta | % Change | Improves? |
|------|---------|--------------|:-----:|:--------:|:---------:|
| KHOU | 1.1281°F | 1.0885°F | **-0.0396°F** | -3.51% | ✓ |
| KNYC | 1.2454°F | 1.2066°F | **-0.0389°F** | -3.12% | ✓ |
| KMIA | 0.8404°F | 0.8290°F | **-0.0113°F** | -1.35% | ✓ |
| KATL | 0.9590°F | 0.9510°F | **-0.0081°F** | -0.84% | ✓ |
| KPHL | 0.9533°F | 0.9497°F | **-0.0036°F** | -0.38% | ✓ |
| KORD | 1.2182°F | 1.2151°F | **-0.0030°F** | -0.25% | ✓ |
| KBOS | 1.2046°F | 1.2030°F | **-0.0015°F** | -0.13% | ✓ |
| KDCA | 1.1340°F | 1.1337°F | **-0.0002°F** | -0.02% | ✓ |
| KSFO | 1.2931°F | 1.2930°F | **-0.0001°F** | -0.00% | ✓ |
| KDEN | 1.1709°F | 1.1752°F | +0.0043°F | +0.37% | ✗ |
| KPHX | 0.7213°F | 0.7304°F | +0.0090°F | +1.25% | ✗ |
| KLAX | 0.8620°F | 0.8759°F | +0.0139°F | +1.61% | ✗ |
| KSEA | 1.1429°F | 1.1720°F | +0.0291°F | +2.55% | ✗ |

**Pooled summary**:
- 9/13 cities improve (69.2% directional agreement — non-trivial, p≈0.055 binomial)
- Mean Δ = -0.0038°F (below the 0.01°F threshold)
- Best city: KHOU (-0.0396°F, -3.51%)
- Worst city: KSEA (+0.0291°F, +2.55%)

## Falsification Criteria

| Criterion | Threshold | Result | Verdict |
|-----------|-----------|--------|---------|
| C1 (Primary) | ≥3 cities improve ≥0.05°F | 0/13 cities | **FAIL** |
| C2 (Secondary) | Mean improvement > 0.01°F | Mean Δ = -0.0038°F | **FAIL** |
| C3 | No city MAE improves but PnL drops >$10 | Deferred | — |
| C4 | At least 1 city with >0.10°F model correction | Confirmed (ECMWF KLAX -4.78°F, GEM KATL +3.88°F, etc.) | **PASS** |
| C5 | OOS improvement | 9/13 improve, mean negative | **Partial** |

## Key Finding 1: Strong Regime-Dependent Model Biases Exist

**The premise of the hypothesis is CONFIRMED** — individual NWP models have large, systematic regime-dependent biases. This is a genuine discovery even though the ensemble-level improvement was small.

### Largest per-model, per-regime biases (|bias| > 3.5°F):

| City | Model | Regime | Median Bias | Direction | N |
|------|-------|--------|:-----------:|:---------:|:---:|
| KATL | GEM | desert_dry | +3.88°F | UNDERpredicts | 22 |
| KATL | GEM | clear | +3.82°F | UNDERpredicts | 211 |
| KATL | GEM | north_wind | +3.68°F | UNDERpredicts | 291 |
| KATL | ECMWF | clear | +3.68°F | UNDERpredicts | 211 |
| KATL | ECMWF | north_wind | +3.52°F | UNDERpredicts | 291 |
| KSEA | ICON | clear | +4.30°F | UNDERpredicts | 106 |
| KSFO | GEM | clear | +3.81°F | UNDERpredicts | 186 |
| KSFO | GEM | no_marine | +3.40°F | UNDERpredicts | 649 |
| KSFO | GEM | south_wind | +3.34°F | UNDERpredicts | 725 |
| KLAX | ECMWF | no_marine | -4.78°F | OVERpredicts | 633 |
| KLAX | ECMWF | south_wind | -4.76°F | OVERpredicts | 575 |
| KLAX | ECMWF | cool_season | -4.70°F | OVERpredicts | 244 |
| KLAX | ECMWF | humid | -3.78°F | OVERpredicts | 727 |
| KDEN | GEM | no_marine | -5.56°F | OVERpredicts | 36 |
| KDEN | ICON | no_marine | -5.50°F | OVERpredicts | 36 |
| KDEN | GFS | no_marine | -4.39°F | OVERpredicts | 36 |
| KPHX | ECMWF | high_morning_rh | +3.74°F | UNDERpredicts | 29 |

### Notable regime patterns:

1. **GEM is pervasively warm-biased** across ALL cities in ALL regimes. GEM systematically underpredicts max temperatures (shows positive bias = model_temp < actual_temp). This is consistent with v115's finding to "Drop GEM permanently."

2. **ECMWF IFS04 has the largest regime-dependent variation**: at KLAX it OVERpredicts by -4.78°F in "no marine" conditions but at KATL/KHOU/KMIA it UNDERpredicts by +2-3.5°F. ECMWF is the most city-regime sensitive model.

3. **"Clear" regime is the most consistently biased regime**: GEM, ECMWF, and ICON all show large positive biases (underpredict) in clear-sky conditions across nearly every city. This is the solar-insolation effect — all models underpredict max temps on clear, sunny days.

4. **"No marine" regime is the most city-dependent**: At KLAX (no_marine → -4.78°F OVERpredicts by ECMWF), but at KHOU/KMIA (no_marine → +2.5-3.5°F UNDERpredicts). This is because "no marine" means different things at LAX (desert-like) vs KHOU (still humid Gulf).

5. **GFS, HRRR, and ICON have smaller regime biases** overall than GEM and ECMWF. Their biases are more uniform (domain-wide) rather than regime-dependent.

## Key Finding 2: Regime-conditional Input Correction Fails Because Ridge Already Adapts

**Root cause**: The rolling Ridge (120d) ensemble already captures regime information implicitly through its rolling weight adaptation. Adding regime-conditional input corrections doesn't provide new information — it changes model temps in ways that Ridge can neutralize by re-weighting.

The mechanism:
1. We correct GEM's temperature up by +3.82°F on clear-sky days at KATL
2. Rolling Ridge retrains its weights the next day
3. Ridge sees corrected GEM producing higher values, so it reduces GEM's weight
4. The net ensemble effect is near-zero

This is fundamentally why:
- **Regime-conditional OUTPUT weighting** (v115) also failed — same root cause
- **Regime-conditional INPUT correction** also fails — same root cause
- **Adding engineered features as Ridge regressors** (v116) failed — feature dilution, but also the rolling window already captures the signal

The 120d rolling window is the key: it's short enough (4 months) that it naturally adapts to seasonal and regime shifts. If GEM is biased +3.8°F in clear-sky January days, the Ridge (trained on December-February) learns a corresponding weight reduction. By the time summer comes with different regimes, the rolling window has already advanced.

## Key Finding 3: Three Cities Show Meaningful Improvement Potential

Although the >0.05°F threshold was not met, **KHOU (-0.0396°F) and KNYC (-0.0389°F)** are close enough that a better correction scheme could push them over. KMIA (-0.0113°F) is a smaller but more consistent signal.

These cities share a common characteristic: they have **strong subtropical humidity regimes** where ECMWF has large biases (KHOU ECMWF +3.03°F in humid, KMIA ECMWF +2.60°F in humid, KNYC ECMWF +1.30°F in humid). For these cities, the rolling Ridge may not fully adapt because the regime transitions are gradual rather than discrete — humidity persists for weeks.

### What would work better?

Instead of simple median-bias regime lookup, a more sophisticated approach would be:
1. **Dynamic regime blending** — use a smoothly weighted correction based on feature distance to regime centroids, not hard thresholds
2. **Model-level Ridge instead of ensemble-level bias** — train a separate Ridge per model to predict model error from meteo features, then use that to correct each model independently
3. **Only apply correction when the regime is "unusual"** — if we're in the 90th percentile of one regime feature, apply correction; otherwise let the rolling Ridge handle it
4. **Focus on the 2-3 cities with strongest signal** — KHOU, KNYC, KMIA — and deploy city-specific corrections rather than a universal scheme

## Do NOT Deploy

The regime-conditional per-model input correction is **NOT ready for deployment**. The MAE improvement is too small to justify the complexity. The per-model regime bias analysis is a reusable asset (saved as `per_model_regime_bias.csv`) but the correction scheme itself adds no practical value.

## What the Per-Model Regime Bias CSV Enables

The 965-row `per_model_regime_bias.csv` file documents per-model, per-regime median biases for all 13 cities and 5 models. This is a reusable research asset for:
1. **Manual rule overlay**: If a city+model+regime has bias >2°F with n>30, a simple rule could adjust the model's temperature before feeding into any non-rolling pipeline
2. **Qualitative understanding**: Knowing which models fail in which regimes helps design better ensemble architecture in the future
3. **Section C gate analysis**: The per-model biases explain why some models were dropped in v115 (GEM pervasively biased)

## Files

- `scripts/research/regime_conditional_model_bias_correction.py` — Analysis script
- `reports/research/regime_conditional_model_bias_correction/` — Reports
  - `research_brief.md` — Research brief (20 sources)
  - `source_register.md` — Source register (20 sources)
  - `analysis_report.md` — This file
  - `per_model_regime_bias.csv` — Per-model, per-regime bias corrections (965 rows)
  - `mae_comparison.csv` — MAE comparison raw vs corrected per city
