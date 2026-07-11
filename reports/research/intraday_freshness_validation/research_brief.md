# Research Brief: Intraday Fresh Forecast Validation (Phase 1-3)

## Mode

New Direction — First systematic PnL-level test of using time-stamped intraday weather model forecasts (fresh model runs) for EV bracket selection across KXHIGH markets.

## Hypothesis

Using the freshest available intraday model run (HRRR every 3h, GFS every 6h) instead of the static T-24h snapshot forecast will improve EV bracket selection and produce positive incremental PnL across KXHIGH core cities.

## Mechanism

1. NWP models produce new runs every 3-12 hours, each incorporating more recent observations (radar, radiosonde, surface) and refined short-range physics.
2. The T-24h snapshot is a single forecast valid-time at T-24h. As settlement approaches, newer model runs (T-21h, T-18h, ..., T-1h) have systematically lower error because they assimilate more recent data.
3. v68 found that fresher model data is 42-71% more accurate than T-24h data at the MAE level (2-4°F improvement). This is an order of magnitude larger than the existing ensemble-vs-market discrepancy (0.4-0.8°F).
4. If a fresh forecast shifts the ensemble's predicted temperature by >= 0.5°F, it changes the bracket-level probability distribution enough to alter EV rankings for at least 5% of tradeable events.
5. The EV pipeline with rolling Ridge already uses T-24h forecasts. Substituting the freshest available model run (via `daily_max_temp_f_for_target_date` from the intraday snapshot) should reduce prediction error and improve bracket selection.

## New Evidence Trigger

N/A — this is a New Direction. H1 has been identified as the primary intraday research hypothesis but has never been tested at PnL level (only at MAE level in v68, which was never followed to PnL).

## Prior Repo Artifacts Consulted

1. `resources/intraday_freshness_validation_arc.md` — Full three-phase protocol for freshness validation
2. `resources/intraday_trading_research.md` — Three hypotheses (H1 fresh forecasts, H2 METAR, H3 ML)
3. `data/intraday_weather_model_backfill/canonical_snapshots.csv` — 273K rows of backfilled intraday model snapshots with init times and daily_max_temp_f_for_target_date for HRRR, NBM, GFS across 13 stations
4. `data/processed/merged_1min/` — 1-minute KXHIGH market data with T-24h ensemble forecasts (GFS, ICON, GEM) for 19 cities, Jan-Jun 2026
5. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — T-24h snapshot market prices and ground truth
6. Scripts: `scripts/research/intraday_weather_model_collector.py`, `scripts/research/audit_intraday_weather_model_asof.py`, `scripts/research/backfill_intraday_weather_model_snapshots.py` — Data collection pipeline
7. `scripts/research/intraday_ev_pipeline_test.py` — Prior intraday EV test (used merged_1min only, no fresh forecasts)
8. LOOP_STATE.md (v68, v120, v121, v122, v129 entries) — Prior intraday-related work
9. `strategies/weather_modeling/` — Rolling Ridge ensemble methodology documentation
10. `resources/research_brief_template.md` — Template guidelines
11. `data/intraday_weather_model_backfill/canonical_manifest.json` — Data provenance metadata
12. `reports/research/intraday_ev_test/` — Prior intraday EV test results (KNYC, KLAX) without fresh forecasts

## Source Register

Sources quota: New Direction requires at least 15 substantive sources.

