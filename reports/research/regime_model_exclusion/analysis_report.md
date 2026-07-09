# Analysis Report: Regime-Aware Model Exclusion (RAME)

**Date**: 2026-07-09 (v129)
**Mode**: New Direction
**Script**: `scripts/research/regime_model_exclusion.py`
**Research Brief**: `reports/research/regime_model_exclusion/research_brief.md`
**Source Register**: `reports/research/regime_model_exclusion/source_register.md`

## Hypothesis (restated)

Excluding individual NWP models (GFS, ICON, GEM, ECMWF IFS04, HRRR) from the 5-model rolling Ridge ensemble on days where the v128 per-model regime bias analysis shows |median_bias| > 2.5°F with ≥50 samples — using T-24h meteo regime features — reduces ensemble MAE by ≥0.03°F for ≥4/13 KXHIGH cities compared to the full 5-model rolling Ridge baseline.

## Result

**HYPOTHESIS NOT CONFIRMED — PRIMARY FALSIFICATION CRITERION FAILS (C1: 0/13 cities ≥0.03°F improvement).** Secondary criterion C2 passes (no city degrades >0.05°F), but C3 (mean delta negative) and C4 (top candidates pass) both fail.

### Primary Analysis: 2.5°F Exclusion Threshold

**69 exclusion rules across 13 cities** — models excluded when |bias| > 2.5°F in a regime with ≥50 training samples.

| City | Full MAE | Excl MAE | Delta | % Change | Excl Days % | Excl Acc | Improves? |
|------|:--------:|:--------:|:-----:|:--------:|:-----------:|:--------:|:---------:|
| KHOU | 1.1281°F | 1.1088°F | **-0.0193°F** | -1.71% | 100.0% | 57.3% | ✓ |
| KPHX | 0.7213°F | 0.7091°F | **-0.0123°F** | -1.70% | 98.3% | 55.4% | ✓ |
| KNYC | 1.2454°F | 1.2360°F | **-0.0094°F** | -0.76% | 50.0% | 49.4% | ✓ |
| KSEA | 1.1429°F | 1.1361°F | **-0.0068°F** | -0.59% | 53.9% | 52.1% | ✓ |
| KDEN | 1.1709°F | 1.1657°F | **-0.0052°F** | -0.44% | 78.7% | 57.9% | ✓ |
| KMIA | 0.8404°F | 0.8367°F | **-0.0037°F** | -0.44% | 34.3% | 52.5% | ✓ |
| KBOS | 1.2046°F | 1.2046°F | +0.0000°F | +0.00% | 0.0% | — | ✗ |
| KPHL | 0.9533°F | 0.9533°F | +0.0000°F | +0.00% | 0.0% | — | ✗ |
| KORD | 1.2182°F | 1.2182°F | +0.0000°F | +0.00% | 0.0% | — | ✗ |
| KSFO | 1.2931°F | 1.2937°F | +0.0006°F | +0.05% | 97.2% | 47.4% | ✗ |
| KLAX | 0.8620°F | 0.8628°F | +0.0009°F | +0.10% | 92.1% | 52.4% | ✗ |
| KDCA | 1.1340°F | 1.1398°F | +0.0059°F | +0.52% | 42.7% | 39.5% | ✗ |
| KATL | 0.9590°F | 0.9649°F | +0.0059°F | +0.61% | 100.0% | 47.8% | ✗ |

