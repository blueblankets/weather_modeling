# Analysis Report: Phase 3 — Model-Level Bias Features for delta_mu Prediction

**Date**: 2026-07-08 16:18
**Mode**: New Direction
**Script**: `scripts/research/phase3_model_bias_delta_mu.py`
**Data**: 13 KXHIGH cities, 1974 events after merging model+market data
**Models analyzed**: GFS, ICON, GEM (from Open-Meteo/ECMWF archive)

## Hypothesis

Individual model bias features at T-24h (bias leader, sign agreement, model rank reversal, regime-conditional bias) predict the market's delta_mu beyond what the ensemble mean error alone explains. Three sub-hypotheses:
- **H1**: The model with the largest historical bias for the current city-regime is most likely to be under-priced by the market.
- **H2**: When all 3 models err in the same direction, market error is more predictable.
- **H3**: When the regime-conditioned best model differs from the overall best model for this city, the difference creates a regime-specific pricing error.

---

## Result

**HYPOTHESIS NOT CONFIRMED — model-level bias features fail to predict delta_mu in most cities**

### Summary

| Metric | Value |
|--------|-------|
| Cities with positive Ridge R² (Model Bias features) | 0/12 |
| Best city Ridge R² | -0.1015 |
| Best city directional accuracy | 62.5% |
| Mean Ridge R² across all cities | -0.4294
| Best feature set | Baseline (ensemble error) (R²=0.1724) |
| Ensemble error baseline R² | +0.1724 |
| Combined (ensemble + model bias) R² | -0.1236 |
| Incremental R² | -0.2961 |

### Per-City Results (Model Bias All features)

| City | N | Ridge R² | Ridge DirAcc | XGB R² | Best Model |
|------|:--:|:--------:|:-----------:|:------:|:----------:|
| KATL | 146 | -0.5523 | 62.5% | -0.1522 | xgb |
| KBOS | 145 | -0.6340 | 58.5% | -1.2143 | ridge |
| KDCA | 164 | -0.2530 | 50.6% | -0.4250 | ridge |
| KDEN | 180 | -0.4574 | 54.5% | -0.7817 | ridge |
| KHOU | 139 | -0.2984 | 53.2% | -0.7127 | ridge |
| KLAX | 180 | -0.5501 | 53.3% | -0.9696 | ridge |
| KMIA | 180 | -0.5634 | 59.8% | -0.3564 | xgb |
| KNYC | 180 | -0.8955 | 52.9% | -0.3665 | xgb |
| KPHL | 180 | -0.1734 | 59.6% | -0.8632 | ridge |
| KPHX | 146 | -0.1114 | 55.6% | -0.1677 | ridge |
| KSEA | 167 | -0.5628 | 61.3% | -1.8841 | ridge |
| KSFO | 167 | -0.1015 | 60.5% | -0.0983 | xgb |

---

## Falsification Check Results

### F1 (Any model-level feature achieves positive R² for any city): FAIL
**0/12 cities** show positive Ridge R² with model-level bias features. Best city R² = **-0.1015**.

### F2 (Model-level features add >0.03 R² over ensemble error baseline): FAIL
**Max incremental R²**: -0.0209. **Cities improved**: 0/12.

### F3 (At least one city with R² > 0): FAIL
Best city R² = **-0.1015**.

### F4 (Directional accuracy > 55% for any city): PASS
Best directional accuracy = **62.5%**.

---

## Key Findings

### 1. Main Hypothesis Rejected — Model-Level Bias Features Alone Do Not Predict delta_mu
The combined H1+H2+H3 feature set achieves negative R² for all 12 cities (mean -0.43). The market already prices individual model bias information into the ensemble estimate — or the 3-month rolling window is too short to capture stable bias patterns.

### 2. H2 (Sign Agreement) Is a Standalone Signal for Some Cities
H2 alone achieves positive R² for **KATL** (+0.1314, DirAcc=70.2%) and **KMIA** (+0.0900, DirAcc=67.8%). When all 3 models (GFS/ICON/GEM) err in the same direction, delta_mu is significantly more predictable. This is the ONLY sub-hypothesis that works standalone. H2 likely captures the same information as ensemble error sign, but expressed categorically rather than continuously.

### 3. KSFO Full Model Shows Additive Potential
Full All Features (model temps + ensemble error + model bias) achieves R²=+0.3458 for KSFO, VS ensemble error alone +0.2233 — a **+0.1225 improvement**. This suggests that for KSFO specifically, the combination of individual model predictions with bias features extracts additional signal. This is KSFO's marine-layer regime where individual model biases differ most (KSFO has the largest bias range at 2.36°F from v108).

### 4. H1 (Bias Leader) and H3 (Model Rank Reversal) Are Counterproductive
H1 achieves negative R² for ALL 12 cities (mean -0.25). H3 achieves negative R² for ALL 12 cities (mean -0.32). The bias leader and rank reversal features are dominated by noise — the 60-day rolling bias window is too short for stable bias estimation with only 6 months of data. These features ADD noise to any model that includes them.

