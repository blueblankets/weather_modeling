# Intraday Model Freshness Validation Arc

## Task

Validate whether using time-stamped intraday weather model forecasts
(the freshest available model run) improves EV bracket selection and
PnL over the static T-24h daily-max forecast baseline.

## Prior Work

- v68 (forecast assimilation timing): fresher model data is 42-71%
  more accurate than T-24h data at the MAE level. MAE improvement of
  2-4°F is an order of magnitude larger than ensemble-vs-market
  discrepancy. This was tested at MAE level only — never at PnL level.
- v129 (data collection): built the intraday collection pipeline at
  `data/intraday_weather_model/` capturing model init time and
  availability time for every prediction. Data exists.
- The portfolio window model test (same cycle) found no significant
  improvement from freshness for LAX intraday — but this was one city,
  one test, and the script was buggy (always-empty forecast arrays
  due to date-matching issues).

## Data

- `data/intraday_weather_model/snapshots_20260709.csv` — 6,264 rows
  with queried_at_utc, model_init_time_utc, model_availability_time_utc,
  forecast_valid_time_utc, temperature_2m_f, daily_max_temp_f_for_target_date,
  station, model_key (hrrr_conus, etc.)
- `data/intraday_weather_model_backfill/` — backfill data with
  source comparisons (NOAA GRIB vs Open-Meteo)
- `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` —
  market prices at T-24h snapshot
- `data/external/ensemble_hourly/` — static daily ensemble forecasts

## Phase 1: Do Fresher Forecasts Differ?

### Test
For each city × date pair where both T-24h daily-max forecast and
an intraday fresher forecast exist, compute:
- `delta_temp = freshest_available_forecast_temp - T24h_forecast_temp`
- Mean absolute delta across all pairs
- Distribution of deltas (what fraction exceed 1°F, 2°F, 5°F?)

### Criteria
- **Pass**: Mean absolute delta >= 0.5°F, OR >20% of deltas exceed 1°F.
  Either threshold confirms forecasts differ materially.
- **Fail**: If neither threshold is met, forecasts are effectively
  identical — skip Phase 2/3 and reject intraday freshness.

If Phase 1 fails, stop here and document: "Intraday forecasts do not
differ meaningfully from T-24h forecasts for this model/city set."

## Phase 2: Do Fresher Forecasts Change Bracket Selection?

### Test
For each event (city × date), compute the EV pipeline's recommended
bracket using:
1. The T-24h daily-max forecast (baseline)
2. The freshest available model run (intraday)

Measure:
- `bracket_selection_change_rate = fraction of events where the two
  methods select DIFFERENT brackets`
- For events where they differ: compute PnL for the intraday choice vs
  the T-24h choice using actual market prices at entry time

### Criteria
- **Pass**: Bracket selection changes for >= 5% of events AND the
  intraday choice has higher PnL on average (one-sided test, p < 0.10).
- **Marginal**: Selection changes >= 5% but PnL difference not
  significant — note that freshness may still add diversification.
- **Fail**: Selection change < 5% — intraday data does not alter
  trading decisions.

## Phase 3: Full Intraday EV Backtest

### Test
Run the full EV pipeline (rolling Ridge, city subsets, rolling ECDF,
maker execution at bid+1¢/ask-1¢) using the freshest available model
run for each trade, compared against the T-24h static forecast baseline.

### Scope
- All 13 core KXHIGH cities (skip non-core for this test — their
  2-model ensemble may not have intraday data)
- Jan-Jun 2026 test period where intraday data is available
- If intraday data only covers a subset of dates, test on that
  subset and note the coverage gap.

### Statistical Validation
1. **Paired permutation test**: 5000 shuffles of trade assignment
   between intraday-fresh and T-24h baseline. p < 0.05 to validate.
2. **Placebo — shifted dates**: Shift intraday timestamps by 7 days,
   re-run, PnL should be near zero (p > 0.50).
3. **Placebo — stale data**: Use the *oldest* available forecast
   instead of the freshest. Stale PnL should be worse than baseline.
4. **Fee sensitivity**: ±20% on maker/taker fees.

### Falsification Criteria
1. Intraday-fresh PnL > T-24h baseline PnL (p < 0.05 paired perm)
2. At least 50% of cities show non-negative delta
3. Placebo tests pass
4. Fee sensitivity passes

## Deliverables

Create `reports/research/intraday_freshness_validation/` with:
- `research_brief.md` — methodology, evidence trace, source register
- `analysis_report.md` — Phase 1/2/3 results with all statistical tests
- `source_register.md` — sources tracing to v68, v129, and this arc

Create `scripts/research/intraday_freshness_validation.py` — standalone
script that runs all three phases with documented CLI.

Save intermediate results (Phase 1 delta stats, Phase 2 selection
change rates, Phase 3 full trade log).

Update `LOOP_STATE.md`, `NEXT_ACTIONS.md`.

## Outcome rules
- If Phase 1 fails: mark intraday freshness REJECTED, file under
  Do Not Revisit. Do not proceed to Phase 2/3.
- If Phase 2 fails: note that freshness doesn't change bracket
  selection. Do not proceed to Phase 3. Intraday data may still
  be useful for real-time monitoring but not for PnL improvement.
- If Phase 3 passes with p < 0.05: intraday freshness is VALIDATED.
  Update `resources/integration_arc_prompt.md` to include intraday
  model freshness as a proven improvement in the unified strategy.
  The next integration arc should stack it.
- If Phase 3 fails: intraday freshness REJECTED for EV pipeline.
  Update integration arc prompt to remove intraday section.
- If all phases pass: write a clear summary for the user and update
  the unified integration arc prompt to include intraday freshness.

## Rules
- Do not test new hypotheses beyond freshness validation.
- Pre-register all three phases before running any code.
- Report failures honestly — do not massage thresholds.
- Do not create a successor task. Complete when done.
- Commit and push all changes.