**Pooled summary**:
- 6/13 cities improve (46.2% — lower than v128's 69.2%)
- Mean Δ = -0.0033°F (directional positive but tiny, same as v128)
- Best city: KHOU (-0.0193°F, -1.71%) — the best individual city improvement across ANY regime-conditional approach
- Worst city: KATL (+0.0059°F, +0.61%)

### Secondary Analysis: 3.0°F Exclusion Threshold

**31 exclusion rules** — stricter threshold, more selective.

| City | Full MAE | Excl MAE | Delta | Verdict |
|------|:--------:|:--------:|:-----:|:-------:|
| KNYC | 1.2454°F | 1.2328°F | **-0.0126°F** | ✓ |
| KHOU | 1.1281°F | 1.1194°F | **-0.0087°F** | ✓ |
| KLAX | 0.8620°F | 0.8628°F | +0.0009°F | ✗ |
| KSEA | 1.1429°F | 1.1439°F | +0.0010°F | ✗ |
| KSFO | 1.2931°F | 1.2993°F | +0.0062°F | ✗ |
| KATL | 0.9590°F | 0.9899°F | **+0.0309°F** | ✗ |

Only 2/13 cities improve. KATL degrades (+0.0309°F) because ECMWF exclusion on 10 regimes + GEM exclusion on 6 regimes leaves only GFS+HRRR, a 2-model Ridge that underperforms the 5-model ensemble.

## Falsification Criteria

| Criterion | Threshold | 2.5°F Result | 3.0°F Result | Verdict |
|-----------|-----------|:------------:|:------------:|:-------:|
| C1 (Primary) | ≥4 cities ≥0.03°F improvement | 0/13 | 0/13 | **FAIL** |
| C2 (No degrade >0.05°F) | No city >+0.05°F | 0 cities | 0 cities | PASS |
| C3 (Mean delta negative) | Mean Δ < 0 | -0.0033°F ✓ | +0.0014°F ✗ | **FAIL** |
| C4 (Top v128 candidates) | KATL/GEM, KLAX/ECMWF, KSEA/ICON pass | All fail | All fail | **FAIL** |
| C5 (Walk-forward OOS) | Rolling 120d validates | Inconclusive | Inconclusive | Inc. |

## Key Finding 1: Regime-Exclusion Degenerates to Static Exclusion

The 2.5°F threshold produces 69 exclusion rules, but many models are excluded in **most or all** regimes for a given city:

| City | Models excluded | Regimes triggering exclusion | Effective exclusion rate |
|------|----------------|----------------------------|:------------------------:|
| KATL | ICON (8 regimes), GEM (8), ECMWF (10) | Nearly all weather conditions | 100% of days |
| KHOU | ECMWF (12 regimes) | All conditions with adequate data | 100% of days |
| KLAX | ECMWF (5 regimes) | Humid, clear, no_marine, south_wind, cool_season | 92.1% of days |
| KSFO | GEM (6 regimes) | Humid, no_marine, south_wind, north_wind, clear, cool_season | 97.2% of days |
| KPHX | ICON (2 regimes), GEM (1), ECMWF (4) | Marine_layer, warm_season, clear, weak_marine | 98.3% of days |

When a model is excluded on 92-100% of days, regime-aware exclusion **is equivalent to permanent model exclusion** (v115/v117). The v129 result confirms the v115 finding: dropping certain models (GEM, ECMWF for many cities) helps marginally, but regime-conditioning adds no value over permanent exclusion.

## Key Finding 2: The Three Regime-Adaptation Failures Share a Root Cause

All regime-conditional approaches to improving the rolling Ridge ensemble have failed, and they all share the same root cause:

| Approach | What changed | Result | Root cause |
|----------|-------------|--------|------------|
| v115 Regime weighting | Output weights conditioned on regime | 5/13 cities, marginal | Ridge already adapts |
| v116 Augmented features | Meteo features as Ridge regressors | 12/13 degrade | Feature dilution + Ridge capture |
| v128 Input correction | Model temps corrected before Ridge | 0/13 ≥0.05°F | Ridge re-weights |
| **v129 Model exclusion** | Models excluded per regime | **0/13 ≥0.03°F** | Exclusion = permanent for many cities |

The 120d rolling window is the key: it's short enough (4 months) that it naturally adapts to all regime shifts that persist for more than a few weeks. By the time summer arrives with different regimes, the Ridge has already retrained on summer data.

## Key Finding 3: KHOU ECMWF Exclusion Is the Strongest Signal

KHOU shows the best improvement across BOTH v128 (-0.0396°F) and v129 (-0.0193°F) — the strongest individual city improvement of any regime-conditional approach. The mechanism is clear:

- **KHOU ECMWF bias**: +3.32°F in humid conditions (n=518), +3.34°F with high_morning_rh (n=415), +3.76°F in no_marine (n=199)
- Houston's subtropical humidity creates a persistent ECMWF warm bias that the rolling Ridge cannot fully neutralize because ECMWF is only mildly biased (~1°F) in non-humid conditions
- The regime signal is concentrated: ECMWF is bad ~88% of days at KHOU, but the 12% of non-humid days show near-zero ECMWF bias
- Excluding ECMWF on humid days produces a consistent -0.02°F improvement

However, the improvement is still only **-0.0193°F** — below the falsification threshold. And it's inconsistent across thresholds (2.5°F: -0.0193°F vs 3.0°F: -0.0087°F).

## Root Cause: Rolling Ridge Adaptiveness

The fundamental finding across v128 and v129 is the same: **the 120d rolling Ridge window already captures all regime information that matters for ensemble temperature prediction.** Any explicit regime conditioning adds redundant information at best, or noisy information that Ridge can neutralize.

The rolling window works because:
1. **Weather regimes persist**: marine layer lasts weeks, heat waves last days, seasons last months. A 120d window captures these naturally.
2. **Ridge weights are continuous**: Ridge doesn't just learn "low weight for GEM in clear conditions" — it learns the optimal weight for GEM given all conditions in the last 120 days. Weight adjusts automatically as regime changes.
3. **Regime transitions are gradual**: No hard threshold is needed — Ridge smoothly transitions weights as the training window advances from winter to summer.

## Do NOT Deploy

Regime-aware model exclusion is **NOT ready for deployment**. The MAE improvement (max -0.0193°F for KHOU) is too small to justify the complexity of maintaining 69 regime-specific exclusion rules. The v115/v117 static city-specific subsets (which drop GEM permanently) already capture most of the benefit at zero complexity cost.

## What the Per-Model Regime Bias CSV Still Enables

The 965-row `per_model_regime_bias.csv` from v128 is confirmed as a **qualitative research asset** but not a deployable correction. It documents:
- Which models are systematically biased in which regimes for which cities
- The qualitative patterns (GEM always bad, ECMWF regime-sensitive, HRRR always good)
- Supporting evidence for the v115 recommendation to drop GEM permanently

## Files

- `scripts/research/regime_model_exclusion.py` — Analysis script
- `reports/research/regime_model_exclusion/`
  - `research_brief.md` — Research brief (20 sources)
  - `source_register.md` — Source register (20 sources)
  - `analysis_report.md` — This file
  - `exclusion_rules.json` — Per-city, per-model exclusion rules (2.5°F threshold)
  - `mae_comparison.csv` — MAE comparison full vs excluded per city
  - `per_city_exclusions.csv` — Per-day exclusion log (1,330 rows)
