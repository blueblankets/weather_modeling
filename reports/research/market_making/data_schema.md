# Market Making — Data Schema & Requirements

## Available Data

### 0. Live Kalshi Order Book (Public API, No Auth Needed)
**Endpoint:** `https://api.elections.kalshi.com/trade-api/v2`

| Endpoint | Description | Auth Needed |
|----------|-------------|-------------|
| `/events?series_ticker=KXHIGHLAX&status=open&with_nested_markets=true` | List open events with bracket markets | No |
| `/markets/{ticker}/orderbook` | Full order book depth (all YES/NO bid levels) | No |

**Data returned by `/events` endpoint per market:**
- `yes_bid_dollars`, `yes_ask_dollars` — top-level bid/ask prices
- `yes_bid_size_fp`, `yes_ask_size_fp` — top-level bid/ask sizes (CONTRACTS AVAILABLE)
- `volume_fp`, `volume_24h_fp`, `open_interest_fp` — volume metrics
- `last_price_dollars`, `previous_yes_bid_dollars`, `previous_yes_ask_dollars`
- `strike_type`, `cap_strike`, `ticker`, `close_time`, `status`

**Data returned by `/markets/{ticker}/orderbook`:**
- `orderbook_fp.yes_dollars`: Arrays of `[price, count]` for YES bids (all levels)
- `orderbook_fp.no_dollars`: Arrays of `[price, count]` for NO bids (all levels)
- Sorted ascending by price; best bid is the last element
- Implied YES ask = 1.0 - best NO bid
- Implied NO ask = 1.0 - best YES bid
- Access with `depth=N` parameter (0=all levels, 1-100)

**Update vs prior analysis (July 2026):**
- Bid/ask sizes ARE available via the live API (`yes_bid_size_fp`, `yes_ask_size_fp`)
- Full order book depth IS available via the API (no auth)
- The prior gap analysis was done without testing the live API

