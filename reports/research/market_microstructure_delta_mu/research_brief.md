# Research Brief: Market Microstructure Features for Delta_mu Prediction

## Mode

**New Direction** — First systematic test of market-microstructure features (not weather-model features) as predictors of Kalshi KXHIGH market pricing error (delta_mu = actual_temp - market_mu_k). All prior delta_mu prediction attempts used weather-model error features (v103 error persistence, v107 hourly gap, Phase 3 model bias, v112/v113 meteorological-context features). This is the first to use purely market-observable features from the T-24h bracket prices themselves.

## Hypothesis

Market microstructure features at T-24h — spread width across brackets, volume concentration, pricing asymmetry between strike types, and bid-ask imbalance — predict the market's implied temperature error (delta_mu) across KXHIGH cities, independent of and complementary to weather-model error signals.

### Sub-hypotheses

**H1 (Spread/Volume Regimes)**: Events with wide spreads or low volume have systematically larger |delta_mu| because informed participants are absent or the market is stale.

**H2 (Bid-Ask Asymmetry)**: When the bid side is systematically wider than the ask side (or vice versa), it signals directional uncertainty that correlates with delta_mu direction — the market is unsure which way is more likely.

**H3 (Bracket Concentration)**: When pricing mass is concentrated in fewer brackets (high Gini of midpoint prices across brackets), the market has higher conviction about a narrower temperature range, leading to smaller |delta_mu|. When pricing is diffuse across many brackets, the market is uncertain and errors are larger.

**H4 (Cross-Bracket Pricing Inconsistency)**: When adjacent brackets have overlapping price ranges (e.g., a bracket at 70F priced at 0.30 and bracket at 72F also at 0.30), it signals incoherent pricing that predicts higher |delta_mu|.

## Mechanism

Market microstructure can predict pricing errors through several channels:

1. **Stale pricing**: Low volume + wide spreads = prices haven't updated to latest forecast → larger delta_mu
2. **Disagreement**: Wide spreads reflect genuine uncertainty among participants → market's mu_k is noisier → larger error
3. **Herding / anchoring**: When one bracket has disproportionate volume, participants may anchor on that bracket even when fundamentals change → predictable bias
4. **Asymmetric information flow**: Bid liquidity dries up faster than ask (or vice versa) when informed participants trade → directional delta_mu signal
5. **Pricing coherence**: Inconsistent bracket pricing across the temperature axis indicates the market hasn't formed a coherent temperature distribution → large error expected

These mechanisms are orthogonal to weather-model error: the market could be wrong about the weather due to model limitations AND because of microstructure noise. If microstructure features predict delta_mu where weather-model features do not, they represent an additive signal.

## Prior Repo Artifacts Consulted

1. `strategies/weather_model_error_lax_t24h/status.md` — Prior failed attempt at delta_mu prediction using Tier C physical features
2. `strategies/weather_modeling/status.md` — Full weather modeling strategy state
3. `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` — Fusion of weather-model delta_mu signals (v111), pooled $+99 PnL
4. `reports/research/model_error_decomposition/phase3_delta_mu/analysis_report.md` — Model-level bias features (failed except KSFO/KATL/KMIA)
5. `reports/research/meteo_context_error_prediction/analysis_report.md` — Meteorological-context features (v112, v113)
6. `scripts/research/mu_k_estimation_comparison.py` — Mu_k estimation methods (unexecuted)
7. `next_actions.md` — Project action queue
8. `REASEARCH_DIRECTIONS.md` — User's research priorities, Direction B
9. `strategies/weather_model_error_lax_t24h/assumptions.md`

## Falsification Criteria

- **F1**: No sub-hypothesis achieves positive R² for ≥3 cities (mean cross-validated)
- **F2**: No single feature achieves Spearman |r| > 0.10 with delta_mu across the pooled dataset
- **F3**: Combined model (all microstructure features) does not improve R² over the v111 fusion baseline when added as features
- **F4**: Directional accuracy of any sub-hypothesis does not exceed 55% for any city

## Data Plan

**Data source**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Same dataset used for all prior delta_mu research. Contains T-24h bid/ask/midpoint/volume per bracket, event date, actual temperature, and result.

**Feature engineering per event**:

1. **Spread features**: min/max/mean/median spread (ask-bid) across brackets; spread-relative-to-midpoint ratios
2. **Volume features**: Gini coefficient of volume across brackets; total volume; volume concentration (top-3 share)
3. **Bid-Ask features**: bid-side depth (sum of bid prices * bracket width), ask-side depth (sum of ask prices * bracket width), bid-ask imbalance ratio
4. **Pricing shape**: Kurtosis/skewness of midpoint prices across bracket centers; entropy of midpoint distribution
5. **Strike-type features**: Mean midpoint price by strike type (greater/between/less); greater-minus-less midpoint differential
6. **Cross-bracket coherence**: Adjacent-bracket price difference mean/variance; price monotonicity violations

**Target**: Per-event delta_mu = actual_temp - mu_k_pw_mean (probability-weighted mean — the current production method per mu_k comparison)

## Leakage Risks

1. **Lookahead in volume features**: Volume at T-24h is observable at decision time — no leakage. Same for bid/ask.
2. **Feature-target correlation from construction**: mu_k is computed from midpoints; target is actual - mu_k. Some features (spread, volume) are computed from the same bracket data. This is not leakage — it's the prediction problem (can microstructure features at T-24h tell us about the error in mu_k estimated from those same brackets?)
3. **City cross-contamination**: Events are per-city, no leakage across cities.
4. **Temporal leakage**: Walk-forward validation with expanding training window prevents future data contaminating past.

## Validation Split

**Walk-forward design**: Train on expanding windows (3-month initial, 1-month test steps). Same methodology as v111/v112/v113 for comparability.

**Training data**: Jan-Jun 2026 events across 13 KXHIGH cities

**Test protocol**: Per-city Ridge regression with 5-fold cross-validation within training window + held-out month for OOS

**Significance**: Permutation test on R² (1000 shuffles)

## Execution Constraints

- Purely a research finding — no direct trade execution
- If signal found, would be integrated as additional feature in the v111 fusion model
- Feature computation cost: near-zero (from existing dataset, no API calls)
- All 13 cities available in the dataset
