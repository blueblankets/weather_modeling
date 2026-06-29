# Future Agent Action Plan

## Objective
Build a proper multi-city historical Kalshi dataset using the candlestick-based approach that produced the original KLAX T-24h data.

## The Problem
The `/historical/markets` endpoint returns settlement-time prices (not T-24h tradeable prices). The original `collect_kalshi_t24h.py` script for KLAX works because it:
1. Gets market tickers from `/historical/markets` (this correctly returns the markets that existed)
2. Queries the **candlestick endpoint** at a specific timestamp (T-24h before close) to get the actual tradeable prices at that time

The candlestick approach is what gives the correct T-24h prices. The historical data already collected in `data/raw/*_historical.csv` has correct results/expiration_values but wrong prices — use these CSVs as a starting point to know which markets existed, then overlay the correct T-24h prices from candlesticks.

## Implementation Plan

### Phase 1: Build the Multi-City Collector (30 min coding)

1. **Read `strategies/weather_model_error_lax_t24h/src/collect_kalshi_t24h.py`** — this is the working template. Key functions:
   - `get_markets(event_ticker)`: tries `/historical/markets` first, then `/markets`
   - `get_candle_near(ticker, target_ts, is_hist)`: gets candlestick data at a specific timestamp
   - The script iterates dates from Feb 2025, for each date gets the event's markets, then for each market gets the candlestick at T-24h

2. **Adapt for multi-city** — change `make_ticker()` to accept a series parameter (KXHIGHLAX, KXHIGHNY, etc.)

3. **Series to collect** (in priority order for weather research):
   - KXHIGHNY, KXLOWTNYC (NYC)
   - KXHIGHCHI, KXLOWTCHI (Chicago)
   - KXHIGHTSFO, KXLOWTSFO (San Francisco)
   - KXHIGHTPHX, KXLOWTPHX (Phoenix)
   - KXHIGHTDC, KXLOWTDC (Washington DC)

4. **Output**: One CSV per series in `data/raw/{series}_t24h.csv` with the same schema as `kalshi_lax_t24h_prices.csv`

### Phase 2: Merge with ACIS/METAR Data (15 min)

5. **ACIS weather** — already collected for all 13 stations in `data/external/acis_*.csv`. Merge on `event_date`.

6. **IEM METAR data** — the hourly METAR data for each city needs to be collected. Use `scripts/data/collect_acis_weather.py` as a template (it uses the Mesonet API which is the IEM data source). For each city, collect hourly METARs to compute the NWSvsMETAR discrepancy.

### Phase 3: Validate Strategy Across Cities (60 min compute)

7. **Run the unified strategy on each city**:
   - Load T-24h prices
   - Compute bracket ranks
   - Apply low-volume filter
   - Compute vol trade (Buy R1, Sell R3+, maker fees)
   - Compare results across cities

8. **Document findings** in each city under `resources/cities/{city}/`

### Key Details for the Collector

- **Base URL**: `https://api.elections.kalshi.com/trade-api/v2`
- **Delay**: 0.15s between calls (as in the original script — it works)
- **Candlestick endpoint**: `/historical/markets/{ticker}/candlesticks` or `/series/{series}/markets/{ticker}/candlesticks`
- **Target timestamp**: 24 hours before `close_time` (use the `close_time` field from the market data, subtract 24h)
- **Rate limiting**: The original script used 0.15s delay and handled 429s with exponential backoff
- **Authentication**: None needed for reading market data from `api.elections.kalshi.com`

### Files to Read Before Starting
- `strategies/weather_model_error_lax_t24h/src/collect_kalshi_t24h.py` — the working template
- `scripts/data/historical_collector.py` — the (broken) attempt, learn from its mistakes
- `strategies/unified_volatility_nws/` — the best strategy to cross-validate

### Quick Start Command
```bash
cd E:/Projects/kalshi_weather_agent_loops
.venv/Scripts/python strategies/weather_model_error_lax_t24h/src/collect_kalshi_t24h.py
```
This runs the original KLAX collector. Adapt it for other cities by changing the series ticker in `make_ticker()`.
