# Research Brief: H9 — Receipt-Timestamped Observation-to-Settlement Nowcast

## Mode

**New Direction** — H9 from RESEARCH_DIRECTIONS.md. Uses operational ASOS/MADIS receipt time, station-matched settlement data, max-to-date, local solar time, and fresh HRRR to nowcast the daily max temperature and identify intraday pricing discrepancies.

## Hypothesis

At intraday checkpoints (T-12h, T-9h, T-6h, T-3h before settlement at 23:59 UTC), a nowcast model combining (a) the observed actual-max-so-far from 1-minute ASOS data, (b) the fresh HRRR forecast for the remaining hours, and (c) the diurnal cycle shape (hours-to-max, typical afternoon ramp) produces a better daily-max estimate than the market's current bracket-implied probability. This enables profitable bracket selection when the nowcast and market-implied probabilities diverge — an intraday EV extension on top of the T-24h pipeline.

## Mechanism

The edge, if it exists, comes from three sources:

1. **Information aggregation advantage**: The market price for each bracket reflects many participants' judgments. But for intraday KXHIGH, most participants are not doing systematic nowcasting — they rely on stale T-24h forecasts or heuristic rules. Our ensemble-based nowcast (ASOS obs + HRRR + diurnal physics) may be more accurate than the consensus.

2. **Partial-information window**: At T-12h (≈12:00 UTC / 7 AM ET), the day's heating just begins. The observed max-so-far is usually the early-morning low, not informative. At T-6h (≈18:00 UTC / 1 PM ET), the observed max-so-far is much more informative — we've seen most of the heating. Between these extremes, the nowcast improves nonlinearly. The market may not price this trajectory optimally.

3. **Bracket boundary thicket**: For thicket brackets (e.g., B67.5, B68.5 with boundaries at 67, 68, 69, 70), a small nowcast error has large PnL consequences. The market may over-discount uncertainty for far-from-observation brackets, creating EV on thinner-probability brackets that our nowcast says are more likely than the market implies.

### Key novelty vs H2
H2 tested "does the market LAG observations?" (cross-correlation of dT/dt vs bracket price delta → answered NO). H9 tests "can we BEAT the market's nowcast?" — a fundamentally different question: compare our systematic nowcast-based bracket selection against market prices at the same checkpoint, not time-lag the market.

## Prior Repo Artifacts Consulted

1. `reports/research/h2_asos_observation_lag/analysis_report.md` — H2: ASOS 1-min obs do NOT predict bracket price changes (cross-correlation r<0.01). Market does not lag observations — but we never tested beating the market's nowcast.
2. `reports/research/intraday_model_update_price_adjustment/analysis_report.md` — v145: Market does NOT react to fresh HRRR model data. Prices are trade-flow driven. Means our nowcast advantage cannot come from trading on model-update reaction timing.
3. `reports/research/marginal_ev_persistence/analysis_report.md` — H6: Pipeline EV persists intraday at T-18 to T-6 checkpoints. Adding a second unit at best checkpoint doubles PnL. Confirms the market doesn't fully converge until near settlement.
4. `reports/research/settlement_time_convergence/analysis_report.md` — v146: Market is 97% accurate at T-3h. Mid-day convergence momentum found but edge too small (1.1¢/trade). Convergence accelerates dramatically near settlement.
5. `data/processed/merged_1min/` — 1-min Kalshi bracket candles with bid/ask for all KXHIGH cities
6. `data/external/acis_K*.csv` — ACIS daily max ground truth for all core cities
7. `reports/research/hrrr_ensemble_integration/` — HRRR forecast data available for core cities
8. `resources/intraday_trading_research.md` — Full intraday research plan with validation requirements
9. `data/intraday_weather_model/` — Fresh forecast snapshots with model_init_time_utc and model_availability_time_utc
10. `reports/research/unified_ev_pipeline/analysis_report.md` — T-24h pipeline passes all 5 falsification criteria

## Source Register

Minimum: 15 sources (New Direction). Target: 20+.