### 1. 1-Minute KXHIGH Snapshots (18 cities, ~2.8 GB)
**Location:** `E:\Projects\kalshi_weather_agent_loops\data\raw\kalshi_1min\`

| City        | File                        | Size (MB) |
|-------------|-----------------------------|-----------|
| Los Angeles | KXHIGHLAX_1min_2026.csv     | 226       |
| New York    | KXHIGHNY_1min_2026.csv      | 221       |
| Chicago     | KXHIGHCHI_1min_2026.csv     | 216       |
| Miami       | KXHIGHMIA_1min_2026.csv     | 204       |
| Denver      | KXHIGHDEN_1min_2026.csv     | 185       |
| ... 14 more | ...                         | 100-175   |

**Schema (27 columns):**

| Column            | Type    | Description                            |
|-------------------|---------|----------------------------------------|
| city              | str     | City name                              |
| nws_station       | str     | NWS station ID (e.g., KLAX)            |
| series_ticker     | str     | Event series (e.g., KXHIGHLAX)         |
| event_date        | date    | Settlement date (YYYY-MM-DD)           |
| event_ticker      | str     | Event ticker                           |
| bracket_ticker    | str     | Bracket ticker                         |
| strike_type       | str     | greater/between/less                   |
| floor_strike      | float   | Lower bound                            |
| cap_strike        | float   | Upper bound                            |
| candle_ts_utc     | datetime| Snapshot timestamp (UTC)               |
| end_period_ts     | int     | Unix timestamp of period end           |
| yes_bid_open      | float   | Bid at open of minute                  |
| yes_bid_high      | float   | Highest bid in minute                  |
| yes_bid_low       | float   | Lowest bid in minute                   |
| yes_bid_close     | float   | Bid at close of minute                 |
| yes_ask_open      | float   | Ask at open of minute                  |
| yes_ask_high      | float   | Highest ask in minute                  |
| yes_ask_low       | float   | Lowest ask in minute                   |
| yes_ask_close     | float   | Ask at close of minute                 |
| midpoint          | float   | (bid_close + ask_close) / 2            |
| trade_open        | float   | Trade price at open                    |
| trade_high        | float   | Highest trade price in minute          |
| trade_low         | float   | Lowest trade price in minute           |
| trade_close       | float   | Last trade price in minute             |
| trade_volume      | float   | Volume traded in minute                |
| actual_temp       | float   | Actual temperature (settled)           |
| result            | str     | yes/no (market outcome)                |

**Coverage:** Jan 2026 onwards. ~140M rows total across all 18 cities.
**Granularity:** 1-minute bars (OHLC for bid, ask, and trade prices).

### 2. T-24h Snapshots (Historical, Multi-City)
**Location:** `E:\Projects\kalshi_weather_agent_loops\data\raw\kalshi_allcities_t24h_2026.csv`

~24h before each event close, a single snapshot was taken. Used for the original weather model error analysis. Not sufficient for market making.

### 3. LOWT Data (3 cities)
**Location:** `E:\Projects\kalshi_weather_agent_loops\data\raw\KXLOWT*_prices.csv`

Multi-snapshot data for LOWT (low temperature) events in LAX/CHI/SFO. Lower overall liquidity but tighter spreads.

---

## Minimum Data Requirements for Market Making

### To run a spread capture strategy:
| Requirement                    | Status           | Workaround                |
|--------------------------------|------------------|---------------------------|
| Bid/ask prices at entry time   | PARTIAL          | Use 1-min OHLC            |
| Bid/ask sizes (depth)          | NOT AVAILABLE    | Estimate from open interest|
| Trade flow / tick data         | NOT AVAILABLE    | Use trade volume as proxy  |
| Volume-weighted execution      | NOT AVAILABLE    | Use midpoint fills         |

### To run a full market making strategy:
| Requirement                    | Status           | Notes                     |
|--------------------------------|------------------|---------------------------|
| Real-time order book           | NOT AVAILABLE    | Need API access           |
| Tick-level trade data          | NOT AVAILABLE    | Need Kalshi WebSocket     |
| Bid/ask depth at multiple levels| NOT AVAILABLE   | Need Kalshi REST API      |
| Maker/taker fee schedule       | PARTIAL          | Doc-implied formula: 0.25 × 0.07 × p × (1-p) |
| Historical fills / P&L data    | NOT AVAILABLE    | Need Kalshi API           |
| Inventory tracking             | NOT AVAILABLE    | Need execution data       |

### Key Gaps for Full MM Research (Updated July 2026)

| Requirement | Status | Resolution |
|-------------|--------|------------|
| Order book depth (bid sizes at each level) | **AVAILABLE** | `/markets/{ticker}/orderbook` API (no auth) |
| Top-level bid/ask sizes | **AVAILABLE** | `yes_bid_size_fp` / `yes_ask_size_fp` from events API |
| Trade-level tick data | NOT AVAILABLE | Need Kalshi WebSocket or `/markets/{ticker}/trades` |
| Real-time order book updates | NOT AVAILABLE | Need WebSocket stream |
| Historical order book depth | NOT AVAILABLE | Only 1-min OHLC saved historically |
| Maker/taker fee schedule | PARTIAL | Doc-implied formula: 0.25 × 0.07 × p × (1-p) for maker |
| Fill probability model | NOT AVAILABLE | Need to simulate from depth changes |
| Historical fills / P&L data | NOT AVAILABLE | Need Kalshi API with auth |

### Previously listed as gaps (now resolved):
- ~~Bid/ask sizes (depth)~~ ✅ Available via live API
- ~~Real-time or WebSocket order book~~ ✅ REST API gives point-in-time full book
- ~~API access needed~~ ✅ Public API works for read-only analysis

---

## What 1-Min Data Enables Right Now

Even without live API access, the 1-min data lets us:

1. **Simulate spread capture**: Enter at bid, exit at ask (or vice versa) within the same minute window — limited by 1-min resolution.
2. **Analyze spread dynamics**: How does spread vary by city, time-of-day, time-to-close, volume?
3. **Detect order flow imbalance**: Compare trade price vs midpoint to see if buyers or sellers dominate.
4. **Backtest entry timing**: Find the optimal window to leg into a bracket position.
5. **Estimate execution costs**: What slippage would you face entering/exiting different bracket ranks?
