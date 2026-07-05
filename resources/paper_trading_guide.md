# Paper Trading Guide

## Purpose of Paper Trading

Paper trading does NOT prove a strategy is profitable. It proves the
strategy is **operationally sound** — that the signals can be generated
in real time, orders can be placed, fills happen as expected, and the
system runs without errors in a realistic environment.

A strategy should only reach paper trading after it has passed all
three robustness checks from the master prompt (multiple comparison
correction, walk-forward CV, placebo tests). Paper trading is not
a substitute for backtesting rigor.

## When to Paper Trade

A strategy may enter paper trading when:

- It has passed all robustness checks in backtesting (Step 6 A-C).
- The implementation plan is documented in `research_plan.md`.
- The execution rules are deterministic and unambiguous.
- Paper trading will answer specific operational questions, not
  profitability questions.

## What Paper Trading Validates

### 1. Data Pipeline
- Can you pull market data (prices, volumes, bids, asks) at the
  required frequency?
- Can you pull weather model data (ensemble forecasts) on schedule?
- Are all data sources reliable? Do they have outages, delays, or
  format changes?
- Can you merge Kalshi data with weather model data in real time?

### 2. Signal Generation
- Does the signal computation run within the time window available
  before the market closes or expires?
- Are there edge cases the backtest didn't cover (missing brackets,
  new contract series, holidays, early close)?
- Does the signal produce a tradeable order (specific ticker,
  specific side, specific price)?

### 3. Order Execution
- **Order placement**: Can the system place limit orders at the
  intended price? Can it cancel and replace if the price moves?
- **Fill tracking**: Are fills monitored? Are partial fills handled?
- **Order book depth**: Is there actually liquidity at the quoted
  bid/ask? (Backtests assume the quoted spread is fillable — paper
  trading reveals whether this is true.)
- **Stale quotes**: How often do prices update? Are old bid/ask
  quotes still valid?

### 4. Position and Risk Management
- PnL tracking across all open positions.
- Position limits: max contracts, max exposure per city/category.
- Time-to-close tracking: when must positions be closed?

### 5. Operations
- Error handling: what happens when an API call fails?
- Logging: can you reconstruct every trade decision after the fact?
- Restart recovery: if the process dies, can it resume cleanly?

## What Sends a Strategy Back a Stage

Paper trading can reveal issues that force a return to backtesting:

| Issue Found | Send Back To |
|-------------|-------------|
| Bid/ask quotes are not fillable at quoted prices | Step 5 (Backtest) — recost with realistic fill rates |
| Signal computation takes too long, misses window | Step 4 (Strategy Definition) — redesign signal pipeline |
| Missing data sources (weather models unavailable in real time) | Step 2 (Research) — find alternative data |
| Order placement/cancellation fails systematically | Step 4 — redesign execution model |
| Fill rates differ significantly from backtest assumptions | Step 5 — recalibrate execution model |
| Strategy depends on a market condition that doesn't recur | Step 1 (Review) — check if the edge has decayed |
| Transaction costs or slippage are higher than modeled | Step 5 — re-run with conservative cost assumptions |

If the issue is operational (API reliability, logging, error
handling), fix it in the paper trading system and continue paper
trading. If the issue changes the fundamental PnL picture, go back
to backtesting.

## What Validates the Strategy Further

Paper trading by itself never validates a strategy. It only rules out
operational failure modes. To move toward live trading, you need:

1. **Minimum 30 independently resolved trades** — each trade settles
   (contract expires) and the outcome is known. This is a hard minimum.
   Fewer than 30 trades is insufficient to assess operational reliability.
2. **Minimum 14 calendar days** of continuous running — enough time
   for weekly patterns, API key rotations, weekend/holiday edge cases,
   and any nightly maintenance windows to be observed.
3. **Zero critical data or execution bugs** during the entire paper
   trading period. Non-critical bugs (cosmetic, logging, minor latency)
   are acceptable but must be documented. Critical bugs include:
   - Signal generation running on stale/missing data
   - Orders not placed or not cancelled as intended
   - Position tracking desync (system thinks it has different positions
     than it actually does)
   - PnL calculation errors
   - Any bug that would cause financial loss in live trading
4. **Cost model validated against real fills** — actual bid/ask
   spreads observed during paper trading match the backtest assumptions
   within a reasonable margin (e.g., 20%).
5. **Ongoing backtest check** — while paper trading, extend the
   backtest with new data as it becomes available. The strategy should
   continue to perform in the extended backtest.
6. **All three robustness checks re-run** on the expanded dataset.
   If the p-values or Sharpe have degraded significantly, the strategy
   may have been a false positive or the edge may be decaying.

## Paper Trading Architecture Principles

### Separation of Concerns
The paper trading system should have three independent layers:

1. **Data layer**: Pulls price + model data, stores it, serves it.
   Independent of strategy logic.
2. **Strategy layer**: Reads data, generates signals, logs decisions.
   No direct market interaction.
3. **Execution layer**: Takes signals, places orders, tracks fills.
   Mockable — can swap between paper and live execution.

This lets you test each layer independently and swap in live
execution later without rewriting the strategy.

### Log Everything
Every signal generation decision, every order placed or cancelled,
every fill or partial fill, every error — log with timestamp. You
should be able to replay any day's trading from the logs.

### Start Small
- Trade 1 contract per signal initially.
- Trade 1-2 cities, not all 20.
- Run for 2-4 weeks before expanding scope.
- Monitor daily for the first week.

### Idempotent Signal Generation
The same inputs (market data + model data at time T) should always
produce the same signal. This lets you replay historical paper
trading days to debug issues. Avoid any randomness or statefulness
in signal generation.

## Pre-Paper Trading Checklist

Before starting paper trading, confirm each item:

- [ ] Strategy passed all three robustness checks (A, B, C)
- [ ] Backtest assumptions are documented in `assumptions.md`
- [ ] Execution rules are deterministic and documented
- [ ] Data sources for live signals are identified and tested
- [ ] Kalshi API access is available (read-only minimum)
- [ ] Paper trading system can log all events
- [ ] Error handling and restart recovery are implemented
- [ ] Position limits are set (max 1 contract per signal to start)
- [ ] Monitoring schedule is set (daily checks first week)
- [ ] Paper trading duration and success criteria are defined
- [ ] Rollback plan is documented: what conditions send back to
      backtesting, what conditions advance toward live trading
