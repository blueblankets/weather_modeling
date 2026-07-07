# Wind-Direction-Partitioned Bias Analysis — Phase 2

**Date**: 2026-07-07
**Mode**: Prior Strategy Refinement — Station-Specific Settlement Mechanics Phase 2
**Hypothesis**: The 4-model Ridge ensemble prediction error (residual vs ACIS ground truth) can be partitioned by daily mean wind direction, revealing systematic biases of >0.5°F in specific wind quadrants.

## Result Summary

**Hypothesis confirmed for 3 cities (KDEN, KSEA, KBOS), partially supported for 4 more, and unsupported for 6 cities.**

### Strongest Wind-Direction Signals (R² > 0.10)

#### 1. KDEN (Denver) — R² = 0.124 (+18.3% OOS MAE improvement)

| Quadrant | Bias (°F) | n | Significant |
|----------|----------|---|------------|
| N | -4.19 | 50 | Yes |
| SE | +2.86 | 24 | Yes |
| S | +3.71 | 109 | Yes |
| SW | +3.28 | 63 | Yes |

**5/6 quadrants same-sign in 2024 vs 2025**. The pattern is clear: north winds bring cold downslope on Denver's high plains (ensemble overpredicts), while south/southwest winds bring warm upslope (ensemble underpredicts). The Chinook wind effect (west winds across the Rockies raising temps 30-50°F) is not captured in the data because westerly days are rare in the aligned subset (only 14 W, 15 NW).

**Actionable**: Adding a wind-direction-based correction to the Denver ensemble could reduce MAE by ~0.75°F OOS. This is the single highest-value finding.

#### 2. KSEA (Seattle) — R² = 0.129 (OOS neutral -0.4%)

| Quadrant | Bias (°F) | n | Significant |
|----------|----------|---|------------|
| N | +1.48 | 176 | Yes |
| E | +5.08 | 17 | Yes |
| SE | +4.79 | 68 | Yes |
| SW | -1.84 | 182 | Yes |

**5/6 quadrants same-sign in 2024 vs 2025**. The E/SE bias (+5°F) is striking but from small samples (17, 68 days). SW flow (the dominant regional wind) shows a negative bias of -1.84°F. The convergence zone effect is real: when the wind is from the E/SE, the Puget Sound convergence zone creates unique conditions the model misses.

**However**, the OOS test shows essentially NO net MAE improvement (-0.4%). The corrections trade off across quadrants. The pattern is robust but the small sample in extreme quadrants limits practical application.

### Moderate Wind-Direction Signals (R² < 0.05)

#### 3. KBOS (Boston) — R² = 0.015 (+8.8% OOS)

The SE bias (+2.43°F) corresponds to sea-breeze suppression (sea breeze brings cooler marine air, ensemble predicts warmer). E bias (+0.94°F) is consistent with an onshore flow effect. **6/8 quadrants same-sign** — good temporal stability. Small OOS gain (+0.145°F) but directionally correct.

#### 4. KORD (Chicago) — R² = 0.019 (+0.4% OOS)

E (+1.56°F) and SE (+2.05°F) biases suggest lake-moderated conditions where the ensemble is warm-biased. This is the OPPOSITE of the expected lake-breeze cold bias — when wind is from the east (off Lake Michigan), the ensemble OVERpredicts temperature. This could be because lake breezes arrive midday, cutting the high, and the ensemble doesn't capture the sharp drop.

**4/8 quadrants same-sign in 2024 vs 2025**. Modest temporal stability.

#### 5. KDCA (Washington DC) — R² = 0.019 (OOS -6.6%)

SW (+1.39°F) warm bias — **confirmed the Phase 1 hypothesis** from Predict & Profit. The SW flow warm bias is real at +1.39°F. E (-0.97°F) bias likely reflects Potomac river/coastal moderation.

**However**, temporal consistency is poor (1/8 quadrants). The OOS test shows MAE WORSENS when corrections are applied. The SW warm bias exists in the full dataset but is not stable year-over-year.

