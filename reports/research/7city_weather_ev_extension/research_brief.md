# Research Brief: Weather-Model EV Pipeline Extension to 7 Non-Core KXHIGH Cities

## Mode
New Direction — First application of weather-model-based EV pipeline to the 7 non-core KXHIGH cities that currently use pure-market signals only.

## Hypothesis
A weather-model ensemble (GFS+ICON from hourly ensemble data, computing hourly-derived daily max) can generate a positive-EV bracket selection signal for the 7 non-core KXHIGH cities (Austin, Dallas, Las Vegas, Minneapolis, New Orleans, Oklahoma City, San Antonio) that currently have no weather-model-based EV pipeline.

**Primary test**: Does the hourly-derived ensemble estimate beat the market's implied temperature (mu_k) at T-24h as measured by MAE, for any of these 7 cities? (Section C gate test)

**Secondary test**: If the gate passes for any city, does the resulting EV signal generate positive PnL in backtest? If the gate fails, can the weather model improve the existing pure-market bracket selection (buy_highest_vol) by filtering low-confidence brackets?

## Mechanism
1. The 7 non-core cities have KXHIGH max-temperature markets but no weather-model-based ensemble in the current EV pipeline. The pure-market bracket selection study found buy_highest_vol generates +$237.94 maker across all 20 KXHIGH cities, but this is a simple volume-based signal with no weather prediction.
2. The hourly ensemble dataset covers all 7 cities with 912 days (2024-01-01 to 2026-06-30) of GFS and ICON hourly temperature forecasts at 24-hour granularity.
3. The v106 study demonstrated that hourly-derived daily max (max of hourly GFS/ICON temps) improves ensemble MAE by +4.05% across the 13 core cities. The same hourly-to-daily aggregation should work for the 7 non-core cities.
4. The v107 study showed that the gap between hourly-derived max and model-supplied daily max predicts delta_mu (market's implied temperature error). If this holds for the 7 non-core cities, the hourly ensemble provides BOTH an improved point estimate AND a predictor of market error.
5. **Gate passage is not strictly necessary** — even if the ensemble does not beat the market's MAE, the weather model can serve as a filter: it can identify when the market's estimate is likely unreliable (high ensemble spread, large hourly gap) and suppress the pure-market signal for those events.

## New Evidence Trigger
Not applicable (New Direction). However, the following prior findings directly justify this work:
- v106: Hourly-derived daily max improves ensemble for 10/13 core cities (+4.05% MAE, 0.042°F) — the UNIQUE dataset for this (hourly ensemble data) also exists for all 7 non-core cities
- v105 (Pure Market Bracket Selection): buy_highest_vol works on all 20 KXHIGH cities, including the 7 non-core (+$237.94 total) — proving these cities have tradeable markets
- v109: H2 sign agreement overlay for KATL/KMIA suggests even simple weather features add value to market-only signals

## Prior Repo Artifacts Consulted
1. `reports/research/pure_market_bracket_selection_7cities/analysis_report.md` — v105: buy_highest_vol results for all 20 cities (+$237.94 maker)
2. `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` — v106: hourly-derived daily max improves ensemble for 10/13 core cities
3. `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md` — v107: hourly gap predicts delta_mu for KPHX/KSEA/KSFO
4. `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` — v104: established EV pipeline methodology (+$162.33 maker, 13 cities)
5. `reports/research/model_error_decomposition/analysis_report.md` — v108: per-model bias analysis, relevant for determining if GFS/ICON bias patterns extend to these cities
6. `data/external/ensemble_hourly/` — Hourly ensemble dataset for all 20+ stations (GFS/ICON hourly temps)
7. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market data with actual_temp for all 20 KXHIGH cities

## Source Register

Minimum 15 sources (New Direction). At least 5 mechanism/settlement/meteorology/data-generation. At least 3 challenge/complicate.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` (v106) | Repo analysis (mechanism) | Establishes that hourly-derived daily max improves ensemble MAE for 10/13 core cities | Mean ΔMAE +0.042°F (+4.05%), binomial p=0.0461. Strongest in diurnal-sensitive cities (KSEA +14.6%, KHOU +9.3%) | Core city results only — 7 non-core cities have different climatology | **Supports** — same hourly→daily max methodology should transfer to non-core cities |
| 2 | `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md` (v107) | Repo analysis (delta_mu) | Hourly gap (hourly-derived max minus model-supplied max) predicts delta_mu for KPHX/KSEA/KSFO | GFS hourly gap Spearman r=+0.217 pooled. High-gap events: 0.39°F larger \|delta_mu\ | (1.845 vs 1.455) | Core city results only — non-core cities not tested | **Supports** — hourly gap signal may extend to non-core cities as a market-error filter |
| 3 | `reports/research/pure_market_bracket_selection_7cities/analysis_report.md` (v105) | Repo analysis (market signal) | Establishes baseline PnL for all 20 KXHIGH cities using pure-market signals (no weather model) | buy_highest_vol: +$237.94 maker across all 20 cities. Extra 7 cities: $0.13/trade vs core $0.045/trade | Backtest using T-24h data only; execution model is midpoint maker fills | **Supports** — provides baseline PnL to measure weather-model improvement against |
| 4 | `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` (v104) | Repo analysis (methodology) | Establishes the EV pipeline methodology for weather-model-based bracket selection | +$162.33 maker across 13 cities using 5-model HRRR-enhanced ensemble, Section C gate passes for 13/13 cities | Requires ACIS ground truth for MAE computation — not available for non-core cities | **Complicates** — without ACIS ground truth, must use market actual_temp as target, which is only available for 2026 (6 months) |
| 5 | `reports/research/cdf_calibration_bracket_ev/analysis_report.md` | Repo analysis (methodology) | Establishes CDF calibration methodology for bracket-level EV estimation | EV ranking robust to sigma ±50%; method uses N(mu, sigma) mapped to bracket CDF | Calibrated on core cities with ACIS data | **Supports** — CDF method is data-independent and transferable |
| 6 | `data/external/ensemble_hourly/` — 20 city hourly ensemble CSVs | Dataset (model forecasts) | Primary weather data source for 7 non-core cities with no ACIS ground truth | 912 days (2024-2026), 24-hourly GFS/ICON/GEM temps in °F. All 7 non-core cities have hourly data | GEM is missing for ~38% of entries; GFS and ICON are complete | **Supports** — hourly data is the only available weather forecast source for non-core cities |
| 7 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Dataset (market data) | Market data with bracket prices and actual_temp for all 20 KXHIGH cities | 19,506 rows, Jan-Jun 2026. All 7 non-core cities have actual_temp (840-1086 events each) | Only 6 months of data; actual_temp is Kalshi-reported, not from ACIS station network | Primary data: provides ground truth for ensemble training AND bracket prices for EV computation |
| 8 | Open-Meteo API documentation (https://open-meteo.com/en/docs/historical-forecast-api) | External (API documentation) | Documents the hourly forecast data schema used to generate the ensemble_hourly dataset | Provides GFS/ICON/GEM/GEFS/ECMWF hourly temps at various grid resolutions. Historical forecasts available from 2024-01-01 | API specification, not operational validation | **Supports** — understanding the data generation process helps assess feature reliability |
| 9 | NWS — Austin/San Antonio climate summary (https://www.weather.gov/wrh/climate?wfo=ewx) | External (meteorology) | Austin climatology — helps understand diurnal temperature patterns for KAUS | Austin: mean Jul max 96°F, mean Jan max 62°F. Diurnal range ~20°F summer, ~15°F winter. Strongly continental despite Texas location | General climate normals, not forecast-specific | **Context** — diurnal range affects hourly-to-daily max conversion quality |
| 10 | NOAA — Las Vegas climate data (https://www.weather.gov/wrh/climate?wfo=vef) | External (meteorology) | Las Vegas climatology — desert regime with strong diurnal swings | Las Vegas: mean Jul max 104°F, Jan max 58°F. Diurnal range 25-30°F. Strongly arid, clear skies dominate | Climate normals, not forecast verification | **Supports** — high diurnal range means hourly-derived max more valuable than model-supplied daily max |
| 11 | NOAA — Minneapolis climate data (https://www.weather.gov/mpx/climate) | External (meteorology) | Minneapolis climatology — continental with large seasonal variation | Minneapolis: mean Jul max 83°F, Jan max 24°F. High interannual variability, strong lake effect from nearby Lake Minnetonka/Mississippi | Climate normals, not forecast verification | **Complicates** — strong continental climate means model forecasts may perform worse than coastal cities |
| 12 | Wilks (2019) — Statistical Methods in the Atmospheric Sciences, Ch. 7 (Forecast Verification) | Academic (methodology) | Provides framework for evaluating ensemble skill with limited data | Mean Absolute Error (MAE) is a robust, non-parametric skill score. Small-sample MAE requires at least 50 events for 95th percentile stability | Textbook framework, not specific to NWP validation | **Supports** — with 180 market events (6 months), MAE should be sufficiently stable |
| 13 | Hamill (2018) — Practical Guide to Ensemble Forecasting | Academic (methodology) | Documents that 2-member ensembles (GFS+ICON) have skill but are under-dispersive | "2-member ensembles capture error correlation poorly but mean bias can be useful. Adding more members is critical for probabilistic calibration." | 2018 AMS monograph — well-cited | **Complicates** — with only GFS+ICON (GEM too sparse), the ensemble may be too small for reliable probabilistic calibration |
| 14 | `reports/research/ev_pipeline_intraday_exit/analysis_report.md` | Repo analysis (execution) | Tests intraday exit timing for EV pipeline — relevant for understanding when the signal decays | Intraday exit before settlement adds complexity; no clear improvement over T-24h-to-settlement hold | Core city results — may differ for non-core markets | **Context** — non-core cities may have lower liquidity, making intraday exit more harmful |
| 15 | Kalshi market structure — volume/spread analysis (from cross-strategy calibration reports) | Repo analysis (microstructure) | Documents per-city volume and spread differences across all 20 KXHIGH cities | Non-core cities have 40-60% lower volume than core 13. Spreads are similar ($0.11-$0.14) but fill rates may differ | Estimated from backtest data, not live observations | **Complicates** — lower volume means weather-model EV signals may have worse fill rates than pure-market signals |
| 16 | `reports/research/model_error_decomposition/analysis_report.md` (v108) | Repo analysis (mechanism) | Systematic model error decomposition — documents per-model bias by city | GFS wins 10/13 cities (mean MAE 1.170°C), GEM 1.607°C (+0.437). City-specific best model varies by regime | Core city results only | **Supports** — GFS likely dominates for non-core cities too, but bias patterns may differ |
| 17 | `scripts/research/phase3_model_bias_delta_mu.py` | Repo script (methodology) | Prior delta_mu prediction script — merge and feature engineering patterns reusable for non-core cities | Uses Open-Meteo daily max temps merged with market data. Walk-forward validation design | Code artifact, not independent | **Supports** — provides reusable merge and validation patterns |
| 18 | NWS — Digital Forecast Database (NDFD) verification (https://www.weather.gov/mdl/ndfd_verification) | External (meteorology) | NWS NDFD is the official U.S. weather service forecast — often the reference for KXHIGH markets | NDFD MAE for max temp: 3.5-4.0°F at Day 1 lead time across CONUS. Worse in mountainous/arid regions (MT, AZ, NV) | Aggregate CONUS numbers — city-specific verification may differ | **Complicates** — NDFD (which influences market expectations) has 3.5-4°F MAE for CONUS, so the GFS/ICON hourly ensemble starting at ~1.5°F MAE has real room to beat the market |

**Source counts**: 18 total (target: 15, met). Mechanism/meteorology/data-generation: 9 (sources 1, 6, 8-12, 13, 16, 18 — target: 5, met). Challenge/complicate: 4 (sources 4, 11, 13, 15, 18 — target: 3, met).

## Falsification Criteria
The hypothesis will be rejected or revised if:

1. **F1 — Section C gate fails for ALL 7 cities**: If the hourly-derived ensemble (GFS+ICON, hourly-derived daily max) does not beat the market's mu_k MAE for at least 1 of the 7 cities at p<0.10.
2. **F2 — No PnL improvement over pure-market baseline**: If the weather-model EV signal (for any gate-passing city or filtered signals) does not improve maker PnL over the buy_highest_vol baseline.
3. **F3 — Weather model degrades performance**: If adding weather-model-derived filters to the pure-market signal reduces PnL by more than 5% without any compensating risk reduction.
4. **F4 — Insufficient data**: If the 6-month market data window (Jan-Jun 2026) provides fewer than 80 events per city after merging with hourly ensemble data, making city-level analysis unreliable.

## Data Plan
**Data required**:
1. Hourly ensemble data (20 cities, 2024-2026) — GFS/ICON hourly temps in °F
2. Market data (20 cities, 2026) — bracket prices, mu_k (pw_mean), actual_temp, total_volume
3. ACIS ground truth (13 core cities, 2024-2026) — for cross-validation (primary comparison uses market actual_temp)

**Merging**: For each of the 7 non-core cities:
1. Compute hourly-derived daily max from GFS and ICON hourly temps
2. Also extract: daily min (for diurnal range), hourly gap (max hourly temp minus max of model-supplied values), ensemble spread at peak hour
3. Compute ensemble mean = (daily_max_gfs + daily_max_icon) / 2 (or Ridge-weighted if enough data)
4. Merge with market data on (city, date) for Jan-Jun 2026
5. Compute mu_k from bracket prices using pw_mean method (established standard)
6. Compute delta_mu = actual_temp - mu_k

**Training**: Use 2024-2025 hourly data (730 days) for ensemble coefficient estimation (Ridge). Test on Jan-Jun 2026 (181 days) against market data.

**Important**: Both ensemble and market mu_k use the SAME date. The hourly ensemble with GFS/ICON produces forecasts for the target date (daily max of that date). At T-24h on event_date-1, the market prices the event_date's max temp. Both see forecasts produced ~18-30h before the event.

## Leakage Risks
1. **Market actual_temp as training target**: Using actual_temp from market data as the training target means any errors in Kalshi's reported temperature affect coefficient estimates. Mitigation: cross-validate against ACIS ground truth for the 13 overlapping cities to quantify Kalshi reporting error.
2. **Lookahead in hourly ensemble**: The hourly ensemble data for a given date includes forecasts from multiple initialization times. We must ensure we use only the forecast for that specific date (not an analysis or reanalysis). The data schema confirms each row has a specific datetime; we extract only the hourly trajectory for the target date.
3. **Temporal autocorrelation**: Consecutive days have correlated weather — walk-forward validation with embargo reduces leakage.
4. **Volume-based selection bias**: Market prices are only available when Kalshi lists brackets, which is typically 4-7 days before settlement. The actual_temp is Kalshi-reported, which may differ from official observations.

## Validation Split
**Primary**: Walk-forward with 120-day rolling Ridge training window (matching the v102 established method). For each month in Jan-Jun 2026:
- Train on the 120 days of hourly ensemble data ending at the last day of the previous month
- Test on the current month's market events
- Use StandardScaler on training data only

**Secondary**: Pool cross-city validation — train on 6 of the 7 cities, test on the held-out 7th. Repeat 7 times. This tests whether the methodology generalizes across non-core city regimes.

**Baseline**: Pure-market buy_highest_vol PnL for each city (from v105), and (for data available) the simple max-of-ensemble-mean at T-24h.

## Execution Constraints
- Non-core cities have 40-60% lower volume than core 13 — maker fill rates may be lower
- The pure-market baseline (buy_highest_vol) already works on these cities (+$0.13/trade) — weather model improvement must beat this bar
- Bracket selection is at T-24h (same as v105), holding to settlement
- Maker midpoint fills assumed (best case); taker fills tested as worst case
- Kalshi fees: $0.0025/share maker rebate, $0.005/share taker fee

## Result Summary
*(To be filled after analysis)*
