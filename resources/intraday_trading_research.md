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

Each hypothesis must pass:
1. **Out-of-sample test**: Train on pre-2026, test on Jan-Jun 2026
2. **Permutation test**: 5000 shuffles, p < 0.05
3. **Placebo — shifted dates**: Shift by 7 days, PnL must be zero
4. **Placebo — reversed signals**: Flip buys/sells, must lose money
5. **Multiple comparison correction**: If testing N variants/cities,
   use Bonferroni threshold = 0.05 / N
6. **Fee sensitivity**: ±20% on maker/taker fees, still profitable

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
