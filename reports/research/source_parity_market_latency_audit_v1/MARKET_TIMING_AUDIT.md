# Market-incorporation timing audit — source parity / market latency v1

Date: 2026-09-09 UTC

## Verdict

`MARKET_TIMING_UNMEASURED`

The repository does not contain a synchronized, event-level executable Kalshi
order-book/trade stream around any of the newly captured LAV source-arrival
events. The predeclared market-lead gate therefore cannot be evaluated from
existing data.

This is not a `MARKET_LEAD_FAIL`: there is not enough admissible evidence to say
the market moved before LAV. It is also not a PASS.

## Inventory of existing evidence

### Historical one-minute weather candles

The repository contains large KXHIGH one-minute datasets and merged minute-level
tables with bid/ask OHLC, midpoint and trade volume, e.g.
`data/processed/merged_1min/*.csv`. Existing H11 analysis explicitly treats these
as a degraded microstructure proxy and notes that L2 depth is missing.

These records are useful for broad spread/liquidity research but are inadmissible
for this audit's executable stale-quote test because they aggregate an entire
minute and do not preserve the order-book sequence surrounding source receipt.

### Isolated weather order-book snapshots

The tracked files

- `data/market_making/deep_orderbook_2026-07-06.json` and
- `data/market_making/orderbook_snapshot_2026-07-06T03-56-43.610668+00-00.json`

contain point-in-time KXHIGHMIA book depth. The associated
`data/market_making/orderbook_snapshots.csv` has only its header on the audited
base. The market-making report itself describes the retained sample as isolated
and calls for repeated snapshots.

These snapshots are not synchronized to the 2026-09-09 LAV arrivals, do not form
a continuous event stream, and do not establish the first quote/trade change
after feature readiness.

### Existing H11 research

`reports/research/h11_order_flow_state_prediction/` analyzes one-minute KXHIGH
candles. It explicitly states that depth data would be needed for true
order-flow imbalance. Its historical simulation therefore cannot substitute for
the present event-level market timing gate.

No tracked source on the audited base provides a continuous weather-market
WebSocket order-book stream aligned to the LAV live-receipt ledger.

## Missing fields/evidence for the current four LAV events

For the four captured LAV logical cycles, the repository lacks a synchronized
market stream containing all of:

1. weather contract ticker/event identity;
2. full initial L2 snapshot and subsequent depth deltas;
3. WebSocket `sid`/`seq` ordering for book messages;
4. public trades and exchange event timestamps;
5. local receive timestamp and monotonic capture index for every message;
6. market lifecycle/status around the event;
7. series fee type/multiplier plus exact fee-rounding context;
8. continuous coverage from at least one minute before source readiness through
   fifteen minutes after source readiness.

Without those fields, no event can enter the predeclared market-lead denominator.

## Current Kalshi interface contract for prospective capture

Official Kalshi documentation currently provides the required primitives:

- WebSocket endpoint:
  `wss://external-api-ws.kalshi.com/trade-api/ws/v2`.
- `orderbook_delta` sends a complete `orderbook_snapshot` followed by
  incremental `orderbook_delta` messages and includes `sid` and `seq`.
- `trade` provides public trade messages with market ticker, trade id, prices,
  count, taker side and millisecond exchange timestamp.
- `ticker` provides current bid/ask, sizes, volume/open interest and exchange
  timestamps.
- `market_lifecycle_v2` supplies explicit lifecycle changes; REST `GET /markets`
  / `GET /markets/{ticker}` supplies the current status.
- `GET /series/{series_ticker}` exposes `fee_type` and `fee_multiplier`.

Official references:

- https://docs.kalshi.com/websockets
- https://docs.kalshi.com/websockets/orderbook-updates
- https://docs.kalshi.com/websockets/public-trades
- https://docs.kalshi.com/websockets/market-ticker
- https://docs.kalshi.com/getting_started/market_lifecycle
- https://docs.kalshi.com/api-reference/market/get-series
- https://docs.kalshi.com/getting_started/fee_rounding

The authenticated WebSocket requires the existing project Kalshi API key/private
key configuration, but this audit does not place orders and does not need trading
write permissions.

## Prospective synchronized capture plan

For each future LAV cycle admitted to the timing sample:

1. Resolve the open KXHIGH event and all relevant brackets for each target
   station before the watch window begins. Save exact market/series metadata and
   settlement rules.
2. Start the Kalshi WebSocket at least one minute before the expected LAV
   availability window. Subscribe to `orderbook_delta`, `trade`, `ticker`, and
   `market_lifecycle_v2` for those exact market tickers.
3. Preserve the raw WebSocket message append-only with local UTC receive time,
   monotonic time, capture index, `sid`, `seq`, exchange `ts_ms` when present,
   market ticker, and raw-message SHA-256. Never reconstruct a missing book delta
   silently; a sequence gap invalidates that market interval until a new snapshot
   is obtained and recorded.
4. In parallel, run this audit's `watch-cycle` LAV collector at the frozen
   30-second source polling cadence. Both collectors use the same machine clock.
5. When LAV becomes feature-ready, preserve the exact latest reconstructed book
   at or before readiness. Continue market capture for at least 15 minutes.
6. Record the first subsequent order-book sequence change, first subsequent
   trade, executable top-of-book/depth at 0–1, 1–5 and 5–15 minutes, and whether
   the market was `active` throughout the purported stale window.
7. Bind the event to the exact series fee definition and apply the current fee
   and rounding contract. No profitability statement is allowed without depth
   and no-fill treatment.
8. If WebSocket coverage disconnects, sequence continuity fails, market status is
   inactive, or source receipt is left-censored, the event is retained but marked
   timing-ineligible rather than patched with candles.

### Restart/resume contract

- WebSocket raw messages and LAV receipt events are append-only JSONL.
- Each process writes an atomic run manifest first, including host clock sample,
  git commit, config hash and exact market/source identities.
- On restart, record a discontinuity event and obtain fresh order-book snapshots;
  never assume deltas across the gap.
- A completed event gets a sealed manifest with file hashes and coverage bounds.

### Promotion threshold

Do not emit `MARKET_LEAD_PASS` or `MARKET_LEAD_FAIL` until the frozen minimum of
20 usable genuinely first-seen source events across at least three UTC dates is
met. Until then, `MARKET_TIMING_UNMEASURED` remains the only admissible market
verdict.

