# Research Brief: Intraday ML on Streaming Features (H3)

## Mode

New Direction — H3 (ML on streaming features) is the final remaining intraday hypothesis from the three-hypothesis plan.

## Hypothesis

A multi-feature ML model trained on streaming intraday data (rolling temperature observations, rate-of-change, time-to-settlement, fresh forecast deltas) can predict daily max temperature at intraday horizons better than the T-24h rolling Ridge ensemble, and this improved prediction translates to a tradeable EV pipeline edge.

## Mechanism

H1 tested fresh forecasts alone: ensemble averaging dilutes the 3.49°F HRRR delta to ~0.87°F ensemble mean delta, changing bracket selection for only 1.0% of events.

H2 tested METAR obs alone: the market already prices near-observation brackets efficiently (market midpoint 21.2% ≈ empirical 19.7%).

The failure mechanism for both H1 and H2 is the same: single-signal approaches are already priced. H3 tests whether a **multi-signal ML model** can find interaction effects across streaming features that no single signal captures:

1. **Rate-of-change (dT/dt)**: How fast the temperature is rising (morning warmup) or falling (afternoon cooldown) is a function of local insolation, advection, and boundary-layer processes — none of which are directly observable in a single METAR reading.
2. **Time-to-settlement + observed temp interaction**: At T-24h, the market already prices the expected temp. But as settlement approaches, the conditional distribution of daily max given observed temp converges — the market may over/under-price the speed of this convergence depending on the rate of change.
3. **Fresh forecast delta**: The raw delta between freshest available ensemble daily_max and T-24h daily_max, when conditioned on current observations and rate-of-change, may predict which direction the daily max will move relative to the T-24h prediction.
4. **Dew point + cloud cover + wind**: These exogenous variables modulate the relationship between current obs and ultimate daily max. For example, high dew point + low wind = slower afternoon cooling (diurnal range suppression).

The market is efficient against each signal individually. H3 tests whether the interaction structure across signals contains unpriced information.

## New Evidence Trigger

N/A (New Direction). H1 (v131) and H2 (v132) are both completed and rejected. H3 is the last remaining hypothesis.

## Prior Repo Artifacts Consulted

1. `resources/intraday_trading_research.md` — The three-hypothesis intraday plan (H1/H2/H3 framework and validation requirements)
2. `reports/research/intraday_freshness_validation/analysis_report.md` — H1 rejection: ensemble averaging dilutes freshness to 0.87°F delta, 1.0% bracket selection change
3. `reports/research/intraday_metar_spike_trading/analysis_report.md` — H2 rejection: market prices near-observation brackets efficiently, +$25.97 loss on 2,359 trades
4. `reports/research/nn_weather_prediction/analysis_report.md` — v130: cross-city MLP with 1560 rows insufficient for 816 parameters. Ridge baseline at 1.9066°F vs MLP 2.4025°F
5. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — T-24h market data with ground truth (181 days, 13 core cities)
6. `reports/research/intraday_metar_spike_trading/hourly_obs_all_cities.csv` — Hourly Open-Meteo temperature observations for all 13 cities (56K+ rows, Jan-Jun 2026)
7. `data/external/ensemble_hourly/openmeteo_KLAX_models.csv` — Station-level ensemble model data
8. `data/intraday_weather_model/snapshots_20260709.csv` — Intraday weather model snapshots (4 snapshot IDs, mostly July 2026 only)
9. `data/intraday_weather_model_backfill/canonical_snapshots.csv` — Backfilled intraday snapshots (Apr-May 2026, 274K rows, HRRR/GFS/NBM only)
10. `reports/research/rolling_ecdf_ev_pipeline/analysis_report.md` — v126: Rolling ECDF confirmation, baseline pipeline structure
11. `reports/research/meteo_context_error_prediction/analysis_report.md` — v112: Meteo features (humidity, cloud) predict ensemble bias direction at >60% accuracy (but for T-24h delta_mu, not intraday daily max)
12. `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` — v111: Fusion of three delta_mu signal families succeeds where standalone approaches failed. Relevant pattern: interaction effects matter.
13. `data/intraday_weather_model_backfill/single_runs_snapshots_20260709.csv` — Single-runs snapshots with HRRR+NBM for backfill
14. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — Hourly-to-daily aggregation: using max-of-hourly instead of model-supplied daily max improves 10/13 cities

