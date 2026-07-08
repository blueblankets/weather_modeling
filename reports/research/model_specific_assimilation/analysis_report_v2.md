# Model-Specific Market Assimilation Analysis (V2)

**Date**: 2026-07-08 03:13 UTC
**Mode**: New Direction — Cross-sectional model-price correlation analysis

---

## Overview

**Problem**: Per-model event attribution is not feasible at 1-min resolution because
all three model temperature values (GFS/ICON/GEM) change at nearly the same timestamps
in the merged data (~98% multi-model events). The underlying model runs happen at
different times, but Open-Meteo archives all models at the same hourly boundary.

**V2 Approach**: Instead of event-based analysis, compute per-bracket Spearman
correlations between market midpoint and each model's temperature across all time
points within each event day. The model whose temperature best correlates with
market prices is the model the market is effectively 'pricing from.'

---

## Cross-City Summary

### Model-Outlier Structure (Overall Disagreement Patterns)

Which model is most often the outlier (largest deviation from 3-model mean)?
This tells us which model provides the 'different voice' in the ensemble.

| City | GEM outlier | ICON outlier | GFS outlier | TIE | Mean |σ| |
|------|------------|-------------|-------------|-----|----------|
| KATL | 65843 (39%) | 37752 (22%) | 42604 (25%) | 24004 (14%) | 1.4F |
| KBOS | 67748 (40%) | 30920 (18%) | 50453 (30%) | 18621 (11%) | 1.9F |
| KDCA | 84844 (43%) | 51032 (26%) | 48357 (25%) | 13056 (7%) | 1.7F |
| KHOU | 52878 (34%) | 43185 (28%) | 43306 (28%) | 14909 (10%) | 1.5F |
| KLAX | 104860 (44%) | 71523 (30%) | 35194 (15%) | 29110 (12%) | 2.2F |
| KMIA | 69813 (30%) | 64682 (27%) | 68716 (29%) | 33178 (14%) | 1.2F |
| KNYC | 98401 (41%) | 53695 (22%) | 58332 (24%) | 30168 (13%) | 1.7F |
| KPHX | 119805 (70%) | 13501 (8%) | 20512 (12%) | 18466 (11%) | 3.6F |
| KSEA | 78170 (38%) | 55603 (27%) | 59507 (29%) | 13924 (7%) | 1.3F |
| KSFO | 39482 (19%) | 75846 (37%) | 61542 (30%) | 25706 (13%) | 2.3F |

### Best Model for Market Price Correlation

For each (event_date, bracket) pair, compute Spearman ρ between midpoint and each model's temperature. The model with highest |ρ| is the 'best explainer' of market prices.

| City | N (date-bracket pairs) | Best = GFS | Best = ICON | Best = GEM | Best = Ensemble | GFS wins % |
|------|------------------------|------------|-------------|-------------|-----------------|------------|
| KATL | 871 | 289 (33%) | 270 (31%) | 312 (36%) | 27 (3%) | 33% |
| KBOS | 837 | 284 (34%) | 250 (30%) | 303 (36%) | 26 (3%) | 34% |
| KDCA | 958 | 289 (30%) | 308 (32%) | 361 (38%) | 22 (2%) | 30% |
| KHOU | 803 | 265 (33%) | 252 (31%) | 286 (36%) | 36 (4%) | 33% |
| KLAX | 1024 | 486 (47%) | 299 (29%) | 239 (23%) | 28 (3%) | 47% |
| KMIA | 999 | 289 (29%) | 375 (38%) | 335 (34%) | 19 (2%) | 29% |
| KNYC | 980 | 258 (26%) | 400 (41%) | 322 (33%) | 19 (2%) | 26% |
| KPHX | 842 | 228 (27%) | 214 (25%) | 400 (48%) | 22 (3%) | 27% |
| KSEA | 973 | 272 (28%) | 301 (31%) | 400 (41%) | 20 (2%) | 28% |
| KSFO | 1002 | 397 (40%) | 336 (34%) | 269 (27%) | 26 (3%) | 40% |

### Mean Spearman ρ by Model

