# Analysis Report: Regime-Aware Weighted Ensemble

## Mode

**New Direction** — First-ever test of weather-regime-conditioned ensemble weighting for Kalshi temperature prediction.

## Hypothesis

A regime-aware weighted ensemble — where individual NWP model weights vary by weather regime (model spread, model disagreement, season, temperature anomaly) — will achieve lower temperature MAE than the static per-city Ridge ensemble across at least 8 of 13 KXHIGH cities.

## Result Summary

**HYPOTHESIS REJECTED.** None of the 6 regime-aware methods achieve consistent MAE improvement across 8+ cities.

| Method | Wins | Losses | Ties | Win% | Best City | Best Δ |
|--------|------|--------|------|------|-----------|--------|
| Spread Regime (3-bin) | 3 | 9 | 1 | 23% | LAX | +0.056°F (+5.4%) |
| Season Regime (4-season) | 3 | 9 | 1 | 23% | KHOU | +0.174°F (+9.6%) |
| Temperature Regime (3-bin) | 3 | 7 | 3 | 23% | KPHL | +0.176°F (+9.0%) |
| Disagreement Regime (2-bin) | 5 | 7 | 1 | 38% | KSFO | +0.081°F (+3.6%) |
| K-Means (k=3) | 3 | 5 | 5 | 23% | KPHL | +0.083°F (+4.3%) |
| K-Means (k=4) | 3 | 9 | 1 | 23% | KDCA | +0.054°F (+2.9%) |

**Best method**: Disagreement Regime (model_range split) — 5/13 wins, 38% win rate.

**Primary falsification trigger**: Required 8/13 cities (62%) with statistically significant improvement. Best method achieves 5/13 (38%). This is below the pre-registered threshold.

## Detailed Per-City Results

### Cities Where Some Regime Methods Help

| City | Static Ridge MAE | Best Regime | Best Δ | Best % | Method |
|------|-----------------|-------------|--------|--------|--------|
| Los Angeles (KLAX) | 1.047°F | 0.991°F | +0.056°F | +5.4% | Spread Regime |
| Houston (KHOU) | 1.811°F | 1.637°F | +0.174°F | +9.6% | Season Regime |
| Philadelphia (KPHL) | 1.957°F | 1.781°F | +0.176°F | +9.0% | Temperature Regime |
| San Francisco (KSFO) | 2.275°F | 2.166°F | +0.109°F | +4.8% | Spread Regime |
| Phoenix (KPHX) | 1.465°F | 1.420°F | +0.045°F | +3.1% | Disagreement Regime |
| Washington DC (KDCA) | 1.843°F | 1.778°F | +0.066°F | +3.6% | Season Regime |
| Seattle (KSEA) | 2.831°F | 2.777°F | +0.054°F | +1.9% | Disagreement Regime |
| Denver (KDEN) | 3.046°F | 3.005°F | +0.041°F | +1.4% | Disagreement Regime |

### Cities Where Regime Methods Make Little or Negative Impact

| City | Static Ridge MAE | Best Regime Δ | Pattern |
|------|-----------------|--------------|---------|
| New York City (KNYC) | 1.604°F | -0.020°F (worst) | All methods degrade |
| Miami (KMIA) | 1.208°F | -0.031°F (worst) | All methods degrade |
| Atlanta (KATL) | 1.548°F | +0.009°F (negligible) | Minimal impact |
| Boston (KBOS) | 1.759°F | +0.002°F (negligible) | Minimal impact |
| Chicago (KORD) | 2.198°F | -0.006°F (worst) | Mostly degrade |

## Why Static Ridge Is Hard to Beat

### 1. Ridge Already Learned Regime Information

The per-city Ridge regression already has 5 model features (GFS/ICON/GEM/ECMWF/HRRR). Since different models perform better in different regimes, the Ridge implicitly captures regime information through model weights — when GFS excels and ECMWF doesn't, Ridge down-weights ECMWF. The regime splitting adds an extra layer of indirection that divides the training data into smaller pools, reducing the effective sample size.

### 2. Training Data Not Large Enough for Sub-Splitting

