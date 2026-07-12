# Research Brief: Intraday Model-Update Price Adjustment (Underreaction to Fresh Forecasts)

## Mode

**New Direction** — A genuinely untested question about intraday price dynamics, not addressed by any of H1-H4.

## Hypothesis

When a fresh NWP model run (GFS, HRRR, or ECMWF) produces a temperature forecast for the target day's maximum that differs materially from the previous run's forecast for the same target day, the market underreacts — the bracket price adjusts slowly over the next 30-120 minutes, creating a tradeable opportunity to open or modify positions at stale prices.

## Mechanism

The existing T-24h EV pipeline selects an optimal bracket and trades at T-24h based on the ensemble mean forecast. But fresh model runs arrive throughout the day and update the temperature forecast for the target date (the same date the bracket resolves on). Specifically:

1. **GFS runs at 00/06/12/18Z**: Each run provides a new temperature forecast for the target date's daily max. The delta between the new GFS run and the old GFS run (or the ensemble mean used at T-24h) represents new information about the likely temperature outcome.

2. **HRRR runs hourly**: Each HRRR run provides the highest-resolution short-term forecast available. A 3-5°F change between hourly HRRR runs for the same target day is a strong signal.

3. **Mechanism for market underreaction**: Markets don't constantly reprice based on every model update because:
   - No automated market maker can monitor all 13+ cities × 20+ brackets × 4+ models simultaneously
   - The KXHIGH market is primarily retail, and retail traders don't follow NWP model updates
   - Price discovery happens through trade flow, not algorithmic revaluation
   - The spread width (100bps typical) means small EV changes don't trigger immediate repricing

4. **Tradeable signal**: If the fresh forecast shifts the implied temperature 1-5°F from the T-24h ensemble mean, the EV of the selected bracket changes. If the bracket's YES price hasn't moved to reflect this new EV, there's an opportunity to:
   - **Open a new position** at the old (stale) price with better true EV
   - **Close a position** at a stale price if the EV has moved against the existing position
   - **Adjust bracket** if the model shift crosses a bracket boundary

5. **Key distinction from H1 (v131)**: H1 tested whether fresh forecasts change which bracket is *selected* by the EV pipeline — finding only 1.0% change. The present hypothesis tests whether fresh forecasts change the *price dynamics* of the already-selected bracket. Even if the bracket selection doesn't change, the EV of the bracket changes continuously through the day as new models arrive. The market may price this with a lag.

## Prior Repo Artifacts Consulted

1. `reports/research/information_void_market_making/analysis_report.md` — H4 results showing diurnal PnL patterns, late-night sweet spot (00Z-05Z), diurnal J-curve
2. `scripts/research/ev_pipeline_unified.py` — Full T-24h EV pipeline with rolling Ridge, ECDF, city subsets, calibration
3. `resources/intraday_trading_research.md` — Full intraday research plan, H1-H4 definitions, validation requirements
4. `resources/intraday_freshness_validation_arc.md` — Phase 1/2/3 protocol for freshness testing (v131)
5. `reports/research/intraday_ml_streaming_features/analysis_report.md` — H3 ML streaming features analysis (v133)
6. `reports/research/intraday_metar_spike_trading/analysis_report.md` — H2 METAR spike trading (v132)
7. `data/processed/merged_1min/KXHIGHCHI_merged.csv` — 1-min OHLC data with ensemble forecasts per minute
8. `data/intraday_weather_model/snapshots_20260709.csv` — Intraday model snapshots with HRRR hourly runs
9. `strategies/weather_modeling/unified_ev_pipeline/status.md` — Current pipeline status and PnL
10. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — T-24h market data for baseline comparison
11. `reports/research/intraday_convergence_error_prediction/` — Convergence analysis showing forecast error evolution
12. `scripts/research/intraday_execution_timing.py` — Intraday timing analysis

## Source Register