| City | GFS ρ | ICON ρ | GEM ρ | Ensemble ρ | Ensemble > GFS? | N |
|------|-------|--------|-------|------------|-----------------|---|
| KATL | -0.064 | -0.062 | -0.059 | -0.059 | YES | 871 |
| KBOS | 0.028 | 0.003 | 0.015 | 0.017 | no | 837 |
| KDCA | -0.027 | -0.034 | -0.018 | -0.026 | YES | 958 |
| KHOU | 0.009 | 0.007 | 0.022 | 0.014 | YES | 803 |
| KLAX | 0.266 | 0.233 | 0.242 | 0.249 | no | 1024 |
| KMIA | -0.029 | -0.039 | -0.006 | -0.026 | YES | 999 |
| KNYC | -0.092 | -0.124 | -0.072 | -0.100 | no | 980 |
| KPHX | 0.090 | 0.074 | 0.130 | 0.098 | YES | 842 |
| KSEA | 0.132 | 0.123 | 0.141 | 0.133 | YES | 973 |
| KSFO | 0.220 | 0.187 | 0.210 | 0.213 | no | 1002 |

### GFS Advantage Over Alternatives

| City | GFS vs ICON (mean Δρ) | GFS vs GEM (mean Δρ) | GFS beats both? |
|------|------------------------|-----------------------|-----------------|
| KATL | -0.002 | -0.010 | no |
| KBOS | +0.025 | +0.015 | no |
| KDCA | +0.007 | -0.009 | no |
| KHOU | +0.003 | -0.012 | no |
| KLAX | +0.033 | +0.042 | YES |
| KMIA | +0.010 | -0.023 | no |
| KNYC | +0.032 | -0.025 | no |
| KPHX | +0.016 | -0.029 | no |
| KSEA | +0.009 | -0.010 | no |
| KSFO | +0.032 | +0.026 | YES |

---
## Per-City Detail

### KATL

**Model Disagreement**: Mean = 1.4F, >2°F = 20%, >5°F = 1%
**Most frequent outlier**: GEM

**Price-Model Correlation**
- Total (date, bracket) pairs: 871
- Best model = GFS: 289 (33%)
- Best model = ICON: 270 (31%)
- Best model = GEM: 312 (36%)
- Best model = Ensemble: 27 (3%)
- Mean ρ: GFS=-0.064, ICON=-0.062, GEM=-0.059, Ensemble=-0.059
- GFS vs ICON Δρ: -0.002
- GFS vs GEM Δρ: -0.010

**Ensemble beats GFS** — the market prices a blend, not a single model.

### KBOS

**Model Disagreement**: Mean = 1.9F, >2°F = 34%, >5°F = 5%
**Most frequent outlier**: GEM

**Price-Model Correlation**
- Total (date, bracket) pairs: 837
- Best model = GFS: 284 (34%)
- Best model = ICON: 250 (30%)
- Best model = GEM: 303 (36%)
- Best model = Ensemble: 26 (3%)
- Mean ρ: GFS=0.028, ICON=0.003, GEM=0.015, Ensemble=0.017
- GFS vs ICON Δρ: +0.025
- GFS vs GEM Δρ: +0.015

**GFS beats ensemble** by 0.011 ρ — the market may anchor on GFS specifically.

### KDCA

**Model Disagreement**: Mean = 1.7F, >2°F = 30%, >5°F = 2%
**Most frequent outlier**: GEM

**Price-Model Correlation**
- Total (date, bracket) pairs: 958
- Best model = GFS: 289 (30%)
- Best model = ICON: 308 (32%)
- Best model = GEM: 361 (38%)
- Best model = Ensemble: 22 (2%)
- Mean ρ: GFS=-0.027, ICON=-0.034, GEM=-0.018, Ensemble=-0.026
- GFS vs ICON Δρ: +0.007
- GFS vs GEM Δρ: -0.009

**Ensemble beats GFS** — the market prices a blend, not a single model.

### KHOU

**Model Disagreement**: Mean = 1.5F, >2°F = 22%, >5°F = 1%
**Most frequent outlier**: GEM

**Price-Model Correlation**
- Total (date, bracket) pairs: 803
- Best model = GFS: 265 (33%)
- Best model = ICON: 252 (31%)
- Best model = GEM: 286 (36%)
- Best model = Ensemble: 36 (4%)
- Mean ρ: GFS=0.009, ICON=0.007, GEM=0.022, Ensemble=0.014
- GFS vs ICON Δρ: +0.003
- GFS vs GEM Δρ: -0.012

**Ensemble beats GFS** — the market prices a blend, not a single model.

### KLAX

**Model Disagreement**: Mean = 2.2F, >2°F = 44%, >5°F = 7%
**Most frequent outlier**: GEM