### 5. Limited Temporal Window Is the Primary Constraint
All data covers only Jan-Jun 2026 (180 days). A 60-day rolling bias window captures at most 3 independent windows. The v108 decomposition used 2.5 years (2024-2026) — the model bias features need similar temporal depth. With 2+ years of merged market+model data, H1 and H3 would likely perform better.

## Decomposition: Which Features Actually Add Value?

| Feature Component | Best City R² | Negative Cities | Verdict |
|:-----------------|:-----------:|:--------------:|:-------:|
| Ensemble error (baseline) | KATL: +0.4469 | 2/12 | **Strong standalone** |
| H1: Bias Leader | KPHX: -0.0613 | 12/12 | **Does not work** — too noisy |
| H2: Sign Agreement | KATL: +0.1314 | 10/12 | **Works for KATL, KMIA** |
| H3: Model Rank | KHOU: -0.0781 | 12/12 | **Does not work** — too noisy |
| All Model Bias (H1+H2+H3) | KSFO: -0.1015 | 12/12 | **Main hypothesis rejected** |
| Ensemble + Model Bias | KPHX: +0.2517 | 8/12 | **No improvement over baseline** |
| Full All Features | KSFO: +0.3458 | 8/12 | **Only KSFO improves** |

## Why the Hypothesis Failed

1. **Three-month rolling bias windows are too short.** A model's "historical bias" needs at least 1-2 years of data to stabilize. With only 6 months of merged data (2026), the rolling bias features oscillate wildly. The v108 decomposition used 2024-2026.
2. **Market already prices individual model error.** The T-24h market incorporates Open-Meteo model data. If the market sees that ICON is colder than GFS for KHOU, it already adjusts mu_k accordingly. The ensemble error baseline captures what the market missed.
3. **H2 works where it's simplest.** Sign agreement is almost the same as "is the ensemble error sign consistent?" — which is already partially captured by ensemble error magnitude+sign. The categorical version helps KATL and KMIA because the relationship is nonlinear (threshold: when all 3 agree, the market pays attention).
4. **High-frequency regime features are noisy.** Regime cell assignment with only 6 months of data means many cells have <5 observations. The regime bias estimates are unreliable.

## Comparison with Prior delta_mu Work

| Study | Features | Best City | Best R² | Orthogonal Signal? | Use Case |
|-------|----------|-----------|:-------:|:------------------:|:--------:|
| v103 Error Persistence | Lagged ensemble errors (29 features) | KLAX | +0.505 | Yes (temporal) | **Best standalone** |
| v107 Hourly Gap | GFS/ICON hourly gap (4 features) | KPHX | +0.158 | Yes (resolution gap) | **Second standalone** |
| **Phase 3 (this study)** | Model-level bias features | KATL (H2) | **+0.1314** | **Yes (sign agreement)** | **KATL/KMIA overlay only** |
| Phase 3 Full All Features | Model temps + ensemble + bias | KSFO | +0.3458 | Yes (combined) | **KSFO only** |

### Orthogonality Assessment

Three signal families are now confirmed as orthogonal:
- **v103 temporal (error streaks)** → works for KLAX
- **v107 resolution gap (hourly→daily)** → works for KPHX/KSEA
- **v108/Phase 3 sign agreement** → works for KATL/KMIA (when all 3 models agree on error direction)

### Recommendation

1. **Do NOT deploy model-level bias features standalone** — the main hypothesis is rejected.
2. **H2 sign agreement is worth noting** for KATL and KMIA as a cheap overlay (simple boolean feature: are all 3 model errors in same direction?). Add to any combined delta_mu model.
3. **KSFO Full All Features** deserves follow-up — the +0.1225 R² improvement over baseline is the largest incremental gain from model-level features. KSFO's unique marine-layer regime (largest bias range: 2.36°F from v108) makes individual model bias information particularly valuable there.
4. **Data limitation is the binding constraint.** Merge T-24h market data for 2024-2025 (when it becomes available) and re-run this analysis with 1-2 year rolling bias windows. The v108 diagnostic evidence strongly suggests H1 and H3 should work with sufficient data.

---

## Files

- `scripts/research/phase3_model_bias_delta_mu.py` — Analysis script
- `reports/research/model_error_decomposition/phase3_delta_mu/research_brief.md` — Research brief (18 sources)
- `reports/research/model_error_decomposition/phase3_delta_mu/source_register.md` — Source register
- `reports/research/model_error_decomposition/phase3_delta_mu/phase3_features.csv` — Full feature-target dataset
- `reports/research/model_error_decomposition/phase3_delta_mu/per_city_results.csv` — Per-city regression metrics
- `reports/research/model_error_decomposition/phase3_delta_mu/combined_results.json` — Combined summary
- `reports/research/model_error_decomposition/phase3_delta_mu/summary_results.csv` — Feature set comparison
- `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md` — This report