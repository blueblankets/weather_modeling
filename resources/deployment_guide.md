# Deployment Stages: Paper → Live Tiny → Live

This guide covers the two deployment stages after backtesting:
paper trading and live tiny. Each stage has specific entry criteria,
what it validates, failure conditions that send it back, and
success criteria that advance it forward.

---

# Paper Trading Stage

## Purpose

Paper trading does NOT prove a strategy is profitable. It proves the
strategy is **operationally sound** — signals can be generated in real
time, orders can be placed, fills happen as expected, and the system
runs without errors in a realistic environment.

## When to Paper Trade

A strategy may enter paper trading when all three robustness checks
from the master prompt (Step 6 A-C) are passed: multiple comparison
correction, walk-forward CV, and placebo tests.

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
- **Order confirmation**: Every placed order must be verified —
  did it actually reach the exchange? Was the fill price what we
  expected? Log every confirmation or failure.

## What Sends a Strategy Back a Stage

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

Paper trading by itself never validates a strategy. To move toward
live tiny, you need:

1. **Minimum 30 independently resolved trades** — each trade settles
   (contract expires) and the outcome is known. This is a hard minimum.
   Fewer than 30 trades is insufficient to assess operational reliability.
2. **Minimum 14 calendar days** of continuous running — enough time
   for weekly patterns, API key rotations, weekend/holiday edge cases,
   and any nightly maintenance windows to be observed.
3. **Zero critical data or execution bugs** during the entire paper
   trading period. Critical bugs include:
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
   If p-values or Sharpe have degraded significantly, the strategy
   may have been a false positive or the edge may be decaying.

---

# Live Tiny Stage

## Purpose

Live tiny is the first stage where **real money is at risk**, but at
a scale where a full system failure costs pennies, not dollars. It
validates that the execution system works correctly with real orders,
real fills, real fees, and real settlement.

Live tiny is not about profitability. It is about **system integrity**
under real market conditions.

## Entry Criteria

The strategy must have passed all paper trading criteria above
(30 resolved trades, 14 calendar days, zero critical bugs).

## Live Tiny Rules

### Position and Dollar Limits
- **Maximum 1 contract per signal** (a contract is $1 face value).
  Never exceed 1 contract per position during live tiny.
- **Maximum total exposure**: $10 at any time (10 contracts across
  all open positions). This caps worst-case loss from a bug at ~$10.
- **Maximum daily loss limit**: $5. If total realized + unrealized
  loss exceeds $5 in a single day, all trading stops and the agent
  must flag the system for review.

### Order Integrity
- **Every order must be confirmed**: After placing an order, the
  system must verify the order reached the exchange and check its
  status (filled, partially filled, open, rejected). Log the
  confirmation or the failure.
- **Fill vs expected**: Compare each fill's price and quantity to
  what was intended. Log any discrepancy.
- **Cancel confirmation**: When cancelling an order, verify the
  cancel succeeded. An order that wasn't cancelled could fill later
  unexpectedly.
- **Rejected orders**: If an order is rejected by the exchange, log
  the rejection reason and do not retry blindly. Investigate first.

### Wallet and Balance Management
- **Check balance before every trade**: Verify the account has
  enough available balance to cover the trade (including fees).
  Log the balance snapshot alongside the trade decision.
- **Track open orders**: Maintain a local record of all open orders.
  Before placing a new order, reconcile against the exchange's
  open orders list to detect desync.
- **Settlement tracking**: When contracts expire, reconcile the
  settlement outcome (YES/NO) against your expected PnL. Log any
  discrepancy.
- **Daily reconciliation**: At the end of each day, compute
  expected PnL from your local records, compare to the exchange's
  reported PnL, and log the result.

### Error Handling and Bug Recovery
- **Any order failure stops the system**: If an order placement,
  cancellation, or confirmation fails, the system must stop
  generating new signals and flag for human review. Do not silently
  retry.
- **Any PnL discrepancy stops the system**: If daily reconciliation
  shows a mismatch between local and exchange PnL, stop and flag.
- **Position tracking desync stops the system**: If the local open
  positions list doesn't match the exchange's open positions list,
  stop and flag.
- **The agent must fix bugs, not just log them**: If the system
  detects a bug during live tiny, the agent must identify the root
  cause, fix the code, test the fix on historical replay, and only
  then restart live tiny. Do not patch in place while live.
- **Restart recovery**: If the system crashes, it must be able to
  reconstruct its state from the exchange (open orders, positions,
  balance) without relying on local state that may be stale.
  Test this recovery path explicitly.

## What Sends Live Tiny Back

| Issue Found | Action |
|-------------|--------|
| Any order placement/cancellation failure | Stop. Fix bug. Re-run paper trading with the fix. |
| Fill price differs from intended by >1 tick | Stop. Investigate execution model. Return to backtesting if systematic. |
| Wallet balance desync (local != exchange) | Stop. Fix balance tracking. Return to paper trading. |
| Daily PnL reconciliation mismatch | Stop. Fix PnL tracking. Re-run paper trading. |
| Position tracking desync | Stop. Fix position tracking. Re-run paper trading. |
| Any critical bug | Stop. Fix. Re-run paper trading with fix. |
| Daily loss limit ($5) breached | Stop. Review strategy. May need to return to backtesting. |

## What Validates Live Tiny to Full Live

To graduate from live tiny to full live trading:

1. **Minimum 20 resolved live tiny trades** — real money, real fills,
   real settlement. All 20 must have clean audit trails.
2. **Minimum 14 calendar days** with zero critical bugs.
3. **Zero order execution failures** — every order placed, confirmed,
   and filled as expected.
