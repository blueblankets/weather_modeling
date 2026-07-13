# Intraday Strategy Reassessment

## Decision

Do not deploy a directional intraday KXHIGH strategy from the current
historical corpus. The only admissible intraday candidate is signal-screened
passive execution of the already-validated T-24 forecast edge, and it remains
paper-only until actual fill and markout telemetry meets the gate below.

## What Explains The T-24 / Intraday Difference

The T-24 strategy is a forecast-versus-market calibration trade. The market
still has meaningful residual error at that horizon. Intraday, new forecasts
and observations cause more price movement, but prior research does not show a
predictable *direction* after accounting for the executable bid/ask.

This reconciles the apparently conflicting findings:

1. `forecast_assimilation_timing` found large forecast accuracy improvements
   at shorter horizon.
2. `intraday_model_update_price_adjustment` found no signed relationship
   between HRRR forecast changes and subsequent bracket-price changes
   (pooled r=-0.0039; direction match 41.8%).
3. `forecast_assimilation_timing/model_update_analysis_report.md` found larger
   absolute price movement around update events. This is volatility, not a
   directional underreaction that can be bought or sold.

The market can move more at information times while still making the next
direction unpredictable.

## New Executable Test

`scripts/research/backtest_intraday_drift_executable.py` replaces the earlier
pre-event-drift simulation's estimated spread and midpoint-maker assumptions.

- Signal: select the maximum early-to-T-8 midpoint drift using only quotes
  observed before T-8.
- Entry: buy YES at the first recorded ask at or after T-8.
- Exit: sell YES at the first recorded bid at or after T-1.
- No bid at T-1: value the exit at zero; do not discard it.
- Comparator: choose a random eligible bracket within the same event.
- Fee assumption: conservative per-leg `0.007 * p * (1-p)`; rerun with the
  account's exact fee schedule before any execution decision.

Results across 10 KXHIGH series:

| Metric | Result |
|---|---:|
| Event trades | 1,644 |
| Total executable taker PnL | -$113.07 |
| Mean PnL / trade | -$0.0688 |
| Positive trades | 41.0% |
| Random-bracket PnL | -$43.29 |
| One-sided random-bracket p-value | 1.0000 |

The early-drift selection is materially worse than a random executable bracket
in its own event. The previously reported positive drift result had two
problems: midpoint/estimated-spread execution and exclusion of brackets with
no bid at exit, which creates survivorship bias.

## Other Intraday Directions

- Fresh-model underreaction: rejected. The price moves around forecast updates,
  but the model change does not predict the sign of the move.
- Hourly/METAR Ridge: rejected. It is less accurate than the T-24 ensemble and
  mixes the already-observed daily maximum with the next overnight state.
- Pre-event momentum: rejected as a directional taker strategy by the new
  executable test above.
- Cross-bracket locked arbitrage: not testable in the historical merged files.
  They retain non-exhaustive bracket subsets; `backtest_cross_bracket_arbitrage.py`
  correctly rejects all 10 series as incomplete rather than inventing a basket.
- Blind market making: not deployable. Existing virtual-fill tests use book
  movement as a fill proxy and cannot establish queue position or actual fills.

## Only Candidate Worth A Live Gate

Use the proven T-24 fair value as a *reservation price*, not as a fresh
intraday prediction. Post passive orders only when all conditions hold:

1. The T-24 model still has positive net EV after the current bid/ask and the
   account's actual fee schedule.
2. The bracket is liquid and has at least two ticks of inside room.
3. The quote is no more than one tick inside the book and is cancelled after
   two minutes or any material book/observation change.
4. Do not quote during a verified weather-information arrival; preferentially
   sample quiet periods such as 00Z-05Z, where the prior virtual study found
   lower adverse selection, but treat its PnL estimate as unvalidated.
5. Restrict initial exposure to one contract and impose a zero-net inventory
   target per event.

## Go / No-Go Gate

The strategy may graduate from paper only after at least 100 **actual** fills
in each tested condition, captured through authenticated Kalshi order/fill and
orderbook streams:

- Net realized PnL after exact fees is positive.
- 5-minute and 30-minute signed markout after a fill are non-negative.
- Fill rate and cancel rate are measured from the exchange, not inferred from
  a disappeared book level.
- A holdout block remains positive after the quote rule is fixed.

Kalshi documents authenticated WebSocket orderbook, trade, and fill streams;
the public REST endpoint alone cannot measure our queue position or actual
fills. The Aviation Weather Center supplies current METAR data at minute
cadence, but that data is a risk/cancel trigger here, not a directional-alpha
input.

## Sources

- Kalshi WebSocket and orderbook documentation:
  https://docs.kalshi.com/getting_started/quick_start_websockets
- Kalshi public market-data documentation:
  https://docs.kalshi.com/getting_started/quick_start_market_data
- Kalshi public trade channel:
  https://docs.kalshi.com/websockets/public-trades
- Aviation Weather Center Data API:
  https://connect.aviationweather.gov/data/api/