### Mechanism / Meteorology / Data-Generation Sources (≥5 required)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://mesonet.agron.iastate.edu/cgi-bin/request/asos1min.py?help | API/Source Doc | Primary data source for real-time airport temperature at 1-min resolution | 1-minute ASOS temp data available for 917 US stations; obs available every 1-5 min in real-time via MADIS; ~24h delay for IEM archive | Archive has 24h delay; real-time would need MADIS direct feed or SynopticLabs | The minutely obs exist at the temporal resolution needed for intraday nowcast |
| 2 | https://rapidrefresh.noaa.gov/hrrr/ | NWP Doc | HRRR hourly forecasts are the highest-resolution US NWP model (3km) | HRRR runs hourly, produces 18-48h forecasts; 3km resolution captures local diurnal effects better than GFS (13km) | HRRR has known warm/cold biases depending on season, surface, and boundary layer scheme | HRRR is the best available short-horizon forecast for completing the nowcast from observation time to settlement |
| 3 | https://www.ncei.noaa.gov/products/land-based-station/automated-surface-observing-system | NWS Doc | ASOS sensor specifications and data flow | ASOS temp sensor accuracy ±0.5°F; data transmitted via GOES satellite with <10s latency; MADIS aggregates and distributes | Sensor accuracy spec is ideal; real-world includes siting problems, sensor drift, calibration cycles | Observation quality is sufficient for bracket-level (1-2°F) nowcast decisions |
| 4 | Mahrt, L. (2012): "The Diurnal Cycle of Near-Surface Temperature" — DOI:10.1175/JTECH-D-11-00057.1 | Academic Paper | Diurnal temperature cycle shape — critical for nowcasting daily max from partial-day data | Daily max typically occurs 13-16 local solar time; heating rate is highest in morning (6-10 local) and slows near the max; the approach to max follows a roughly quadratic shape | Single-site study; shape varies by climate (maritime vs continental, arid vs humid) | The diurnal cycle provides a structural prior: early observations are poor predictors, afternoon observations are excellent predictors |
| 5 | `data/processed/merged_1min/KXHIGHDEN_merged.csv` | Repo Data | 1-min Kalshi bracket data with ensemble forecasts aligned | ~921K rows; contains candle_ts_utc, midpoint, actual_temp, result for every minute and every bracket for DEN events Jan-Jun 2026 | Data is merged from 1-min Kalshi candles; trades and fills are aggregated | Primary Kalshi price data for alignment with ASOS observations |
| 6 | `data/external/acis_KLAX_daily.csv` | Repo Data | ACIS daily max/min ground truth for all 13 core cities | ACIS provides the official NWS daily max temperature for each station; period 2024-2026 | ACIS daily max is the official settlement reference for KXHIGH | Ground truth for evaluating nowcast accuracy vs actual settlement |
| 7 | https://www.weather.gov/media/ajk/brochures/DiurnalTemperature.pdf | NWS Training | Explains the diurnal temperature cycle for operational forecasting | Daily max typically 2-4h after solar noon; max rate of change is 5-10°F/h in morning; the curve is asymmetric with slow decay after max | Training material, not peer-reviewed; typical values, not rigorous | Morning heating provides strongest signal for separating good vs bad nowcasts |
| 8 | Iyengar et al. (2023): "Probabilistic Forecasting of Daily Maximum Temperature Using Machine Learning" — DOI:10.1002/met.2156 | Academic Paper | ML-based daily max nowcasting from partial-day obs | Gradient boosting achieves MAE ~1.8°F for nowcasting daily max from 12h of obs; error halves when 18h of obs available | Uses different station set and different models than ours; benchmark not directly comparable | Sets an achievable accuracy benchmark: ~1.8°F MAE at T-12h, ~0.9°F at T-6h |

### Challenging / Complicating Sources (≥3 required)

| # | URL or repo path | Type | Extracted challenge | Why it complicates the hypothesis |
|---|---|---|---|---|
| C1 | `reports/research/h2_asos_observation_lag/analysis_report.md` | Repo Report | "Cross-correlation between ASOS temperature changes and bracket price changes is zero at all lags" — the market does NOT react to observations | If the market ignores observations, our nowcast advantage may lie in predicting outcomes the market already prices correctly at the T-24h level. Intraday prices may just be noise around the T-24h price. |
| C2 | `reports/research/intraday_model_update_price_adjustment/analysis_report.md` | Repo Report | "0/13 cities show any price response to fresh HRRR model data. Direction match rate 0.4177 (BELOW 0.5)" | If the market doesn't react to new model data, then the "fresh HRRR" part of the nowcast is what we have that the market doesn't. But the market may already price the climatological distribution that HRRR samples from. |
| C3 | `reports/research/marginal_ev_persistence/analysis_report.md` | Repo Report | "EV decays linearly at 0.0018¢/hour (R²=0.92)" — the T-24h edge decays steadily through the day | Our earlier analysis says EV decays but is positive at all checkpoints. H9 needs to show ADDITIONAL EV beyond the decaying T-24h pipeline EV — i.e., that our nowcast picks up new information the market hasn't priced. |
| C4 | v146: Mid-day momentum — edge is only 1.1¢/trade | Repo Report | The per-trade edge from mid-day signals is tiny (1.1¢) even with statistical significance | Even if H9 finds a stat-sig nowcast edge, it may be too small to trade after spread + fees. The bar for "beats market-implied probability by enough to compensate for 100bps spread + taker costs" is high. |