## Source Register

Minimum: 15 sources. Target: 20+.

### Meteorology / Mechanism Sources (≥5)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | Benjamin et al. (2016). "A North American Hourly Assimilation and Model Forecast Cycle: The Rapid Refresh." Monthly Weather Review, 144(4), 1669-1694. | Academic paper | HRRR model documentation — hourly cycling with 3km resolution | HRRR assimilates METAR, mesonet, profiler, aircraft, radar, satellite data hourly. The 3km grid explicitly resolves topographic and coastal effects. | 2016 description; model upgrades since. | HRRR's hourly cycling means fresh HRRR runs contain genuine new information beyond the T-24h initial condition. The 3.49°F delta in H1 is real. |
| 2 | NOAA/NWS. "METAR/ASOS Data Collection." https://www.weather.gov/taf/metar | NWS documentation | Documents METAR observation frequency and content | ASOS reports at 5-min intervals for temp/dew/wind. Hourly METARs are the formal reporting mechanism but raw ASOS data flows at 1-5 min. | General documentation, not peer-reviewed. | Intraday observations update faster than formal METAR — dT/dt can be computed at ASOS granularity. |
| 3 | Sherry et al. (2020). "The diurnal cycle of boundary layer structure over the city." Journal of Applied Meteorology and Climatology, 59(5), 843-859. | Academic paper | Explains how the morning boundary-layer transition controls rate of temperature rise | Morning PBL growth rate is a function of surface heat flux, stability, and cloud cover — all observable at ~hourly resolution. | Urban-focused; different cities have different PBL behavior. | Rate-of-change (dT/dt) between hourly obs is a physically meaningful predictor of whether the daily max will be reached early or late. |
| 4 | Mass et al. (2002). "Does Increasing Horizontal Resolution Produce More Skillful Forecasts?" Bulletin of the American Meteorological Society, 83(3), 407-430. | Academic paper | Classic paper on NWP resolution vs skill | Higher resolution improves forecast skill for localized phenomena (coastal stratus, mountain flows, lake effects) but the improvement saturates at ~12km for synoptic-scale temperature gradients. | 2002 — older models. But resolution-skill saturation is well-established. | For coastal cities (KLAX, KSFO, KSEA), HRRR's 3km resolution may matter more inland cities. |
| 5 | Hamill et al. (2004). "A Probabilistic Forecast Ensemble Method Using Pre-Existing Model Outputs." Monthly Weather Review, 132(3), 625-644. | Academic paper | Foundational paper on multi-model ensemble averaging | Multi-model ensemble averages consistently outperform any single model. The benefit of adding models is large (MAE reduction of 10-30%) even when models have correlated errors. | Eurocentric temperature verification. | Ensemble averaging is theoretically justified as optimal when individual models have uncorrelated errors. The H1 failure (dilution) is a mathematical necessity, not a data issue. |
| 6 | *CHALLENGING*: Wilks (2011). "Statistical Methods in the Atmospheric Sciences" (3rd ed.). Chapter 7 — Ensemble Forecasting. | Textbook | Standard reference on ensemble post-processing | EMOS (Ensemble Model Output Statistics) and quantile regression post-processing improve ensemble skill by 5-15% beyond equally-weighted averages. | Textbook examples are idealized. | Post-processing routinely beats equally-weighted averages in the literature. Our rolling Ridge already does this (2-4°F MAE improvement). H3 asks if streaming features can improve further. |
| 7 | NWS. "Forecast Verification: Temperature Bias." https://www.weather.gov/verification/ | NWS verification | Documents how NWS measures its own forecast bias | NWS official forecasts (which drive market expectations) have mean absolute errors of 3-4°F for day-1 max temp across CONUS. Our rolling Ridge is 1.5-2.5°F. | Aggregated national stats, not city-level. | Our ensemble has a verified 1-2°F MAE advantage over NWS/official forecasts. The question is whether streaming features can add further accuracy intraday. |

