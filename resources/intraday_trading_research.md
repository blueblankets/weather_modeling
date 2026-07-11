# Intraday Trading Research Direction

## Core Question

We can make positive EV trades at T-24h on all 20 cities. But the
backtest uses one price snapshot per day. How do we remain profitable
when trading intraday — entering and exiting at different times,
reacting to new information?

## Three Hypotheses to Test (Separately, With Validation)

### H1: Fresh Model Forecasts
**Theory**: New model runs (GFS every 6h, HRRR hourly, ECMWF every 12h)
provide better temperature predictions than the T-24h forecast used in
the backtest. If we re-evaluate EV when a fresh run arrives, bracket
selection should improve.

**Data available**: `data/intraday_weather_model/` — snapshots with
model_init_time_utc and model_availability_time_utc for every forecast.

**Must test**: Do fresh forecasts change bracket selection? Does
PnL improve vs stale T-24h forecast? See
`resources/intraday_freshness_validation_arc.md` for the three-phase
validation protocol.

### H2: METAR Observations
**Theory**: ASOS/METAR weather observations update every 5-60 minutes
(depending on station). These report actual current temperature at the
airport. If actual temp is already at or near a bracket boundary hours
before settlement, the bracket's probability shifts dramatically.
Traders use this for "spike" trades — when a bracket that seemed
impossible suddenly becomes plausible.

**Data available**: Open-Meteo's historical weather API provides
hourly observations. METAR via aviationweather.gov or NOAA's

**Must test**: 
- At what time before settlement do actual observations become
  predictive of the final daily max/min?
- For a bracket at temperature T, if actual temp at t-6h is already
  within 1°F of T, what is the empirical P(bracket hits)?
- Can a simple rule ("if actual > bracket floor at t-3h, buy YES")
  generate positive EV?

### H3: Machine Learning on Fresh Data
**Theory**: A model trained on streaming features (fresh forecasts,
rolling temperature observations, dew point, wind speed, heat wave
indicators, Mesonet data) can predict the target better than the
static T-24h ensemble.

**Features**:
- Fresh model forecasts (from H1 data pipeline)
- Rolling window of actual temps (last 1h, 3h, 6h of obs)
- Rate of change (dT/dt from obs)
- Dew point, wind speed/direction, pressure (from METAR/Open-Meteo)
- Heat wave / cold snap indicators (3-day rolling average anomaly)
- Mesonet data (if available — higher granularity than ASOS)
- Time-to-settlement (error shrinks as settlement approaches)

**Target**: The daily max/min temperature for the event date.

**Must validate**:
- Walk-forward: train on 2024, test on 2025-2026
- Per-city: some cities may benefit more than others
- Compare against T-24h Ridge baseline — does ML beat the static ensemble?
- Permutation test: p < 0.05 on PnL improvement
- Placebo: shuffled timestamps should produce no edge
- The model must NOT use future data (no lookahead — feature
  timestamps must precede the prediction timestamp)

## Validation Requirements (ALL hypotheses)

Each hypothesis must pass ALL THREE validation schemes (they test
different failure modes):

### Scheme A: Walk-Forward (Primary)
- Rolling window: train on 120 days, test on next 30 days, slide
  forward by 30 days. This produces ~6 non-overlapping test periods
  across 2026.
- Report: mean PnL per period, standard error, one-sample t-test
  against zero (p < 0.05).
- Tests adaptability: can the strategy perform across different
  weather regimes (winter, spring, summer)?

### Scheme B: Full OOS Split (Secondary)
- Train on 2024-01 to 2025-12-31, test on 2026-01-01 to 2026-06-30.
- Report: aggregate PnL, permutation test (5000 shuffles, p < 0.05).
- Tests absolute performance: does the strategy work on unseen data?

### Scheme C: Mix-and-Match (Sensitivity)
- Randomly sample 80% of dates (preserving temporal order within
  each date), train, test on remaining 20%. Repeat 5x with different
  seeds.
- Report: mean PnL across 5 folds, min/max, fraction of folds with
  positive PnL.
- Tests sensitivity: is the result dependent on one specific
  train/test composition?

### Additional Tests (Apply to all schemes)
- **Placebo — shifted dates**: Shift all timestamps by 7 days.
  PnL must be indistinguishable from zero (p > 0.50).
- **Placebo — reversed signals**: Flip buys/sells. Must lose money
  (p < 0.05 one-sided).
- **Multiple comparison correction**: If testing N variants/cities,
  use Bonferroni threshold = 0.05 / N.
- **Fee sensitivity**: ±20% on maker/taker fees, still profitable.

### Passing Criteria

A specific approach (H1, H2, or H3) is VALIDATED only if all four
passing conditions are met. If it fails, document the failure, learn
from it, and test the next approach.

**The intraday research direction itself must NOT be abandoned.**
We already know the T-24h strategy works. The question is how to
extend it to intraday. Three distinct approaches are outlined (H1,
H2, H3). If all three fail with the current methodology, refine the
approach and re-test. Do not conclude "intraday is impossible" —
conclude "this specific approach didn't work, here's why, try X next."

Examples of productive refinement after failure:
- H1 (fresh forecasts) fails → maybe the forecast delta is too small
  to change bracket selection. Test H2 (METAR) instead.
- H2 fails for a simple rule → try a more sophisticated model
  (e.g., "actual temp + rate of change + time-to-settlement" instead
  of just "actual > threshold").
- H3 (ML) overfits → reduce features, add regularization, test on
  more cities.
- All three fail on core cities → test on non-core cities (less
  efficient markets may have larger intraday edges).

The research direction continues until at least one approach passes
all validation gates for at least one city, OR until all reasonable
approaches have been genuinely attempted with documented failures
explaining why each cannot work.

## Deliverables

For each hypothesis tested:
- `reports/research/intraday_H1_fresh_forecasts/` (or H2, H3)
  with research_brief.md, analysis_report.md, source_register.md
- Standalone research script
- Full results with all statistical tests
- Clear pass/fail conclusion

## Rules
- Test hypotheses SEPARATELY. Do not combine them into one black box.
- If H1 passes, fold into the unified integration arc. If it fails,
  mark as rejected and move to H2.
- Do NOT test new hypotheses beyond H1-H3.
- Do NOT create successor tasks. Complete when all three are tested
  (or as many as time allows).
- Commit and push all changes.