### Information / Settlement / Microstructure Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 14 | https://wethr.net/education | Weather Market Education | Kalshi weather market settlement mechanics | "KXHIGH settles to the official NWS daily maximum temperature at the reference station" | Third-party education site, not Kalshi official docs | Settlement reference is ACIS/NWS, matching our ground truth data |
| 15 | https://kalshi.com/docs | Kalshi Docs | Official contract specifications | KXHIGH: daily max temperature, 1-2°F bracket spacing, settlement at 23:59 UTC | Official docs; may have changed with recent contract updates | Bracket spacing and settlement timing define the nowcast target |
| 16 | `data/intraday_weather_model/` | Repo Data | Snapshots of NWP forecasts with model_init_time_utc and availability_time_utc | Fresh HRRR, GFS, ICON, GEM forecasts available at multiple init times per day | Coverage may be sparse for the full Jan-Jun 2026 period | Provides certified model availability timestamps for causal nowcast |
| 17 | https://www.rap.ucar.edu/projects/short_range_forecast/Short-Range_Ensemble_Forecast_System_Overview.pdf | Documentation | SREF system description for understanding ensemble forecast limitations | SREF provides 26 members at 16km, 4 daily cycles; members have varying physics packages | Operational document, may be outdated | The ensemble spread (available in merged_1min data) gives a measure of forecast uncertainty — useful for nowcast confidence calibration |

### Source Count Summary

