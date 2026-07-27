# Market-Prior Correction: Data Lineage and Holdout Lock

## Purpose

This experiment tests one narrow claim: whether timestamp-certified HRRR/GFS
weather information can profitably correct Kalshi's T-24 bracket probabilities
after the spread, the general Kalshi taker fee, and a one-minute execution lag.

The policy was selected using data ending June 30, 2026. July 1-25, 2026 is a
researcher-sealed retrospective validation window: its outcomes had not been
loaded for this experiment when the policy was frozen, but the dates had
already elapsed. The Git commit containing `locked_policy.json` is the
pre-access registration boundary, not evidence of a prospective trial.

## Admitted Sources

- Weather predictions: the corrected causal HRRR/GFS rolling-ridge output in
  `base_weather_predictions/causal_predictions.csv`. Its inputs are NOAA-native
  GRIB records with model initialization, object `Last-Modified`, model
  availability, and valid timestamps. Forecast availability must precede the
  market decision.
- Market signal: Kalshi API one-minute bid/ask candle ending exactly at the
  timestamp-certified weather decision.
- Execution: the closing bid/ask in the one-minute candle ending 60 seconds
  after the decision. The signal candle's price is never used as the realized
  fill.
- Outcomes: settled Kalshi bracket result. Weather observations become eligible
  for rolling residual features only at the recorded
  `outcome_available_time`, 48 hours after their decision.
- Fees: `ceil_centicent(0.07 * C * P * (1-P))`, applied at the realized
  execution price, followed by non-direct-member balance rounding to a whole
  cent. KXHIGH is governed by Kalshi's general event-contract fee formula and
  has no settlement fee.

The two frozen development inputs and their normalized-text SHA-256 values are stored in
`locked_policy.json`. Holdout evaluation fails if either input changes.

Fee references:

- https://kalshi.com/docs/kalshi-fee-schedule.pdf
- https://docs.kalshi.com/getting_started/fee_rounding

## Rejected Sources

- Open-Meteo Historical Forecast and the legacy merged one-minute weather
  tables: model runs and publication timestamps are absent, so they cannot
  support causal backtests.
- Legacy same-day rolling bias, MAE, or streak features: several prior scripts
  include the event's own realized temperature before the decision.
- End-of-day `total_volume` and similar market fields: these were captured after
  the decision in prior microstructure work.
- Guaranteed midpoint or maker fills: not executable evidence.
- Chicago/KXHIGHCHI: repository market lineage points to KMDW while weather,
  ASOS, and lake features point to KORD. Chicago remains excluded until that
  mapping is resolved.

## Development Result

The locked model is a 25% log-odds correction from Kalshi toward the causal
weather probability:

`sigmoid(market_logit + 0.25 * (weather_logit - market_logit))`

It takes at most one trade per station-date when signal-time expected value is
at least $0.05. April-June development produced 86 trades on 55 dates,
+$5.85 net PnL, and positive PnL in all three months. Its one-sided p-value is
descriptive only because model and threshold selection used these months.

## Locked Holdout Test

- Window: July 1-25, 2026, inclusive.
- Primary metric: total net taker PnL.
- Dependence unit: event date.
- Primary inference: one-sided event-date sign-flip test, 1,000,000 draws,
  seed 20260726.
- Dependence-robust inference: one-sided centered circular moving-block
  bootstrap with 3-day blocks, 1,000,000 draws, seed 20260728.
- Confidence interval: event-date nonparametric bootstrap, 1,000,000 draws,
  seed 20260727.
- Completeness gate: all 300 possible station-date weather predictions and
  coverage-manifest keys, at least 180 station-dates with an exact signal and
  next-minute quote, and all 12 locked stations represented in both.
- Success: PnL greater than zero, both one-sided p-values below 0.05, and every
  timestamp/leakage gate passes.
- No optional stopping: later dates cannot be appended to rescue this test.

This lock permits causal online adaptation only through weather outcomes whose
availability time precedes each decision. It does not permit model,
hyperparameter, feature, threshold, fee, execution, or test changes after July
outcomes are opened.

Because the July dates elapsed before this lock, a separate fixed prospective
window beginning July 27, 2026 is required for the strongest confirmation even
if the retrospective OOS result is favorable.