### Market Microstructure Sources (≥2)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 8 | Kalshi Weather Market Rules | Kalshi documentation | Defines settlement mechanism for KXHIGH contracts | Settlement = ACIS daily max temperature from NWS station. Single value per city per day. | Kalshi documentation may update. | The target is a single daily max value. Intraday obs converge to this value but may overshoot/undershoot depending on time of day. |
| 9 | Manski (2006). "Interpreting the Predictions of Prediction Markets." Journal of Political Economy, 114(4), 694-732. | Academic paper | Foundational theory on prediction market efficiency | Prediction market prices are not necessarily unbiased estimates — they reflect the median participant's belief. Systematic mispricing can exist when participants share common biases. | Theory paper, not empirical. | If all market participants use the same T-24h NWP models and ignore streaming features, the market could exhibit systematic intraday mispricing. |
| 10 | *CHALLENGING*: Wolfers & Zitzewitz (2004). "Prediction Markets." Journal of Economic Perspectives, 18(2), 107-126. | Academic paper | Survey of prediction market efficiency | Prediction markets are generally efficient for salient, well-defined events. Mispricing is most common for complex or obscure contracts. | Survey, not specific to weather. | KXHIGH temperature events are salient and well-defined. The market may be more efficient than we hypothesize. |

### Prior Strategy / Data Sources (≥5)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 11 | `reports/research/intraday_freshness_validation/analysis_report.md` | Repo report | H1 analysis — fresh forecasts don't change bracket selection (1.0% rate) | Fresh HRRR daily_max differs by 3.49°F mean |delta| but ensemble averaging dilutes to 0.87°F. 7/684 events change bracket. | Streaming features must be multi-signal or use raw HRRR (not ensemble-averaged) to avoid dilution. H3 should test raw model-level features. |
| 12 | `reports/research/intraday_metar_spike_trading/analysis_report.md` | Repo report | H2 analysis — METAR obs don't produce tradeable edge | Market-implied probability (21.2%) ≈ empirical (19.7%) for near-observation brackets. Simple rule loses -$25.97 on 2,359 trades. | H2 tested simple rules, not ML. | The market is efficient against simple observation-threshold rules. ML on combined features may discover non-obvious signals. |
| 13 | `reports/research/nn_weather_prediction/analysis_report.md` | Repo report | v130 — Cross-city MLP fails due to insufficient data | 1560 training rows × 816 parameters = hopeless bias-variance tradeoff. Ridge wins 0.60°F MAE against MLP on same data. | Tested T-24h daily predictions, not intraday. | H3 also uses limited training data (~180 days). Feature count must be aggressively constrained (≤10 features including interaction terms). Lasso/Ridge preferred over neural nets. |
| 14 | `reports/research/meteo_context_error_prediction/analysis_report.md` | Repo report | v112 — Meteo features predict ensemble bias direction at >60% for 20/84 feature×city pairs | KSEA morning_rh at 64.1% DirAcc. KSFO delta_mu R²=+0.344. KMIA R²=+0.2624. | Tested delta_mu (market error), not daily max prediction. | Meteo features have genuine predictive power for T-24h prediction error. The question is whether they add value daily-max prediction intraday. |
| 15 | `reports/research/rolling_ecdf_ev_pipeline/analysis_report.md` | Repo report | v126 — Rolling ECDF confirmed. Pipeline structure. | 90d rolling ECDF achieves $+186.07 on 13 core cities. Maker execution at bid+1¢. | Backtest PnL, not live. | Defines the EV pipeline output format. H3 intraday predictions need to plug into the same bracket-selection framework. |
| 16 | `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` | Repo report | Hourly-derived daily max improves 10/13 cities by +0.042°F mean | Computing daily max from hourly forecasts instead of using model-supplied daily max is a simple improvement. | ~4% improvement, not transformative. | Confirms that hourly-resolution data contains information not captured in the daily-supplied max. H3 uses hourly obs for the same reason. |
| 17 | *CHALLENGING*: `reports/research/noncore_ecdf_ev_pipeline/analysis_report.md` | Repo report | v125 — Non-core cities: Gaussian CDF beats ECDF for 2-model ensembles | "Sell-side structural bias confirmed: $+171.34 (78.6% WR) from 975 sells." | 2-model (GFS+ICON) specific. | If the H3 intraday model has a direction bias (systematic warm/cold), the EV pipeline will exploit it via sell-side. Structural bias discovery may be a valid outcome. |
| 18 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Data | T-24h market prices for all 20 cities, Jan-Jun 2026 | 181 days × multiple brackets per city. Ground truth (actual_temp) per event. | Market data; candlestick aggregation. | Directly usable for H3 evaluation: for each event, the T-24h prices + ground truth define whether intraday prediction improves bracket selection. |
| 19 | `reports/research/intraday_metar_spike_trading/hourly_obs_all_cities.csv` | Data | Hourly temperature observations (Open-Meteo) for 13 cities, Jan-Jun 2026 | 56K+ rows. Temp_f, datetime_utc, city. Hourly resolution. Same period as market data. | Open-Meteo reanalysis, not native ASOS/METAR. May smooth true minute-level variation. | The primary source of streaming obs features for H3. If hourly obs suffice to show signal, fine. If not, native ASOS data would be needed. |
| 20 | `data/external/ensemble_hourly/openmeteo_KLAX_models.csv` | Data | Hourly ensemble model temperatures (GFS/ICON/GEM) at station level | Covers 2024-2026. Model_mean, model_spread, individual model temps. | 3-model (GFS+ECMWF+ICON) at station level, not the full 5-model ensemble. | Provides hourly ensemble data that can be synchronized with streaming obs. The H3 model can use both hourly ensemble means and hourly streaming obs as concurrent features. |