4. **Zero wallet or position desync events** — local records always
   matched the exchange.
5. **Daily PnL reconciliation** matched every day.
6. **The execution layer is identical** between live tiny and full
   live — only the position limits and dollar caps change. If the
   execution code changes for full live, go back to live tiny.

## Architecture Principles

### Separation of Concerns
The trading system must have three independent layers:

1. **Data layer**: Pulls price + model data, stores it, serves it.
   No knowledge of strategy or orders.
2. **Strategy layer**: Reads data, generates signals, logs decisions.
   No direct market interaction. Output is a trade signal (ticker,
   side, price, quantity).
3. **Execution layer**: Takes signals, places orders, tracks fills,
   manages balance. Must be mockable — can swap between paper,
   live tiny, and live execution without changing strategy code.

This lets you test each layer independently and swap execution
without rewriting the strategy.

### Log Everything
Every signal generation decision, every order placed or cancelled,
every fill or partial fill, every error — log with timestamp and a
unique trade ID. You should be able to replay any day's trading
from the logs.

### Idempotent Signal Generation
The same inputs (market data + model data at time T) must always
produce the same signal. This lets you replay historical trading
days to debug issues. Avoid randomness or statefulness in signal
generation.

### Order Confirmation as a Hard Requirement
The system must never assume an order was placed. Every order
requires explicit confirmation from the exchange. If confirmation
doesn't arrive within a timeout, treat it as a failure.

### Fail Fast, Fix Thoroughly
Any execution error stops the system immediately. The agent must
investigate, fix, test on replay, and restart cleanly. No silent
retries, no in-place patches while money is at risk.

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
      backtesting, what conditions advance to live tiny

## Pre-Live-Tiny Checklist

Before starting live tiny, confirm each item:

- [ ] All paper trading criteria met (30 trades, 14 days, zero bugs)
- [ ] Execution layer supports order confirmation (place, fill check,
      cancel check)
- [ ] Wallet balance is checked before every trade
- [ ] Daily PnL reconciliation implemented
- [ ] Open position reconciliation implemented
- [ ] Maximum exposure capped at $10
- [ ] Daily loss limit set to $5
- [ ] Restart recovery tested (system can reconstruct state from
      exchange)
- [ ] Error handling stops the system, does not silently retry
- [ ] Bug fix protocol documented (stop → fix → replay → restart)
|- [ ] Account funded with minimal balance ($20-50 recommended)

---

# KXHIGH Market Making Strategy

## Viability Decision: VIABLE with constraints

Based on 72+ orderbook snapshots, 378 carry-to-settlement observations, and 5 dedicated research cycles, KXHIGH market making is viable under specific constraints. Full decision report at `reports/research/kxhigh_mm_viability_report.md`.

## Strategy Components

### 1. Smart Bracket Filter (mandatory)

Only place orders on brackets where the current spread exceeds 100bps (the structural tick-minimum barrier on Kalshi). ~83.3% of KXHIGH brackets sit exactly at 100bps with zero inside room — these are skipped. Brackets that are >100bps are 100% persistent (once wide, stays wide), so periodic checks catch them.

```python
# Pseudocode: bracket selection
for bracket in all_brackets:
    if bracket.current_spread_bps > 100:
        place_maker_bid()  # Inside room exists
    else:
        skip()  # No room to improve
```

### 2. 120s Default Refresh Delay

| Delay | Fill Rate | Benefit Captured |
|-------|-----------|-----------------|
| 60s   | 16.3%     | —               |
| 120s  | 41.9%     | 79% of max      |
| 300s  | 52.9%     | 100%            |

120s captures 79% of the maximum fill rate benefit at 40% of the wait time. ~1 trade every 2.5 minutes per bracket set; 2-3 fills per 5-minute cycle across 4 cities.

### 3. City Priority

| Priority | Cities | Basis |
|----------|--------|-------|
| 1 | LAX, ATL | Best fill rate + depth |
| 2 | DC, BOS | Medium fill rate |
| 3 | MIA | Promising but under-sampled |
| Skip | THOU, TLV | Low depth, insufficient fill data |

### 4. Not Viable — Do Not Execute

- **Dual-side (YES+NO) quoting**: Only 4.2% of brackets support it. Spread capture per dual bracket is ~2x a single-side entry (4.67c vs 2.3c), but automation complexity is not justified.
- **Carry-to-settlement**: NEVER profitable (0/378 observations). PredictDiff-based carry from model disagreement has never produced positive carry in this regime. Removed from strategy.

## Settlement Process

- **Tool**: `scripts/execution/settlement_watch.py`
- **Schedule**: Run on July 7+ after event close
- **Mechanism**: Calls `automated_signal_executor.py --settle-only` in a loop with configurable interval (default 60 min, max 48 retries)
- **Positions tracked**: Open orders from `scripts/execution/paper_trade_log/open_orders.json`
- **Settlement data**: Fetches Kalshi API `settlement_value` to determine YES/NO outcome

## Deployment State (July 2026)

- **Phase**: Paper trading — 2 trades placed, awaiting first settlement (July 7)
- **Signal**: KXHIGH combined GFS+Ridge ensemble
- **System components deployed**:
  - `live_signal_monitor.py` — data layer (GFS + Ridge fetch)
  - `automated_signal_executor.py` — strategy + paper execution
  - `kxhigh_fill_tracker.py` — MM viability research with smart bracket filter + 120s delay
  - `settlement_watch.py` — settlement retry loop
- **Next milestone**: July 7 settlement → first realized PnL → evaluate paper trading exit criteria