**Price-Model Correlation**
- Total (date, bracket) pairs: 1024
- Best model = GFS: 486 (47%)
- Best model = ICON: 299 (29%)
- Best model = GEM: 239 (23%)
- Best model = Ensemble: 28 (3%)
- Mean ρ: GFS=0.266, ICON=0.233, GEM=0.242, Ensemble=0.249
- GFS vs ICON Δρ: +0.033
- GFS vs GEM Δρ: +0.042

**GFS beats ensemble** by 0.017 ρ — the market may anchor on GFS specifically.

### KMIA

**Model Disagreement**: Mean = 1.2F, >2°F = 12%, >5°F = 0%
**Most frequent outlier**: GEM

**Price-Model Correlation**
- Total (date, bracket) pairs: 999
- Best model = GFS: 289 (29%)
- Best model = ICON: 375 (38%)
- Best model = GEM: 335 (34%)
- Best model = Ensemble: 19 (2%)
- Mean ρ: GFS=-0.029, ICON=-0.039, GEM=-0.006, Ensemble=-0.026
- GFS vs ICON Δρ: +0.010
- GFS vs GEM Δρ: -0.023

**Ensemble beats GFS** — the market prices a blend, not a single model.

### KNYC

**Model Disagreement**: Mean = 1.7F, >2°F = 32%, >5°F = 3%
**Most frequent outlier**: GEM

**Price-Model Correlation**
- Total (date, bracket) pairs: 980
- Best model = GFS: 258 (26%)
- Best model = ICON: 400 (41%)
- Best model = GEM: 322 (33%)
- Best model = Ensemble: 19 (2%)
- Mean ρ: GFS=-0.092, ICON=-0.124, GEM=-0.072, Ensemble=-0.100
- GFS vs ICON Δρ: +0.032
- GFS vs GEM Δρ: -0.025

**GFS beats ensemble** by 0.008 ρ — the market may anchor on GFS specifically.

### KPHX

**Model Disagreement**: Mean = 3.6F, >2°F = 56%, >5°F = 30%
**Most frequent outlier**: GEM

**Price-Model Correlation**
- Total (date, bracket) pairs: 842
- Best model = GFS: 228 (27%)
- Best model = ICON: 214 (25%)
- Best model = GEM: 400 (48%)
- Best model = Ensemble: 22 (3%)
- Mean ρ: GFS=0.090, ICON=0.074, GEM=0.130, Ensemble=0.098
- GFS vs ICON Δρ: +0.016
- GFS vs GEM Δρ: -0.029

**Ensemble beats GFS** — the market prices a blend, not a single model.

### KSEA

**Model Disagreement**: Mean = 1.3F, >2°F = 19%, >5°F = 0%
**Most frequent outlier**: GEM

**Price-Model Correlation**
- Total (date, bracket) pairs: 973
- Best model = GFS: 272 (28%)
- Best model = ICON: 301 (31%)
- Best model = GEM: 400 (41%)
- Best model = Ensemble: 20 (2%)
- Mean ρ: GFS=0.132, ICON=0.123, GEM=0.141, Ensemble=0.133
- GFS vs ICON Δρ: +0.009
- GFS vs GEM Δρ: -0.010

**Ensemble beats GFS** — the market prices a blend, not a single model.

### KSFO

**Model Disagreement**: Mean = 2.3F, >2°F = 48%, >5°F = 7%
**Most frequent outlier**: ICON

**Price-Model Correlation**
- Total (date, bracket) pairs: 1002
- Best model = GFS: 397 (40%)
- Best model = ICON: 336 (34%)
- Best model = GEM: 269 (27%)
- Best model = Ensemble: 26 (3%)
- Mean ρ: GFS=0.220, ICON=0.187, GEM=0.210, Ensemble=0.213
- GFS vs ICON Δρ: +0.032
- GFS vs GEM Δρ: +0.026

**GFS beats ensemble** by 0.007 ρ — the market may anchor on GFS specifically.

---
## Conclusion

*To be filled after analysis.*

## Falsification Criteria Assessment

| Criterion | Result |
|-----------|--------|
| 1. No model consistently best explains prices | |
| 2. GFS is NOT the best in GFS-dominant cities | |
| 3. Ensemble beats GFS in most cities | |
| 4. Model correlation so low (<0.2) as to be meaningless | |