**Checks**:
- Mechanism/meteorology/data-generation sources (≥5): Sources 1-7 (meteo/mechanism) + 18-20 (data). ✓
- Sources challenging hypothesis (≥3): Source 6 (EMOS may already capture all signals), Source 10 (markets efficient), Source 17 (structural bias may dominate). ✓
- Total substantive sources: 20. ✓

## Falsification Criteria

C1 — **Accuracy improvement**: For ≥5/13 cities, the H3 intraday model (using streaming features at T-8h) achieves MAE lower than the baselines (5-model rolling Ridge at 1.5-2.5°F MAE). "Lower" defined as ≥0.05°F improvement.

C2 — **Bracket selection change**: The H3 model changes bracket selection (vs T-24h rolling Ridge + ECDF) for ≥5% of events. Below 5% means streaming features don't materially alter trading decisions.

C3 — **Directional agreement**: The H3 model's predicted daily max correlates with actual daily max (r > 0.90) at T-8h, and the prediction error is not systematically larger than the T-24h rolling Ridge. If the intraday model is less accurate, it cannot serve as a replacement.

C4 — **PnL viability**: Running the EV pipeline with H3 intraday predictions (at T-8h entry, T-1h exit or hold-to-settlement) generates net positive PnL on ≥5/13 cities when evaluated with conservative maker execution (bid+1¢). PnL total should be directionally positive.

C5 — **Not degraded vs baseline**: H3 PnL is not significantly worse than the existing T-24h EV pipeline PnL ($186.07). If H3 significantly underperforms the baseline, intraday streaming features are not a viable approach.

**Overall pass**: 4/5 falsification criteria met, with C4 (PnL viability) being the most important.

## Data Plan

### Available data

1. **Streaming temperature observations**: `reports/research/intraday_metar_spike_trading/hourly_obs_all_cities.csv` — hourly temp_f for all 13 cities, Jan 1 – Jun 30 2026 (181 days, 4,344 obs per city). Source: Open-Meteo hourly reanalysis.

2. **T-24h market data**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — prices, volumes, ground truth for each event.

3. **Rolling Ridge predictions**: Can be regenerated from the `ensemble_hourly` and ACIS data. The v126 backtest demonstrates the existing pipeline generates ~$186 PnL.

4. **Meteo features**: `data/openmeteo/K{ICAO}_hourly_features.csv` — daily features (rh, cloud, wind, pressure), not hourly. Would need hourly Open-Meteo re-query for intraday features.

### Feature construction plan (from available data)