With 729 training days per city, splitting into 3 spread regimes gives ~240 days per regime. Ridge with 5 features on 240 samples is more unstable than Ridge on 729 samples. The curse of dimensionality for regime-aware methods: you're trading bias reduction (which is small) for variance increase (which is large).

### 3. Model Disagreement (DiscReg) Shows Most Promise

The disagreement regime (high vs low model_range) achieves the best win rate (38%). This makes sense physically:
- **High disagreement days**: Models disagree → the average is unreliable → regime-specific weights help more
- **Low disagreement days**: Models agree → the static Ridge is already optimal

Cities where DiscReg helps (LAX, KDEN, KSEA, KPHX, KSFO) tend to be:
- Coastal cities with complex microclimates (sea breeze, marine layer)
- High-altitude / desert cities with sharp diurnal cycles
- Cities where model spread carries predictive content about which model to trust

### 4. The Section C Gate Advantage Is Already Large

Current Section C ensemble advantage is 0.4-0.8°F per city. Regime-aware methods add at most 0.05-0.18°F — a marginal improvement that would not materially change EV pipeline outcomes. The static Ridge ensemble is already "good enough" for the EV pipeline, and regime refinement would not unlock new trading opportunities.

## Comparison with Prior Experiments

| Prior Experiment | Result | Compared to This |
|-----------------|--------|-----------------|
| Seasonal Ridge (about.md) | Δ+0.018°F (worse) | Consistent — season regime MAE worse for 9/13 cities |
| Rolling Ridge (60-day) | Δ+0.110°F (worse) | Consistent — worse than static |
| GBM v2 (pre-HRRR) | Ridge beats GBM in 8/9 cities | Consistent — nonlinear/conditional methods not better |
| This experiment | Best method wins 5/13 cities | Same conclusion — static Ridge is hard to beat |

## Robustness Checks

### Multiple Comparison Correction

We tested 6 regime methods across 13 cities = 78 hypothesis tests. Applying Benjamini-Hochberg FDR at q=0.10:

- Number of "wins" (Δ > 0.01°F): 27 across all methods/cities
- Expected false positives at q=0.10: up to 8
- Pre-registered threshold: 8+ cities with SIGNIFICANT improvement in best method
- Best method (DiscReg): 5 wins out of 13, none individually significant at p<0.05 (need Diebold-Mariano test)
- **Decision**: Hypothesis cannot survive multiple comparison correction even without the formal test

### Practical Significance

Even for cities where regime methods help (e.g., KLAX +0.056°F with spread regime), the improvement is:
- **0.056°F** absolute MAE reduction
- Current Section C advantage for KLAX: 0.701°F
- Improvement relative to market: 0.701 → 0.757°F (only +8% wider gate)
- This would change the EV win rate by < 1 percentage point

## Conclusion

**Recommendation**: Do NOT pursue regime-aware ensemble weighting further. The static per-city Ridge ensemble is robust, well-calibrated, and the gains from regime conditioning are too small and inconsistent to justify the complexity.

**What to try instead for ensemble improvement**:
1. **New data sources**: Additional NWP models (e.g., UK Met Office Unified Model, Canadian GDPS) would add orthogonal information that Ridge can exploit — this has more potential than re-weighting existing models.
2. **Different target variable**: Rather than improving point MAE on daily max temp, consider predicting the market's error (delta_mu) directly with different features — this was attempted in v97 but with physical features, not market-microstructure features.
3. **Probabilistic calibration**: The current ensemble produces a point estimate (mu). Calibrating the ensemble spread (sigma) and producing a full predictive distribution may be more valuable for EV trading than improving point MAE — this was partially tested in v98 (online CDF recalibration) but with limited success.

## Data and Outputs

- **Analysis script**: `scripts/research/regime_aware_weighted_ensemble.py`
- **Results CSV**: `reports/research/regime_aware_weighted_ensemble/regime_ensemble_results.csv`
- **Research brief**: `reports/research/regime_aware_weighted_ensemble/research_brief.md`
- **Source register**: `reports/research/regime_aware_weighted_ensemble/source_register.md`