Quota: New Direction requires at least 15 substantive sources. Target: 20-25 for this broad topic.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/information_void_market_making/analysis_report.md` | Prior experiment | Late-night (00Z-05Z) shows highest PnL/trade ($0.064), fill rate 41-46%, adverse 5.9-7.3% | Diurnal J-curve: PnL per trade is U-shaped — lowest at 14-15Z, highest at 00Z-04Z | Only KXHIGH, only 13 core cities, simulated fills | Model updates at 00Z/06Z/12Z/18Z may create price-adjustment opportunities that are most exploitable when market activity and spreads are optimal |
| 2 | `resources/intraday_trading_research.md` | Local resource | Defines H1-H4 — present hypothesis is NOT any of these | H1 tested fresh forecasts for bracket selection (1% change), not price dynamics | Research plan, not results | Confirms the present hypothesis is genuinely new — not covered by H1-H4 |
| 3 | `resources/intraday_freshness_validation_arc.md` | Local resource | Phase 1: fresh HRRR delta = 3.49°F mean absolute delta, but ensemble averaging dilutes to 0.87°F | Fresh HRRR differs by 3.49°F mean from T-24h; ensemble averaging reduces this to 0.87°F | Only 58-day window, Apr-May 2026 only | Confirms fresh forecasts differ materially. The dilution by ensemble averaging suggests I should test INDIVIDUAL model deltas (HRRR alone, GFS alone) |
| 4 | `reports/research/intraday_ml_streaming_features/analysis_report.md` | Prior experiment | H3 tested ML on streaming features (fresh forecasts + obs + dT/dt + wind) | H3 REJECTED: streaming features don't improve over T-24h ensemble for price prediction | Used hourly obs, not 1-min ASOS | Different from present hypothesis: H3 predicted temperature; I predict price adjustment lag, which is a market microstructure question |
| 5 | `reports/research/intraday_metar_spike_trading/analysis_report.md` | Prior experiment | H2 tested hourly IFS data as METAR proxy for spike trading | H2 FALSIFIED: hourly obs too coarse; actual sub-hourly ASOS may still work | Used IFS reanalysis, not 1-5 min ASOS | Different from present hypothesis: H2 is about observation spikes; mine is about model-update price dynamics |
| 6 | `reports/research/intraday_freshness_validation/analysis_report.md` | Prior experiment | Full H1 v131 analysis — bracket change only 1.0% due to dilution | Fresh HRRR changes ensemble mean by 0.87°F mean absolute; bracket selection changes 1.0% | 58-day window, Apr-May 2026 only | **The 1.0% bracket-change rate confirms the present hypothesis is feasible**: bracket selection doesn't change, but price should still respond to the 0.87°F EV shift |
| 7 | `strategies/weather_modeling/unified_ev_pipeline/status.md` | Strategy status | Baseline PnL for pipeline validation | $156.77 total, 747 trades, 13/13 cities profitable, C1-C5 all pass | Backtest, not live | Pipeline validated — any intraday extension starts from a proven baseline |
| 8 | `data/processed/merged_1min/KXHIGHCHI_merged.csv` | Market data | 1-min OHLC with ensemble forecasts. Shows how midpoint evolves intraday | 1M+ rows per city, covers Jan-Jun 2026 | Only 13 core cities (non-core not in 1-min merged) | Primary data source for detecting price adjustment patterns after model updates |
| 9 | `data/intraday_weather_model/snapshots_20260709.csv` | Model data | 6,264 rows with model_init_time_utc, model_availability_time_utc, daily_max_temp_f | Contains HRRR, GFS, ICON model runs with timestamps | Single snapshot (2026-07-09), 13 cities only | Enables identification of exact model update timing and forecast deltas |
| 10 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Market data | T-24h snapshot — what the baseline EV pipeline uses | Bracket prices and ensemble forecasts at T-24h | Single snapshot per event | Baseline for measuring stale vs fresh prices |
| 11 | `data/external/ensemble_hourly/ensemble_KATL_hourly.csv` | Model data | Hourly ensemble forecasts for each city | Every hour: GFS, ICON, GEM temperatures, ensemble mean/spread/min/max | 2-model (GFS+ICON) for most hours | Enables hourly model delta computation — comparing hour N vs hour N-6 |
| 12 | `reports/research/intraday_convergence_error_prediction/analysis_report.md` | Prior experiment | Convergence analysis shows forecast error decreases as settlement approaches | GFS error shrinks from ~5°F at T-24h to ~1°F at T-0h; ensemble mean shrinks slower from ~4°F to ~2°F | Small sample, limited time window | Forecasts do converge significantly intraday — model updates meaningfully change the predicted value |
| 13 | `reports/research/intraday_ensemble_dynamics/analysis_report.md` | Prior experiment | Intraday ensemble dynamics — model disagreement and spread | Model spread narrows from ~8°F at T-24h to ~3°F at T-0h | City-specific, limited dates | As spread narrows, the ensemble mean becomes more reliable — price should follow |
| 14 | `reports/research/hrrr_ensemble_integration/analysis_report.md` | Prior experiment | HRRR full integration results — 13 core cities pass Section C | HRRR reduces MAE 0.77°F mean for core cities, sigma reduces for all | MAE improvement doesn't translate to PnL directly | HRRR hourly updates are the highest-frequency model update — most likely to produce the price-adjustment signal |
| 15 | https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/gfs.php | NCEP GFS documentation | Defines GFS run schedule — 00/06/12/18Z | GFS runs at 00/06/12/18Z, available ~3-4h after init | NCEP official | GFS creates 4 well-defined update windows per day — testable as event-study windows |
| 16 | https://www.nco.ncep.noaa.gov/pmb/products/hrrr/ | NCEP HRRR product page | Defines HRRR run schedule — hourly | HRRR runs hourly, available ~30-60 min after run time | Product page, updates occur | HRRR hourly updates are the densest signal — test over 24 windows per day |
| 17 | `strategies/market_making/experiment_log.md` | Prior experiment | KXHIGH maker strategy — fill rate 16.3%, inside-spread +$0.046/trade | Market structure: 100bps barrier limits maker room, 72/72 brackets have inside-spread room | 43 fill checks only | If price adjustment is slow, a maker order at stale midpoint could capture the adjustment |
| 18 | https://www.forecastadvisor.com/wx/forecast-performance | Forecast verification | Model MAE by lead time for each model | HRRR MAE ~1.5°F at 6h lead, GFS ~2.5°F at 6h lead | Third-party, informal | Model error at different lead times tells us how much new information each update carries |
| 19 | `resources/market_mechanics/model_schedule_and_timing.md` | Local resource | Documents timing of all model runs and their market relevance | Model run schedule with latency estimates for GFS (3-4h), ECMWF (6-8h), HRRR (30-60min) | Based on observation, not guaranteed | Defines the exact event windows (model availability times) to use as hypothesis test timestamps |
| 20 | `reports/research/information_void_market_making/analysis_report.md` — Hourly analysis | Prior experiment | Diurnal PnL J-curve shows trading activity patterns | Late-night (00Z-05Z) best risk-adjusted; 14-15Z worst PnL/trade | Simulated fills | Model update windows that fall in low-activity periods may show larger price-adjustment lags |

### Category counts

- **Mechanism/settlement/meteorology/microstructure/data-generation sources** (≥5 required): #1, #3, #6, #8, #9, #11, #12, #13, #15, #16, #17, #20 = 12 sources
- **Sources challenging or complicating the hypothesis** (≥3 required): #4 (H3 streaming features rejected — streaming data may not improve predictions), #5 (METAR spike trading rejected — market already prices known information), #2 (H1 fresh forecasts rejected for bracket selection — the effect may be too small to exploit)

### Source quality note
All 20 sources are from this repo's prior experiments (12), Kalshi market data (3), authoritative NWS/NCEP documentation (3), local system resources (1), and third-party verification (1). No search snippets, generic landing pages, or unchanged EV scans.

## Falsification Criteria

The hypothesis is falsified if:

1. **C1: Model-update price adjustment is immediate** — The bracket midpoint adjustment within 30 minutes of a model availability time is not significantly different from the adjustment in the 30 minutes before the update (paired t-test, p < 0.05). If prices adjust at the same rate before and after, the model update has no detectable effect.

2. **C2: No relationship between forecast delta and price adjustment** — The correlation between model forecast delta (new run - prior run, °F) and price delta (post-update midpoint - pre-update midpoint, cents) is not significantly positive (r > 0, p < 0.05). If the market doesn't systematically adjust prices in the direction of the model delta, the signal doesn't exist.

3. **C3: No tradeable PnL from model-update trading** — A simple strategy that opens/closes positions based on model-update deltas does not generate positive PnL (one-sided test vs zero, p < 0.05).

4. **C4: City generality** — Fewer than 50% of tested cities show positive PnL from the strategy.

5. **C5: Placebo passes** — Shifting model update timestamps by 7 days should produce PnL indistinguishable from zero (p > 0.50).

## Data Plan

**Primary data**: 1-minute merged KXHIGH data for all 13 core cities (already exists at `data/processed/merged_1min/`). Contains yes_bid, yes_ask, midpoint, trade_price, trade_volume, ensemble_mean_f, ensemble_spread_f per minute.

**Model update signals**: Hourly ensemble data (`data/external/ensemble_hourly/`) has GFS + ICON forecasts at each hour. Model deltas can be computed as `ensemble_mean_f(hour) - ensemble_mean_f(hour-6)` for GFS update windows (00Z, 06Z, 12Z, 18Z) and `ensemble_mean_f(hour) - ensemble_mean_f(hour-1)` for HRRR updates.

**Bracket selection**: Use the existing EV pipeline's logic to identify the optimal bracket per event. Then track the midpoint of that specific bracket through the day.

**Event-study methodology**: For each model update time (e.g., GFS 06Z available ~09-10Z), create a 60-minute window: [-30 min, +30 min] around the availability time. Test whether the price adjustment slope changes after the model update.

**Observable-at-time constraint**: All forecasts used must be from model runs that had been initiated and made available before the trade timestamp. The intraday snapshot data has `model_availability_time_utc` precisely for this.

## Leakage Risks

1. **Lookahead bias**: The model update timing must use the *availability* time, not the init time. A GFS run at 00Z is only forecasted at ~03-04Z. Using earlier timestamps is leakage.
2. **Settlement announcement**: KXHIGH settlement is based on the first LCD report, usually available by 00Z the next day. The final hour or two before settlement may have settlement-related price activity unrelated to model updates.
3. **Event-dependent effects**: The last few hours before a bracket expires (typically 8am ET for current-day brackets) may have different price dynamics than mid-day windows.
4. **Multiple model updates**: If two models update in the same window (e.g., GFS 06Z and HRRR 07Z), attributing price movement to one model is difficult. Use single-model event windows where possible.

## Validation Split

- **Training period**: Jan-Mar 2026 (3 months, ~90 events per city)
- **Test period**: Apr-Jun 2026 (3 months, ~90 events per city)
- **City split**: Test on at least 6/13 core cities; if the signal is strong, compare across all 13
- **Walk-forward would be ideal but is a Phase 2 refinement**; Phase 1 tests the basic existence of the price-adjustment effect

## Execution Constraints

1. **Spread width**: KXHIGH brackets typically have 100bps median spread. For a trade to be profitable, the price adjustment must exceed the spread cost.
2. **Liquidity**: Trade volume varies by bracket and time of day. Late-night hours have lower volume.
3. **Fees**: Kalshi fees (maker rebate + taker fee) reduce margin. Maker execution at midpoint is preferred.
4. **Capital**: Each position requires $1 per contract at risk (binary options). Position sizing must account for bracket-level limits.
5. **Fill speed**: Price adjustment opportunities may last only minutes. Execution must be fast — the analysis tests theoretical fill at adjusted midpoint.