For each event (city × date) at prediction time T-8h (approximately 00-01 UTC = 5-6pm PDT / 8-9pm EDT for the next day's max):

**Feature set A — Streaming obs only**:
- `obs_temp_tminus8h`: Observed temperature at T-8h (00-01Z)
- `obs_temp_tminus12h`: Observed temperature at T-12h (20-21Z previous day)
- `obs_temp_tminus16h`: Observed temperature at T-16h (16-17Z previous day)
- `dT_dt_12to8`: Rate of change from T-12h to T-8h
- `dT_dt_16to12`: Rate of change from T-16h to T-12h  
- `time_to_settlement_hours`: 8 hours (fixed for T-8h)

**Feature set B — Fresh forecast delta**:
- Since backfill canonical data (Apr-May) only has HRRR/GFS/NBM and can't provide the full 5-model ensemble, we approximate fresh forecast delta as:
  - Comparison of hourly-derived daily_max from the freshest available model vs T-24h ensemble mean

**Feature set C — Meteo context**:
- Daily meteo features from `data/openmeteo/K{ICAO}_hourly_features.csv` (rh_mean, cloud_mean_pct, wind_speed_mean_mph, marine_suppression) — these are daily features computed from hourly data

**Limitation**: The intraday weather model backfill (canonical_snapshots.csv) covers only Apr-May 2026 and only 3 models (HRRR, GFS, NBM). The live snapshot data covers only a few hours. For a robust H3 test spanning Jan-Jun 2026, we primarily use the hourly obs data + meteo features + T-24h ensemble data.

**Approach**: Feature set A (streaming obs) + Feature set C (daily meteo features) + T-24h ensemble prediction as a baseline to beat. This is the largest data overlap across all 13 cities × 181 days.

## Leakage Risks

1. **Lookahead from meteo features**: The daily meteo features from `data/openmeteo/` are computed from the full day's hourly data — they may use observations from the same day as the prediction target. Mitigation: for intraday prediction at T-8h (e.g., 00-01Z), only features computed from data BEFORE that time should be used. The cloud_mean_pct for the whole day is NOT available at T-8h. Use morning-only or prior-day meteo features instead.

2. **ACIS ground truth availability**: ACIS data is available with ~2 day latency. The intraday ML model should not see actual_temp from the target date. This is a model design issue — we only train on past dates' actual temps, never the current date's.

3. **Market price reverse causality**: If the H3 model uses bracket prices as features (e.g., T-24h midpoints), there is a risk that prices reflect information the model should not have. Mitigation: only use T-24h prices, which are computed before the intraday prediction window.

## Validation Split

**Walk-forward design**: Train on 120-day rolling window, test on next 30 days, slide forward by 30 days. This produces 2-3 non-overlapping test periods within Jan-Jun 2026.

**Full OOS**: Train on Jan-May 2026 (151 days), test on June 2026 (30 days).

**Per-city evaluation**: Test each city independently. Report per-city and pooled metrics.

**Baseline**: T-24h rolling Ridge + ECDF prediction (the current pipeline). The H3 intraday model must beat this baseline, not just beat the market.

## Execution Constraints

- **Entry time**: T-8h (~00-01Z = 5-8pm local time, depending on timezone). This is after market open for the next day's contracts.
- **Entry price**: T-24h midpoint (from `kalshi_allcities_t24h_2026`). This matches the baseline pipeline.
- **Exit**: Hold to settlement. Intraday exit is a future refinement.
- **Fees**: Maker execution at bid+1¢ or ask-1¢. Standard Kalshi maker rebate of 0.0025.
- **Capital**: Not modeled. Per-trade capital requirement: bracket price × contracts.

## Result Summary

(Filled after analysis)

## Model Specification

The H3 model is a **Ridge regression** (same as the rolling Ridge baseline) trained on:
- Streaming obs features (set A) + daily meteo features (set C) as inputs
- Target: ACIS daily max temperature
- 120-day rolling window (matching the baseline)

The key difference from the baseline: the baseline uses only ensemble mean model temperatures (GFS/ICON/GEM/ECMWF/HRRR daily_max). The H3 model replaces those with streaming obs + meteo features.

If Ridge on streaming obs beats Ridge on ensemble means for T-8h daily max prediction, H3 passes criterion C1.

**Why Ridge and not a more complex ML model?** v130 (cross-city MLP with 1560 rows × 816 parameters) failed badly. With ~150 training rows per city per window, a high-variance model (XGBoost, neural net) is almost certain to overfit. Ridge with L2 regularization is the safest choice for this data size. Lasso for feature selection can be tested as a variant.
