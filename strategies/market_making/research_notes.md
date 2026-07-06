# Market Making Research Notes

This file has been replaced by comprehensive analysis.

**See:**
- `reports/research/market_making/live_order_book_analysis.md` — Full live API analysis
- `reports/research/market_making/data_schema.md` — Updated data schema with API info
- `scripts/research/market_making_orderbook.py` — Order book scanner & analysis
- `scripts/research/market_making_depth_analysis.py` — Deep order book analysis

**Key discovery (July 2026):** The Kalshi public API (`/markets/{ticker}/orderbook`) provides full order book depth with bid sizes at all price levels — no authentication required. This was previously assumed unavailable.