### Mechanism / Meteorology / Microstructure / Data-Generation Sources (≥5)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/intraday_weather_model_backfill/canonical_snapshots.csv` | Intraday model data | 273K rows of HRRR/NBM/GFS snapshots with model_init_time_utc, model_availability_time_utc, daily_max_temp_f_for_target_date | HRRR has 309 model init times across 45 days (Apr 2 - May 16 2026), 4+ init times per day. GFS and NBM only have 3 days of data. | Only HRRR has sufficient coverage (45 days). GFS/NBM coverage is negligible. | Hypothesis can only be tested on HRRR data for 45 days. GFS/NBM insufficient for standalone test. |
| 2 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` | 1-min market data | Contains ensemble_mean_f for KXHIGH across 183 days Jan-Jun 2026 — baseline T-24h comparison | LAX merged 1-min has 1,082,633 rows, 183 event dates, 24h coverage. Ensemble mean changes 25,926x across the day. | Ensemble mean in merged_1min is the T-24h snapshot, NOT fresh forecasts. | Need to align: canonical backfill has fresh forecasts for HRRR; merged_1min has T-24h baseline prices. |
| 3 | `resources/intraday_freshness_validation_arc.md` | Protocol doc | Defines three-phase test protocol (Phase 1: delta stats, Phase 2: bracket selection change, Phase 3: full PnL backtest) with falsification criteria | v68 found fresher model data 42-71% more accurate than T-24h at MAE level. Phase 1 pass threshold: mean |delta| >= 0.5°F OR >20% of deltas exceed 1°F. | v68 finding was on MAE only, not PnL. Large MAE improvement may not translate to PnL if bracket selection is insensitive. | Phase 1 is a necessary filter: if fresh forecasts don't differ meaningfully from T-24h, no PnL test needed. |
| 4 | `strategy` (v68 finding, recorded in LOOP_STATE.md) | Prior result | Previous freshness MAE analysis: 2-4°F improvement from fresh model data | Fresher model data is 42-71% more accurate than T-24h data at MAE level. | Was tested on older model configurations, not current HRRR-enhanced ensemble. MAE improvement may have shrunk with better baseline. | The 2-4°F MAE advantage is large enough to change bracket selection, but must be verified against the current rolling Ridge (120d) baseline. |
| 5 | `data/intraday_weather_model_backfill/canonical_manifest.json` | Data provenance | Documents source, collection method, and backfill process | Backfill collected from Open-Meteo single-runs API with model-specific lag as availability estimate. Timestamps track queried_at_utc, model_init_time_utc, model_availability_time_utc. | Availability times are estimated (static lag by model), not verified against NOAA publication log. | Freshness definition matters: "available to trader" timestamp may differ from "model run published" timestamp. |
| 6 | NOAA HRRR technical documentation (https://rapidrefresh.noaa.gov/hrrr/) | Meteorology docs | HRRR produces new forecast every hour, assimilating latest radar/surface/satellite data at 3km CONUS resolution | HRRR updates hourly with 18h forecast horizon. The 3km resolution resolves terrain effects that global models (GFS at 13km) cannot. | Only hourly, not sub-hourly. | HRRR's hourly update cycle means fresh forecasts are available every hour, making H1 feasible for real-time application. |
| 7 | Open-Meteo NOAA GFS documentation (https://open-meteo.com/en/docs/gfs-api) | API documentation | Source of GFS forecast data used in the backfill pipeline | GFS runs at 00/06/12/18 UTC, available ~3.5h after init. GFS has 0.25° resolution (~28km). Single-runs endpoint provides hourly forecasts from a single init time. | GFS 0.25° is coarser than HRRR 3km. GFS only updates 4x/day. | For intraday trading, HRRR is the primary source (hourly updates). GFS is secondary (every 6h). |

### Sources That Challenge or Complicate the Hypothesis (≥3)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 8 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Prior research | Rolling Ridge (120d) achieves strong baseline. Fresh forecasts need to beat it. | Rolling Ridge achieves $1,580.51 maker PnL on 13 KXHIGH cities. The baseline is strong — any improvement from fresh forecasts must be incremental. | Backtest uses T-24h snapshots only — does not test intraday variation. | The baseline is already strong. Freshness improvement must be measured as delta over this $1,580 baseline. Small improvements may be masked by noise. |
| 9 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | Prior research | ECDF bracket selection is sensitive to temperature predictions (49.4% of events change bracket between Gaussian and ECDF) | ECDF changes bracket selection for 49.4% of events vs Gaussian CDF. The CDF model change alone produces $+59.64. | Temperature prediction change is different from CDF model change. ECDF is sensitive to residual distribution, not just ensemble mean. | Fresh forecasts change the ensemble mean (GFS/ICON/GEM temps). A 0.5°F shift in predicted temp could shift the mean enough to change bracket ranks. But the residual distribution (ECDF) is from rolling Ridge errors, not raw model errors. |
| 10 | `data/intraday_weather_model_backfill/canonical_snapshots.csv` (coverage analysis) | Data gap | Canonical backfill only covers Apr 2 - May 29 2026 for HRRR GFS coverage only Apr 23-25, NBM also Apr 23-25 | Only 58 days of HRRR backfill data spanning Apr 2 - May 29. This is during spring transition — not representative of all seasons. | Only 58 days. No summer, fall, or winter data. Results may not generalize. | If the hypothesis passes on 58 spring days, it's promising but requires year-round validation. If it fails, it may only be during stable spring conditions. |
| 11 | `reports/research/multi_hour_ensemble_prediction/analysis_report.md` | Prior research | v121 tested 48-feature hourly Ridge across 12 cities — HYPOTHESIS FALSIFIED because feature dilution on 120d windows | 48-feature approach (24 GFS + 24 ICON hourly forecasts) degraded MAE for 10/12 cities. Additional prediction features did not help. | This tested pre-given hourly forecast values as Ridge features, not fresh model runs. Different premise. | Suggests that more forecast data doesn't automatically improve the rolling Ridge. Fresh forecasts must be tested against the Ridge baseline directly, not as additional features. |
| 12 | `reports/research/nn_weather_prediction/analysis_report.md` | Prior research | v130 tested neural networks for temperature prediction — HYPOTHESIS FALSIFIED. Temperature prediction from ensemble means is approximately linear. | Cross-city MLP achieved 2.4025°F MAE vs Ridge 1.9066°F. Temperature prediction from ensemble means is approximately linear — Ridge captures nearly all explainable variance. | Fresh HRRR runs may contain genuinely new information not in the ensemble mean. The linearity finding is about combining existing model forecasts, not about new model runs. | Fresh forecasts (new HRRR runs) add new information not in the ensemble mean — this is fundamentally different from combining existing forecasts better. The linearity objection doesn't apply to H1. |

### Supporting/Context Sources (≥3)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 13 | `scripts/research/audit_intraday_weather_model_asof.py` | Analysis script | Shows how model-init times map to availability timestamps | Script computes availability_lag_minutes for each model to determine when forecasts are practically available. HRRR lag ~105 min. | Based on Open-Meteo metadata, not actual NOAA FTP/TDS monitoring. | Freshness must account for the ~105 min HRRR availability lag. A model run at T-6h may only be usable at T-4h15m. |
| 14 | `resources/integration_arc_prompt.md` | Integration plan | Defines the unified integration arc that would include intraday freshness if validated | Intended as the stacking benchmark for all validated improvements. | Not yet implemented. No test data. | If H1 passes, fresh forecasts would stack on top of city subsets, rolling Ridge, rolling ECDF, etc. |
| 15 | `strategies/weather_modeling/status.md` | Strategy status | Tracks current T-24h deployment status | All 13 core cities validated with rolling Ridge (120d) + rolling ECDF (90d) + maker execution. Deployment-ready. | Current strategy is T-24h only. No intraday handling. | H1 fresh forecasts would be the first intraday extension of the validated T-24h pipeline. |
| 16 | NOAA HRRRv4 verification (https://rapidrefresh.noaa.gov/internal/hrrr/display_hrrr_4panel_verification_bias_mse.html) | Meteorology verification | HRRR known biases impact freshness benefit | HRRR shows systematic diurnal bias patterns (cold bias at night, warm bias in afternoon) during spring. Verification available. | Verification page is for HRRRv4, not Open-Meteo's exact implementation. | HRRR bias means "fresher" may not mean "better" — spring diurnal biases could offset the freshness advantage during certain hours. |
| 17 | `data/intraday_weather_model_backfill/single_runs_snapshots_20260710.csv` (~159MB) | Raw data | Back-up source if canonical_snapshots is insufficient | 158MB single-runs data with GFS/ICON/GEM/ECMWF. Broader model coverage than canonical. | Not yet cleaned into canonical format. Availability timestamps may differ. | Fallback data if canonical only has HRRR. Single runs provide GFS/ICON/GEM intraday data for comparison. |

### Source Count Summary

- **Total sources**: 17
- **Mechanism/Meteorology/Microstructure/Data-generation sources**: 7 (items 1, 2, 3, 5, 6, 7, 16) — meets the ≥5 threshold
- **Challenge/complicate hypothesis**: 5 (items 8, 9, 10, 11, 12) — meets the ≥3 threshold
- **Supporting/context**: 5 (items 13, 14, 15, 17) — complements the source base

## Falsification Criteria

**Phase 1 Falsification** (stop here if either condition holds):
- Mean absolute delta (fresh_forecast_temp - T24h_forecast_temp) < 0.5°F
- AND less than 20% of deltas exceed 1.0°F
- If both fail: fresh forecasts do not differ materially from T-24h. Mark as rejected.

**Phase 2 Falsification** (stop here if):
- Bracket selection changes for < 5% of events OR
- Intraday selection does not have higher PnL on average (one-sided p >= 0.10)

**Phase 3 Falsification** (ALL must fail to reject):
1. Intraday-fresh PnL <= T-24h baseline PnL (permutation p >= 0.05)
2. Fewer than 50% of cities show non-negative PnL delta
3. Placebo (shifted dates) PnL > actual PnL OR placebo not near-zero
4. Fee sensitivity fails (±20% on fees changes sign of PnL improvement)

## Data Plan

**Fresh forecast data**: `data/intraday_weather_model_backfill/canonical_snapshots.csv` (273K rows). Columns: station, target_date_utc, model_key, model_init_time_utc, daily_max_temp_f_for_target_date, forecast_valid_time_utc, forecast_horizon_hour. HRRR covers 45 days (Apr 2 - May 16). For each date, pick the freshest available model run (max model_init_time_utc) that is still before settlement.

**Baseline T-24h data**: `data/processed/merged_1min/KXHIGH*.csv` — contains ensemble_mean_f (5-model ensemble) and individual model temps (GFS, ICON, GEM) at the T-24h snapshot. Need to extract one row per event with the T-24h ensemble temperature prediction.

**Market prices**: merged_1min data has bid/ask/midpoint at 1-min resolution. Use the T-24h price (first row per event near T-24h) as entry price for both baseline and fresh-forecast evaluation. Use settlement actual_temp for ground truth.

**Alignment**: For each city × event_date where BOTH merged_1min and canonical backfill exist (Apr 2 - May 29), compute:
- Baseline bracket selection using ensemble_mean_f from merged_1min
- Fresh-forecast bracket selection using the newest HRRR daily_max_temp_f_for_target_date
- Compare bracket selections and compute PnL using market prices

**Observable-at-time constraint**: The fresh forecast must be *available* (model_availability_time_utc) before the trade. HRRR availability lag ~105 min means a model init at 06:00 UTC is available at ~07:45 UTC. Trade entry is at T-24h (~08:00 UTC for a next-day event). So freshest usable forecast for a T-24h entry is the model run available before the T-24h timestamp.

### Data Scope Limitation

The canonical backfill covers **45 HRRR days** (April 2 - May 16 2026) and only **3 GFS/NBM days** (Apr 23-25 2026). Only HRRR has sufficient coverage for a meaningful test. The merged_1min data covers Jan-Jul 2026. The overlap (Apr 2 - May 16) is 45 days. This is short but sufficient for Phase 1 (delta statistics) and Phase 2 (bracket change rate). Phase 3 will be limited to 45 days, which reduces statistical power.

If Phase 1/2 pass but Phase 3 fails, we will note the data limitation and recommend re-testing with a year of intraday HRRR data before final rejection.

## Leakage Risks

1. **Future information from fresh forecasts**: If a fresh forecast run at T-18h is used for "T-24h bracket selection", the selection uses the T-18h prediction but the entry price is from T-24h — this creates a leakage: the fresh forecast is from 6h after the price snapshot. Proper accounting requires using the entry price at the time the fresh forecast is available, not the T-24h snapshot price.

2. **Fresh forecast vs T-24h forecast from same model family**: The merged_1min uses GFS/ICON/GEM ensemble. The canonical backfill uses HRRR. If we compare HRRR fresh (which is a daily_max from HRRR) against ensemble_mean_f (5-model average from GFS/ICON/GEM/GFS.025/HRRR), the comparison is not apples-to-apples. The real test should be: does substituting the HRRR daily_max temperature from the freshest run (while holding other models' T-24h values constant) change the ensemble prediction?

3. **Date range mismatch**: Canonical data covers Apr 2 - May 29 (spring). Results may not generalize to summer, fall, or winter.

## Validation Split

- **Phase 1**: Full overlap dataset (all 13 cities, all dates with both merged_1min and canonical HRRR)
- **Phase 2**: Same overlap dataset, split by city
- **Phase 3**: 45-day overlapping window. Use walk-forward within the 45 days: train rolling Ridge (120d) on 2024-2025 data, evaluate on the 45-day overlap. If insufficient pre-period data, fall back to using the T-24h rolling Ridge that was already trained on Jan-Jun 2026 data and compare fresh vs baseline on the 45-day subset.

## Execution Constraints

1. **HRRR availability lag**: HRRR is available ~105 min after init time. For a next-day event (settlement at ~04:00 UTC), T-24h is ~04:00 UTC previous day. The HRRR run at 00:00 UTC would be available at ~01:45 UTC — before the T-24h deadline. The HRRR run at 03:00 UTC would be available at ~04:45 UTC — after T-24h. So for next-day settlement events, the freshest usable HRRR run is the 00:00 UTC run, available at ~01:45 UTC.

2. **Same-day settlement different**: For same-day events (settlement same day as trade), the T-24h constraint doesn't apply. Fresh HRRR runs at 06/09/12/15/18 UTC would all be available before settlement (04:00 UTC next day). But the backfill data only has valid-time data, not same-day settlement.

3. **Market liquidity**: 45 days provides at most ~580 tradeable events (13 cities × 45 days). If bracket selection changes for 5% of events, that's ~29 trades. Statistical significance requires a larger sample.

4. **Taker vs maker**: Use maker execution model (midpoint fill at T-24h price) for both baseline and fresh-forecast evaluation to isolate freshness effect from execution effects.
