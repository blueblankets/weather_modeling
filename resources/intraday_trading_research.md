# Intraday Trading Research Direction

## Core Question

We can make positive EV trades at T-24h on all 20 cities. How do we
extend that edge to intraday?

**IMPORTANT**: Read `reports/research/intraday_research_forensic_review/analysis_report.md`
before designing any intraday experiment. Prior intraday studies (H1-H5)
were rejected methodology-wise — do not build on their flawed timing or
data assumptions. The forensic review specifies the required corrections
(certified model availability timestamps, receipt-timestamped ASOS,
executable bid/ask, event-time clocks, exhaustive cross-bracket checks).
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
**Theory**: ASOS/METAR weather observations update every 1-5 minutes
(raw sensor data, not just the hourly formal report). These report
actual current temperature at the airport. If actual temp is already
at or near a bracket boundary minutes before settlement, the bracket's
probability shifts dramatically. A sudden observation spike (e.g., +2°F
in 5 minutes) could push the daily high past a bracket threshold before
the market fully prices it in.

**Status**: Initial test (v132) was FALSIFIED, but it used **hourly
IFS analysis data** as a METAR proxy — NOT actual 1-5 minute ASOS
observations. The hourly data is too coarse to detect the intra-hour
spike dynamic. The hypothesis should be re-tested with proper
sub-hourly ASOS data before being abandoned.

**Proper test would require**:
- 1-5 minute ASOS observations from the NWS API / IEM (not hourly
  IFS reanalysis)
- Focus on sudden dT/dt > 1°F in < 10 minutes near bracket boundaries
- Test: does the bracket's YES price react within 1-5 minutes of the
  observation spike? If lag exists, there's a tradeable edge.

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

### H4: Information-Void Market Making
**Theory**: Between data updates — no new METAR observation for 20 min,
no new model run for 4 hours, overnight when nothing happens — the
market's information flow pauses but order flow continues. Market makers
widen spreads or withdraw during these voids. A patient maker who
recognizes "no new information expected for the next N minutes" can
post tighter spreads and capture the spread without adverse selection
risk, because there's nothing to be adversely selected on.

**Key insight**: Adverse selection happens when someone has better
information. In an information void, nobody has better information.
The edge comes from being willing to quote when others aren't.

**Signals that an information void is active**:
- No new temperature observation for > 5 min. ASOS samples every
  minute and raw observations are available via NWS API / IEM at
  1-5 minute granularity, even though formal METAR reports are hourly.
- For AWOS stations: minute-by-minute obs available continuously.
- No model run expected in the next 60 min (check run schedules:
  HRRR top of hour, GFS 00/06/12/18Z + ~4h latency)
- Time between 06Z and 12Z (overnight US) — lowest information density
- Low trade volume (last 5 min volume = 0)
- Stable bracket prices (midpoint unchanged for > 10 min)

**During a void, deploy inside-spread market making**:
- Post limit orders at best_bid + 1¢ / best_ask - 1¢
- Withdraw immediately when new information arrives (METAR update,
  model run availability, or sudden price movement)
- Hold positions only until the void ends or the spread captures

**Must test**:
- Can we reliably detect information voids from the Kalshi API
  and external data sources?
- What is the fill rate during information voids vs normal periods?
- What is the adverse selection rate during voids vs normal periods?
- Does the inside-spread strategy generate positive PnL during
  voids, controlling for overall market conditions?
- Walk-forward validation, permutation test, shifted-date placebo,
  fee sensitivity — same as other hypotheses.

**Data available**: 1-minute merged Kalshi data for bid/ask/volume
history; intraday weather model snapshots for model run timing;
Open-Meteo hourly obs for METAR timing.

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