### Weak or Null Signals

| City | R² | OOS Δ | Verdict |
|------|-----|-------|---------|
| KLAX | 0.019 | -3.9% | Near-zero bias, no actionable signal |
| KMIA | 0.009 | 0.0% | Effectively zero wind-direction signal |
| KNYC | 0.021 | +2.0% | Small signal, not actionable |
| KPHL | 0.007 | +1.4% | No meaningful wind-direction pattern |
| KHOU | 0.023 | +8.7% | Small E/S negative bias, limited data |
| KPHX | 0.049 | -8.7% | SW/SE signal but OOS worsens |
| KSFO | 0.030 | -0.8% | S wind warm bias, not stable OOS |

## Key Conclusions

### 1. Wind Direction Matters, But Mostly for High-Difficulty Cities

The three cities with the strongest wind-direction signals (KDEN R²=0.124, KSEA R²=0.129) are also the three most meteorologically complex cities in the repo (complex terrain, convergence zone, marine layer). The cities where the ensemble already works well (KLAX, KMIA) show no meaningful wind-direction signal.

### 2. Temporal Instability Limits Practical Value

For most cities, the wind-direction bias pattern is not stable between 2024 and 2025. The corrections that improve MAE in the discovery period often hurt in the OOS period. This suggests:
- Some quadrant biases are noise, not systematic effects
- Year-to-year weather regime variability shifts the dominant wind patterns
- A rolling-window estimation (e.g., 90-day lookback) would be more robust than a static correction

### 3. KDCA SW Warm Bias is Real But Not Stable

The Predict & Profit claim of KDCA SW flow warm bias (+1.2°F) is confirmed in this analysis (+1.39°F in the full dataset). However, temporal consistency is poor: the 2024 and 2025 patterns disagree. This could be because:
- The bias is regime-dependent (not purely wind-direction-driven)
- 2024 vs 2025 had different synoptic patterns (e.g., more/less troughing)

### 4. KORD Lake Breeze Pattern is Reversed from Expectation

The Phase 1 hypothesis predicted KORD lake breeze = cold bias (ensemble overpredicts). The data shows the opposite: E/SE winds produce a **warm** ensemble bias (+1.56°F to +2.05°F). This could mean:
- When the lake breeze arrives, it cuts the afternoon high — the ensemble, being trained on all days, overestimates the temp on those days
- But the 4-model Ridge might already capture some portion of the lake breeze via GFS temperature
- The residual warm bias suggests the ensemble systematically misses the magnitude of lake-moderated afternoon temperatures

### 5. Practical Recommendation

The `station_bias_corrections.json` should be used with caution:
- **Apply for KDEN** (strong signal, good temporal stability, +18.3% OOS improvement)
- **Skip for all other cities** unless a rolling-window estimation is implemented
- **KSEA/KBOS corrections** may help but should be validated on 2026 H2 data before deployment
- **KDCA SW correction** should not be applied — the pattern is not stable year-to-year

## Deliverables

- `reports/research/station_settlement_mechanics/station_bias_analysis_full.json` — Full per-city results with all quadrant stats and OOS tests
- `reports/research/station_settlement_mechanics/station_bias_corrections.json` — Per-city quadrant bias corrections (2024-trained, 0.3°F minimum threshold)
- `reports/research/station_settlement_mechanics/wind_bias_summary.csv` — Summary table for cross-city comparison

## Next Steps (not handoff)

1. **KDEN bias correction deployment**: Add wind-direction-conditioned bias correction to the Denver ensemble prediction. This is the only city with a clear, stable, actionable signal.
2. **Rolling window estimation**: Replace static 2024-trained corrections with a rolling 90-day lookback for KSEA, KBOS, and KORD. This may improve OOS stability.
3. **Phase 3 — Trading Overlay**: Integrate the KDEN wind-direction correction into the Section C EV pipeline and measure the impact on gate performance.
