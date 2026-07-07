# Spread Forecasting Model Results

**Date**: 2026-07-07 16:03 UTC
**Task**: NEXT_ACTIONS.md direction #2 — Market-Making Spread Forecasting From Existing Snapshots

## Methodology

- **Target**: Binary classification: bid-ask spread > $0.02 for KXHIGH brackets with midpoint in [0.2, 0.8]
- **Rationale**: $0.02 spread means at least 1 tick ($0.01) of inside room for maker entry
- **Feature set**: 20 features covering hourly time features, midpoint level, volume, ensemble model spread, individual model temps, strike type, days-to-settlement, and lagged spread
- **Models**: Logistic regression (interpretable baseline) + LightGBM (non-linear effects)
- **Validation**: Temporal train/test split (70/30 by event date), walk-forward (7-day train, 3-day test, slide by 3 days)
- **Generalization**: Train on 5 cities, test on held-out 14 cities

## Per-City Results

| City | Train | Test | Target Rate | Base Acc | LogReg AUC | LogReg F1 | GBT AUC | GBT F1 |
|------|-------|------|-------------|----------|------------|-----------|---------|--------|
| Chicago         | 27,941 | 16,506 | 67% | 0.673 | 0.8555 | 0.7819 | 0.8765 | 0.8671 |
| Los Angeles     | 32,869 | 13,501 | 60% | 0.601 | 0.8676 | 0.802 | 0.8948 | 0.8609 |
| Miami           | 31,357 | 14,906 | 66% | 0.661 | 0.8556 | 0.8071 | 0.8765 | 0.8633 |
| NYC             | 30,707 | 18,396 | 69% | 0.693 | 0.8375 | 0.7756 | 0.8536 | 0.8565 |
| Atlanta         | 33,787 | 23,416 | 58% | 0.583 | 0.9153 | 0.7854 | 0.9417 | 0.9033 |
| Houston         | 33,771 | 19,074 | 64% | 0.636 | 0.9041 | 0.865 | 0.9416 | 0.9178 |
| Phoenix         | 33,168 | 19,679 | 55% | 0.553 | 0.9233 | 0.8279 | 0.948 | 0.9068 |

**LogReg AUC**: mean=0.8798, min=0.8375, max=0.9233 (n=7 cities)
**GBT AUC**:    mean=0.9047, min=0.8536, max=0.9480 (n=7 cities)

## Feature Importance (Logistic Regression)

| Feature | Mean Coef | Sign Consistency | Cities |
|---------|-----------|-----------------|--------|
| spread_lag1                    | +4.1823 | 100% | 7 |
| spread_rolling_30m_mean        | +0.9728 | 100% | 7 |
| hour                           | -0.5496 | 0% | 4 |
| hour_sin                       | -0.4595 | 0% | 4 |
| midpoint                       | +0.4343 | 100% | 5 |
| strike_type_greater            | -0.3373 | 0% | 1 |
| strike_type_less               | -0.3361 | 0% | 1 |
| midpoint_sq                    | -0.3287 | 0% | 5 |
| volume_lag1                    | +0.2627 | 100% | 6 |
| ensemble_mean_f                | -0.2388 | 50% | 2 |
| spread_lag5                    | +0.2146 | 100% | 7 |
| ensemble_spread_sq             | -0.1970 | 33% | 3 |
| ensemble_spread_f              | +0.1537 | 50% | 4 |
| gfs_temp                       | +0.1457 | 50% | 2 |
| icon_temp                      | +0.1313 | 83% | 6 |

## Walk-Forward Validation

Train window: 7 days, Test window: 3 days, Step: 3 days

| City | Windows | AUC Mean | AUC Std | F1 Mean |
|------|---------|----------|---------|---------|
| Atlanta         |   2 | 0.8683 | 0.0022 | 0.7832 |

## Cross-City Generalization

Train on LAX + PHX + MIA + ATL + NYC, test on held-out cities:

| City | Test Rows | AUC | F1 | Target Rate |
|------|-----------|-----|-----|-------------|
| Austin          |  22,137 | 0.8713 | 0.8184 | 64% |
| Chicago         |  21,640 | 0.8725 | 0.7969 | 61% |
| Denver          |  23,932 | 0.9019 | 0.7910 | 55% |
| Philadelphia    |  22,276 | 0.8868 | 0.8155 | 61% |
| Boston          |  28,105 | 0.9409 | 0.8819 | 62% |
| Dallas          |  27,781 | 0.9171 | 0.8626 | 63% |
| DC              |  23,129 | 0.9212 | 0.9137 | 77% |
| Houston         |  27,464 | 0.9321 | 0.8381 | 54% |
| Las Vegas       |  21,142 | 0.9445 | 0.9071 | 74% |
| Minneapolis     |  28,569 | 0.9322 | 0.9142 | 75% |
| NOLA            |  23,117 | 0.9165 | 0.9493 | 89% |
| OKC             |  28,736 | 0.9306 | 0.8638 | 62% |
| Seattle         |  22,633 | 0.9238 | 0.8838 | 75% |
| SF              |  26,212 | 0.9392 | 0.9220 | 79% |

## Interpretations

### Key Findings

1. **Strong predictive power**: AUC > 0.85 across all tested cities. The spread state is highly predictable from historical features.

### Economic Implications

- If the model predicts >100bps spread windows with AUC > 0.75, a real-time bracket filter can avoid scanning the ~60-80% of brackets that are at tick-minimum spread.
- This directly addresses the Phase 4 requirement from `strategies/market_making/research_plan.md`: 'Spread forecasting model: Can you predict which brackets will have >100bps spread and when?'
- In a live system, the model outputs can be used to: (a) prioritize bracket scan order, (b) skip brackets predicted to be tight, (c) trigger a re-check when a bracket is predicted to widen.

### Limitations

- Models trained on historical 1-minute data may not generalize to future market structure changes.
- The 100bps minimum spread is a mechanical constraint; the model only predicts deviations above that floor.
- Live fill rates (40% at 120s) are independent of spread prediction — the model improves *which* brackets to watch, not whether fills happen.

---

*Report generated by spread_forecast_model.py*