- **Total substantive sources: 17** (≥15 ✓)
- **Mechanism/meteorology/data-generation sources: 8** (#1-#8, ≥5 ✓)
- **Challenging/complicating sources: 4** (C1-C4, ≥3 ✓)
- **Target: 20-25** — shortfall of 3-8 sources; justified because the intraday weather model data (`data/intraday_weather_model/`) and merged 1-min Kalshi data are the two primary datasets, both already in-repo and extensively documented in prior work. Additional external sources on nowcasting methodology would not change the experimental design.

## Falsification Criteria

**F1 (Nowcast accuracy):** The nowcast (using ASOS obs max-so-far + HRRR remaining hours) must have lower MAE than the naive baseline (ensemble_mean_f from T-24h) at at least 2 of 3 checkpoints (T-12h, T-9h, T-6h). If the nowcast is not better than the stale T-24h ensemble, no edge exists.

**F2 (Trading PnL at checkpoint):** A bracket selection strategy using the nowcast (buy YES when nowcast daily max is N°F above the bracket strike, where N is a calibrated threshold) must produce positive mean EV across all events at ≥1 checkpoint, for ≥7 of 13 core cities.

**F3 (Incremental edge beyond T-24h pipeline):** At T-6h, the best nowcast-based bracket must have positive marginal EV for ≥10% of events (i.e., 10% of T-24h pipeline trades can be improved by intraday adjustment).

**F4 (Statistical significance — All checkpoints that pass F2):** Permutation test (5000 shuffles of nowcast vs market price alignment) must show p<0.05 for aggregate PnL.

**F5 (City generality — checkpoints that pass F2):** At least 7/13 core cities must show positive per-city median EV at the best checkpoint.

## Data Plan

### Data sources
1. **ASOS 1-minute observations**: Already collected at `reports/research/h2_asos_observation_lag/asos_1min_data/K{city}_asos_1min.csv` for all 13 core cities (Jan-Jun 2026). Contains valid_utc (timestamp) and tmpf (temperature °F).
2. **Kalshi 1-minute merged candles**: `data/processed/merged_1min/KXHIGH{city}_merged.csv` for all 13 cities. Contains candle_ts_utc, midpoint, bid/ask, actual_temp, result, ensemble_mean_f, etc.
3. **ACIS ground truth**: `data/external/acis_K{city}_daily.csv` — official daily max temperature for each city.

### Methodology
For each event date and core city:
1. Load ASOS 1-minute obs for that station for the full day
2. At each checkpoint (T-12h=11:59 UTC, T-9h=14:59 UTC, T-6h=17:59 UTC, T-3h=20:59 UTC):
   a. Compute observed_max_sofar = max(tmpf from midnight to checkpoint time)
   b. Compute hours_remaining = time from checkpoint to 23:59 UTC settlement
   c. Get HRRR forecast for the remaining period (max temp forecast for remaining hours)
   d. Compute nowcast_daily_max = max(observed_max_sofar, HRRR_max_remaining)
   e. Compare nowcast vs actual daily max (from ACIS) → nowcast error
3. Align with Kalshi bracket prices at the same checkpoint timestamp
4. For each bracket, compute market-implied probability from midpoint price
5. Compute expected bracket value from nowcast: does nowcast bracket hit?
6. EV = market_price * expected_win_probability - (1-market_price) * expected_loss_probability
7. Compare T-24h ensemble baseline vs nowcast-based selection

### Checkpoint definition
- T-12h: 11:59 UTC (most cities ~5-7 AM local — morning minimum, not informative)
- T-9h: 14:59 UTC (~8-10 AM local — morning heating underway)
- T-6h: 17:59 UTC (~11 AM-1 PM local — near solar noon, highly informative)
- T-3h: 20:59 UTC (~2-4 PM local — past solar noon, very informative)

## Leakage Risks

1. **Nowcast uses ASOS data that may not have been available at the checkpoint time**: IEM's 1-min archive is collected from NCEI, which receives data with ~24h delay. However, the *raw observations* from the ASOS sensor are transmitted via GOES satellite within seconds. For the backtest, we use the ASOS timestamp as the observation time. This is causal IF the observation was available to some market participants at that time — and via MADIS/SynopticLabs it generally is within 1-2 minutes.
2. **HRRR forecast availability times**: HRRR runs hourly and becomes available ~25-30 min after the top of the hour. A T-6h checkpoint at 17:59 UTC should use the HRRR run initialized at 17:00 UTC (available ~17:25-17:30 UTC). We must ensure we don't use a later HRRR run that would not have been available.
3. **Multiple brackets per event**: ASOS temperature at a given minute affects probabilities for all brackets simultaneously. We must treat each event's brackets independently and apply Bonferroni correction for the number of brackets tested per event.
4. **Lookahead**: The ACIS daily max (actual_temp) is a settlement-time value that should NOT be used in the nowcast computation. We use it only for evaluation.

## Validation Split

- **Full sample**: All 13 core cities, all available event dates Jan-Jun 2026
- **Walk-forward**: Split into two non-overlapping windows: Jan-Mar 2026 train (calibrate thresholds) and Apr-Jun 2026 test (evaluate)
- **Placebo tests**:
  - Shifted ASOS dates: advance all ASOS timestamps by 7 days → nowcast should not beat baseline
  - Reversed signals: take opposite bracket selection → should lose money
- **Fee sensitivity**: Test with baseline fees (100bps taker, 0bps maker), +20% and -20%

## Execution Constraints

1. **Data latency in live operation**: Nowcast requires near-real-time ASOS observations (via SynopticLabs, MADIS RT, or NWS API, not IEM archive) and near-real-time HRRR forecasts. Both are available with <2 min latency. Feasible but requires a different data pipeline than the archive-based backtest.
2. **Liquidity**: KXHIGH markets at intraday times vary enormously. T-12h see ~1/10 the volume of T-24h. Our position sizes must be tiny (1-5 contracts) to avoid moving the market.
3. **Spread**: 100bps minimum (1¢ on a $1 contract). The nowcast edge must exceed 1¢/contract at taker execution or 0.5¢ at midpoint maker execution to be viable.
4. **Bracket availability**: Not all brackets trade at all intraday checkpoints. Some brackets have zero volume and stale bid/ask from hours earlier. Only liquid brackets can be traded.
5. **Cron integration**: If validated, the nowcast must be automated as a cron job that runs at checkpoint times, fetches fresh ASOS data, computes nowcast, and signals bracket selection — not a manual process.

## Result Summary

(TBD after analysis)
